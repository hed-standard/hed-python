"""Utilities for loading and outputting HED schema."""

from __future__ import annotations

import functools
import json
import os
import warnings
from collections import defaultdict
from urllib.error import URLError

from semantic_version import Version

from hed.errors.exceptions import HedExceptions, HedFileError
from hed.schema import hed_cache
from hed.schema.hed_schema import HedSchema
from hed.schema.hed_schema_group import HedSchemaGroup
from hed.schema.schema_header_util import validate_version_string
from hed.schema.schema_io import schema_util
from hed.schema.schema_io.df2schema import SchemaLoaderDF
from hed.schema.schema_io.json2schema import SchemaLoaderJSON
from hed.schema.schema_io.schema_merge import (
    GroupSpec,
    merge_group,
    resolve_group,
    settle_merged_file_rows,
    use_standard_spelling,
)
from hed.schema.schema_io.wiki2schema import SchemaLoaderWiki
from hed.schema.schema_io.xml2schema import SchemaLoaderXML

MAX_MEMORY_CACHE = 40


def load_schema_version(xml_version=None, xml_folder=None) -> HedSchema | HedSchemaGroup:
    """Return a HedSchema or HedSchemaGroup extracted from xml_version

    Parameters:
        xml_version (str or list): List or str specifying which official HED schemas to use. It must be given:
                                           no schema is loaded by default.
                                           A json str format is also supported,
                                           based on the output of HedSchema.get_formatted_version
                                           Basic format: `[schema_namespace:][library_name_]X.Y.Z`.
                                           A str may hold several entries separated by commas; spaces around
                                           an entry of a str are ignored. An entry of a list is read as written.
        xml_folder (str): Path to a folder containing schema.

    Returns:
        Union[HedSchema, HedSchemaGroup]: The schema or schema group extracted.

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED for every failure: no version is given (None, an empty string or list, an
            empty entry, or a namespace with no version), a version is not a semantic version, the specified version
            cannot be found or loaded, or the versions cannot be combined.
    """
    _require_version(xml_version)
    # Check if we start and end with a square bracket, or double quote. This might be valid json
    if isinstance(xml_version, str) and ((xml_version[0], xml_version[-1]) in [("[", "]"), ('"', '"')]):
        try:
            xml_version = json.loads(xml_version)
        except json.decoder.JSONDecodeError as e:
            raise HedFileError(
                HedExceptions.SCHEMA_LOAD_FAILED, f"Version specification is not valid JSON: {e}", xml_version
            ) from e
        _require_version(xml_version)
    if isinstance(xml_version, list):
        xml_versions = parse_version_list(xml_version)
        schemas = [
            _load_schema_version(xml_version=version, xml_folder=xml_folder) for version in xml_versions.values()
        ]
        if len(schemas) == 1:
            return schemas[0]

        name = ",".join([schema.version for schema in schemas])
        return HedSchemaGroup(schemas, name=name)
    else:
        # Only here: the entries of a list reach _load_schema_version joined by commas, and they are not trimmed.
        xml_version = ",".join(entry.strip() for entry in xml_version.split(","))
        return _load_schema_version(xml_version=xml_version, xml_folder=xml_folder)


def _require_version(xml_version):
    """Raise SCHEMA_LOAD_FAILED unless a version specification is given: no schema version is chosen for the caller.

    Parameters:
        xml_version: The version specification passed to load_schema_version.

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED if the value is None, empty, only blanks, an empty list, or neither a
            string nor a list.
    """
    if isinstance(xml_version, str) and xml_version.strip():
        return
    if isinstance(xml_version, list) and xml_version:
        return
    raise HedFileError(
        HedExceptions.SCHEMA_LOAD_FAILED,
        f"A schema version must be given; found {xml_version!r}",
        None,
    )


def _missing_version_error(version_spec):
    """Return the SCHEMA_LOAD_FAILED error for a version specification with an empty entry or no version."""
    return HedFileError(
        HedExceptions.SCHEMA_LOAD_FAILED,
        f"A schema version must be given; the version specification {version_spec!r} has an entry with no version",
        version_spec,
    )


