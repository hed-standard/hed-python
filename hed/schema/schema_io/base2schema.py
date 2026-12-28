"""Abstract base class for loading HED schema files into HedSchema objects."""

import copy
from abc import ABC, abstractmethod

from hed.errors.error_types import ErrorSeverity, SchemaAttributeErrors, SchemaErrors
from hed.errors.exceptions import HedExceptions, HedFileError
from hed.schema import hed_schema_constants, hed_schema_constants as constants, schema_header_util
from hed.schema.hed_schema import HedSchema
from hed.schema.hed_schema_constants import HedKey
from hed.schema.schema_io import df_constants, df_util, schema_util


class SchemaLoader(ABC):
    """Baseclass for schema loading, to handle basic errors and partnered schemas

    Expected usage is SchemaLoaderXML.load(filename)

    SchemaLoaderXML(filename) will load just the header_attributes
    """

    def __init__(self, filename, schema_as_string=None, schema=None, file_format=None, name=""):
        """Loads the given schema from one of the two parameters.

        Parameters:
            filename(str or None): A valid filepath or None
            schema_as_string(str or None): A full schema as text or None
            schema(HedSchema or None): Deprecated; removal scheduled for 2.0.0 (tests/test_deprecations.py).
                                       A HED schema to parse this file into; it must be a with-standard
                                       schema with the same value.
            file_format(str or None): The format of this file if needed(only for owl currently)
            name(str or None): Optional user supplied identifier, by default uses filename
        """
        if schema_as_string and filename:
            raise HedFileError(
                HedExceptions.SCHEMA_LOAD_FAILED, "Both a filename and a schema string were given.", filename
            )
        self.file_format = file_format
        self.filename = filename
        self.name = name if name else filename
        self.schema_as_string = schema_as_string
        self.appending_to_schema = False
        # Single-schema errors found before the schema object exists (header); moved to it below.
        self._pending_load_issues = []
        try:
            self.input_data = self._open_file()
        except OSError as e:
            raise HedFileError(
                HedExceptions.SCHEMA_LOAD_FAILED, f"Cannot open the schema file: {e.strerror}", self.name
            ) from e
        except (TypeError, ValueError) as e:
            raise HedFileError(HedExceptions.SCHEMA_LOAD_FAILED, f"Cannot read the schema: {e}", self.name) from e

        # self._schema.filename = filename
        hed_attributes = self._get_header_attributes(self.input_data)
        self._pending_load_issues += schema_header_util.validate_attributes(hed_attributes, name=self.name)
        # A library name must be written in lowercase (reported above), but it loads in any case: the loaded schema
        # holds it in lowercase, so lookups, namespace groups and saved files all see one spelling.
        if hed_attributes.get(hed_schema_constants.LIBRARY_ATTRIBUTE):
            library_name = hed_attributes[hed_schema_constants.LIBRARY_ATTRIBUTE]
            hed_attributes[hed_schema_constants.LIBRARY_ATTRIBUTE] = library_name.lower()

        with_standard = hed_attributes.get(hed_schema_constants.WITH_STANDARD_ATTRIBUTE, "")
        self.library = hed_attributes.get(hed_schema_constants.LIBRARY_ATTRIBUTE, "")
        version_number = hed_attributes.get(hed_schema_constants.VERSION_ATTRIBUTE, "")
        if not schema:
            self._schema = HedSchema()
        else:
            # Work on a copy: the passed schema may be the shared object that load_schema_version caches.
            self._schema = copy.deepcopy(schema)
            self.appending_to_schema = True
            if not self._schema.with_standard:
                raise HedFileError(
                    HedExceptions.SCHEMA_LOAD_FAILED,
                    "Loading multiple normal schemas as a merged one with the same namespace. "
                    "Ensure schemas have the withStandard header attribute set",
                    self.name,
                )
            elif with_standard != self._schema.with_standard:
                raise HedFileError(
                    HedExceptions.SCHEMA_LOAD_FAILED,
                    f"Merging schemas requires same withStandard value ({with_standard} != {self._schema.with_standard}).",
                    self.name,
                )
            hed_attributes[hed_schema_constants.VERSION_ATTRIBUTE] = self._schema.version_number + f",{version_number}"
            hed_attributes[hed_schema_constants.LIBRARY_ATTRIBUTE] = self._schema.library + f",{self.library}"
        if name:
            self._schema.name = name
        self._schema.filename = filename
        self._schema.header_attributes = hed_attributes
        self._schema.load_issues = list(self._schema.load_issues) + [
            dict(issue, severity=ErrorSeverity.ERROR) for issue in self._pending_load_issues
        ]
        self._loading_merged = False
        self.fatal_errors = []

    @property
    def schema(self):
        """The partially loaded schema if you are after just header attributes."""
        return self._schema

    @classmethod
    def load(cls, filename=None, schema_as_string=None, schema=None, file_format=None, name=""):
        """Loads and returns the schema, including partnered schema if applicable.

        Parameters:
            filename(str or None): A valid filepath or None
            schema_as_string(str or None): A full schema as text or None
            schema(HedSchema or None): A HED schema to merge this new file into
                           It must be a with-standard schema with the same value.
            file_format(str or None): If this is an owl file being loaded, this is the format.
                Allowed values include: turtle, json-ld, and owl(xml)
            name(str or None): Optional user supplied identifier, by default uses filename

        Returns:
            HedSchema: The new schema
        """
        loader = cls(filename, schema_as_string, schema, file_format, name)
        return loader._load()

    def _load(self):
        """Parses the previously loaded data into a schema holding exactly what the file declares.

        An unmerged partnered library file yields a library-only schema: its own elements with
        ``inLibrary`` stamped and rooted tags left at the root. The standard partner is never
        loaded here; ``hed.schema.hed_schema_io`` combines the result with its partner through
        ``schema_io.schema_merge.merge_group``.

        Returns:
            schema(HedSchema): The new schema
        """
        # When appending into an existing schema the base is already complete, so parse as merged.
        self._loading_merged = True if self.appending_to_schema else self._schema.merged
        self._parse_data()
        self._schema.finalize_dictionaries()
        if not self.appending_to_schema and not self._schema.library:
            # Imported here: schema_merge imports this module.
            from hed.schema.schema_io.schema_merge import use_reserved_spelling

            use_reserved_spelling(self._schema)
            self._schema.finalize_dictionaries()
        self.fix_extras()
        self._lowercase_in_library_marks()
        return self._schema

    def _lowercase_in_library_marks(self):
        """Hold every ``inLibrary`` value in lowercase, recording each value the file did not write in lowercase.

        The value of ``inLibrary`` is a library name, which must be written in lowercase but loads in any case,
        like the library name of the header. Elements, schema attributes and properties, and the rows of the
        Sources, Prefixes and External annotations sections are all covered.
        """
        not_lowercase = set()
        for section in self._schema._sections.values():
            # Every entry, including the second of two with one name, which only all_entries holds.
            for entry in section.all_entries:
                value = entry.attributes.get(HedKey.InLibrary)
                if isinstance(value, str) and value != value.lower():
                    not_lowercase.add(value)
                    entry.attributes[HedKey.InLibrary] = value.lower()
        for key, df in (self._schema.extras or {}).items():
            if df is None or df_constants.in_library not in df.columns:
                continue
            marks = df[df_constants.in_library].fillna("").astype(str)
            if (marks != marks.str.lower()).any():
                not_lowercase.update(mark for mark in marks if mark != mark.lower())
                df = df.copy()
                df[df_constants.in_library] = marks.str.lower()
                self._schema.extras[key] = df
        for value in sorted(not_lowercase):
            record_load_issue(
                self._schema,
                SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_INVALID,
                f"The inLibrary value '{value}' is not in lowercase; it is read as '{value.lower()}'.",
            )

    @abstractmethod
    def _open_file(self):
        """Overloaded versions should retrieve the input from filename/schema_as_string"""
        pass

    @abstractmethod
    def _get_header_attributes(self, input_data):
        """Overloaded versions should return the header attributes from the input data."""
        pass

    @abstractmethod
    def _parse_data(self):
        """Puts the input data into the new schema"""
        pass

    def _add_to_dict_base(self, entry, key_class):
        if not entry.has_attribute(HedKey.InLibrary) and self.appending_to_schema and self._schema.merged:
            return None

        # inLibrary tells a library's elements from its standard partner's in a merged view. The elements of
        # an unmerged partnered file are all the library's, so they are stamped here; a merged file carries the
        # attribute itself, and an unpartnered library is never stamped, because it has no standard partner.
        if self.library and self._schema.with_standard and not self._schema.merged:
            # only add it if not already present - This is a rare case
            if not entry.has_attribute(HedKey.InLibrary):
                entry._set_attribute_value(HedKey.InLibrary, self.library)

        return self._schema._add_tag_to_dict(entry.name, entry, key_class)

    @staticmethod
    def find_rooted_entry(tag_entry, schema, loading_merged, full_paths=False):
        """This semi-validates rooted tags, raising an exception on major errors

        Parameters:
            tag_entry(HedTagEntry): the possibly rooted tag
            schema(HedSchema): The schema being loaded
            loading_merged(bool): If this schema was already merged before loading
            full_paths(bool): If the file gives every tag its path in the merged schema, as JSON does. A rooted tag of
                an unmerged file is then already under its anchor, instead of at the top level.

        Returns:
            Union[HedTagEntry, None]: The base tag entry from the standard schema
                Returns None if this tag isn't rooted

        :raises HedFileError:
            - A rooted attribute is not a string
            - A rooted attribute indicates a tag that doesn't exist in the base schema.

        Notes:
            - A rooted attribute in a schema with no partner, and a rooted tag in the wrong place, are load issues: the
              schema loads and check_compliance reports SCHEMA_LIBRARY_INVALID.
        """
        rooted_tag = tag_entry.has_attribute(constants.HedKey.Rooted, return_value=True)
        if rooted_tag is not None:
            if not schema.with_standard:
                # Loaded past: the attribute is ignored; check_compliance reports it.
                record_load_issue(
                    schema,
                    HedExceptions.SCHEMA_LIBRARY_INVALID,
                    f"Rooted tag attribute found on '{tag_entry.short_tag_name}' in a standard schema.",
                )
                return None

            if not isinstance(rooted_tag, str):
                raise HedFileError(
                    HedExceptions.SCHEMA_LIBRARY_INVALID,
                    f"Rooted tag '{tag_entry.short_tag_name}' is not a string.",
                    schema.name,
                )

            if tag_entry.parent_name and not loading_merged and not full_paths:
                # Loaded past: the node stays where it is; check_compliance reports it.
                record_load_issue(
                    schema,
                    HedExceptions.SCHEMA_LIBRARY_INVALID,
                    f"Found rooted tag '{tag_entry.short_tag_name}' as a non root node.",
                )
                return None

            if not tag_entry.parent_name and loading_merged:
                # Loaded past: the node is already placed; check_compliance reports it.
                record_load_issue(
                    schema,
                    HedExceptions.SCHEMA_LIBRARY_INVALID,
                    f"Found rooted tag '{tag_entry.short_tag_name}' as a root node in a merged schema.",
                )
                return None

            if (
                tag_entry.parent_name
                and tag_entry.parent_name.split("/")[-1].casefold() != rooted_tag.split("/")[-1].casefold()
            ):
                # In a merged schema, and in a file that gives full paths, a node with rooted=XXX is a direct child
                # of XXX (SCHEMA_LIBRARY_INVALID). XXX may be written in short or long form, as the anchor lookup
                # schema.tags.get accepts both; short names are unique, so the last segments are compared.
                # Loaded past: the node stays where it is; check_compliance reports it.
                record_load_issue(
                    schema,
                    HedExceptions.SCHEMA_LIBRARY_INVALID,
                    f"Found rooted tag '{tag_entry.short_tag_name}' with rooted={rooted_tag} under "
                    f"'{tag_entry.parent_name}' in {'a merged' if loading_merged else 'an unmerged'} schema; "
                    f"it must be a direct child of '{rooted_tag}'.",
                )
                return None

            if not loading_merged and schema.with_standard and not schema.merged:
                # Library-only load of an unmerged file: the partner is not present, so the anchor is
                # resolved when the library is merged with its partner (schema_merge._target_tag_name).
                return None

            rooted_entry = schema.tags.get(rooted_tag)
            if not rooted_entry or rooted_entry.has_attribute(constants.HedKey.InLibrary):
                raise HedFileError(
                    HedExceptions.SCHEMA_LIBRARY_INVALID,
                    f"Rooted tag '{tag_entry.short_tag_name}' not found in paired standard schema",
                    schema.name,
                )

            if loading_merged:
                return None

            return rooted_entry
        return None

    def _add_load_issue(self, error_code, message, line_number=None, line=None):
        """Record a single-schema error and keep loading; check_compliance reports it."""
        record_load_issue(self._schema, error_code, message, line_number, line)

    def _add_fatal_error(
        self,
        line_number,
        line,
        warning_message="Schema term is empty or the line is malformed",
        error_code=HedExceptions.SCHEMA_LOAD_FAILED,
    ):
        self.fatal_errors += schema_util.format_error(line_number, line, warning_message, error_code)

    def fix_extras(self):
        """Fixes the extras after loading the schema, to ensure they are in the correct format."""
        if not self._schema or not hasattr(self._schema, "extras") or not self._schema.extras:
            return

        for key, extra in self._schema.extras.items():
            self._schema.extras[key] = extra.rename(columns=df_constants.EXTRAS_CONVERSIONS)
            if key in df_constants.extras_column_dict:
                self._schema.extras[key] = self.fix_extra(key)

    def fix_extra(self, key):
        """Normalize an extras dataframe by ensuring required columns are present and in canonical order.

        Parameters:
            key (str): The extras dict key identifying which extra dataframe to fix.

        Returns:
            pd.DataFrame: The normalized dataframe with required columns added and sorted.

        """
        df = self._schema.extras[key]
        priority_cols = df_constants.extras_column_dict[key]
        col_to_add = [col for col in priority_cols if col not in df.columns]
        if col_to_add:
            df[col_to_add] = ""
        # Keep in_library column (if present) at the end for round-trip tracking
        other_cols = sorted(set(df.columns) - set(priority_cols) - {df_constants.in_library})
        in_library_col = [df_constants.in_library] if df_constants.in_library in df.columns else []
        df = df[priority_cols + other_cols + in_library_col]
        df = df.sort_values(by=priority_cols + other_cols)
        return df


