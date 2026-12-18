"""Compare HED schemas and generate structured changelog reports.

This module provides tools for analyzing differences between HED schema versions or variants.
It supports fine-grained comparisons at the entry level (tags, units, properties, etc.),
detection of schema metadata changes, and structured changelog generation suitable for
documentation and version control. All changes are categorized by severity (Major, Minor,
Patch, Unknown) and organized by schema section for easy interpretation.

Typical workflow:
    1. Load two HED schema versions using HedSchema or HedSchemaGroup
    2. Create a SchemaComparer with both schemas
    3. Call compare_schemas() for raw comparison data or gather_schema_changes() for
       categorized changes
    4. Use pretty_print_change_dict() to format for human reading or export

Example:
    >>> from hed import load_schema_version
    >>> from hed.schema.schema_comparer import SchemaComparer
    >>> schema_v83 = load_schema_version("8.3.0")
    >>> schema_v84 = load_schema_version("8.4.0")
    >>> comparer = SchemaComparer(schema_v83, schema_v84)
    >>> changes = comparer.gather_schema_changes()
    >>> print(comparer.pretty_print_change_dict(changes))
"""

import difflib
from collections import defaultdict

import pandas as pd

from hed.schema.hed_schema import HedKey
from hed.schema.hed_schema_constants import HedSectionKey
from hed.schema.schema_io import df_util
from hed.schema.schema_io.df_constants import (
    EXTERNAL_ANNOTATION_KEY,
    PREFIXES_KEY,
    SOURCES_KEY,
    UNIQUE_EXTRAS_KEYS,
    in_library as _in_library,
)


