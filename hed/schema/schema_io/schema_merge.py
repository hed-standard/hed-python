"""Combine the schemas of a namespace group into one vocabulary.

Loading a version specification has three separable steps, and this module owns the last two:

1. Resolve each version string to a file (``hed.schema.hed_schema_io`` and the cache).
2. **Prepass** (:func:`resolve_group`): construct a loader for every file. Constructing a
   :class:`~hed.schema.schema_io.base2schema.SchemaLoader` reads only the header attributes, so
   the group rules - one listing per schema name, a single standard partner, an
   unpartnered library alone, a listed standard matching the partner - are decided and the load
   order chosen before any file body is parsed. A group that breaks a rule fails here.
3. **Merge** (:func:`merge_group`): pick the base - the first merged library file if no unmerged
   library is listed before it (it already contains the whole standard, so the standard is not loaded
   separately), else one copy of the cached standard partner - then parse each remaining member as what its file is
   (library-only for unmerged files, full for merged files) and insert its elements with the
   element compatibility rules applied to whatever is already present.

``load_schema`` on a single unmerged file is the degenerate case: one member, standard copied once.

Package-internal: nothing here is part of the public ``hed.schema`` API.
"""

from __future__ import annotations

import copy
import functools
from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd

from hed.errors.exceptions import HedExceptions, HedFileError
from hed.schema.hed_schema import HedSchema
from hed.schema.hed_schema_constants import (
    LIBRARY_ATTRIBUTE,
    UNMERGED_ATTRIBUTE,
    VERSION_ATTRIBUTE,
    WITH_STANDARD_ATTRIBUTE,
    HedKey,
    HedSectionKey,
    valid_header_attributes,
)
from hed.schema.hed_schema_entry import HedSchemaEntry
from hed.schema.schema_io import df_constants, df_util
from hed.schema.schema_io.base2schema import SchemaLoader

# Sections merged by name, in loader order (domains before their users). Unit classes
# and their units are handled together; tags last.
_SIMPLE_SECTIONS = (
    HedSectionKey.Properties,
    HedSectionKey.Attributes,
    HedSectionKey.UnitModifiers,
)

# Attributes a shared element may differ in (spec 3.1.2.4 element compatibility), casefolded: schema attribute
# names are case-insensitive (spec 3.1.5).
_NOT_COMPARED = (HedKey.InLibrary.casefold(), HedKey.HedID.casefold())

# Attributes whose values are names of case-insensitive elements (spec 3.1.5): unit classes, value classes and tags.
# Any other attribute whose definition has tagRange, unitClassRange or valueClassRange is treated the same way.
_CASE_INSENSITIVE_VALUES = (
    HedKey.UnitClass.casefold(),
    HedKey.ValueClass.casefold(),
    HedKey.RelatedTag.casefold(),
    HedKey.SuggestedTag.casefold(),
    HedKey.Rooted.casefold(),
)
_NAME_RANGES = (HedKey.TagRange, HedKey.UnitClassRange, HedKey.ValueClassRange)


@dataclass
class GroupSpec:
    """The load plan for one namespace group, decided from headers before any body is parsed.

    Attributes:
        partner (str): The standard schema version the group's libraries are partnered with
            ("" only when the group is a single unpartnered library or a single standard).
        members (list[SchemaLoader]): Header-only loaders for the library schemas, in listed
            order with listed standards removed. Each is parsed by ``merge_group``.
        base (SchemaLoader or None): The member whose file already contains the whole standard
            (the first merged library file, when no unmerged library is listed before it), or the lone
            standard/unpartnered schema when there are no partnered libraries. None means "copy the
            cached standard partner".
        name (str): User supplied identifier for the group, used in error messages.
    """

    partner: str
    members: list[SchemaLoader]
    base: SchemaLoader | None = None
    name: str = field(default="")


def resolve_group(loaders: list[SchemaLoader], name: str = "") -> GroupSpec:
    """Decide from headers alone whether a namespace group is legal and how to load it.

    Parameters:
        loaders (list[SchemaLoader]): One header-only loader per version string, in listed order.
        name (str): Identifier for messages.

    Returns:
        GroupSpec: The load plan.

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED with one issue per violated rule (all rules are checked).
    """
    members = list(loaders)
    issues = []
    issues += _check_one_version_per_schema(members)
    libraries = [loader for loader in members if loader.schema.library]
    standards = [loader for loader in members if not loader.schema.library]
    if len(members) > 1:
        for loader in libraries:
            if not loader.schema.with_standard:
                issues.append(
                    _rule_issue(f"Unpartnered library schema '{loader.schema.version}' must be alone in its namespace")
                )
    partners = sorted({loader.schema.with_standard for loader in libraries if loader.schema.with_standard})
    if len(partners) > 1:
        issues.append(_rule_issue(f"Library schemas in one namespace group have different partners: {partners}"))
    partner = partners[0] if len(partners) == 1 else ""
    for loader in standards:
        if partner and loader.schema.version_number != partner:
            issues.append(
                _rule_issue(
                    f"Standard schema '{loader.schema.version_number}' differs from the group partner '{partner}'"
                )
            )
    if issues:
        versions = [loader.schema.version for loader in loaders]
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            f"Cannot combine schemas {versions}: " + "; ".join(issue["message"] for issue in issues),
            filename=name,
            issues=issues,
        )

    if not libraries:
        # Only (identical) standards, or nothing partnered: the single remaining schema is the result.
        return GroupSpec(partner=partner, members=[], base=members[0], name=name)
    # A merged file holds the whole standard, so the first one serves as the base and the partner is not loaded as a
    # file of its own, wherever it is listed. The spelling of a name written with different capitalization in two
    # schemas does not depend on the base: merge_group applies the first listed spelling afterwards (spec 3.1.2.4).
    base = next((loader for loader in libraries if loader.schema.merged), None)
    if not partner:
        base = libraries[0]  # a single unpartnered library
    return GroupSpec(partner=partner, members=libraries, base=base, name=name)