def load_schema(hed_path, schema_namespace=None, schema=None, name=None, xml_folder=None) -> HedSchema:
    """Load a schema from the given file or URL path.

    Parameters:
        hed_path (str): A filepath or url to open a schema from.
            If loading a TSV file, this should be a single filename where:
            Template: basename.tsv, where files are named basename_Struct.tsv, basename_Tag.tsv, etc.
            Alternatively, you can point to a directory containing the .tsv files.
        schema_namespace (str or None): The name_prefix all tags in this schema will accept.
        schema (HedSchema or None): Deprecated; removal scheduled for 2.0.0. A HED schema to parse
            this file into (it must be a with-standard schema with the same value). The passed
            schema is copied, not changed. Combine
            schemas with a version list in load_schema_version instead.
        name (str or None): User supplied identifier for this schema
        xml_folder (str or None): Folder searched first for the standard schema partner of an
            unmerged partnered library; the normal cache is used when the partner is not there.

    Returns:
        HedSchema: The loaded schema. An unmerged partnered library is returned combined with its
            standard schema partner.

    Raises:
        HedFileError: Empty path passed.
        HedFileError: Unknown extension.
        HedFileError: Any fatal issues when loading the schema.

    """
    if not hed_path:
        raise HedFileError(HedExceptions.SCHEMA_LOAD_FAILED, "Empty file path passed to load_schema", filename=hed_path)

    is_url = hed_cache._check_if_url(hed_path)
    if is_url:
        try:
            file_as_string = schema_util.url_to_string(hed_path)
        except URLError as e:
            raise HedFileError(
                HedExceptions.SCHEMA_LOAD_FAILED, f"Cannot read the schema at URL '{hed_path}': {e}", hed_path
            ) from e
        return from_string(
            file_as_string,
            schema_format=os.path.splitext(hed_path.lower())[1],
            schema_namespace=schema_namespace,
            schema=schema,
            name=name,
            xml_folder=xml_folder,
        )

    # The URL branch above returns through from_string, which warns once itself.
    _warn_if_schema_parameter(schema)
    lower_path = hed_path.lower()
    if lower_path.endswith(".tsv") or os.path.isdir(hed_path):
        if schema is not None:
            raise HedFileError(
                HedExceptions.SCHEMA_LOAD_FAILED,
                "Cannot pass a schema to merge into spreadsheet loading currently.",
                filename=name,
            )
        loader = SchemaLoaderDF(hed_path, None, name=name or "")
    elif lower_path.endswith((".xml", ".mediawiki", ".json")):
        loader = _open_schema_loader(os.path.splitext(lower_path)[1], filename=hed_path, schema=schema, name=name)
    else:
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            "Unknown schema extension: a schema file ends in .xml, .mediawiki, .json or .tsv, or is a TSV folder",
            filename=hed_path,
        )

    hed_schema = _finish_load(loader, xml_folder)
    if schema_namespace:
        hed_schema.set_schema_prefix(schema_namespace=schema_namespace)

    return hed_schema


def from_string(
    schema_string, schema_format=".xml", schema_namespace=None, schema=None, name=None, xml_folder=None
) -> HedSchema:
    """Create a schema from the given string.

    Parameters:
        schema_string (str): An XML or MEDIAWIKI file as a single long string
        schema_format (str):         The schema format of the source schema string.
            Allowed normal values: .mediawiki, .xml, .json
        schema_namespace (str, None):  The name_prefix all tags in this schema will accept.
        schema (HedSchema or None): Deprecated; removal scheduled for 2.0.0. A HED schema to parse
            this file into (it must be a with-standard schema with the same value). The passed
            schema is copied, not changed. Combine
            schemas with a version list in load_schema_version instead.
        name (str or None): User supplied identifier for this schema
        xml_folder (str or None): Folder searched first for the standard schema partner of an
            unmerged partnered library; the normal cache is used when the partner is not there.

    Returns:
        HedSchema: The loaded schema. An unmerged partnered library is returned combined with its
            standard schema partner.

    :raises HedFileError:
        - If empty string or invalid extension is passed.
        - Other fatal formatting issues with file

    Notes:
        - The loading is determined by file type.

    """
    if not schema_string:
        raise HedFileError(HedExceptions.SCHEMA_LOAD_FAILED, "Empty string passed to from_string", filename=name)

    _warn_if_schema_parameter(schema)
    if isinstance(schema_string, str):
        # Replace carriage returns with new lines since this might not be done by the caller
        schema_string = schema_string.replace("\r\n", "\n")

    loader = _open_schema_loader(schema_format, schema_as_string=schema_string, schema=schema, name=name)
    hed_schema = _finish_load(loader, xml_folder)
    if schema_namespace:
        hed_schema.set_schema_prefix(schema_namespace=schema_namespace)
    return hed_schema