_EXTRA_SECTION_NAMES = {
    df_constants.SOURCES_KEY: "Sources",
    df_constants.PREFIXES_KEY: "Prefixes",
    df_constants.EXTERNAL_ANNOTATION_KEY: "External annotations",
}


def record_repeated_extras_keys(schema, section_key, rows, merged=False):
    """Record each key that one file gives two rows of the Sources, Prefixes or External annotations section.

    A key (``source``; ``prefix``; ``prefix`` and ``id``) appears at most once in its section of a file, compared
    without regard to case (``df_util.extras_key``). The file still loads with all of its rows; check_compliance
    reports SCHEMA_DUPLICATE_NODE. A reader calls this with the rows exactly as the file wrote them, before
    identical rows are combined. A row whose key is empty, such as a blank line of a TSV file, is not counted. In a
    merged partnered library file the rows with ``inLibrary`` (the library's) and those without (the partner's)
    are counted apart: a library row with the key of a partner row is a different error, SCHEMA_LIBRARY_INVALID.
    In any other file all rows are counted together.

    Parameters:
        schema (HedSchema): The schema being loaded; its header attributes are already read.
        section_key (str): The section's key in ``HedSchema.extras``.
        rows (pd.DataFrame or None): The rows of the section as written in the file.
        merged (bool): True if the file is in merged form.
    """
    key_columns = df_constants.UNIQUE_EXTRAS_KEYS.get(section_key)
    if rows is None or rows.empty or key_columns is None:
        return
    rows = rows.rename(columns=df_constants.EXTRAS_CONVERSIONS)
    rows = rows.loc[:, ~rows.columns.duplicated()]
    if not set(key_columns) <= set(rows.columns):
        return
    apart = merged and schema.library and schema.with_standard and df_constants.in_library in rows.columns
    marks = rows[df_constants.in_library].fillna("").astype(str) != "" if apart else [False] * len(rows)
    counts = {}  # (marked, comparison key) -> [number of rows, key as first written]
    for marked, key in zip(marks, rows[key_columns].fillna("").astype(str).itertuples(index=False), strict=True):
        folded = df_util.extras_key(key)
        if not any(folded):
            continue
        entry = counts.setdefault((bool(marked), folded), [0, list(key)])
        entry[0] += 1
    for count, written in counts.values():
        if count > 1:
            record_load_issue(
                schema,
                SchemaErrors.SCHEMA_DUPLICATE_NODE,
                f"The key {written} appears in {count} rows of the {_EXTRA_SECTION_NAMES[section_key]} section; a key "
                f"appears at most once in its section of a schema file, compared without regard to case.",
            )