def merge_group(
    spec: GroupSpec,
    load_partner: Callable[[str], HedSchema],
    local_partner: Callable[[str], HedSchema | None] | None = None,
) -> HedSchema:
    """Execute a load plan: parse the members and combine them into one finished schema.

    Parameters:
        spec (GroupSpec): The plan from :func:`resolve_group` (or a single-member plan).
        load_partner (Callable[[str], HedSchema]): Returns the shared, cached standard schema for a
            version string; used only when ``spec.base`` is None. The result is deep-copied, never
            modified.
        local_partner (Callable[[str], HedSchema | None] or None): Returns the standard schema for a version
            string if it is on this machine, else None, and never downloads. It gives the spelling of the
            standard tags in a merged library file (see :func:`use_standard_spelling`); None uses only the
            reserved tag names.

    Returns:
        HedSchema: A finished, finalized schema.

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED with one issue per incompatible element.
        HedFileError: SCHEMA_LIBRARY_INVALID when a rooted tag names an anchor that is not a
            standard schema tag.
    """
    if spec.base is not None:
        result = spec.base._load()
    else:
        result = copy.deepcopy(load_partner(spec.partner))
    if not spec.members:
        return result
    # Keep the partner this load used for the duplicate-row rule and the unmerged save (issue #1504): a copied
    # partner gives its rows now, before any library's are added; a merged base is not paired with a loaded
    # partner, so the function that finds one is kept and called only if the rows are needed.
    if spec.partner:
        if spec.base is None:
            result._partner_extras_keys = df_util.extras_key_sets(result.extras)
        else:
            result._partner_source = functools.partial(load_partner, spec.partner)

    loaded = [result if member is spec.base else member._load() for member in spec.members]
    if spec.partner and any(schema.merged for schema in loaded):
        partner = local_partner(spec.partner) if local_partner else None
        for schema in loaded:
            if schema.merged:
                use_standard_spelling(schema, partner)
    # Taken before anything is merged into the base, which is one of the members when a merged file is the base.
    listed_spellings = [_library_spellings(schema) for schema in loaded]
    listed_libraries = [schema.library for schema in loaded if schema.library]
    listed_keys = _listed_key_spellings(loaded)
    # Taken before any library's rows are added: a copied partner's rows, or the unmarked rows of a merged base.
    partner_rows = _partner_rows(result)
    # The rows of each merged member that repeat a partner key, for check_compliance: they are kept once, as the
    # partner's, so they are recorded before the rows are combined.
    merged_rows_with_partner_keys = {}
    for schema in loaded:
        rows = _library_rows_with_partner_keys(schema.extras, partner_rows) if schema.merged else {}
        if rows:
            merged_rows_with_partner_keys[schema.library] = rows
    issues = []
    for member, library in zip(spec.members, loaded, strict=True):
        if member is not spec.base:
            issues += merge_into(result, library)
    issues += _extra_row_conflicts(loaded, partner_rows, spec.partner)
    if issues:
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            f"{len(issues)} incompatible element(s) found while merging schemas {[s.version for s in loaded]}",
            filename=spec.name or loaded[0].name,
            issues=issues,
        )

    first = loaded[0]
    result.header_attributes = _merged_header(spec, loaded)
    unmerged = [schema for schema in loaded if schema is not result and schema.library and not schema.merged]
    result._unmerged_libraries = frozenset(schema.library for schema in unmerged)
    result._unmerged_extras_keys = {schema.library: df_util.extras_row_keys(schema.extras) for schema in unmerged}
    result.filename = first.filename
    result.name = first._name
    result.source_format = first.source_format
    result.prologue = first.prologue
    result.epilogue = first.epilogue
    result.missing_sections = list(dict.fromkeys(section for schema in loaded for section in schema.missing_sections))
    # Each member's single-schema errors, for check_compliance; a copied partner's own are not the group's.
    result.load_issues = [issue for schema in loaded for issue in schema.load_issues]
    # A partnered library may use everything its partner defines, the extras rows included (spec
    # Appendix A: a library's rows "are merged with those of the standard schema"). Every member of the
    # group contributes its rows; the base (partner copy or merged file) already holds its own.
    for library in loaded:
        if library is not result:
            result.extras = _merge_extras(library, result.extras, partner_rows)
    if result.merged:
        result.extras = _drop_library_rows_with_partner_keys(result.extras, partner_rows)
    result.extras = _use_listed_key_spelling(result.extras, listed_keys)
    _use_listed_spelling(result, listed_spellings)
    _use_listed_contributor_order(result, listed_libraries)
    result._merged_rows_with_partner_keys = merged_rows_with_partner_keys
    result.finalize_dictionaries()
    return result


def _use_listed_contributor_order(result: HedSchema, listed_libraries: list) -> None:
    """Put the ``inLibrary`` values of every element in the order of the version specification.

    The base of a group (a merged file, if there is one) is merged first, whatever its place in the listing, so the
    libraries that contribute a shared element are first recorded in merge order.

    Parameters:
        result (HedSchema): The merged schema; changed in place.
        listed_libraries (list): The library names of the group's schemas, in the order listed.
    """
    listed = [library.casefold() for library in listed_libraries]

    def rank(library):
        return listed.index(library) if library in listed else len(listed)

    for section in result._sections.values():
        for entry in section.all_entries:
            value = entry.attributes.get(HedKey.InLibrary)
            if not isinstance(value, str) or "," not in value:
                continue
            ordered = ",".join(sorted(value.split(","), key=rank))
            if ordered == value:
                continue
            entry.attributes[HedKey.InLibrary] = ordered
            inherited = getattr(entry, "inherited_attributes", None)
            if inherited is not None and inherited is not entry.attributes:
                inherited[HedKey.InLibrary] = ordered


# The names of the extra sections, by their key in ``HedSchema.extras``.
_EXTRA_SECTION_NAMES = {
    df_constants.SOURCES_KEY: "Sources",
    df_constants.PREFIXES_KEY: "Prefixes",
    df_constants.EXTERNAL_ANNOTATION_KEY: "External annotations",
}


def _marked(df):
    """A boolean mask of the rows of an extras DataFrame that carry an ``in_library`` mark."""
    if df_constants.in_library not in df.columns:
        return pd.Series(False, index=df.index)
    return df[df_constants.in_library].fillna("").astype(str) != ""