def from_dataframes(schema_data, schema_namespace=None, name=None) -> HedSchema:
    """Create a schema from the given string.

    Parameters:
        schema_data (dict of str or None): A dict of DF_SUFFIXES:file_as_string_or_df
                              Should have an entry for all values of DF_SUFFIXES.
        schema_namespace (str, None):  The name_prefix all tags in this schema will accept.
        name (str or None): User supplied identifier for this schema

    Returns:
        HedSchema:  The loaded schema.

    Raises:
        HedFileError: If empty/invalid parameters.
        Exception: Other fatal I/O or formatting issues.

    Notes:
        - The loading is determined by file type.

    """
    if not schema_data or not isinstance(schema_data, dict):
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED, "Empty or non dict value passed to from_dataframes", filename=name
        )

    loader = SchemaLoaderDF(None, schema_data, name=name or "")
    hed_schema = _finish_load(loader, None)

    if schema_namespace:
        hed_schema.set_schema_prefix(schema_namespace=schema_namespace)

    return hed_schema


def _warn_if_schema_parameter(schema):
    """Warn once per call site that the schema= parameter is deprecated (removal scheduled for 2.0.0)."""
    if schema is not None:
        warnings.warn(
            "The schema= parameter of load_schema and from_string is deprecated and will be removed in "
            "hedtools 2.0.0; combine schemas with a version list in load_schema_version instead.",
            DeprecationWarning,
            stacklevel=3,
        )


def _open_schema_loader(schema_format, filename=None, schema_as_string=None, schema=None, name=None):
    """Construct the loader for a format; construction reads only the header attributes.

    Parameters:
        schema_format (str): ".xml", ".mediawiki" or ".json" (a file extension).
        filename (str or None): Path to load from, or None when loading from a string.
        schema_as_string (str or None): The whole file as a string, or None when loading from a file.
        schema (HedSchema or None): Existing schema to append into (deprecated path).
        name (str or None): User supplied identifier.

    Returns:
        SchemaLoader: A loader whose ``.schema`` carries the header attributes; call ``_load()``
            to parse the body.

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED for any other format.
    """
    loaders = {".xml": SchemaLoaderXML, ".mediawiki": SchemaLoaderWiki, ".json": SchemaLoaderJSON}
    for extension, loader_class in loaders.items():
        if schema_format.endswith(extension):
            return loader_class(filename, schema_as_string, schema, None, name or "")
    raise HedFileError(
        HedExceptions.SCHEMA_LOAD_FAILED,
        f"Unknown schema format '{schema_format}': a schema is .xml, .mediawiki or .json",
        filename=filename or name,
    )


def _finish_load(loader, xml_folder):
    """Parse a header-read loader into a complete schema, combining an unmerged library with its partner.

    Loaders return exactly what a file declares; for an unmerged partnered library that is the
    library's own elements only. Such a file is the one-member namespace group: the partner is loaded
    once through the cache and copied, and the library is inserted into that copy.
    Standard schemas, unpartnered libraries, merged library files, and appends into an existing
    schema are simply parsed.

    Parameters:
        loader (SchemaLoader): A constructed loader (header attributes read, body not yet parsed).
        xml_folder (str or None): Folder searched first for the partner; falls back to the cache.

    Returns:
        HedSchema: The complete schema.

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED if the partner cannot be loaded.
    """
    header = loader.schema
    if loader.appending_to_schema or not header.with_standard:
        return loader._load()
    if header.merged:
        # A merged file holds its own copy of the standard; its standard tags take the partner's spelling, and a
        # row of its own extra sections with the key of a partner row must have that row's contents.
        schema = loader._load()
        use_standard_spelling(schema, _local_partner(header.with_standard, xml_folder))
        settle_merged_file_rows(schema)
        schema.finalize_dictionaries()
        return schema
    spec = GroupSpec(partner=header.with_standard, members=[loader], base=None, name=loader.name)
    return merge_group(
        spec,
        functools.partial(_load_partner, xml_folder=xml_folder),
        functools.partial(_local_partner, xml_folder=xml_folder),
    )


def _load_partner(with_standard, xml_folder=None):
    """Load a standard schema partner: from xml_folder if present there, else from the cache.

    Parameters:
        with_standard (str): The standard schema version.
        xml_folder (str or None): Folder to search first.

    Returns:
        HedSchema: The shared cached standard schema (callers must copy before modifying).

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED wrapping the underlying failure.
    """
    try:
        return _load_schema_version(xml_version=with_standard, xml_folder=xml_folder)
    except HedFileError as e:
        error = e
        # The folder has no file for the version, or has one that cannot be loaded.
        if xml_folder and e.code == HedExceptions.SCHEMA_LOAD_FAILED:
            try:
                return _load_schema_version(xml_version=with_standard, xml_folder=None)
            except HedFileError as e2:
                error = e2
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            message=f"Cannot load withStandard schema '{with_standard}'",
            filename=error.filename,
        ) from error