class SchemaComparer:
    """Compare two HED schemas and generate structured change documentation.

    This class enables detailed, section-by-section comparison of HED schemas with support
    for filtering by attributes (e.g., InLibrary only). Comparisons identify matching entries,
    entries present only in one schema, and entries with the same name but differing attributes.
    Supports analysis of schema metadata (prologue, epilogue, headers), multi-value attributes
    (suggestedTag, relatedTag), and structured data (Sources, Prefixes, extras).

    All changes are categorized by severity level (Major for significant breaking changes,
    Minor for backward-compatible additions, Patch for attribute updates, Unknown for
    unclassified changes) and organized by schema section for easy navigation and reporting.

    Attributes:
        schema1 (HedSchema): The first schema to compare (typically older or baseline version).
        schema2 (HedSchema): The second schema to compare (typically newer or variant version).
        MISC_SECTION (str): Internal key for schema metadata changes (prologue, epilogue).
        HED_ID_SECTION (str): Internal key for HED ID attribute changes.
        EXTRAS_SECTION (str): Internal key for extras (Sources, Prefixes) changes.
        SOURCES (str): Key for Sources extras section.
        PREFIXES (str): Key for Prefixes extras section.
        ANNOTATION_PROPERTY_EXTERNAL (str): Key for AnnotationPropertyExternal extras.
        SECTION_ENTRY_NAMES (dict): Maps HedSectionKey to singular form (e.g., "Tag").
        SECTION_ENTRY_NAMES_PLURAL (dict): Maps HedSectionKey to plural form (e.g., "Tags").
    """

    # Class-level constants
    MISC_SECTION = "misc"
    HED_ID_SECTION = "HedId changes"
    # Where a change comes from when a schema is a library merged with its standard partner: the library's own
    # entries carry inLibrary, the partner's do not. Absent from the change dictionaries of unpartnered schemas.
    ORIGIN_KEY = "origin"
    LIBRARY_ORIGIN = "library"
    PARTNER_ORIGIN = "partner"
    EXTRAS_SECTION = "Extras changes"
    SOURCES = SOURCES_KEY
    PREFIXES = PREFIXES_KEY
    ANNOTATION_PROPERTY_EXTERNAL = EXTERNAL_ANNOTATION_KEY

    SECTION_ENTRY_NAMES = {
        HedSectionKey.Tags: "Tag",
        HedSectionKey.Units: "Unit",
        HedSectionKey.UnitClasses: "Unit Class",
        HedSectionKey.ValueClasses: "Value Class",
        HedSectionKey.UnitModifiers: "Unit Modifier",
        HedSectionKey.Properties: "Property",
        HedSectionKey.Attributes: "Attribute",
        MISC_SECTION: "Misc Metadata",
        HED_ID_SECTION: "Modified Hed Ids",
        SOURCES: "Sources",
        PREFIXES: "Prefixes",
        ANNOTATION_PROPERTY_EXTERNAL: "AnnotationPropertyExternal",
    }

    SECTION_ENTRY_NAMES_PLURAL = {
        HedSectionKey.Tags: "Tags",
        HedSectionKey.Units: "Units",
        HedSectionKey.UnitClasses: "Unit Classes",
        HedSectionKey.ValueClasses: "Value Classes",
        HedSectionKey.UnitModifiers: "Unit Modifiers",
        HedSectionKey.Properties: "Properties",
        HedSectionKey.Attributes: "Attributes",
        MISC_SECTION: "Misc Metadata",
        HED_ID_SECTION: "Modified Hed Ids",
        EXTRAS_SECTION: "Extras",
        SOURCES: "Sources",
        PREFIXES: "Prefixes",
        ANNOTATION_PROPERTY_EXTERNAL: "AnnotationPropertyExternal",
    }

    def __init__(self, schema1, schema2):
        """Initialize the SchemaComparer with two schemas.

        Parameters:
            schema1 (HedSchema): The first schema to compare (typically older version).
                               Will be treated as the baseline for comparison.
            schema2 (HedSchema): The second schema to compare (typically newer version).
                               Differences are relative to schema1.

        Raises:
            TypeError: If either schema is not a valid HedSchema instance.
        """
        self.schema1 = schema1
        self.schema2 = schema2

    def find_matching_tags(self, sections=(HedSectionKey.Tags,), return_string=True):
        """Find entries with matching names in both schemas.

        This method identifies all entries that exist in both schemas with the same name,
        regardless of whether their attributes differ. Includes both exact matches and
        entries with the same name but different attributes (unequal entries).

        Parameters:
            sections (tuple): Tuple of HedSectionKey values indicating which sections to compare.
                            Default is (HedSectionKey.Tags,). Set to None to compare all sections.
            return_string (bool): If True, return formatted string. If False, return dictionary.
                                 Default is True.

        Returns:
            str or dict: If return_string is True, returns formatted string listing all matching
                        entries organized by section. If False, returns dictionary mapping section
                        keys to dictionaries of matching entries (combines exact matches and
                        unequal entries with same names).

        Example:
            >>> comparer = SchemaComparer(schema1, schema2)
            >>> output = comparer.find_matching_tags(return_string=True)
            >>> print(output)  # Displays formatted list by section
        """
        matches, _, _, unequal_entries = self.compare_schemas(sections=sections)
        header_summary = self._get_tag_name_summary((matches, unequal_entries))

        # Combine the two dictionaries
        for section_key, section_dict in matches.items():
            section_dict.update(unequal_entries[section_key])

        if return_string:
            final_string = "Nodes with matching names:\n"
            final_string += self._pretty_print_header(header_summary)
            return final_string
        return matches

    def compare_schemas(self, attribute_filter=HedKey.InLibrary, sections=(HedSectionKey.Tags,)):
        """Compare two schemas section by section, categorizing entries by match status.

        This is the core comparison method that categorizes all schema entries into four groups:
        matches (identical entries), entries only in schema1, entries only in schema2, and
        entries with the same name but different attributes. For Tags, the short_tag_name
        is used as the matching key; for other sections, the name attribute is used.

        The comparison also examines schema metadata including save header attributes,
        prologue, and epilogue when miscellaneous sections are included.

        Parameters:
            attribute_filter (HedKey or None): If provided, only entries with this attribute are
                                              compared (e.g., HedKey.InLibrary filters to library
                                              entries only). Set to None to compare all entries.
                                              Default is HedKey.InLibrary.
            sections (tuple or None): Tuple of HedSectionKey values to compare. If None, compares
                                     all sections including miscellaneous metadata. Default is
                                     (HedSectionKey.Tags,).

        Returns:
            tuple: Four dictionaries (matches, not_in_schema1, not_in_schema2, unequal_entries):
                - matches (dict): Dict[section_key -> Dict[name -> (entry1, entry2)]]
                  Entries identical in both schemas
                - not_in_schema1 (dict): Dict[section_key -> Dict[name -> entry]]
                  Entries only in schema2 (added in schema2)
                - not_in_schema2 (dict): Dict[section_key -> Dict[name -> entry]]
                  Entries only in schema1 (removed from schema2)
                - unequal_entries (dict): Dict[section_key -> Dict[name -> (entry1, entry2)]]
                  Entries with same name but different attributes or values

        Example:
            >>> matches, added, removed, modified = comparer.compare_schemas(
            ...     attribute_filter=HedKey.InLibrary,
            ...     sections=(HedSectionKey.Tags, HedSectionKey.Units)
            ... )
            >>> for tag, (e1, e2) in matches[HedSectionKey.Tags].items():
            ...     print(f"Tag {tag} unchanged")
        """
        matches, not_in_schema2, not_in_schema1, unequal_entries = {}, {}, {}, {}
        # An unpartnered library's entries carry no inLibrary (every entry is the library's own), so for such a
        # schema the inLibrary filter admits every entry; a partnered schema beside it keeps the filter.
        filter1 = self._filter_for(self.schema1, attribute_filter)
        filter2 = self._filter_for(self.schema2, attribute_filter)

        # Handle miscellaneous sections
        if sections is None or self.MISC_SECTION in sections:
            unequal_entries[self.MISC_SECTION] = {}
            if self.schema1.get_save_header_attributes() != self.schema2.get_save_header_attributes():
                unequal_entries[self.MISC_SECTION]["header_attributes"] = (
                    str(self.schema1.get_save_header_attributes()),
                    str(self.schema2.get_save_header_attributes()),
                )
            if self.schema1.prologue != self.schema2.prologue:
                unequal_entries[self.MISC_SECTION]["prologue"] = (self.schema1.prologue, self.schema2.prologue)
            if self.schema1.epilogue != self.schema2.epilogue:
                unequal_entries[self.MISC_SECTION]["epilogue"] = (self.schema1.epilogue, self.schema2.epilogue)

        # Compare sections
        for section_key in HedSectionKey:
            if sections is not None and section_key not in sections:
                continue
            dict1, dict2 = {}, {}
            section1, section2 = self.schema1[section_key], self.schema2[section_key]
            name_attribute = "short_tag_name" if section_key == HedSectionKey.Tags else "name"

            for entry in section1.all_entries:
                if not filter1 or entry.has_attribute(filter1):
                    dict1[getattr(entry, name_attribute)] = entry

            for entry in section2.all_entries:
                if not filter2 or entry.has_attribute(filter2):
                    dict2[getattr(entry, name_attribute)] = entry

            not_in_schema2[section_key] = {key: dict1[key] for key in dict1 if key not in dict2}
            not_in_schema1[section_key] = {key: dict2[key] for key in dict2 if key not in dict1}
            unequal_entries[section_key] = {
                key: (dict1[key], dict2[key])
                for key in dict1
                if key in dict2 and not self._same_entry(dict1[key], dict2[key])
            }
            matches[section_key] = {
                key: (dict1[key], dict2[key])
                for key in dict1
                if key in dict2 and self._same_entry(dict1[key], dict2[key])
            }

        return matches, not_in_schema1, not_in_schema2, unequal_entries

    def gather_schema_changes(self, attribute_filter=None):
        """Generate a structured changelog by comparing the two schemas.

        This is the primary method for understanding what changed between schemas. It performs
        a comprehensive comparison, categorizes all differences by severity level, and handles
        specialized comparisons for different entry types (tags, units, etc.) and attributes.
        Results are organized by schema section for easy navigation.

        Severity levels:
        - Major: Breaking changes (tag removed, unit class removed from tag)
        - Minor: Backward-compatible additions or inherited attribute changes (tag added, unit added)
        - Patch: Non-breaking modifications (attribute changed, description updated, position moved)
        - Unknown: Unclassified changes

        Parameters:
            attribute_filter (HedKey or None): If provided, only entries with this attribute are
                                              compared (e.g., compare only library entries).
                                              Set to None to compare all entries. Default is None.

        Returns:
            dict: Dictionary mapping section keys to lists of change dictionaries. Organized as:
                  {section_key -> [{"change_type": str, "change": str, "tag": str}, ...]}
                  where:
                  - section_key: HedSectionKey (Tags, Units, etc.) or special key (Misc, HedId)
                  - change_type: "Major", "Minor", "Patch", or "Unknown"
                  - change: Description of the change
                  - tag: Name of affected entry

        Example:
            >>> changes = comparer.gather_schema_changes()
            >>> for section, changes_list in changes.items():
            ...     print(f"\n{section}:")
            ...     for change in changes_list:
            ...         print(f"  {change['tag']}: {change['change']}")
        """
        _, not_in_1, not_in_2, unequal_entries = self.compare_schemas(attribute_filter=attribute_filter, sections=None)
        change_dict = defaultdict(list)
        self._add_removed_items(change_dict, not_in_2)
        self._add_added_items(change_dict, not_in_1)
        self._add_unequal_entries(change_dict, unequal_entries)
        self._add_extras_changes(change_dict)
        self._sort_changes_by_severity(change_dict)
        if self._is_partnered_library():
            self._mark_origins(change_dict)
        return {key: change_dict[key] for key in self.SECTION_ENTRY_NAMES if key in change_dict}

    @staticmethod
    def _same_entry(entry1, entry2):
        """Entry equality that ignores ``inLibrary``: the attribute is loader bookkeeping, not schema content.

        A partnered library's entries carry it and an unpartnered library's do not, so the same tag in score
        1.0.0 (unpartnered) and score 1.1.0 (partnered) must still compare equal.
        """
        if entry1 == entry2:
            return True

        def without_stamp(attributes):
            return {
                key: value for key, value in (attributes or {}).items() if key.casefold() != HedKey.InLibrary.casefold()
            }

        if entry1.name != entry2.name or (entry1.description or "") != (entry2.description or ""):
            return False
        if not entry1._compare_attributes_no_order(without_stamp(entry1.attributes), without_stamp(entry2.attributes)):
            return False
        inherited1 = without_stamp(getattr(entry1, "inherited_attributes", None))
        inherited2 = without_stamp(getattr(entry2, "inherited_attributes", None))
        if not entry1._compare_attributes_no_order(inherited1, inherited2):
            return False
        units1 = getattr(entry1, "units", None) or {}
        units2 = getattr(entry2, "units", None) or {}
        if units1.keys() != units2.keys():
            return False
        return all(SchemaComparer._same_entry(units1[name], units2[name]) for name in units1)

    @staticmethod
    def _filter_for(schema, attribute_filter):
        """Return the attribute filter to apply to *schema*: none for an unpartnered library asked for inLibrary."""
        if attribute_filter == HedKey.InLibrary and schema.library and not schema.with_standard:
            return None
        return attribute_filter

    def _is_partnered_library(self):
        """Return True if either schema is a library merged with a standard partner."""
        return any(schema.library and schema.with_standard for schema in (self.schema1, self.schema2))

    def _mark_origins(self, change_dict):
        """Add ``origin`` to every change: ``library`` for the library's own entries, ``partner`` for entries
        that came in from the standard partner (no inLibrary attribute). Metadata and extras changes are the
        library's. An entry is looked up in schema2 first, then schema1 (a removed entry exists only there)."""
        for section_key, changes in change_dict.items():
            for change in changes:
                if self.ORIGIN_KEY in change:  # extras rows are marked from their in_library column
                    continue
                origin = self.LIBRARY_ORIGIN
                lookup_section = change.get("section", section_key)
                lookup_name = change["tag"]
                if "unit" in change:  # a unit added to or removed from a unit class: the unit decides
                    lookup_section, lookup_name = HedSectionKey.Units, change["unit"]
                if isinstance(lookup_section, HedSectionKey):
                    entry = None
                    for schema in (self.schema2, self.schema1):
                        entry = schema.get_tag_entry(lookup_name, key_class=lookup_section)
                        if entry is not None:
                            break
                    if entry is not None and not entry.has_attribute(HedKey.InLibrary):
                        origin = self.PARTNER_ORIGIN
                change[self.ORIGIN_KEY] = origin

    def pretty_print_change_dict(self, change_dict, title="Schema changes", use_markdown=True):
        """Format a change dictionary into a human-readable string.

        Converts the structured change dictionary from gather_schema_changes into a formatted
        text report suitable for display in terminals, documentation, or markdown files.
        Changes are sorted by severity level within each section and organized by section type.

        Parameters:
            change_dict (dict): Dictionary of changes as returned by gather_schema_changes.
                              Format: {section_key -> [{"change_type": str, "change": str, "tag": str}]}
            title (str): Title for the change report. Default is "Schema changes". In markdown mode
                         it becomes a level-two heading (``## title``); an empty title emits no heading.
            use_markdown (bool): If True, use the PRERELEASE_CHANGES.md layout: ``## title``, a blank
                                line, then per section a bold ``**Name:**`` header, a blank line,
                                ``- `` bullets, and a blank line before the next section. If False,
                                use plain text with a bare title, plain headers, and tab-indented
                                lines. Default is True.

        Returns:
            str: Formatted string representation of the changes, ending in a single newline. Sections
                 are in the order of SECTION_ENTRY_NAMES whatever the order of change_dict (keys not in
                 SECTION_ENTRY_NAMES follow, in dict order); changes within each section keep the order
                 given, which is by severity (Major -> Minor -> Patch -> Unknown) for gather_schema_changes
                 output. Empty if change_dict is empty.

        Example:
            >>> changes = comparer.gather_schema_changes()
            >>> output = comparer.pretty_print_change_dict(
            ...     changes,
            ...     title="HED 8.3.0 -> 8.4.0 Changes",
            ...     use_markdown=True
            ... )
            >>> print(output)
            >>> # Can be written to file for changelog documentation
        """
        if not change_dict:
            return ""
        final_strings = []
        if title:
            final_strings.append(f"## {title}" if use_markdown else title)
            final_strings.append("")
        # A partnered library's changes are printed in two blocks: the library's own entries first, then the
        # entries that changed because the standard partner changed (a different partner version, usually).
        library_changes, partner_changes = self._split_by_origin(change_dict)
        if partner_changes and not library_changes:
            final_strings.append("No changes in the library's own entries.")
            final_strings.append("")
        final_strings += self._render_sections(library_changes, use_markdown)
        if partner_changes:
            heading = f"From the partner standard schema ({self._partner_versions()})"
            final_strings.append(f"### {heading}" if use_markdown else heading)
            final_strings.append("")
            final_strings += self._render_sections(partner_changes, use_markdown)
        return "\n".join(final_strings)

    def _split_by_origin(self, change_dict):
        """Return (library_changes, partner_changes); changes without an origin count as the library's."""
        library_changes, partner_changes = {}, {}
        for section_key, changes in change_dict.items():
            for change in changes:
                target = partner_changes if change.get(self.ORIGIN_KEY) == self.PARTNER_ORIGIN else library_changes
                target.setdefault(section_key, []).append(change)
        return library_changes, partner_changes

    def _partner_versions(self):
        """Return the partner versions as ``8.4.0 -> 8.5.0``, or one version if both schemas share it."""
        versions = [str(schema.with_standard or "none") for schema in (self.schema1, self.schema2)]
        return versions[0] if versions[0] == versions[1] else f"{versions[0]} -> {versions[1]}"

    def _render_sections(self, change_dict, use_markdown):
        """Render the sections of a change dictionary as lines, in SECTION_ENTRY_NAMES order."""
        lines = []
        line_prefix = "- " if use_markdown else "\t"
        known_keys = [key for key in self.SECTION_ENTRY_NAMES if key in change_dict]
        extra_keys = [key for key in change_dict if key not in self.SECTION_ENTRY_NAMES]
        for section_key in known_keys + extra_keys:
            section_dict = change_dict[section_key]
            name = self.SECTION_ENTRY_NAMES_PLURAL.get(section_key, section_key)
            line_endings = "**" if use_markdown else ""
            lines.append(f"{line_endings}{name}:{line_endings}")
            if use_markdown:
                lines.append("")
            for item in section_dict:
                change, tag, change_type = item["change"], item["tag"], item["change_type"]
                lines.append(f"{line_prefix}{tag} ({change_type}): {change}")
            lines.append("")
        return lines

    def compare_differences(self, attribute_filter=None, title="", use_markdown=True):
        """Compare two schemas and return a formatted report of all differences.

        Convenience method that combines gather_schema_changes() and pretty_print_change_dict()
        to produce a complete, human-readable comparison report in one call. If no title is
        provided, generates a descriptive title from the schema names. In markdown mode the result
        is the layout of hed-schemas' ``prerelease/PRERELEASE_CHANGES.md`` and can be written to
        that file as is.

        Parameters:
            attribute_filter (HedKey or None): If provided, only entries with this attribute are
                                              compared. Set to None to compare all entries.
                                              Default is None.
            title (str): Custom title for the report. If empty string (default), generates a
                        title like "Differences between SchemaName1 and SchemaName2".
            use_markdown (bool): Passed to pretty_print_change_dict. Default is True.

        Returns:
            str: Formatted string describing all differences between the schemas. Empty if the
                 schemas do not differ.

        Example:
            >>> report = comparer.compare_differences()
            >>> print(report)
            >>> # Or save to file
            >>> with open("PRERELEASE_CHANGES.md", "w") as f:
            ...     f.write(report)
        """
        changelog = self.gather_schema_changes(attribute_filter=attribute_filter)
        if not title:
            title = f"Differences between {self.schema1.name} and {self.schema2.name}"
        return self.pretty_print_change_dict(changelog, title=title, use_markdown=use_markdown)

    # Private helper methods

    def _pretty_print_header(self, summary_dict):
        """Format a summary dictionary of tag names by section into a string.

        Converts a dictionary of section names to tag/entry names into a human-readable
        multi-line summary. Each section appears as a header with comma-separated names.

        Parameters:
            summary_dict (dict): Dictionary mapping section keys to lists of tag/entry names.
                              Format: {section_key -> [name1, name2, ...]}

        Returns:
            str: Formatted string with section headers (from SECTION_ENTRY_NAMES_PLURAL)
                 and comma-separated, sorted tag names. Sections without entries are skipped.
                 Includes newlines between sections.

        Example:
            >>> summary = {HedSectionKey.Tags: ["Event", "Action"],
            ...           HedSectionKey.Units: ["s", "Hz"]}
            >>> print(comparer._pretty_print_header(summary))
            Tags: Action, Event
            Units: Hz, s
        """
        output_string = ""
        first_entry = True
        for section_key, tag_names in summary_dict.items():
            if not tag_names:
                continue
            type_name = self.SECTION_ENTRY_NAMES_PLURAL[section_key]
            if not first_entry:
                output_string += "\n"
            output_string += f"{type_name}: "
            output_string += ", ".join(sorted(tag_names))
            output_string += "\n"
            first_entry = False
        return output_string

    @staticmethod
    def _get_tag_name_summary(tag_dicts):
        """Combine multiple tag dictionaries into a unified summary organized by section.

        Merges entries from one or more dictionaries (typically matches and unequal_entries)
        into a single summary dictionary where each section maps to a list of tag/entry names.
        Useful for generating summaries across multiple comparison categories.

        Parameters:
            tag_dicts (tuple or list): Collection of dictionaries mapping section keys to
                                      dictionaries of tag/entry entries.
                                      Format: [{section_key -> {name -> entry, ...}}, ...]

        Returns:
            dict: Dictionary mapping section keys to lists of all tag/entry names from all
                 input dictionaries. Format: {section_key -> [name1, name2, ...]}
                 Entries are deduplicated (sets converted to lists).

        Example:
            >>> dict1 = {HedSectionKey.Tags: {"Event": entry1, "Action": entry2}}
            >>> dict2 = {HedSectionKey.Tags: {"Event": entry3, "State": entry4}}
            >>> summary = SchemaComparer._get_tag_name_summary((dict1, dict2))
            >>> print(summary[HedSectionKey.Tags])  # ["Event", "Action", "State"]
        """
        out_dict = {section_key: [] for section_key in HedSectionKey}
        for tag_dict in tag_dicts:
            for section_key, section in tag_dict.items():
                out_dict[section_key].extend(section.keys())
        return out_dict

    def _add_removed_items(self, change_dict, not_in_2):
        """Add entries for items removed from schema2 to the change dictionary.

        Processes entries that exist in schema1 but have been removed from schema2.
        Categorizes removals as Major severity for Tags (breaking changes) and Unknown
        severity for other section types, except a unit that schema2 still derives (for
        example uV once V takes SI modifiers), which is a Patch.

        Parameters:
            change_dict (defaultdict): Change dictionary to append change entries to.
            not_in_2 (dict): Dictionary of entries present in schema1 but not in schema2.
                           Format: {section_key -> {name -> entry, ...}}
        """
        for section_key, section in not_in_2.items():
            for tag, entry in section.items():
                type_name = self.SECTION_ENTRY_NAMES_PLURAL[section_key]
                change_type = "Major" if section_key == HedSectionKey.Tags else "Unknown"
                change = f"Tag {tag} deleted from {type_name}"
                if section_key == HedSectionKey.Units:
                    derivation = self._still_derivable(tag, self._unit_class_in_schema2(entry))
                    if derivation:
                        change_type = "Patch"
                        change = f"Unit {tag} deleted from {type_name}; {derivation}"
                change_dict[section_key].append({"change_type": change_type, "change": change, "tag": tag})

    def _unit_class_in_schema2(self, unit_entry):
        """Return schema2's unit class entry with the same name as *unit_entry*'s class, or None."""
        unit_class_entry = getattr(unit_entry, "unit_class_entry", None)
        if unit_class_entry is None:
            return None
        return self.schema2.unit_classes.get(unit_class_entry.name)

    @staticmethod
    def _still_derivable(unit_name, unit_class_entry):
        """Say how *unit_name* is still accepted by *unit_class_entry* (HED 8.5.0 drops listed SI variants).

        Parameters:
            unit_name (str): The unit that was removed from the listing.
            unit_class_entry (UnitClassEntry or None): The unit class in the newer schema.

        Returns:
            str or None: ``"still derivable as u + V"`` when the name resolves through an SI modifier on a
                listed unit, ``"still a form of volt"`` when it resolves without a modifier (a plural),
                None when the newer schema does not accept the name at all.
        """
        if unit_class_entry is None:
            return None
        derived = unit_class_entry.get_derivative_unit_entry(unit_name)
        if derived is None or derived.name == unit_name:
            return None
        if unit_name.endswith(derived.name):
            return f"still derivable as {unit_name[: -len(derived.name)]} + {derived.name}"
        return f"still a form of {derived.name}"

    @staticmethod
    def _add_added_items(change_dict, not_in_1):
        """Add entries for items added to schema2 to the change dictionary.

        Processes entries that exist in schema2 but are new (not in schema1).
        All additions are categorized as Minor severity (backward-compatible additions).

        Parameters:
            change_dict (defaultdict): Change dictionary to append change entries to.
            not_in_1 (dict): Dictionary of entries present in schema2 but not in schema1.
                           Format: {section_key -> {name -> entry, ...}}
        """
        for section_key, section in not_in_1.items():
            for tag, _ in section.items():
                change_dict[section_key].append({"change_type": "Minor", "change": f"Item {tag} added", "tag": tag})

    def _add_unequal_entries(self, change_dict, unequal_entries):
        """Add entries for items with differing attributes to the change dictionary.

        Handles entries that exist in both schemas but have different attributes, descriptions,
        or other properties. Dispatches to specialized handlers based on section type:
        - Misc section: metadata changes (prologue, epilogue, headers)
        - Unit classes: unit addition/removal
        - Tags: unit/value classes, hierarchy position, suggested/related tags
        - Other sections: generic attribute comparisons

        Parameters:
            change_dict (defaultdict): Change dictionary to append to.
            unequal_entries (dict): Dictionary mapping section keys to tuples of (entry1, entry2)
                                   for entries with the same name but different attributes.
                                   Format: {section_key -> {name -> (entry1, entry2), ...}}
        """
        for section_key, changes in unequal_entries.items():
            if section_key == self.MISC_SECTION:
                self._add_misc_section_changes(change_dict, section_key, changes)
            else:
                for tag, (entry1, entry2) in changes.items():
                    if section_key == HedSectionKey.UnitClasses:
                        self._add_unit_classes_changes(change_dict, section_key, entry1, entry2)
                    elif section_key == HedSectionKey.Tags:
                        self._add_tag_changes(change_dict, section_key, entry1, entry2)
                    self._check_other_attributes(change_dict, section_key, entry1, entry2)
                    if entry1.description != entry2.description:
                        change_dict[section_key].append(
                            {"change_type": "Patch", "change": f"Description of {tag} modified", "tag": tag}
                        )

    @staticmethod
    def _add_misc_section_changes(change_dict, section_key, changes):
        """Add changes for miscellaneous metadata sections to the change dictionary.

        Processes changes to schema-level metadata such as prologue, epilogue, and header
        attributes. All metadata changes are categorized as Patch severity (non-breaking).

        Parameters:
            change_dict (defaultdict): Change dictionary to append to.
            section_key (str): The section identifier (typically MISC_SECTION).
            changes (dict): Dictionary mapping metadata field names to (old_value, new_value)
                          tuples. Format: {field_name -> (old_val, new_val), ...}
        """
        for misc_section, (value1, value2) in changes.items():
            change_type = "Patch"
            if "prologue" in misc_section or "epilogue" in misc_section:
                change_desc = f"{misc_section} changed: {SchemaComparer._text_change_summary(value1, value2)}"
            else:
                change_desc = f"{misc_section} changed from {value1} to {value2}"
            change_dict[section_key].append({"change_type": change_type, "change": change_desc, "tag": misc_section})

    @staticmethod
    def _text_change_summary(old_text, new_text, max_lines=6, max_chars=120):
        """Describe how a block of text changed, line by line: ``-`` for a removed line, ``+`` for an added
        one, at most ``max_lines`` of each shown and long lines cut, so a prologue or epilogue change shows
        what changed without reproducing the whole text."""
        old_lines = (old_text or "").splitlines()
        new_lines = (new_text or "").splitlines()
        removed = [line for line in difflib.ndiff(old_lines, new_lines) if line.startswith("- ")]
        added = [line for line in difflib.ndiff(old_lines, new_lines) if line.startswith("+ ")]

        def cut(line):
            text = line[2:]  # the line as it is, indentation and all, so a whitespace change is visible
            return text if len(text) <= max_chars else text[: max_chars - 3] + "..."

        parts = []
        for label, lines in (("-", removed), ("+", added)):
            shown = [f"{label} {cut(line)}" for line in lines[:max_lines]]
            if len(lines) > max_lines:
                shown.append(f"{label} ... {len(lines) - max_lines} more")
            parts += shown
        if not parts:
            return "whitespace only"
        return f"{len(removed)} removed, {len(added)} added; " + " | ".join(parts)

    @classmethod
    def _add_unit_classes_changes(cls, change_dict, section_key, entry1, entry2):
        """Add changes in unit class definitions to the change dictionary.

        Compares the units contained in two unit class entries and records additions/removals.
        Unit removals are Major severity (breaking) unless the newer class still derives the unit
        from a listed one (uV as u + V), which is a Patch; unit additions are Patch severity.

        Parameters:
            change_dict (defaultdict): Change dictionary to append to.
            section_key (HedSectionKey): The section identifier (should be HedSectionKey.UnitClasses).
            entry1 (HedSchemaEntry): Unit class entry from schema1.
            entry2 (HedSchemaEntry): Unit class entry from schema2 with the same name.
        """
        for unit in entry1.units:
            if unit not in entry2.units:
                derivation = cls._still_derivable(unit, entry2)
                change_type = "Patch" if derivation else "Major"
                change = f"Unit {unit} removed from {entry1.name}"
                if derivation:
                    change += f"; {derivation}"
                # "unit" names the entry whose origin decides the block (a library may add a unit to a
                # standard unit class; the class is the partner's, the unit is the library's).
                change_dict[section_key].append(
                    {"change_type": change_type, "change": change, "tag": entry1.name, "unit": unit}
                )
        for unit in entry2.units:
            if unit not in entry1.units:
                change_dict[section_key].append(
                    {
                        "change_type": "Patch",
                        "change": f"Unit {unit} added to {entry2.name}",
                        "tag": entry1.name,
                        "unit": unit,
                    }
                )

    def _add_tag_changes(self, change_dict, section_key, entry1, entry2):
        """Add changes in tag definitions to the change dictionary.

        Comprehensive comparison of tag-specific attributes:
        - Unit classes: removals are Major, additions are Patch
        - Value classes: removals are Unknown, additions are Minor
        - Hierarchy position (long_tag_name): Minor severity
        - Multi-value attributes (suggestedTag, relatedTag): Patch severity

        Parameters:
            change_dict (defaultdict): Change dictionary to append to.
            section_key (HedSectionKey): The section identifier (should be HedSectionKey.Tags).
            entry1 (HedTagEntry): Tag entry from schema1.
            entry2 (HedTagEntry): Tag entry from schema2 with the same short name.
        """
        for unit_class in entry1.unit_classes:
            if unit_class not in entry2.unit_classes:
                change_dict[section_key].append(
                    {
                        "change_type": "Major",
                        "change": f"Unit class {unit_class} removed from {entry1.short_tag_name}",
                        "tag": entry1.short_tag_name,
                    }
                )
        for unit_class in entry2.unit_classes:
            if unit_class not in entry1.unit_classes:
                change_dict[section_key].append(
                    {
                        "change_type": "Patch",
                        "change": f"Unit class {unit_class} added to {entry2.short_tag_name}",
                        "tag": entry1.short_tag_name,
                    }
                )
        for value_class in entry1.value_classes:
            if value_class not in entry2.value_classes:
                change_dict[section_key].append(
                    {
                        "change_type": "Unknown",
                        "change": f"Value class {value_class} removed from {entry1.short_tag_name}",
                        "tag": entry1.short_tag_name,
                    }
                )
        for value_class in entry2.value_classes:
            if value_class not in entry1.value_classes:
                change_dict[section_key].append(
                    {
                        "change_type": "Minor",
                        "change": f"Value class {value_class} added to {entry2.short_tag_name}",
                        "tag": entry1.short_tag_name,
                    }
                )
        if entry1.long_tag_name != entry2.long_tag_name:
            change_dict[section_key].append(
                {
                    "change_type": "Minor",
                    "change": f"Tag {entry1.short_tag_name} moved in schema from {entry1.long_tag_name} to {entry2.long_tag_name}",
                    "tag": entry1.short_tag_name,
                }
            )
        self._add_suggested_tag_changes(change_dict, entry1, entry2, HedKey.SuggestedTag, "Suggested tag")
        self._add_suggested_tag_changes(change_dict, entry1, entry2, HedKey.RelatedTag, "Related tag")

    @staticmethod
    def _add_suggested_tag_changes(change_dict, entry1, entry2, attribute, label):
        """Add changes for suggested or related tag attributes to the change dictionary.

        Compares multi-value tag attributes (like suggestedTag or relatedTag) between two
        entries. Values are sorted before comparison to normalize differences. Changes are
        categorized as Patch severity. If the attribute is empty, it is represented as "empty".

        Parameters:
            change_dict (defaultdict): Change dictionary to append to.
            entry1 (HedTagEntry): Tag entry from schema1.
            entry2 (HedTagEntry): Tag entry from schema2 with the same short name.
            attribute (HedKey): The attribute to compare (e.g., HedKey.SuggestedTag,
                              HedKey.RelatedTag).
            label (str): Human-readable label for the attribute (e.g., "Suggested tag",
                        "Related tag").
        """
        related_tag1 = ", ".join(sorted(entry1.inherited_attributes.get(attribute, "").split(",")))
        related_tag2 = ", ".join(sorted(entry2.inherited_attributes.get(attribute, "").split(",")))
        if related_tag1 != related_tag2:
            if not related_tag1:
                related_tag1 = "empty"
            if not related_tag2:
                related_tag2 = "empty"
            change_dict[HedSectionKey.Tags].append(
                {
                    "change_type": "Patch",
                    "change": f"{label} changed on {entry1.short_tag_name} from {related_tag1} to {related_tag2}",
                    "tag": entry1.short_tag_name,
                }
            )

    def _check_other_attributes(self, change_dict, section_key, entry1, entry2):
        """Compare general attributes not handled by specialized methods.

        Checks all attributes except those already handled by specialized comparison methods
        (suggestedTag, relatedTag, unitClass, valueClass). Distinguishes between directly
        set attributes and inherited attributes for tags:
        - Direct attributes: Patch severity
        - Inherited-only attributes (not direct): Minor severity
        - HedID changes: routed to HED_ID_SECTION

        Parameters:
            change_dict (defaultdict): Change dictionary to append to.
            section_key (HedSectionKey): The section identifier.
            entry1 (HedSchemaEntry): Entry from schema1.
            entry2 (HedSchemaEntry): Entry from schema2 with the same name.
        """
        already_checked_attributes = [HedKey.RelatedTag, HedKey.SuggestedTag, HedKey.ValueClass, HedKey.UnitClass]
        unique_keys = set(entry1.attributes.keys()).union(entry2.attributes.keys())
        if section_key == HedSectionKey.Tags:
            unique_inherited_keys = set(entry1.inherited_attributes.keys()).union(entry2.inherited_attributes.keys())
        else:
            unique_inherited_keys = unique_keys
        all_unique_keys = unique_keys.union(unique_inherited_keys).difference(already_checked_attributes)

        # Sorted: a set of strings iterates in an order that changes with the hash seed, and the
        # changelog this feeds is a generated, committed file.
        for key in sorted(all_unique_keys):
            is_inherited = key in unique_inherited_keys
            is_direct = key in unique_keys

            if section_key == HedSectionKey.Tags:
                value1 = entry1.inherited_attributes.get(key)
                value2 = entry2.inherited_attributes.get(key)
            else:
                value1 = entry1.attributes.get(key)
                value2 = entry2.attributes.get(key)

            if value1 != value2:
                change_type = "Patch"
                start_text = f"Attribute {key} "
                if is_inherited and not is_direct:
                    change_type = "Minor"
                    start_text = f"Inherited attribute {key} "

                if value1 is True and value2 is None:
                    end_text = "removed"
                elif value1 is None and value2 is True:
                    end_text = "added"
                else:
                    end_text = f"modified from {value1} to {value2}"

                use_section_key = section_key
                if key.casefold() == HedKey.HedID.casefold():
                    use_section_key = self.HED_ID_SECTION
                change_dict[use_section_key].append(
                    {
                        "change_type": change_type,
                        "change": f"{start_text}{end_text}",
                        "tag": entry1.name if section_key != HedSectionKey.Tags else entry1.short_tag_name,
                        "section": section_key,
                    }
                )

    def _add_extras_changes(self, change_dict):
        """Compare extras dataframes between schemas and record differences.

        Extras are schema-level structured data stored as pandas DataFrames (Sources, Prefixes,
        AnnotationPropertyExternal). Compares row-by-row using key columns defined in
        UNIQUE_EXTRAS_KEYS to identify additions, removals, and modifications. Column names
        are normalized to lowercase for comparison.

        Parameters:
            change_dict (defaultdict): Change dictionary to append to.
        """
        extras1 = getattr(self.schema1, "extras", {}) or {}
        extras2 = getattr(self.schema2, "extras", {}) or {}

        all_keys = set(extras1.keys()).union(extras2.keys())
        for key in sorted(all_keys):
            df1 = extras1.get(key)
            df2 = extras2.get(key)
            # An absent section and one present with no rows are the same thing: writers always
            # emit the section and readers create an empty one when a file lacks it.
            if (df1 is None or df1.empty) and (df2 is None or df2.empty):
                continue
            if df1 is None and df2 is not None:
                self._add_one_sided_extras(change_dict, key, df2, self.schema2, "first")
                continue
            if df2 is None and df1 is not None:
                self._add_one_sided_extras(change_dict, key, df1, self.schema1, "second")
                continue
            if df1 is None and df2 is None:
                continue

            df1 = df1.copy()
            df2 = df2.copy()
            df1.columns = [c.lower() for c in df1.columns]
            df2.columns = [c.lower() for c in df2.columns]

            key_cols = UNIQUE_EXTRAS_KEYS.get(key)
            if not key_cols:
                key_cols = sorted(c for c in set(df1.columns) & set(df2.columns) if c != _in_library)

            compare_cols = sorted(c for c in set(df1.columns) & set(df2.columns) if c != _in_library)
            if not compare_cols:
                continue
            row_origins = self._extras_row_origins(df1, df2, key_cols)

            df1 = df1[compare_cols]
            df2 = df2[compare_cols]

            diff_results = self._compare_dataframes(df1, df2, key_cols)
            first_new = len(change_dict.get(key, ()))
            for diff in diff_results:
                row_key = diff["row"]
                cols = diff["cols"]
                msg = diff["message"]
                if msg == "Row missing in first schema":
                    change_dict[key].append(
                        {
                            "change_type": "Minor",
                            "change": f"Row {row_key} missing in first schema",
                            "tag": str(row_key),
                        }
                    )
                elif msg == "Row missing in second schema":
                    change_dict[key].append(
                        {
                            "change_type": "Minor",
                            "change": f"Row {row_key} missing in second schema",
                            "tag": str(row_key),
                        }
                    )
                elif msg == "Duplicate keys found":
                    change_dict[key].append(
                        {
                            "change_type": "Unknown",
                            "change": f"Duplicate key {row_key} found in one or both schemas",
                            "tag": str(row_key),
                        }
                    )
                elif msg == "Column values differ":
                    col_str = ", ".join(cols) if cols else ""
                    change_dict[key].append(
                        {
                            "change_type": "Patch",
                            "change": f"Row {row_key} columns differ: {col_str}",
                            "tag": str(row_key),
                        }
                    )
            for change in change_dict.get(key, ())[first_new:]:
                if change["tag"] in row_origins:
                    change[self.ORIGIN_KEY] = row_origins[change["tag"]]

    def _add_one_sided_extras(self, change_dict, key, df, schema, missing_in):
        """Record an extras section that only one schema has. When the frame carries ``in_library`` the rows
        are recorded one by one with their origin, so a section that arrived with the partner lands in the
        partner block; otherwise one section-level change is recorded (the library's, by default)."""
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]
        key_cols = UNIQUE_EXTRAS_KEYS.get(key) or sorted(c for c in df.columns if c != _in_library)
        if _in_library not in df.columns or not schema.library or not key_cols:
            change_dict[key].append(
                {"change_type": "Minor", "change": f"Entire {key} section missing in {missing_in} schema", "tag": key}
            )
            return
        for row_key, origin in self._row_origins(df, schema, key_cols).items():
            change_dict[key].append(
                {
                    "change_type": "Minor",
                    "change": f"Row {row_key} missing in {missing_in} schema",
                    "tag": row_key,
                    self.ORIGIN_KEY: origin,
                }
            )

    def _extras_row_origins(self, df1, df2, key_cols):
        """Map each extras row key (as the comparer prints it) to its origin, from the ``in_library`` column a
        merged library load carries: the library's name means the library's own row, anything else a row that
        came in from the partner. The newer schema decides when a row is in both, as for entries; the older
        one answers only for rows it alone has. Empty when neither frame has the column."""
        origins = {}
        for schema, df in ((self.schema2, df2), (self.schema1, df1)):
            for row_key, origin in self._row_origins(df, schema, key_cols).items():
                origins.setdefault(row_key, origin)
        return origins

    def _row_origins(self, df, schema, key_cols):
        """Return {printed row key -> origin} for one frame, or {} if it has no ``in_library`` column."""
        if _in_library not in df.columns or not schema.library:
            return {}
        origins = {}
        for _, row in df.iterrows():
            row_key = row[key_cols[0]] if len(key_cols) == 1 else tuple(row[c] for c in key_cols)
            own = str(row[_in_library]) == str(schema.library)
            origins[str(row_key)] = self.LIBRARY_ORIGIN if own else self.PARTNER_ORIGIN
        return origins

    @staticmethod
    def _compare_dataframes(df1, df2, key_cols):
        """Compare two dataframes row-by-row using key columns.

        Identifies rows that exist only in one dataframe, keys that one dataframe gives more than one row,
        and rows with differing column values. Uses the specified columns as the row identifier for
        comparison, without regard to case.

        Parameters:
            df1 (pd.DataFrame): First dataframe to compare. Should have the key columns.
            df2 (pd.DataFrame): Second dataframe to compare. Should have the key columns.
            key_cols (list): List of column names to use as unique row identifiers.
                           All key columns must exist in both dataframes.

        Returns:
            list: List of difference dictionaries, each containing:
                  - 'row' (tuple or value): The key value(s) identifying the row
                  - 'cols' (list or None): List of column names with differing values, or
                                          None if row is missing or has duplicate keys
                  - 'message' (str): Description of difference type:
                    * "Row missing in first schema"
                    * "Row missing in second schema"
                    * "Duplicate keys found"
                    * "Column values differ"

        Notes:
            - The differences are listed in key order (as text), so two runs on the same frames give the
              same list. A set of keys iterates in an order that changes with the hash seed, which put
              spurious reorderings into the generated changelog.
        """
        results = []

        # Rows are matched by their key compared without regard to case (df_util.extras_key), so a key written in
        # other case is the same row, reported as changed. The key is shown as the second schema writes it.
        def by_key(df):
            rows = {}
            for record in df.to_dict("records"):
                rows.setdefault(df_util.extras_key(record[column] for column in key_cols), []).append(record)
            return rows

        def written(record):
            values = tuple(record[column] for column in key_cols)
            return values[0] if len(values) == 1 else values

        def same(value1, value2):
            return (pd.isna(value1) and pd.isna(value2)) if pd.isna(value1) or pd.isna(value2) else value1 == value2

        rows1, rows2 = by_key(df1), by_key(df2)
        for key in sorted(set(rows1) | set(rows2)):
            if key not in rows1:
                results.append({"row": written(rows2[key][0]), "cols": None, "message": "Row missing in first schema"})
            elif key not in rows2:
                results.append({"row": written(rows1[key][0]), "cols": None, "message": "Row missing in second schema"})
            elif len(rows1[key]) > 1 or len(rows2[key]) > 1:
                results.append({"row": written(rows2[key][0]), "cols": None, "message": "Duplicate keys found"})
            else:
                row1, row2 = rows1[key][0], rows2[key][0]
                unequal_cols = [col for col in df1.columns if not same(row1[col], row2.get(col))]
                if unequal_cols:
                    results.append({"row": written(row2), "cols": unequal_cols, "message": "Column values differ"})

        return results

    @staticmethod
    def _sort_changes_by_severity(changes_dict):
        """Sort the changelist by severity level.

        In-place sorting of change lists by severity order: Major (breaking changes) first,
        followed by Minor, Patch, then Unknown. Used to present the most significant changes
        to users first in formatted output.

        Parameters:
            changes_dict (dict): Dictionary mapping section keys to lists of change dicts.
                               Each change dict must contain a 'change_type' key.
                               Format: {section_key -> [{"change_type": str, ...}, ...]}
        """
        for section in changes_dict.values():
            order = {"Major": 1, "Minor": 2, "Patch": 3, "Unknown": 4}
            section.sort(key=lambda x: order.get(x["change_type"], order["Unknown"]))