def _row_records(df) -> list[dict]:
    """The rows of an extras DataFrame as {column: text}, without the ``in_library`` column; missing is ""."""
    content_columns = [column for column in df.columns if column != df_constants.in_library]
    return df[content_columns].fillna("").astype(str).to_dict("records")


def _row_key(contents: dict, key_columns) -> tuple:
    """The comparison key of a row (:func:`df_util.extras_key`): its key columns, compared without regard to case."""
    return df_util.extras_key(contents.get(column, "") for column in key_columns)


def _partner_rows(result: HedSchema) -> dict:
    """Return the rows of the standard schema partner in the base of a namespace group, by section and comparison key.

    The base is a copy of the partner, whose rows are all the partner's, or a merged library file, whose partner
    rows are the ones without an ``inLibrary`` mark. Call it before any member is merged in. If the partner
    repeats a key, the first of its rows with that key is used.

    Parameters:
        result (HedSchema): The base of the group.

    Returns:
        dict: Section key -> {comparison key: {column: text}}.
    """
    rows = {}
    for section_key, key_columns in df_constants.UNIQUE_EXTRAS_KEYS.items():
        df = result.extras.get(section_key)
        if df is None or df.empty or not set(key_columns) <= set(df.columns):
            continue
        if result.merged:
            df = df[~_marked(df)]
        section_rows = {}
        for contents in _row_records(df):
            section_rows.setdefault(_row_key(contents, key_columns), contents)
        rows[section_key] = section_rows
    return rows


def _drop_library_rows_with_partner_keys(extras: dict, partner_rows: dict) -> dict:
    """Remove the library rows that have the key of a row of the standard schema partner; the partner's row stays.

    Call it only after :func:`_extra_row_conflicts` found no conflict: such a library row then has the contents of
    the partner's row. Repeating it is a compliance error of the library (SCHEMA_LIBRARY_INVALID), not a reason
    the schema cannot load, and the item is kept once, as the partner's.
    """
    kept = dict(extras)
    for section_key, key_columns in df_constants.UNIQUE_EXTRAS_KEYS.items():
        df = kept.get(section_key)
        keys = partner_rows.get(section_key)
        if df is None or df.empty or not keys or not set(key_columns) <= set(df.columns):
            continue
        repeats = pd.Series(
            [df_util.extras_key(row) in keys for row in df[key_columns].itertuples(index=False)], index=df.index
        )
        kept[section_key] = df[~(repeats & _marked(df))].reset_index(drop=True)
    return kept


def _own_extra_rows(schema: HedSchema, partner_rows: dict | None = None) -> dict:
    """Return the rows of the extra sections that a library schema contributes, by section and comparison key.

    An unmerged file holds only its library's rows; in a merged file they are the rows marked with ``inLibrary``,
    and the other rows are its partner's. With ``partner_rows``, a row with the key of a partner row is left out:
    the partner's row is the one kept.

    Parameters:
        schema (HedSchema): One loaded member of a namespace group.
        partner_rows (dict or None): :func:`_partner_rows` of the group; None leaves no row out.

    Returns:
        dict: Section key -> {comparison key: [{column: value}, ...]}, the distinct rows with that key in file
        order, without the ``in_library`` column. Rows that share a key but differ are all kept, so none is lost.
    """
    rows = {}
    for section_key, key_columns in df_constants.UNIQUE_EXTRAS_KEYS.items():
        df = schema.extras.get(section_key)
        if df is None or df.empty or not set(key_columns) <= set(df.columns):
            continue
        if schema.merged:
            if df_constants.in_library not in df.columns:
                continue
            df = df[_marked(df)]
        excluded = (partner_rows or {}).get(section_key, {})
        section_rows = {}
        for record in _row_records(df):
            row_key = _row_key(record, key_columns)
            if row_key in excluded:
                continue
            records = section_rows.setdefault(row_key, [])
            if not _holds_row(records, record, key_columns):
                records.append(record)
        if section_rows:
            rows[section_key] = section_rows
    return rows


def _extra_row_conflicts(loaded: list[HedSchema], partner_rows: dict, partner: str = "") -> list[dict]:
    """Report rows of the extra sections with one key and different contents in a namespace group.

    A row is identified by its key (``source``; ``prefix``; ``prefix`` and ``id``), compared without regard to
    case. Rows with the same key must have the same contents, in two library schemas of the group and in a library
    schema and its standard schema partner; other contents fail the load (SCHEMA_LOAD_FAILED). The ``inLibrary``
    mark is not compared, and neither is the case of the key. When a library repeats a key within its own file (a
    compliance error of that file), every one of its rows with the key is compared with every row of the partner
    and of the other libraries with it; rows of one library are not compared with each other.

    Parameters:
        loaded (list[HedSchema]): The loaded members of the group, in order.
        partner_rows (dict): :func:`_partner_rows` of the group.
        partner (str): The version of the standard schema partner, for messages.

    Returns:
        list[dict]: One SCHEMA_LOAD_FAILED issue for each conflict.
    """
    issues = []
    partner_label = f"the standard schema partner {partner}".rstrip()
    # section key -> {comparison key: [(source label, [contents, ...]), ...]}: the partner, then earlier libraries.
    seen = {
        section_key: {row_key: [(partner_label, [contents])] for row_key, contents in section_rows.items()}
        for section_key, section_rows in partner_rows.items()
    }
    for schema in loaded:
        if not schema.library:
            continue
        for section_key, section_rows in _own_extra_rows(schema).items():
            key_columns = df_constants.UNIQUE_EXTRAS_KEYS[section_key]
            earlier = seen.setdefault(section_key, {})
            for row_key, records in section_rows.items():
                previous = earlier.setdefault(row_key, [])
                for other_label, other_records in previous:
                    differences = sorted(
                        {
                            column
                            for contents in records
                            for other in other_records
                            for column in _different_columns(contents, other, key_columns)
                        }
                    )
                    if differences:
                        written = [records[0].get(column, "") for column in key_columns]
                        issues.append(
                            _rule_issue(
                                f"The {_EXTRA_SECTION_NAMES[section_key]} row {written} of library '{schema.library}' "
                                f"has the same key as the row of {other_label} but different "
                                f"{', '.join(differences)}; rows of an extra section with the same key must have "
                                f"the same contents"
                            )
                        )
                previous.append((f"library '{schema.library}'", records))
    return issues