def _local_partner(with_standard, xml_folder=None):
    """Return a standard schema partner if its file is on this machine, else None; never downloads.

    Parameters:
        with_standard (str): The standard schema version.
        xml_folder (str or None): Folder to search first; then the cache and the bundled schemas.

    Returns:
        HedSchema or None: The shared cached standard schema (callers must not modify it), or None.
    """
    for folder in dict.fromkeys((xml_folder, None)):
        if hed_cache.get_local_hed_version_path(with_standard, local_hed_directory=folder):
            try:
                return _load_schema_version(xml_version=with_standard, xml_folder=folder)
            except HedFileError:
                return None
    return None


# If this is actually used, we could easily add other versions/update this one
def get_hed_xml_version(xml_file_path) -> str:
    """Get the version number from a HED XML file.

    Parameters:
        xml_file_path (str): The path to a HED XML file.

    Returns:
        str: The version number of the HED XML file.

    :raises HedFileError:
        - There is an issue loading the schema
    """
    parser = SchemaLoaderXML(xml_file_path)
    return parser.schema.version


def parse_version_list(xml_version_list) -> dict:
    """Takes a list of xml versions and returns a dictionary split by prefix

        e.g. ["score", "lang"] will return {"": "score, lang"}
        e.g. ["score", "lang", "ol:otherlib"] will return {"": "score, lang", "ol:": "otherlib"}

    Parameters:
        xml_version_list (list): List of str specifying which HED schemas to use

    Returns:
        dict: A dictionary of version strings split by prefix.
    """
    out_versions = defaultdict(list)
    spellings = {}
    for version in xml_version_list:
        schema_namespace = ""
        if not isinstance(version, str):
            raise HedFileError(
                HedExceptions.SCHEMA_LOAD_FAILED,
                f"Must specify schema version by number, found no version on {xml_version_list} schema.",
                filename=None,
            )
        if ":" in version:
            schema_namespace, version = _split_namespace(version)
        if not version.strip():
            raise _missing_version_error(xml_version_list)
        # Namespace names are case-insensitive (issue #1530): ts: and TS: are one namespace group,
        # written as first seen.
        schema_namespace = spellings.setdefault(schema_namespace.casefold(), schema_namespace)
        # A repeated schema is kept so the namespace-group rules report it.
        out_versions[schema_namespace].append(version)

    out_versions = {
        key: ",".join(value) if not key else f"{key}:" + ",".join(value) for key, value in out_versions.items()
    }

    return out_versions


def _split_namespace(version_spec):
    """Split a version specification at its first colon into the namespace name and the rest.

    Parameters:
        version_spec (str): A version specification that contains a colon, such as ``ts:8.5.0``.

    Returns:
        tuple[str, str]: The namespace name and the text after the colon.

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED when the namespace name is empty (``:8.5.0``): a namespace name is one
            or more ASCII letters.
    """
    schema_namespace, _, rest = version_spec.partition(":")
    if not schema_namespace:
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            f"Version specification '{version_spec}' has an empty namespace name before ':'; "
            "a namespace name is one or more ASCII letters",
            version_spec,
        )
    return schema_namespace, rest


def _split_library(xml_version):
    """Split a library version at its first underscore into the library name and the version.

    Parameters:
        xml_version (str): A library version that contains an underscore, such as ``score_2.1.0``.

    Returns:
        tuple[str, str]: The library name and the version.

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED when the library name is empty (``_8.5.0``): a library version is the
            library name, an underscore and the version.
    """
    library_name, _, version = xml_version.partition("_")
    if not library_name:
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            f"Version specification '{xml_version}' has an empty library name before '_'; "
            "a library version is the library name, an underscore and the version",
            xml_version,
        )
    return library_name, version