def mark_unmerged_library_rows(schema, section_key, rows, library, mark_columns=()):
    """Mark every row of an extra section of an unmerged library file as a row of that library.

    Every row of an unmerged file is the library's, so the file writes no ``inLibrary`` on a row. A mark written
    there is not compliant (SCHEMA_LIBRARY_INVALID), recorded for check_compliance; the file still loads, and the
    mark is replaced by the library's name, as for schema elements.

    Parameters:
        schema (HedSchema): The schema being loaded.
        section_key (str): The section's key in ``HedSchema.extras``.
        rows (pd.DataFrame): The rows of the section as read; not changed.
        library (str): The library's name.
        mark_columns (Collection[str]): Other columns in which a reader keeps a mark written on a row.

    Returns:
        pd.DataFrame: The rows with one ``in_library`` column naming the library.
    """
    columns = [column for column in (df_constants.in_library, *mark_columns) if column in rows.columns]
    if any((rows[column].fillna("").astype(str) != "").any() for column in columns):
        record_load_issue(
            schema,
            HedExceptions.SCHEMA_LIBRARY_INVALID,
            f"A row of the {_EXTRA_SECTION_NAMES[section_key]} section of unmerged library '{library}' has the "
            f"inLibrary attribute; every row of an unmerged file is the library's and carries no inLibrary.",
        )
    rows = rows.drop(columns=columns)
    rows[df_constants.in_library] = library
    return rows


def record_load_issue(schema, error_code, message, line_number=None, line=None):
    """Record a single-schema error that a loader loads past, for check_compliance to report.

    Loading assumes that a schema is compliant and loads it even if it is not; an
    error that concerns the schema alone is reported only when the schema is validated.

    Parameters:
        schema (HedSchema): The schema being loaded.
        error_code (str): The error code to report.
        message (str): Human-readable description of the problem.
        line_number (int or None): Line or row number where the problem was found, if known.
        line (str or None): The raw line or row content, if known.
    """
    if line_number is not None:
        issue = schema_util.format_error(line_number, line, message, error_code)[0]
    else:
        issue = {"code": error_code, "message": message}
    issue["severity"] = ErrorSeverity.ERROR
    schema.load_issues.append(issue)