def _different_columns(contents: dict, other: dict, key_columns=()) -> list[str]:
    """Return the columns in which two rows of an extra section differ.

    An absent column counts as empty, and the key columns are compared without regard to case.
    """
    folded = set(key_columns)
    return sorted(
        column
        for column in set(contents) | set(other)
        if (
            df_util.extras_key([contents.get(column, "")]) != df_util.extras_key([other.get(column, "")])
            if column in folded
            else contents.get(column, "") != other.get(column, "")
        )
    )


def _holds_row(records: list[dict], contents: dict, key_columns=()) -> bool:
    """Return True if ``records`` has a row with the same contents (:func:`_different_columns`)."""
    return any(not _different_columns(contents, other, key_columns) for other in records)


def _listed_key_spellings(loaded: list[HedSchema]) -> dict:
    """Return the spelling of each key of the libraries' own rows, from the first library listed that has it.

    Take it before anything is merged into the base, which is one of the members when a merged file is the base.

    Returns:
        dict: Section key -> {comparison key: {key column: written value}}.
    """
    spellings = {}
    for schema in loaded:
        if not schema.library:
            continue
        for section_key, section_rows in _own_extra_rows(schema).items():
            key_columns = df_constants.UNIQUE_EXTRAS_KEYS[section_key]
            section = spellings.setdefault(section_key, {})
            for row_key, records in section_rows.items():
                section.setdefault(row_key, {column: records[0].get(column, "") for column in key_columns})
    return spellings


def _use_listed_key_spelling(extras: dict, spellings: dict) -> dict:
    """Write the key of each library row as the first library listed that contributes it writes it.

    The rows of the partner are not changed: a library row with the key of a partner row is not kept.
    """
    respelled = dict(extras)
    for section_key, section in spellings.items():
        df = respelled.get(section_key)
        key_columns = df_constants.UNIQUE_EXTRAS_KEYS[section_key]
        if df is None or df.empty or not set(key_columns) <= set(df.columns):
            continue
        df = df.copy()
        for index in df.index[_marked(df)]:
            written = section.get(df_util.extras_key(df.loc[index, key_columns]))
            if written:
                for column in key_columns:
                    df.at[index, column] = written[column]
        respelled[section_key] = df
    return respelled


def settle_merged_file_rows(schema: HedSchema):
    """Apply the rules for extra section rows with a partner key to a merged partnered library loaded alone.

    A merged file holds its partner's rows (those without ``inLibrary``) beside its own. A row of its own with the
    key of a partner row must have the partner row's contents, or the file does not load; if it has them, the row
    is kept once, as the partner's. A namespace group applies the same rules in :func:`merge_group`.

    Parameters:
        schema (HedSchema): A loaded merged partnered library file; its extras are replaced.

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED if a row of the library has the key of a partner row and other contents.
    """
    partner_rows = _partner_rows(schema)
    issues = _extra_row_conflicts([schema], partner_rows, schema.with_standard)
    if issues:
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            f"{len(issues)} incompatible element(s) found while loading schema {schema.version}",
            filename=schema.name,
            issues=issues,
        )
    rows = _library_rows_with_partner_keys(schema.extras, partner_rows)
    schema._merged_rows_with_partner_keys = {schema.library: rows} if rows else {}
    schema.extras = _drop_library_rows_with_partner_keys(schema.extras, partner_rows)


def _library_rows_with_partner_keys(extras: dict, partner_rows: dict) -> dict:
    """Return the keys, as written, of the rows with ``in_library`` whose key is the key of a partner row.

    Parameters:
        extras (dict): Section key -> DataFrame of a merged file.
        partner_rows (dict): :func:`_partner_rows` of the file.

    Returns:
        dict: Section key -> list of key tuples, for each section that has such rows.
    """
    found = {}
    for section_key, keys in df_util.extras_row_keys(extras).items():
        df = extras[section_key]
        partner_keys = partner_rows.get(section_key, {})
        rows = [
            key
            for key, marked in zip(keys, _marked(df), strict=True)
            if marked and df_util.extras_key(key) in partner_keys
        ]
        if rows:
            found[section_key] = rows
    return found


def _merge_extras(library: HedSchema, gathered: dict, partner_rows: dict) -> dict:
    """Add one library's rows of the extra sections (Sources, Prefixes, External annotations) to those gathered.

    The library's own rows (:func:`_own_extra_rows`) are added with an ``in_library`` mark naming the library. A row
    already gathered with the same key (compared without regard to case) and the same contents is kept once and the
    library's name is added to its mark; rows of one library that share a key but differ are all added. Rows with
    the key of a partner row are not added. Rows without a mark (the partner's) get an empty one, the marking a
    merged file gives them, so an unmerged save (``schema2base._get_merged_extras``) still writes only a library's
    rows.

    Parameters:
        library (HedSchema): One member of the group.
        gathered (dict): The rows gathered so far, section key -> DataFrame: the base's plus earlier members'.
        partner_rows (dict): :func:`_partner_rows` of the group.

    Returns:
        dict: Section key -> DataFrame, sorted.
    """
    merged = dict(gathered)
    own = _own_extra_rows(library, partner_rows) if library.library else {}
    for section_key, key_columns in df_constants.UNIQUE_EXTRAS_KEYS.items():
        df = merged.get(section_key)
        rows = own.get(section_key, {})
        if df is not None and not df.empty:
            df = df.copy()
            if df_constants.in_library not in df.columns:
                df[df_constants.in_library] = ""
            df[df_constants.in_library] = df[df_constants.in_library].fillna("").astype(str)
        if not rows:
            if df is not None:
                merged[section_key] = df
            continue
        if df is None or df.empty:
            df = pd.DataFrame(columns=[*next(iter(rows.values()))[0], df_constants.in_library])
        existing = {}  # comparison key -> [(index, contents)] of the rows gathered so far
        if set(key_columns) <= set(df.columns):
            content_columns = [column for column in df.columns if column != df_constants.in_library]
            for index, row in df[content_columns].fillna("").astype(str).iterrows():
                contents = row.to_dict()
                existing.setdefault(_row_key(contents, key_columns), []).append((index, contents))
        added = []
        for row_key, records in rows.items():
            for contents in records:
                same = [
                    index
                    for index, other in existing.get(row_key, [])
                    if not _different_columns(contents, other, key_columns)
                ]
                if not same:
                    added.append({**contents, df_constants.in_library: library.library})
                    continue
                names = [name for name in df.at[same[0], df_constants.in_library].split(",") if name]
                if library.library not in names:
                    df.at[same[0], df_constants.in_library] = ",".join(names + [library.library])
        if added:
            df = pd.concat([df, pd.DataFrame(added)], ignore_index=True).fillna("")
        merged[section_key] = df.sort_values(by=list(df.columns)).reset_index(drop=True)
    return merged


