"""Single HED schema object representing a loaded vocabulary specification."""

from __future__ import annotations

import json
import re

from pandas import DataFrame

from hed.errors import ErrorHandler
from hed.errors.error_types import ValidationErrors
from hed.errors.exceptions import HedExceptions, HedFileError
from hed.schema.hed_schema_base import HedSchemaBase
from hed.schema.hed_schema_constants import (
    LIBRARY_ATTRIBUTE,
    UNMERGED_ATTRIBUTE,
    VERSION_ATTRIBUTE,
    WITH_STANDARD_ATTRIBUTE,
    HedKey,
    HedKeyOld,
    HedSectionKey,
)
from hed.schema.hed_schema_entry import HedSchemaEntry, HedTagEntry
from hed.schema.hed_schema_section import (
    HedSchemaSection,
    HedSchemaTagSection,
    HedSchemaUnitClassSection,
    HedSchemaUnitSection,
)
from hed.schema.schema_io import df_util, schema_util
from hed.schema.schema_io.schema2df import Schema2DF
from hed.schema.schema_io.schema2json import Schema2JSON
from hed.schema.schema_io.schema2wiki import Schema2Wiki
from hed.schema.schema_io.schema2xml import Schema2XML


class HedSchema(HedSchemaBase):
    """A HED schema suitable for processing."""

    def __init__(self):
        """Constructor for the HedSchema class.

        A HedSchema can be used for validation, checking tag attributes, parsing tags, etc.
        """
        super().__init__()
        self.header_attributes = {}
        self.filename = None
        self.prologue = ""
        self.epilogue = ""
        self.extras = {}  # Used to store any additional data that might be needed for serialization (like OWL or other formats)

        # This is the specified library name_prefix - tags will be {schema_namespace}:{tag_name}
        self._namespace = ""

        self._sections = self._create_empty_sections()
        self.source_format = None  # The type of file this was loaded from(MEDIAWIKI, XML, or JSON - None if mixed)
        # The libraries of this schema whose source file had the unmerged header attribute. A loaded unmerged
        # file is combined with its partner, and its header then reads as merged; the rules that depend on the
        # file form (specification Appendix B SCHEMA_LIBRARY_INVALID j and l) read this instead.
        self._unmerged_libraries = frozenset()
        # Set by loading (schema_merge.merge_group), for the duplicate-row rule (Appendix B SCHEMA_LIBRARY_INVALID
        # h, issue #1504) and the unmerged save. The rows of each unmerged library file, recorded before they are
        # combined with other rows, since combining keeps one copy of a row and may drop the library's marker.
        self._unmerged_extras_keys = {}
        # The partner's row keys, or a function returning the partner this load used (through xml_folder when
        # given); the keys are worked out from it on first use, so a merged file still loads without its partner.
        self._partner_extras_keys = None
        self._partner_source = None
        # Set by loading a merged partnered library file, alone or in a group: the keys, as written, of its rows with
        # inLibrary that have the key of a partner row. Loading keeps one copy of such a row, the partner's, so the
        # compliance check (SCHEMA_LIBRARY_INVALID) reads them here. Library -> section key -> list of key tuples.
        self._merged_rows_with_partner_keys = {}
        # The required sections absent from the source file, in file order (``"epilogue"``, ``"units"``, ...).
        # A loader records an absent section here and loads it as empty; check_compliance reports each one as
        # SCHEMA_SECTION_MISSING (specification 3.1.4.10, Appendix B SCHEMA_SECTION_MISSING a, issue #1466).
        # Not saved and not compared by __eq__. Only the JSON loader records absences; the MediaWiki and XML
        # loaders raise for a missing core section.
        self.missing_sections = []
        # Single-schema errors a loader met and loaded past, as issue dicts. Loading assumes a schema is compliant
        # and loads it even if it is not (specification 3.1.2.4); check_compliance reports these. Not saved and
        # not compared by __eq__.
        self.load_issues = []

    # ===============================================
    # Basic schema properties
    # ===============================================
    @property
    def version_number(self) -> str:
        """The HED version of this schema.

        Returns:
            str: The version of this schema.
        """
        return self.header_attributes["version"]

    @property
    def version(self) -> str:
        """The complete schema version, including prefix and library name(if applicable).

        Returns:
            str: The complete schema version including library name and namespace.
        """
        libraries = self.library.split(",")
        versions = self.version_number.split(",")
        namespace = self._namespace
        combined_versions = [
            f"{namespace}{version}" if not library else f"{namespace}{library}_{version}"
            for library, version in zip(libraries, versions, strict=False)
        ]

        return ",".join(combined_versions)

    @property
    def library(self) -> str:
        """The name of this library schema if one exists.

        Returns:
            str: Library name if any.
        """
        return self.header_attributes.get(LIBRARY_ATTRIBUTE, "")

    @property
    def schema_namespace(self) -> str:
        """Returns the schema namespace prefix.

        Returns:
            str: The schema namespace prefix.
        """
        return self._namespace

    def can_save(self) -> bool:
        """Returns if it's legal to save this schema.

        You cannot save schemas loaded as merged from multiple library schemas.

        Returns:
            bool: True if this can be saved.
        """
        return not self.library or "," not in self.library

    @property
    def with_standard(self) -> str:
        """The version of the base schema this is extended from, if it exists.

        Returns:
            str: HED version or empty string.
        """
        return self.header_attributes.get(WITH_STANDARD_ATTRIBUTE, "")

    @property
    def unmerged_libraries(self) -> frozenset:
        """The library names of this schema that were loaded from a file with the ``unmerged`` header attribute.

        Returns:
            frozenset: Empty for a standard schema, an unpartnered library, or a library loaded from a merged file.
        """
        return self._unmerged_libraries

    def _get_partner_extras_keys(self) -> dict | None:
        """Return the keys of the standard partner's Sources, Prefixes and External annotations rows.

        The partner is the one this schema was loaded with, so a partner found through ``xml_folder`` is used
        rather than a cached file of the same version. A schema not built by loading falls back to the cache.

        Returns:
            dict or None: Section key -> frozenset of key tuples; None for an unpartnered schema or when the
            partner cannot be loaded.
        """
        if self._partner_extras_keys is None and self.with_standard:
            source = self._partner_source
            if source is None:
                from hed.schema.hed_schema_io import _load_schema_version  # noqa: PLC0415 (avoids an import cycle)

                def source():
                    return _load_schema_version(xml_version=self.with_standard)

            try:
                partner = source()
            except HedFileError:
                return None
            self._partner_extras_keys = df_util.extras_key_sets(partner.extras)
        return self._partner_extras_keys

    @property
    def merged(self) -> bool:
        """Returns if this schema was loaded from a merged file.

        The unmerged header attribute is a boolean whose value is case-insensitive (specification 3.1.2.2):
        only ``true`` in any capitalization marks an unmerged file, so ``unmerged="false"`` is a merged one.

        Returns:
            bool: True if file was loaded from a merged file.
        """
        return str(self.header_attributes.get(UNMERGED_ATTRIBUTE, "")).casefold() != "true"

    @property
    def tags(self) -> HedSchemaTagSection:
        """Return the tag schema section.

        Returns:
            HedSchemaTagSection: The tag section.
        """
        return self._sections[HedSectionKey.Tags]

    @property
    def unit_classes(self) -> HedSchemaUnitClassSection:
        """Return the unit classes schema section.

        Returns:
            HedSchemaUnitClassSection: The unit classes section.
        """
        return self._sections[HedSectionKey.UnitClasses]

    @property
    def units(self) -> HedSchemaUnitSection:
        """Return the unit schema section.

        Returns:
            HedSchemaUnitSection: The unit section.
        """
        return self._sections[HedSectionKey.Units]

    @property
    def unit_modifiers(self) -> HedSchemaSection:
        """Return the modifiers classes schema section.

        Returns:
            HedSchemaSection: The unit modifiers section.
        """
        return self._sections[HedSectionKey.UnitModifiers]

    @property
    def value_classes(self) -> HedSchemaSection:
        """Return the value classes schema section.

        Returns:
            HedSchemaSection: The value classes section.
        """
        return self._sections[HedSectionKey.ValueClasses]

    @property
    def attributes(self) -> HedSchemaSection:
        """Return the attributes schema section.

        Returns:
            HedSchemaSection: The attributes section.
        """
        return self._sections[HedSectionKey.Attributes]

    @property
    def properties(self) -> HedSchemaSection:
        """Return the properties schema section.

        Returns:
            HedSchemaSection: The properties section.
        """
        return self._sections[HedSectionKey.Properties]

    def get_schema_versions(self) -> list[str]:
        """A list of HED version strings including namespace and library name if any of this schema.

        Returns:
            list[str]: The complete version of this schema including library name and namespace.
        """
        return [self.get_formatted_version()]

    def get_formatted_version(self) -> str:
        """The HED version string including namespace and library name if any of this schema.

        Returns:
            str: A json formatted string of the complete version of this schema including library name and namespace.
        """
        return json.dumps(self.version)

    def get_save_header_attributes(self, save_merged: bool = False) -> dict:
        """Returns the attributes that should be saved.

        Parameters:
            save_merged (bool): Whether to save as merged schema.

        Returns:
            dict: The header attributes dictionary.
        """
        sort_to_start = "!!!!!!!!!!!!!!"
        header_attributes = dict(
            sorted(
                self.header_attributes.items(),
                key=lambda x: sort_to_start if x[0] == VERSION_ATTRIBUTE else x[0],
                reverse=False,
            )
        )
        if save_merged:
            header_attributes.pop(UNMERGED_ATTRIBUTE, None)
        else:
            # make sure it's the last attribute(just to make sure it's in an order)
            header_attributes.pop(UNMERGED_ATTRIBUTE, None)
            header_attributes[UNMERGED_ATTRIBUTE] = "True"

        return header_attributes

    def schema_for_namespace(self, namespace: str) -> HedSchema | None:
        """Return HedSchema object for this namespace.

        Parameters:
            namespace (str): The schema library name namespace.

        Returns:
            Union[HedSchema, None]: The HED schema object for this schema, or None if namespace doesn't match.
        """
        if not self._same_namespace(namespace):
            return None
        return self

    def _same_namespace(self, namespace) -> bool:
        """Return True if namespace names this schema's namespace; names are case-insensitive (specification 3.1.1)."""
        return isinstance(namespace, str) and namespace.casefold() == self._namespace.casefold()

    @property
    def valid_prefixes(self) -> list[str]:
        """Return a list of all prefixes this schema will accept

        Returns:
            list[str]:   A list of valid tag prefixes for this schema.

        Notes:
            - The return value is always length 1 if using a HedSchema.
        """
        return [self._namespace]

    def get_extras(self, extras_key) -> DataFrame | None:
        """Get the extras corresponding to the given key

        Parameters:
            extras_key (str): The key to check for in the extras dictionary.

        Returns:
            Union[pd.DataFrame, None]: The DataFrame for this extras key, or None if it doesn't exist or is empty.
        """
        if not hasattr(self, "extras") or extras_key not in self.extras:
            return None
        externals = self.extras[extras_key]
        if externals.empty:
            return None
        return externals

    # ===============================================
    # Creation and saving functions
    # ===============================================

    # todo: we may want to collapse these 6 functions into one like this
    # def serialize(self, filename=None, save_merged=False, file_format=whatever is default):
    #     pass

    def get_as_mediawiki_string(self, save_merged=False) -> str:
        """Return the schema to a MEDIAWIKI string.

        Parameters:
            save_merged (bool): If True, this will save the schema as a merged schema if it is a "withStandard" schema.
                                If it is not a "withStandard" schema, this setting has no effect.

        Returns:
            str: The schema as a string in MEDIAWIKI format.

        """
        output_strings = Schema2Wiki().process_schema(self, save_merged)
        return "\n".join(output_strings)

    def get_as_xml_string(self, save_merged=True) -> str:
        """Return the schema to an XML string.

        Parameters:
            save_merged (bool): If True, this will save the schema as a merged schema if it is a "withStandard" schema.
                                If it is not a "withStandard" schema, this setting has no effect.

        Returns:
            str: The schema as an XML string.

        """
        xml_tree = Schema2XML().process_schema(self, save_merged)
        return schema_util.xml_element_2_str(xml_tree)

    def get_as_json_string(self, save_merged=True) -> str:
        """Return the schema as a JSON string.

        Parameters:
            save_merged (bool): If True, this will save the schema as a merged schema if it is a "withStandard" schema.
                                If it is not a "withStandard" schema, this setting has no effect.

        Returns:
            str: The schema as a JSON string.

        """
        from hed.schema.schema_io.schema2json import Schema2JSON

        converter = Schema2JSON()
        converter.process_schema(self, save_merged)
        return converter.to_json_string()

    def get_as_dataframes(self, save_merged=False) -> dict[DataFrame]:
        """Get a dict of dataframes representing this file

        Parameters:
            save_merged (bool): If True, returns DFs as if merged with standard.

        Returns:
            dict[DataFrame]: A dict of dataframes you can load as a schema.
        """
        output_dfs = Schema2DF().process_schema(self, save_merged)
        return output_dfs

    def save_as_mediawiki(self, filename, save_merged=False):
        """Save as MEDIAWIKI to a file.

        Parameters:
            filename (str): Save location.
            save_merged (bool): If True, this will save the schema as a merged schema if it is a "withStandard" schema.
                                If it is not a "withStandard" schema, this setting has no effect.

        Raises:
            OSError: File cannot be saved for some reason.
        """
        output_strings = Schema2Wiki().process_schema(self, save_merged)
        with open(filename, mode="w", encoding="utf-8", newline="") as opened_file:
            for string in output_strings:
                opened_file.write(string)
                opened_file.write("\n")

    def save_as_xml(self, filename, save_merged=True):
        """Save as XML to a file.

        Parameters:
            filename (str): Save location.
            save_merged (bool): If true, this will save the schema as a merged schema if it is a "withStandard" schema.
                                If it is not a "withStandard" schema, this setting has no effect.

        Raises:
            OSError: File cannot be saved for some reason.
        """
        xml_tree = Schema2XML().process_schema(self, save_merged)
        with open(filename, mode="w", encoding="utf-8", newline="") as opened_file:
            xml_string = schema_util.xml_element_2_str(xml_tree)
            opened_file.write(xml_string)

    def save_as_json(self, filename, save_merged=True):
        """Save as JSON to a file.

        Parameters:
            filename (str): Save location.
            save_merged (bool): If true, this will save the schema as a merged schema if it is a "withStandard" schema.
                                If it is not a "withStandard" schema, this setting has no effect.

        Raises:
            OSError: File cannot be saved for some reason.
        """
        converter = Schema2JSON()
        converter.process_schema(self, save_merged)
        with open(filename, mode="w", encoding="utf-8", newline="") as opened_file:
            opened_file.write(converter.to_json_string(indent=2))

    def save_as_dataframes(self, base_filename, save_merged=False):
        """Save as dataframes to a folder of files.

            If base_filename has a .tsv suffix, save directly to the indicated location.
            If base_filename is a directory(does NOT have a .tsv suffix), save the contents into a directory named that.
            The subfiles are named the same: e.g. HED8.3.0/HED8.3.0_Tag.tsv

        Parameters:
            base_filename (str): Save filename. A suffix will be added to most, e.g. _Tag
            save_merged (bool): If True, this will save the schema as a merged schema if it is a "withStandard" schema.
                                If it is not a "withStandard" schema, this setting has no effect.

        Raises:
            OSError: File cannot be saved for some reason.
        """

        output_dfs = Schema2DF().process_schema(self, save_merged)
        df_util.save_dataframes(base_filename, output_dfs)

    def set_schema_prefix(self, schema_namespace):
        """Set library namespace associated for this schema.

        Parameters:
            schema_namespace (str): Should be empty, or end with a colon.(Colon will be automated added if missing).

        Raises:
            HedFileError: The prefix is invalid.
        """
        if schema_namespace and schema_namespace[-1] != ":":
            schema_namespace += ":"

        # A namespace name is one or more ASCII letters (specification 3.1.1, SCHEMA_LOAD_FAILED h; issue #1522).
        if schema_namespace and not re.fullmatch(r"[A-Za-z]+", schema_namespace[:-1]):
            raise HedFileError(
                HedExceptions.SCHEMA_LOAD_FAILED,
                f"Schema namespace '{schema_namespace[:-1]}' must contain only ASCII letters",
                self.filename,
            )

        self._namespace = schema_namespace

    def __eq__(self, other):
        """Return True if these schema match exactly.

        Parameters:
            other (HedSchema): The schema to be compared.

        Returns:
            bool: True if other exactly matches this schema.

        Notes:
            - Matches must include attributes, tag names, etc.

        """
        if other is None:
            return False
        if self.get_save_header_attributes() != other.get_save_header_attributes():
            return False
        if self.has_duplicates() != other.has_duplicates():
            return False
        if self.prologue.strip() != other.prologue.strip():
            return False
        if self.epilogue.strip() != other.epilogue.strip():
            return False
        if self._sections != other._sections:
            return False
        if self._namespace != other._namespace:
            return False
        return True

    def __getitem__(self, section_key):
        return self._sections[section_key]

    def check_compliance(self, check_for_warnings=True, name=None, error_handler=None) -> list[dict]:
        """Check for HED3 compliance of this schema.

        Parameters:
            check_for_warnings (bool): If True, checks for formatting issues like invalid characters, capitalization.
            name (str): If present, use as the filename for context, rather than using the actual filename.
                        Useful for temp filenames when supporting web services.
            error_handler (ErrorHandler or None): Used to report errors. Uses a default one if none passed in.

        Returns:
            list[dict]: A list of all warnings and errors found in the file. Each issue is a dictionary.
        """
        from hed.schema.schema_validation import compliance

        return compliance.check_compliance(self, check_for_warnings, name, error_handler)

    def get_tags_with_attribute(self, attribute, key_class=HedSectionKey.Tags) -> list[HedSchemaEntry]:
        """Return tag entries with the given attribute.

        Parameters:
            attribute (str): A tag attribute: e.g., HedKey.ExtensionAllowed
            key_class (HedSectionKey): The HedSectionKey for the section to retrieve from.

        Returns:
            list[HedSchemaEntry]: A list of all tags with this attribute.

        Notes:
            - The result is cached so will be fast after first call.
        """
        return self._sections[key_class].get_entries_with_attribute(
            attribute, return_name_only=True, schema_namespace=self._namespace
        )

    def get_tag_entry(
        self, name: str, key_class=HedSectionKey.Tags, schema_namespace: str = ""
    ) -> HedSchemaEntry | None:
        """Return the schema entry for this tag, if one exists.

        Parameters:
            name (str): Any form of basic tag(or other section entry) to look up.
                This will not handle extensions or similar.
                If this is a tag, it can have a schema namespace, but it's not required
            key_class (HedSectionKey or str):  The type of entry to return.
            schema_namespace (str): Only used on Tags. If incorrect, will return None.

        Returns:
            Union[HedSchemaEntry, None]: The schema entry for the given tag, or None if not found.
        """
        if key_class == HedSectionKey.Tags:
            if not self._same_namespace(schema_namespace):
                return None
            if name.casefold().startswith(self._namespace.casefold()):
                name = name[len(self._namespace) :]

        return self._get_tag_entry(name, key_class)

    def find_tag_entry(self, tag, schema_namespace="") -> tuple[HedTagEntry | None, str | None, list[dict]]:
        """Find the schema entry for a given source tag.

        Parameters:
            tag (str, HedTag): Any form of tag to look up. Can have an extension, value, etc.
            schema_namespace (str): The schema namespace of the tag, if any.

        Returns:
            tuple[Union["HedTagEntry", None], Union[str, None], list[dict]]:
            - The located tag entry for this tag.
            - The remainder of the tag that isn't part of the base tag.
            - A list of errors while converting.

        Notes:
            Works left to right (which is mostly relevant for errors).

        """
        if not self._same_namespace(schema_namespace):
            if schema_namespace and not schema_namespace[:-1].isalpha():
                # A prefix with invalid characters has no schema; report the characters, once (Appendix B,
                # TAG_NAMESPACE_PREFIX_INVALID a).
                validation_issues = ErrorHandler.format_error(
                    ValidationErrors.TAG_NAMESPACE_PREFIX_INVALID, tag=tag, tag_namespace=schema_namespace
                )
            else:
                validation_issues = ErrorHandler.format_error(
                    ValidationErrors.HED_LIBRARY_UNMATCHED, tag, schema_namespace, self.valid_prefixes
                )
            return None, None, validation_issues
        return self._find_tag_entry(tag, schema_namespace)

    # ===============================================
    # Private utility functions for getting/finding tags
    # ===============================================
    def _get_tag_entry(self, name, key_class=HedSectionKey.Tags):
        """Return the schema entry for this tag, if one exists.

        Parameters:
            name (str): Any form of basic tag(or other section entry) to look up.
                This will not handle extensions or similar.
            key_class (HedSectionKey or str):  The type of entry to return.

        Returns:
            HedSchemaEntry: The schema entry for the given tag.

        """
        return self._sections[key_class].get(name)

    def _find_tag_entry(self, tag, schema_namespace="") -> tuple[HedTagEntry | None, str | None, list[dict]]:
        """Find the schema entry for a given source tag.

        Parameters:
            tag (str, HedTag): Any form of tag to look up. Can have an extension, value, etc.
            schema_namespace (str): The schema namespace of the tag, if any.

        Returns:
            tuple[Union["HedTagEntry", None], Union[str, None], list[dict]]:
            - The located tag entry for this tag.
            - The remainder of the tag that isn't part of the base tag.
            - A list of errors while converting.

        Notes:
            Works left to right (which is mostly relevant for errors).

        """
        clean_tag = str(tag)
        namespace = schema_namespace
        clean_tag = clean_tag[len(namespace) :]
        working_tag = clean_tag.casefold()

        # Most tags are in the schema directly, so test that first
        found_entry = self._get_tag_entry(working_tag)
        if found_entry:
            # this handles the one special case where the actual tag contains "/#" instead of something specific.
            if working_tag.endswith("/#"):
                remainder = working_tag[-2:]
            else:
                remainder = ""

            return found_entry, remainder, []

        prefix_tag_adj = len(namespace)

        try:
            found_entry, current_slash_index = self._find_tag_subfunction(tag, working_tag, prefix_tag_adj)
        except self._TagIdentifyError as e:
            issue = e.issue
            return None, None, issue

        remainder = None
        if current_slash_index != -1:
            remainder = clean_tag[current_slash_index:]
        if remainder and found_entry.takes_value_child_entry:
            found_entry = found_entry.takes_value_child_entry

        return found_entry, remainder, []

    def _find_tag_subfunction(self, tag, working_tag, prefix_tag_adj):
        """Finds the base tag and remainder from the left, raising exception on issues"""
        current_slash_index = -1
        current_entry = None
        # Loop left to right, checking each word. Once we find an invalid word, we stop.
        while True:
            next_index = working_tag.find("/", current_slash_index + 1)
            if next_index == -1:
                next_index = len(working_tag)
            parent_name = working_tag[:next_index]
            parent_entry = self._get_tag_entry(parent_name)

            if not parent_entry:
                # We haven't found any tag at all yet
                if current_entry is None:
                    error = ErrorHandler.format_error(
                        ValidationErrors.NO_VALID_TAG_FOUND,
                        tag,
                        index_in_tag=prefix_tag_adj,
                        index_in_tag_end=prefix_tag_adj + next_index,
                    )
                    raise self._TagIdentifyError(error)
                # If this is not a takes value node, validate each term in the remainder.
                if not current_entry.takes_value_child_entry:
                    # This will raise _TagIdentifyError on any issues
                    self._validate_remaining_terms(tag, working_tag, prefix_tag_adj, current_slash_index)
                break

            current_entry = parent_entry
            current_slash_index = next_index
            if next_index == len(working_tag):
                break

        return current_entry, current_slash_index

    def _validate_remaining_terms(self, tag, working_tag, prefix_tag_adj, current_slash_index):
        """Validates the terms past current_slash_index.

        Raises:
            _TagIdentifyError: One of the extension terms already exists as a schema term.
        """
        child_names = working_tag[current_slash_index + 1 :].split("/")
        word_start_index = current_slash_index + 1 + prefix_tag_adj
        for name in child_names:
            if self._get_tag_entry(name):
                error = ErrorHandler.format_error(
                    ValidationErrors.INVALID_PARENT_NODE,
                    tag,
                    index_in_tag=word_start_index,
                    index_in_tag_end=word_start_index + len(name),
                    expected_parent_tag=self.tags[name].name,
                )
                raise self._TagIdentifyError(error)
            word_start_index += len(name) + 1

    def has_duplicates(self):
        """Returns the first duplicate tag/unit/etc. if any section has a duplicate name"""
        for section in self._sections.values():
            has_duplicates = bool(section.duplicate_names)
            if has_duplicates:
                # Return first entry of dict
                return next(iter(section.duplicate_names))

        return False

    # ===============================================
    # Semi-private creation finalizing functions
    # ===============================================
    def finalize_dictionaries(self):
        """Call to finish loading."""
        # Kludge - Reset this here so it recalculates while having all properties
        self._schema83 = None
        # A schema finalized before (a merged-form base, a copied partner) may hold attribute lookups
        # computed without the entries added since.
        for section in self._sections.values():
            section._attribute_cache = {}
        self._update_all_entries()

    def _update_all_entries(self):
        """Call finalize_entry on every schema entry(tag, unit, etc)."""
        for key_class, section in self._sections.items():
            self._initialize_attributes(key_class)
            section._finalize_section(self)

    def _initialize_attributes(self, key_class):
        """Set the valid attributes for a section.

        Parameters:
            key_class (HedSectionKey): The section key for the section to update.

        """
        self._sections[key_class].valid_attributes = self._get_attributes_for_section(key_class)

    # ===============================================
    # Getters used to write out schema primarily.
    # ===============================================
    def get_tag_attribute_names_old(self) -> dict[str, HedSchemaEntry]:
        """Return a dict of all allowed tag attributes.

        Returns:
            dict[str, HedSchemaEntry]: A dictionary whose keys are attribute names and values are HedSchemaEntry object.

        """
        return {
            tag_entry.name: tag_entry
            for tag_entry in self._sections[HedSectionKey.Attributes].values()
            if not tag_entry.has_attribute(HedKeyOld.UnitClassProperty)
            and not tag_entry.has_attribute(HedKeyOld.UnitProperty)
            and not tag_entry.has_attribute(HedKeyOld.UnitModifierProperty)
            and not tag_entry.has_attribute(HedKeyOld.ValueClassProperty)
        }

    # ===============================================
    # Private utility functions
    # ===============================================
    @staticmethod
    def _create_empty_sections():
        dictionaries = {}
        # Add main sections
        # Unit class, value class, schema attribute and schema property names are case-insensitive; unit and unit
        # modifier names are case-sensitive (specification 3.1.5).
        dictionaries[HedSectionKey.Properties] = HedSchemaSection(HedSectionKey.Properties, case_sensitive=False)
        dictionaries[HedSectionKey.Attributes] = HedSchemaSection(HedSectionKey.Attributes, case_sensitive=False)
        dictionaries[HedSectionKey.UnitModifiers] = HedSchemaSection(HedSectionKey.UnitModifiers)
        dictionaries[HedSectionKey.Units] = HedSchemaUnitSection(HedSectionKey.Units)
        dictionaries[HedSectionKey.UnitClasses] = HedSchemaUnitClassSection(
            HedSectionKey.UnitClasses, case_sensitive=False
        )
        dictionaries[HedSectionKey.ValueClasses] = HedSchemaSection(HedSectionKey.ValueClasses, case_sensitive=False)
        dictionaries[HedSectionKey.Tags] = HedSchemaTagSection(HedSectionKey.Tags, case_sensitive=False)

        return dictionaries

    def _get_modifiers_for_unit(self, unit):
        """Return the valid modifiers for the given unit

        Parameters:
            unit (str): A known unit.

        Returns:
           list[HedSchemaEntry]: The derived units for this unit.

        Notes:
            This is a lower level one that doesn't rely on the Unit entries being fully setup.
        """
        unit_entry = self.get_tag_entry(unit, HedSectionKey.Units)
        if unit_entry is None:
            return []
        is_si_unit = unit_entry.has_attribute(HedKey.SIUnit)
        is_unit_symbol = unit_entry.has_attribute(HedKey.UnitSymbol)
        if not is_si_unit:
            return []
        if is_unit_symbol:
            modifier_attribute_name = HedKey.SIUnitSymbolModifier
        else:
            modifier_attribute_name = HedKey.SIUnitModifier
        valid_modifiers = self.unit_modifiers.get_entries_with_attribute(modifier_attribute_name)
        return valid_modifiers

    def _add_element_property_attributes(self, attribute_dict, attribute_name):
        attributes = {
            attribute: entry
            for attribute, entry in self._sections[HedSectionKey.Attributes].items()
            if entry.has_attribute(attribute_name)
        }

        attribute_dict.update(attributes)

    def _get_attributes_for_section(self, key_class):
        """Return the valid attributes for this section.

        Parameters:
            key_class (HedSectionKey): The HedKey for this section.

        Returns:
            dict: A dict of all the attributes for this section.
        """
        element_prop_key = HedKey.ElementDomain if self.schema_83_props else HedKeyOld.ElementProperty

        # A schema property carries no schema attribute other than hedId (specification 3.1.4.8), so any other
        # attribute on a property is unknown and reported as SCHEMA_ATTRIBUTE_INVALID. inLibrary is the mark a
        # merged file, or the loader of an unmerged one, puts on a library's own rows; a library property is
        # reported by the library rules (SCHEMA_LIBRARY_INVALID j and k), not a second time here.
        if key_class == HedSectionKey.Properties:
            attributes = self._sections[HedSectionKey.Attributes]
            allowed = {name: attributes.get(name) for name in (HedKey.HedID, HedKey.InLibrary)}
            return {name: entry for name, entry in allowed.items() if entry is not None}

        if key_class == HedSectionKey.Attributes:
            prop_added_dict = dict(self._sections[HedSectionKey.Properties].items())
            self._add_element_property_attributes(prop_added_dict, element_prop_key)
            return prop_added_dict

        if self.schema_83_props:
            attrib_classes = {
                HedSectionKey.UnitClasses: HedKey.UnitClassDomain,
                HedSectionKey.Units: HedKey.UnitDomain,
                HedSectionKey.UnitModifiers: HedKey.UnitModifierDomain,
                HedSectionKey.ValueClasses: HedKey.ValueClassDomain,
                HedSectionKey.Tags: HedKey.TagDomain,
            }
        else:
            attrib_classes = {
                HedSectionKey.UnitClasses: HedKeyOld.UnitClassProperty,
                HedSectionKey.Units: HedKeyOld.UnitProperty,
                HedSectionKey.UnitModifiers: HedKeyOld.UnitModifierProperty,
                HedSectionKey.ValueClasses: HedKeyOld.ValueClassProperty,
            }
            if key_class == HedSectionKey.Tags:
                return self.get_tag_attribute_names_old()

        # Retrieve attributes based on the determined class
        attrib_class = attrib_classes.get(key_class)
        if not attrib_class:
            return []

        attributes = {
            attribute: entry
            for attribute, entry in self._sections[HedSectionKey.Attributes].items()
            if entry.has_attribute(attrib_class) or entry.has_attribute(element_prop_key)
        }
        return attributes

    # ===============================================
    # Semi private function used to create a schema in memory(usually from a source file)
    # ===============================================
    def _add_tag_to_dict(self, long_tag_name, new_entry, key_class):
        section = self._sections[key_class]
        return section._add_to_dict(long_tag_name, new_entry)

    def _create_tag_entry(self, long_tag_name, key_class):
        section = self._sections[key_class]
        return section._create_tag_entry(long_tag_name)

    class _TagIdentifyError(Exception):
        """Used internally to note when a tag cannot be identified."""

        def __init__(self, issue):
            self.issue = issue