@functools.lru_cache(maxsize=MAX_MEMORY_CACHE)
def _load_schema_version(xml_version=None, xml_folder=None):
    """Return specified version

    Parameters:
        xml_version (str): HED version format string. Expected format: '[schema_namespace:][library_name_]X.Y.Z'
                           Further versions can be added comma separated after the version number/library name.
                           e.g. "lib:library_x.y.z,otherlibrary_x.y.z" loads "library" and "otherlibrary" into "lib:"
                           The schema namespace must be the same and not repeated if loading multiple merged schemas.

        xml_folder (str): Path to a folder containing schema.

    Returns:
        HedSchema: The requested HedSchema object.

    Raises:
        HedFileError: The xml_version is not valid.
        HedFileError: The specified version cannot be found or loaded.
        HedFileError: SCHEMA_LOAD_FAILED - the versions in the namespace cannot be combined.
        HedFileError: Other fatal errors loading the schema (These are unlikely if you are not editing them locally).
        HedFileError: The prefix is invalid.
    """
    schema_namespace = ""
    name = xml_version
    if not isinstance(xml_version, str) or not xml_version.strip():
        raise _missing_version_error(xml_version)
    if ":" in xml_version:
        schema_namespace, xml_version = _split_namespace(xml_version)
    xml_versions = xml_version.split(",")
    if any(not version.strip() for version in xml_versions):
        raise _missing_version_error(name)

    if len(xml_versions) == 1:
        return _load_schema_version_sub(xml_versions[0], schema_namespace, xml_folder=xml_folder, name=name)

    # A namespace group: read every header first, decide the rules and the load order, then parse.
    loaders = [
        _open_schema_loader(".xml", filename=_resolve_version_path(version, xml_folder), name=name)
        for version in xml_versions
    ]
    spec = resolve_group(loaders, name=name)
    hed_schema = merge_group(
        spec,
        functools.partial(_load_partner, xml_folder=xml_folder),
        functools.partial(_local_partner, xml_folder=xml_folder),
    )
    if schema_namespace:
        hed_schema.set_schema_prefix(schema_namespace)
    return hed_schema


def _load_schema_version_sub(xml_version, schema_namespace="", xml_folder=None, schema=None, name=""):
    """Return specified version (single version only for this one).

    Parameters:
        xml_version (str): HED version format string. Expected format: '[library_name_]X.Y.Z'.
        schema_namespace (str): The prefix this will have
        xml_folder (str): Path to a folder containing schema
        schema (HedSchema or None): A HED schema to merge this new file into.
        name (str): User supplied identifier for this schema

    Returns:
        HedSchema: The requested HedSchema object.

    Raises:
        HedFileError: For the following issues:
        - The xml_version is not valid.
        - The specified version cannot be found or loaded
        - Other fatal errors loading the schema (These are unlikely if you are not editing them locally)
        - The prefix is invalid
    """
    hed_file_path = _resolve_version_path(xml_version, xml_folder)
    return load_schema(
        hed_file_path, schema_namespace=schema_namespace, schema=schema, name=name, xml_folder=xml_folder
    )


def _resolve_version_path(xml_version, xml_folder=None):
    """Return the path of the cached (or xml_folder) file for one version string.

    Parameters:
        xml_version (str): '[library_name_]X.Y.Z'; it must not be empty.
        xml_folder (str or None): Folder to search instead of the cache.

    Returns:
        str: Path to the schema file.

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED when no version is given, the version is not a semantic version, or no
            file exists for it.
    """
    if not xml_version or not xml_version.strip():
        raise _missing_version_error(xml_version)

    # Parse library name from version string before validation
    library_name = ""
    version_to_validate = xml_version
    if "_" in xml_version:
        library_name, version_to_validate = _split_library(xml_version)
        # A library name is written in lowercase but read in any case: Score_2.1.0 names the file of score_2.1.0.
        library_name = library_name.lower()

    # Validate the version string format
    validation_error = validate_version_string(version_to_validate)
    if validation_error:
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            f"Version '{version_to_validate}' is not a semantic version: {validation_error}",
            xml_version,
        )
    # A version specification may not name a standard schema earlier than 8.0.0
    # (SCHEMA_LOAD_FAILED; issue #1522).
    if not library_name and Version(version_to_validate).major < 8:
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            f"Standard schema version '{version_to_validate}' is earlier than 8.0.0 and cannot be loaded.",
            xml_version,
        )

    try:
        hed_file_path = hed_cache.get_hed_version_path(
            version_to_validate,
            library_name=library_name,
            local_hed_directory=xml_folder,
        )
        if hed_file_path:
            return hed_file_path
        known_versions = hed_cache.get_hed_versions(
            xml_folder, library_name=library_name if library_name else "all", check_prerelease=True
        )
    except OSError as e:
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            f"Cannot read the schema cache {hed_cache.get_cache_directory(xml_folder)}: {e}",
            xml_version,
        ) from e

    library_string = f"for library '{library_name}'" if library_name else ""
    raise HedFileError(
        HedExceptions.SCHEMA_LOAD_FAILED,
        f"HED version {library_string}: '{version_to_validate}' not found. Check {hed_cache.get_cache_directory(xml_folder)} for cache or https://github.com/hed-standard/hed-schemas/tree/main/library_schemas. "
        f"Known versions {library_string}: {known_versions}.",
        "",
    )