def merge_into(result: HedSchema, library: HedSchema) -> list[dict]:
    """Insert one library's elements into ``result``, checking compatibility with what is present.

    Only entries carrying ``inLibrary`` in their own attributes are considered: the rest of a
    merged-form library is the shared standard. Elements absent from ``result`` are inserted as
    fresh entries built by ``result``'s own sections; elements already present must match
    (same attributes apart from ``inLibrary`` and ``hedId``, same description, same ancestor path,
    same ``#`` child presence, and for a unit the same unit class) and then accumulate the library
    name in their ``inLibrary`` value. An element with the name of a standard schema element is a
    load failure (spec 3.1.2.4, 7.4.1), except a unit class named only to add units. An element
    that its own library declares twice is a single-file compliance error: it is inserted through
    the section so that it is recorded in ``duplicate_names`` and reported by schema compliance.

    Parameters:
        result (HedSchema): The schema being built (a private object, already finalized once).
        library (HedSchema): The library to insert, full or library-only form.

    Returns:
        list[dict]: One issue dict per incompatible element; empty if the library merged cleanly.
    """
    issues = []
    for key in _SIMPLE_SECTIONS:
        for entry in library[key].all_entries:
            if HedKey.InLibrary in entry.attributes:
                issues += _merge_named_entry(result, library, entry, key, entry.name)
    issues += _merge_unit_classes(result, library)
    for entry in library.value_classes.all_entries:
        if HedKey.InLibrary in entry.attributes:
            issues += _merge_named_entry(result, library, entry, HedSectionKey.ValueClasses, entry.name)
    issues += _merge_tags(result, library)
    return issues


def element_differences(existing: HedSchemaEntry, entry: HedSchemaEntry) -> list[str]:
    """Describe how two declarations of the same-named element differ, ignoring ``inLibrary`` and ``hedId``.

    A shared element always has a different ``inLibrary`` and ``hedId`` value in each library
    (spec 3.1.2.4 element compatibility), so neither is compared.

    Parameters:
        existing (HedSchemaEntry): The entry already in the merged result.
        entry (HedSchemaEntry): The library's declaration.

    Returns:
        list[str]: Human-readable differences; empty when the declarations are compatible.
    """
    differences = []
    if (existing.description or "") != (entry.description or ""):
        differences.append("description differs")
    # Whether an attribute's values name elements is decided once for both declarations: the definition may be
    # known only to the library's section, since the section of an entry already merged keeps the attribute
    # definitions it was finalized with.
    names = {
        name.casefold()
        for declaration in (existing, entry)
        for name in declaration.attributes
        if _names_elements(declaration, name)
    }
    left = _compared_attributes(existing, names)
    right = _compared_attributes(entry, names)
    if not HedSchemaEntry._compare_attributes_no_order(left, right):
        differences.append(f"attributes differ ({left} vs {right})")
    return differences


def _compared_attributes(entry: HedSchemaEntry, names_elements: set) -> dict:
    """Return the attributes of an entry as compared between two declarations, with casefolded names.

    Schema attribute names are case-insensitive, and so are the tag, unit class and value class names that are the
    values of attributes such as ``relatedTag``, ``unitClass`` and ``valueClass`` (spec 3.1.5); ``inLibrary`` and
    ``hedId`` are left out.

    Parameters:
        entry (HedSchemaEntry): One declaration.
        names_elements (set): Casefolded names of the attributes, besides the known ones, whose values are names.

    Returns:
        dict: Casefolded attribute name -> value.
    """
    compared = {}
    for name, value in entry.attributes.items():
        key = name.casefold()
        if key in _NOT_COMPARED:
            continue
        if isinstance(value, str) and (key in _CASE_INSENSITIVE_VALUES or key in names_elements):
            value = value.casefold()
        compared[key] = value
    return compared


def _names_elements(entry: HedSchemaEntry, attribute_name: str) -> bool:
    """True if the definition of ``attribute_name`` says that its values are tag, unit class or value class names."""
    valid = entry._section.valid_attributes
    # A section with no attributes of its own has an empty list here, not a dict.
    definition = valid.get(attribute_name) if isinstance(valid, dict) else None
    return definition is not None and any(definition.has_attribute(name) for name in _NAME_RANGES)


# ---------------------------------------------------------------------------
# Prepass helpers
# ---------------------------------------------------------------------------


def _check_one_version_per_schema(members):
    """Report every schema name that is listed more than once in the group (spec 3.1.2.4).

    The name is the header's ``library`` attribute ("" for the standard schema), so a file listed
    twice, two versions of one library, and a copy of a library under another file name all fail.
    """
    by_library = {}
    for loader in members:
        by_library.setdefault(loader.schema.library, []).append(loader.schema.version_number)
    issues = []
    for library, versions in by_library.items():
        if len(versions) > 1:
            what = f"library '{library}'" if library else "the standard schema"
            if len(set(versions)) == 1:
                issues.append(
                    _rule_issue(f"{what[0].upper()}{what[1:]} is listed more than once in one namespace group")
                )
            else:
                issues.append(_rule_issue(f"Different versions of {what} in one namespace group: {versions}"))
    return issues


def _rule_issue(message):
    return {"code": HedExceptions.SCHEMA_LOAD_FAILED, "message": message}


# ---------------------------------------------------------------------------
# Section-specific merging
# ---------------------------------------------------------------------------


def _merge_named_entry(result, library, entry, key, target_name, unit_class=None):
    """Merge one non-tag entry looked up by name; returns issues."""
    existing = result[key].get(target_name)
    if existing is not None and _is_standard_element(existing):
        if key != HedSectionKey.Properties:
            return [_partner_name_issue(library, entry, key)]
        # A property is not a schema element or schema attribute: a library that declares one is a compliance
        # error (spec Appendix B SCHEMA_LIBRARY_INVALID j and k), recorded as a duplicate as before.
    if existing is None or _is_standard_element(existing) or _is_own_duplicate(existing, library):
        # New element, or its own library declares it twice (recorded in duplicate_names by the section).
        new_entry = _insert_entry(result, entry, key, target_name)
        if unit_class is not None:
            unit_class.add_unit(new_entry)
        return []
    differences = element_differences(existing, entry)
    if unit_class is not None:
        # A unit's parent is its unit class: a shared unit must be under the same class in each library.
        existing_class = _unit_class_of(result, existing)
        if existing_class is not None and existing_class.name != unit_class.name:
            differences.append(f"unit class differs ('{existing_class.name}' vs '{unit_class.name}')")
    if differences:
        return [_conflict_issue(library, existing, entry, key, differences)]
    _accumulate_in_library(existing, library.library)
    return []


def _merge_unit_classes(result, library):
    issues = []
    for unit_class in library.unit_classes.all_entries:
        target_class = result.unit_classes.get(unit_class.name)
        if HedKey.InLibrary in unit_class.attributes and (
            target_class is None or not _is_unit_class_placeholder(unit_class)
        ):
            # A new class, or a redeclaration of an existing one; a bare redeclaration of an existing
            # class is the placeholder that only adds units (HedSchemaUnitClassSection._check_if_duplicate).
            issues += _merge_named_entry(result, library, unit_class, HedSectionKey.UnitClasses, unit_class.name)
            target_class = result.unit_classes.get(unit_class.name)
        if target_class is None:
            continue
        for unit in unit_class._units:
            if HedKey.InLibrary in unit.attributes:
                issues += _merge_named_entry(result, library, unit, HedSectionKey.Units, unit.name, target_class)
    return issues


def _is_standard_element(existing):
    """True if ``existing`` is an element of the standard schema partner (it has no ``inLibrary``).

    A partnered library schema MUST NOT have an element with the name of one of its standard schema
    partner (spec 7.4.1); such a schema cannot be loaded (spec 3.1.2.4, Standard partner).
    """
    return not existing.attributes.get(HedKey.InLibrary)


def _is_own_duplicate(existing, library):
    """True if ``library`` itself already declared ``existing``: a duplicate within one schema.

    Sharing (spec 3.1.2.4 element compatibility) is between DIFFERENT libraries. An element declared
    twice by the same library is a single-file error, recorded in ``duplicate_names`` and reported by
    schema compliance, exactly as single-file loading records it; it does not stop the load.
    """
    return library.library in existing.attributes[HedKey.InLibrary].split(",")


def _unit_class_of(result, unit):
    """Return the unit class of ``result`` that holds ``unit``, or None."""
    for unit_class in result.unit_classes.all_entries:
        if any(member is unit for member in unit_class._units):
            return unit_class
    return None


def _is_unit_class_placeholder(unit_class):
    """A unit class declared only to add units to an existing class (see HedSchemaUnitClassSection)."""
    return len(unit_class.attributes) == 1 and HedKey.InLibrary in unit_class.attributes and not unit_class.description


def _merge_tags(result, library):
    issues = []
    # all_entries is in parse (depth-first, parents-first) order in both library forms; keep it so the
    # merged result orders siblings exactly as a merged file would.
    entries = [entry for entry in library.tags.all_entries if HedKey.InLibrary in entry.attributes]
    rooted_paths = {}
    for entry in entries:
        target_name = _under_kept_parent(result, _target_tag_name(result, library, entry, rooted_paths))
        is_placeholder = target_name.endswith("/#")
        existing = result.tags.get(target_name) if is_placeholder else result.tags.get(entry.short_tag_name)
        if existing is not None and _is_standard_element(existing):
            issues.append(_partner_name_issue(library, entry, HedSectionKey.Tags))
            continue
        if existing is None or _is_own_duplicate(existing, library):
            # New element, or its own library declares it twice (recorded in duplicate_names by the section).
            _insert_entry(result, entry, HedSectionKey.Tags, target_name)
            continue
        differences = element_differences(existing, entry)
        target_long = target_name[:-2] if is_placeholder else target_name
        if existing.long_tag_name.casefold() != target_long.casefold():
            differences.append(f"ancestor path differs ('{existing.long_tag_name}' vs '{target_long}')")
        elif not is_placeholder:
            has_placeholder_here = result.tags.get(existing.long_tag_name + "/#") is not None
            has_placeholder_there = library.tags.get(entry.name + "/#") is not None
            if has_placeholder_here != has_placeholder_there:
                differences.append("'#' child present in only one declaration")
        if differences:
            issues.append(_conflict_issue(library, existing, entry, HedSectionKey.Tags, differences))
            continue
        _accumulate_in_library(existing, library.library)
    return issues


def _under_kept_parent(result, target_name):
    """Return ``target_name`` with its parent path written as the parent already in ``result`` is.

    A tag that a later schema of the group adds under a tag already present goes under that tag as it is kept,
    whatever case the later schema writes the parent in (spec 3.1.2.4): ``PARENT/Leaf`` under a kept ``Parent`` is
    ``Parent/Leaf``. Entries are merged parents first, so the parent is present unless the path names no parent.
    """
    parent_path, separator, own_name = target_name.rpartition("/")
    if not separator:
        return target_name
    parent = result.tags.get(parent_path)
    if parent is None:
        return target_name
    # The parent's name, not its long_tag_name, which leaves out a trailing '/#': a child of a '#' stays under it.
    return f"{parent.name}/{own_name}"


def _target_tag_name(result, library, entry, rooted_paths):
    """Return the long name the entry gets in the merged result.

    Merged-form libraries already carry full paths. Library-only schemas keep rooted tags at the
    root, so a root tag with ``rooted=X`` is placed under the standard tag ``X`` and its
    descendants follow - the placement the loaders perform when the partner is present.
    """
    if library.merged:
        return entry.name
    first, separator, rest = entry.name.partition("/")
    if not separator:
        anchor_name = entry.attributes.get(HedKey.Rooted)
        if not anchor_name:
            return entry.name
        anchor = result.tags.get(anchor_name)
        if anchor is None or HedKey.InLibrary in anchor.attributes:
            message = f"Rooted tag '{entry.short_tag_name}' not found in paired standard schema"
            raise HedFileError(
                HedExceptions.SCHEMA_LIBRARY_INVALID,
                message,
                library.name,
                issues=[{"code": HedExceptions.SCHEMA_LIBRARY_INVALID, "message": message, "filename": library.name}],
            )
        # Keyed without regard to case: a descendant may write the rooted tag's name in another case.
        rooted_paths[first.casefold()] = anchor.long_tag_name + "/" + first
        return rooted_paths[first.casefold()]
    if first.casefold() in rooted_paths:
        return rooted_paths[first.casefold()] + "/" + rest
    return entry.name


# ---------------------------------------------------------------------------
# Entry construction and bookkeeping
# ---------------------------------------------------------------------------


def _insert_entry(result, entry, key, target_name):
    """Create a fresh entry in ``result``'s section from ``entry``'s declaration and add it."""
    new_entry = result._create_tag_entry(target_name, key)
    # Update in place: a new HedTagEntry aliases inherited_attributes to this dict until finalize,
    # and the tag section sorts on inLibrary through that alias before finalizing entries.
    new_entry.attributes.update(entry.attributes)
    new_entry.description = entry.description
    if entry._unknown_attributes:
        new_entry._unknown_attributes = dict(entry._unknown_attributes)
    result._add_tag_to_dict(target_name, new_entry, key)
    return new_entry


def _accumulate_in_library(existing, library_name):
    libraries = existing.attributes[HedKey.InLibrary].split(",")
    if library_name not in libraries:
        existing.attributes[HedKey.InLibrary] = ",".join(libraries + [library_name])
        inherited = getattr(existing, "inherited_attributes", None)
        if inherited is not None and inherited is not existing.attributes:
            inherited[HedKey.InLibrary] = existing.attributes[HedKey.InLibrary]


def _conflict_issue(library, existing, entry, key, differences):
    return {
        "code": HedExceptions.SCHEMA_LOAD_FAILED,
        "message": (
            f"Element '{entry.name}' in section '{key.value}' declared by "
            f"'{existing.attributes[HedKey.InLibrary]}' and '{library.library}' is incompatible: "
            + "; ".join(differences)
        ),
        "filename": library.name,
    }


def _partner_name_issue(library, entry, key):
    return {
        "code": HedExceptions.SCHEMA_LOAD_FAILED,
        "message": (
            f"Element '{entry.name}' in section '{key.value}' of library '{library.library}' has the name of an "
            f"element of its standard schema partner"
        ),
        "filename": library.name,
    }


def _merged_header(spec, loaded):
    header = dict(loaded[0].header_attributes)
    # An unrecognized attribute of any member is kept, so check_compliance reports it as SCHEMA_HEADER_INVALID
    # (specification 3.1.4.1, issue #1510); the first member's value wins when two members have one.
    for schema in loaded[1:]:
        for name, value in schema.header_attributes.items():
            if name not in valid_header_attributes:
                header.setdefault(name, value)
    header.pop(UNMERGED_ATTRIBUTE, None)
    header[VERSION_ATTRIBUTE] = ",".join(schema.version_number for schema in loaded)
    header[LIBRARY_ATTRIBUTE] = ",".join(schema.library for schema in loaded)
    if spec.partner:
        header[WITH_STANDARD_ATTRIBUTE] = spec.partner
    return header


def use_standard_spelling(schema: HedSchema, partner: HedSchema | None) -> None:
    """Give the standard elements of a merged library schema the spelling of its standard schema partner.

    A merged partnered library file holds a copy of its standard schema partner: the tags without ``inLibrary``.
    Tag names are case-insensitive (specification 3.1.5), but the copy is not a source of spellings: its tags
    take the spelling of the partner's own file, and a library tag under one of them takes the new path. A copy
    that spells a tag differently is not compliant; each such tag is recorded in ``load_issues`` for
    ``check_compliance`` to report, and the schema is loaded with the partner's spelling.

    Schema attributes, properties, unit classes and value classes without ``inLibrary`` are treated the same way
    (specification 3.1.1.2); a name the code knows already has the code's spelling, and the spelling the file wrote
    is in ``file_spellings`` of its section.

    Without the partner, the reserved tags (specification 3.2.8) are still given the spelling of
    ``reserved_tags.json``, which is the spelling of every standard schema, and the names the code knows keep the
    code's spelling.

    Parameters:
        schema (HedSchema): A finalized merged partnered library schema; changed in place.
        partner (HedSchema or None): Its standard schema partner, or None when it is not available.
    """
    # Imported here: hed.validator imports hed.schema.
    from hed.schema.schema_io.base2schema import record_load_issue
    from hed.validator.reserved_checker import ReservedChecker

    tags = schema.tags
    reserved = {name.casefold(): name for name in ReservedChecker.get_instance().reserved_names}
    spellings = {}
    for entry in tags.all_entries:
        own_name = entry.name.rpartition("/")[2]
        if entry.has_attribute(HedKey.InLibrary) or own_name == "#":
            continue
        partner_entry = partner.tags.get(entry.name) if partner is not None else None
        if partner is not None:
            spelling = partner_entry.short_tag_name if partner_entry is not None else own_name
        else:
            spelling = reserved.get(own_name.casefold(), own_name)
        if spelling != own_name:
            record_load_issue(
                schema,
                HedExceptions.SCHEMA_LIBRARY_INVALID,
                f"The standard schema tag '{spelling}' is written '{own_name}' in merged library schema "
                f"'{schema.version}'; it is loaded as '{spelling}' (specification 3.1.1.2, Appendix B "
                f"SCHEMA_LIBRARY_INVALID p).",
            )
            spellings[own_name.casefold()] = spelling
    _rename_tags(tags, spellings)
    for key, kind in _STANDARD_SPELLING_SECTIONS.items():
        section = schema[key]
        respelled = {}
        for entry in section.all_entries:
            if entry.has_attribute(HedKey.InLibrary):
                continue
            partner_entry = partner[key].get(entry.name) if partner is not None else None
            spelling = partner_entry.name if partner_entry is not None else entry.name
            written = section.file_spellings.get(entry.name, entry.name)
            if written != spelling and kind:
                record_load_issue(
                    schema,
                    HedExceptions.SCHEMA_LIBRARY_INVALID,
                    f"The standard schema {kind} '{spelling}' is written '{written}' in merged library schema "
                    f"'{schema.version}'; it is loaded as '{spelling}' (specification 3.1.1.2, Appendix B "
                    f"SCHEMA_LIBRARY_INVALID p).",
                )
            if entry.name != spelling:
                respelled[entry.name.casefold()] = spelling
        section._respell(respelled)


# The case-insensitive sections other than tags whose standard elements a merged copy must spell as the partner
# does, with the kind of element named in a report. Properties are corrected but not reported: SCHEMA_LIBRARY_INVALID
# p names schema elements and schema attributes, and a partnered library's Properties section is covered by reason k.
_STANDARD_SPELLING_SECTIONS = {
    HedSectionKey.Attributes: "attribute",
    HedSectionKey.Properties: "",
    HedSectionKey.UnitClasses: "unit class",
    HedSectionKey.ValueClasses: "value class",
}


def use_reserved_spelling(schema: HedSchema) -> None:
    """Give the reserved tags of a standard schema the spelling of ``reserved_tags.json``.

    That is the spelling of every standard schema, and the checks of reserved tags compare exact names, so a
    standard schema file that writes a reserved tag in other case (``DELAY``) is loaded with the reserved spelling
    (``Delay``). A merged library file's copy then takes that spelling from its partner.

    Parameters:
        schema (HedSchema): A standard schema; changed in place. Call ``finalize_dictionaries`` afterwards.
    """
    # Imported here: hed.validator imports hed.schema.
    from hed.validator.reserved_checker import ReservedChecker

    reserved = {name.casefold(): name for name in ReservedChecker.get_instance().reserved_names}
    spellings = {}
    for entry in schema.tags.all_entries:
        spelling = reserved.get(entry.short_tag_name.casefold())
        if spelling is not None and spelling != entry.short_tag_name:
            spellings[spelling.casefold()] = spelling
    _rename_tags(schema.tags, spellings)


def _rename_tags(tags, spellings: dict) -> None:
    """Rebuild every tag name from the spelling of each of its terms.

    Tag terms (short names) are unique in a schema without regard to case, so a term's spelling is the spelling of
    the tag it names, wherever it appears in a path: renaming a tag renames the paths of its descendants as well.

    Parameters:
        tags (HedSchemaTagSection): The tag section, changed in place.
        spellings (dict): Casefolded term -> spelling; a term not in it keeps its spelling.
    """
    if not spellings:
        return
    for entry in tags.all_entries:
        new_name = "/".join(spellings.get(term.casefold(), term) for term in entry.name.split("/"))
        if new_name == entry.name:
            continue
        old_short = entry.short_tag_name
        entry.name = new_name
        entry.long_tag_name = new_name[:-2] if new_name.endswith("/#") else new_name
        entry.short_tag_name = entry.long_tag_name.rpartition("/")[2]
        parent = entry.parent
        if parent is not None and parent.children.get(old_short) is entry:
            del parent.children[old_short]
            parent.children[entry.short_tag_name] = entry
    tags.root_tags = {tag.short_tag_name: tag for tag in tags.all_entries if not tag.parent}


# Sections whose names are case-insensitive and that libraries contribute to (spec 3.1.5); tags are handled apart.
_RESPELLED_SECTIONS = (HedSectionKey.Attributes, HedSectionKey.UnitClasses, HedSectionKey.ValueClasses)


def _library_spellings(schema: HedSchema) -> dict:
    """Return, per section, the spellings of the elements a library schema contributes (those with ``inLibrary``).

    Parameters:
        schema (HedSchema): One loaded member of a namespace group, before anything is merged into it.

    Returns:
        dict: Section key -> {casefolded name or tag term: spelling}.
    """
    spellings = {}
    for key in _RESPELLED_SECTIONS:
        spellings[key] = {
            entry.name.casefold(): entry.name
            for entry in schema[key].all_entries
            if entry.has_attribute(HedKey.InLibrary)
        }
    spellings[HedSectionKey.Tags] = {
        entry.short_tag_name.casefold(): entry.short_tag_name
        for entry in schema.tags.all_entries
        if entry.has_attribute(HedKey.InLibrary) and not entry.name.endswith("/#")
    }
    return spellings


def _use_listed_spelling(result: HedSchema, listed_spellings: list) -> None:
    """Give each element the libraries contribute the spelling of the first listed schema that declares it.

    A case-insensitive name written with different capitalization in two schemas of a namespace group names one element,
    and the merged result uses the spelling of the first schema in the version specification that declares it
    (spec 3.1.2.4). The elements of the standard schema partner keep the partner's spelling. The members are merged
    into whichever base the group has, so the spelling is applied afterwards, independently of the merge order.

    Parameters:
        result (HedSchema): The merged schema, before it is finalized; changed in place.
        listed_spellings (list): :func:`_library_spellings` of each member, in the order of the version specification.
    """
    for key in (*_RESPELLED_SECTIONS, HedSectionKey.Tags):
        spellings = {}
        for member_spellings in listed_spellings:
            for folded, spelling in member_spellings[key].items():
                spellings.setdefault(folded, spelling)
        if key == HedSectionKey.Tags:
            # Standard tags are not respelled: a library never declares one (spec 7.4.1).
            standard = {
                entry.short_tag_name.casefold()
                for entry in result.tags.all_entries
                if not entry.has_attribute(HedKey.InLibrary)
            }
            _rename_tags(result.tags, {folded: name for folded, name in spellings.items() if folded not in standard})
        else:
            section = result[key]
            library_owned = {}
            for folded, name in spellings.items():
                existing = section.get(folded)
                if existing is not None and existing.has_attribute(HedKey.InLibrary):
                    library_owned[folded] = name
            section._respell(library_owned)
