"""Schema compliance checking for HED schemas.

This module is designed for HED 8.3+ schemas, which carry full domain and
range metadata on their attributes. It can be run on any loaded schema, but
schemas earlier than 8.3 will produce extensive known compliance errors
because they lack the attribute metadata that 8.3 introduced.

The checker validates domain constraints, range constraints, and semantic
rules for all entries in a schema. The schema's own Attributes and
Properties sections define which attributes are valid for each section
(domain) and what type of value each attribute takes (range). This checker
is data-driven by that metadata rather than hard-coding parallel validator
dictionaries.
"""

import re
from collections import defaultdict
from functools import partial

import pandas as pd
from semantic_version import Version

from hed.errors.error_reporter import ErrorHandler, sort_issues
from hed.errors.error_types import (
    ErrorContext,
    ErrorSeverity,
    SchemaAttributeErrors,
    SchemaErrors,
    SchemaWarnings,
)
from hed.errors.exceptions import HedFileError
from hed.schema import hed_cache
from hed.schema.hed_schema import HedKey, HedSchema, HedSectionKey
from hed.schema.hed_schema_constants import ANY_UNITS_CLASS, UNMERGED_ATTRIBUTE, valid_header_attributes
from hed.schema.schema_io import df_constants, df_util
from hed.schema.schema_validation import attribute_validators
from hed.schema.schema_validation.compliance_summary import ComplianceSummary
from hed.schema.schema_validation.hed_id_validator import HedIDValidator
from hed.schema.schema_validation.validation_util import (
    get_allowed_characters_by_name,
    get_problem_indexes,
    schema_version_for_library,
    validate_schema_description,
    validate_schema_tag,
    validate_schema_term,
)

# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def check_compliance(hed_schema, check_for_warnings=True, name=None, error_handler=None):
    """Check a HED schema for compliance.

    Parameters:
        hed_schema (HedSchema): HedSchema object to check for hed3 compliance.
        check_for_warnings (bool): If True, check for formatting issues like
            invalid characters, capitalization, etc.
        name (str): If present, will use as filename for context.
        error_handler (ErrorHandler or None): Used to report errors.
            Uses a default one if none passed in.

    Returns:
        list: A list of all warnings and errors found. Each issue is a dict.
            The returned list has an additional ``compliance_summary``
            attribute (ComplianceSummary) providing a structured report.

    Raises:
        ValueError: If *hed_schema* is not a ``HedSchema`` instance.
    """
    if not isinstance(hed_schema, HedSchema):
        raise ValueError("To check compliance of a HedGroupSchema, call self.check_compliance on the schema itself.")

    error_handler = error_handler or ErrorHandler(check_for_warnings)
    validator = SchemaValidator(hed_schema, error_handler)
    issues = []

    name = name or hed_schema.filename
    error_handler.push_error_context(ErrorContext.FILE_NAME, name)

    issues += validator.check_partner_version()
    issues += validator.check_if_prerelease_version()
    issues += validator.check_prologue_epilogue()
    issues += validator.check_invalid_characters()
    issues += validator.check_attributes()
    issues += validator.check_duplicate_names()
    issues += validator.check_library_partner_rules()
    issues += validator.check_reserved_tags_file()
    issues += validator.check_redundant_units()
    issues += validator.check_any_units_class()
    issues += validator.check_placeholders()
    issues += validator.check_units_unique_across_classes()
    issues += validator.check_duplicate_hed_ids()
    issues += validator.check_extras_columns()
    issues += validator.check_annotation_attribute_values()
    issues += validator.check_header_attributes()
    issues += validator.check_required_sections()
    issues += validator.check_load_issues()

    error_handler.pop_error_context()
    issues = sort_issues(issues)
    return _IssuesListWithSummary(issues, validator.summary)


class _IssuesListWithSummary(list):
    """A list subclass that carries a ``compliance_summary`` attribute."""

    def __init__(self, issues, summary):
        super().__init__(issues)
        self.compliance_summary = summary


# ---------------------------------------------------------------------------
# Constants — domain / range mappings
# ---------------------------------------------------------------------------

#: Map from domain property name to the HedSectionKey it gates.
DOMAIN_TO_SECTION = {
    HedKey.TagDomain: HedSectionKey.Tags,
    HedKey.UnitClassDomain: HedSectionKey.UnitClasses,
    HedKey.UnitDomain: HedSectionKey.Units,
    HedKey.UnitModifierDomain: HedSectionKey.UnitModifiers,
    HedKey.ValueClassDomain: HedSectionKey.ValueClasses,
}

#: Reverse map — section to domain property name.
SECTION_TO_DOMAIN = {v: k for k, v in DOMAIN_TO_SECTION.items()}

#: The five primary content sections.
CONTENT_SECTIONS = frozenset(DOMAIN_TO_SECTION.values())


# ---------------------------------------------------------------------------
# Validator class
# ---------------------------------------------------------------------------


class SchemaValidator:
    """Validates a loaded HedSchema for compliance.

    The five content sections (Tags, UnitClasses, Units, UnitModifiers,
    ValueClasses) are validated using range and domain metadata that the
    schema itself provides in its Attributes and Properties sections.

    Typical usage is through :func:`check_compliance`.
    """

    # -- Range validators ---------------------------------------------------
    # Each range property maps to zero or more validator functions with the
    # signature:  validator(hed_schema, tag_entry, attribute_name) -> list[dict]
    _range_validators = {
        HedKey.BoolRange: [attribute_validators.bool_has_no_value_check],  # present or absent: no value
        HedKey.TagRange: [
            partial(attribute_validators.item_exists_check, section_key=HedSectionKey.Tags),
        ],
        HedKey.NumericRange: [
            attribute_validators.is_numeric_value,
        ],
        HedKey.StringRange: [],  # free-form string — no structural validation
        HedKey.UnitClassRange: [
            partial(attribute_validators.item_exists_check, section_key=HedSectionKey.UnitClasses),
        ],
        HedKey.UnitRange: [
            attribute_validators.unit_exists,
        ],
        HedKey.ValueClassRange: [
            partial(attribute_validators.item_exists_check, section_key=HedSectionKey.ValueClasses),
        ],
    }

    # -- Semantic validators ------------------------------------------------
    # Extra checks for specific attributes, beyond what range covers.
    _semantic_validators = {
        HedKey.TakesValue: [attribute_validators.tag_is_placeholder_check],
        HedKey.UnitClass: [
            attribute_validators.tag_is_placeholder_check,
            attribute_validators.single_unit_class_check,
            attribute_validators.unit_class_requires_numeric_check,
        ],
        HedKey.ValueClass: [attribute_validators.tag_is_placeholder_check],
        HedKey.DeprecatedFrom: [attribute_validators.tag_is_deprecated_check],
        HedKey.ConversionFactor: [attribute_validators.conversion_factor],
        HedKey.AllowedCharacter: [attribute_validators.allowed_characters_check],
        HedKey.InLibrary: [attribute_validators.in_library_check],
    }

    # -----------------------------------------------------------------------
    # Construction
    # -----------------------------------------------------------------------

    def __init__(self, hed_schema, error_handler):
        self.hed_schema = hed_schema
        self.error_handler = error_handler
        self._id_validator = HedIDValidator(hed_schema)
        self.summary = ComplianceSummary(
            schema_name=hed_schema.filename or "",
            schema_version=hed_schema.version_number,
        )

    # -----------------------------------------------------------------------
    # Top-level checks
    # -----------------------------------------------------------------------

    def check_partner_version(self):
        """Check that a partnered library's partner is 8.2.0 or later (SCHEMA_LIBRARY_INVALID, issue #1523).

        Notes:
            - Run first, so the cause comes before the issues that an old partner brings with it (attributes and
              characters the partner does not define); those are still reported.
        """
        self.summary.start_check("partner_version", "Check that a partnered library's partner is 8.2.0 or later.")
        issues = []
        with_standard = self.hed_schema.with_standard
        if with_standard:
            try:
                too_old = Version(with_standard) < Version("8.2.0")
            except ValueError:
                too_old = False
            if too_old:
                issues += ErrorHandler.format_error(
                    SchemaErrors.SCHEMA_LIBRARY_PARTNER_TOO_OLD, self.hed_schema.library, with_standard
                )
        self.error_handler.add_context_and_filter(issues)
        self.summary.record_issues(len(issues))
        return issues

    def check_if_prerelease_version(self):
        """Warn if this schema version is newer than all known released versions."""
        self.summary.start_check(
            "prerelease_version",
            "Check if schema version is newer than all known released versions.",
        )
        issues = []
        libraries = self.hed_schema.library.split(",")
        versions = self.hed_schema.version_number.split(",")
        for library, version in zip(libraries, versions, strict=False):
            all_known = hed_cache.get_hed_versions(library_name=library, check_prerelease=False)
            if not all_known or Version(all_known[0]) < Version(version):
                issues += ErrorHandler.format_error(
                    SchemaWarnings.SCHEMA_PRERELEASE_VERSION_USED,
                    version,
                    all_known,
                )

        if self.hed_schema.with_standard:
            all_known = hed_cache.get_hed_versions(check_prerelease=False)
            if not all_known or Version(all_known[0]) < Version(self.hed_schema.with_standard):
                issues += ErrorHandler.format_error(
                    SchemaWarnings.SCHEMA_PRERELEASE_VERSION_USED,
                    self.hed_schema.with_standard,
                    all_known,
                )
        self.error_handler.add_context_and_filter(issues)
        self.summary.record_issues(len(issues))
        return issues

    def check_header_attributes(self):
        """Report header attributes the specification does not define (SCHEMA_HEADER_INVALID)."""
        self.summary.start_check(
            "header_attributes",
            "Check that the schema header has only recognized attributes.",
        )
        issues = []
        for attribute_name, attribute_value in self.hed_schema.header_attributes.items():
            if attribute_name not in valid_header_attributes:
                issues += ErrorHandler.format_error(SchemaErrors.SCHEMA_HEADER_INVALID, attribute_name, attribute_value)
        self.error_handler.add_context_and_filter(issues)
        self.summary.record_issues(len(issues))
        return issues

    def check_required_sections(self):
        """Report required sections absent from the schema file (SCHEMA_SECTION_MISSING)."""
        self.summary.start_check(
            "required_sections",
            "Check that the schema file has every required section.",
        )
        issues = []
        for section in self.hed_schema.missing_sections:
            issues += ErrorHandler.format_error(SchemaErrors.SCHEMA_SECTION_MISSING, section)
        self.error_handler.add_context_and_filter(issues)
        self.summary.record_issues(len(issues))
        return issues

    def check_load_issues(self):
        """Report the single-schema errors the loader loaded past.

        Loading assumes that a schema is compliant and loads it even if it is not: a section out of order,
        text between the header line and the first section, a malformed header attribute other than
        version, library and withStandard, a malformed schemaLocation, an invalid library name, inLibrary in
        an unmerged library, and a misplaced rooted attribute are recorded by the loader and reported here.
        """
        self.summary.start_check(
            "load_issues",
            "Report single-schema errors that loading tolerated.",
        )
        issues = [dict(issue) for issue in self.hed_schema.load_issues]
        self.error_handler.add_context_and_filter(issues)
        self.summary.record_issues(len(issues))
        return issues

    def check_prologue_epilogue(self):
        """Validate characters in the prologue and epilogue."""
        self.summary.start_check(
            "prologue_epilogue",
            "Validate characters in prologue and epilogue text.",
        )
        self.summary.add_sub_check("prologue character validation")
        self.summary.add_sub_check("epilogue character validation")
        issues = []
        # The prologue and epilogue may hold text characters, the comma and newline;
        # "text" has no double quote (SCHEMA_CHARACTER_INVALID).
        char_set = get_allowed_characters_by_name(["text", "comma", "newline"])
        for label, text in [("Prologue", self.hed_schema.prologue), ("Epilogue", self.hed_schema.epilogue)]:
            for _, index in get_problem_indexes(text, char_set):
                issues += ErrorHandler.format_error(
                    SchemaWarnings.SCHEMA_PROLOGUE_CHARACTER_INVALID,
                    char_index=index,
                    source_string=text,
                    section_name=label,
                )
        self.error_handler.add_context_and_filter(issues)
        self.summary.record_issues(len(issues))
        return issues

    def check_invalid_characters(self):
        """Validate characters in entry names and descriptions."""
        self.summary.start_check(
            "invalid_characters",
            "Validate characters in entry names and descriptions.",
        )
        self.summary.add_sub_check("tag name capitalization")
        self.summary.add_sub_check("term/name character validation")
        self.summary.add_sub_check("description character validation")

        issues = []
        for section_key in HedSectionKey:
            checked = 0
            skipped = 0
            self.error_handler.push_error_context(ErrorContext.SCHEMA_SECTION, str(section_key))
            for entry in self.hed_schema[section_key].values():
                if entry.has_attribute(HedKey.DeprecatedFrom):
                    skipped += 1
                    continue
                checked += 1
                self.error_handler.push_error_context(ErrorContext.SCHEMA_TAG, str(entry))
                validator = validate_schema_tag if section_key == HedSectionKey.Tags else validate_schema_term
                new_issues = validator(entry) + validate_schema_description(entry)
                self.error_handler.add_context_and_filter(new_issues)
                issues += new_issues
                self.error_handler.pop_error_context()
            self.summary.record_section(section_key, checked, skipped)
            self.error_handler.pop_error_context()

        self.summary.record_issues(len(issues))
        return issues

    # -----------------------------------------------------------------------
    # Attribute checking — the core domain + range logic
    # -----------------------------------------------------------------------

    def check_attributes(self):
        """Validate every attribute on every entry in every section.

        For each attribute this performs three layers of checking:

        1. **Domain** — the attribute is valid for the entry's section.
           Any attribute not in the section's ``valid_attributes`` was
           already flagged as ``_unknown_attributes`` during loading;
           those are reported here.
        2. **Range** — the attribute value matches the range type declared
           on the attribute's own definition (boolRange, tagRange, etc.).
        3. **Semantic** — extra attribute-specific rules (e.g. takesValue
           requires a placeholder entry, deprecatedFrom version must exist).
        """
        self.summary.start_check(
            "attributes",
            "Validate attribute domains, ranges, and semantic constraints.",
        )
        self.summary.add_sub_check("unknown/invalid attribute detection (domain)")
        self.summary.add_sub_check("deprecated attribute usage")
        self.summary.add_sub_check("range-based value validation")
        self.summary.add_sub_check("semantic attribute validation")
        self.summary.add_sub_check("hedId validation")

        issues = []
        for section_key in HedSectionKey:
            entry_count = 0
            self.error_handler.push_error_context(ErrorContext.SCHEMA_SECTION, str(section_key))
            for entry in self.hed_schema[section_key].values():
                entry_count += 1
                self.error_handler.push_error_context(ErrorContext.SCHEMA_TAG, entry.name)
                issues += self._check_entry_attributes(entry)
                self.error_handler.pop_error_context()
            self.summary.record_section(section_key, entry_count)
            self.error_handler.pop_error_context()

        self.summary.record_issues(len(issues))
        return issues

    def check_duplicate_hed_ids(self):
        """Check for duplicate hedId values across all schema sections."""
        self.summary.start_check(
            "duplicate_hed_ids",
            "Check for duplicate hedId values within or across schema sections.",
        )
        issues = []
        seen_ids: dict[str, tuple[str, str]] = {}  # maps hedId string → (first tag name, section key)
        for section_key in HedSectionKey:
            section = self.hed_schema[section_key]
            self.summary.record_section(section_key, len(section))
            for entry in section.values():
                hed_id = entry.attributes.get(HedKey.HedID)
                if not hed_id:
                    continue
                if hed_id in seen_ids:
                    first_tag_name, first_section_key = seen_ids[hed_id]
                    self.error_handler.push_error_context(ErrorContext.SCHEMA_SECTION, str(section_key))
                    self.error_handler.push_error_context(ErrorContext.SCHEMA_TAG, entry.name)
                    issues += self.error_handler.format_error_with_context(
                        SchemaAttributeErrors.SCHEMA_HED_ID_INVALID,
                        entry.name,
                        new_id=hed_id,
                        duplicate_tag=first_tag_name,
                        duplicate_tag_section=first_section_key,
                    )
                    self.error_handler.pop_error_context()
                    self.error_handler.pop_error_context()
                else:
                    seen_ids[hed_id] = (entry.name, section_key.value)
        self.summary.record_issues(len(issues))
        return issues

    def check_duplicate_names(self):
        """Check for duplicate entry names across library merges."""
        self.summary.start_check(
            "duplicate_names",
            "Check for duplicate entry names within or across library merges.",
        )
        issues = []
        for section_key in HedSectionKey:
            self.summary.record_section(section_key, len(self.hed_schema[section_key]))
            for name, dups in self.hed_schema[section_key].duplicate_names.items():
                libraries = {e.has_attribute(HedKey.InLibrary) for e in dups}
                code = (
                    SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY
                    if len(libraries) == 2
                    else SchemaErrors.SCHEMA_DUPLICATE_NODE
                )
                issues += self.error_handler.format_error_with_context(
                    code,
                    name,
                    duplicate_tag_list=[e.name for e in dups],
                    section=section_key,
                )
        self.summary.record_issues(len(issues))
        return issues

    # Attributes that are tool bookkeeping, not schema content, and so never a Properties difference.
    _PROPERTY_COMPARE_EXCLUDED = (HedKey.InLibrary, HedKey.HedID)

    def check_library_partner_rules(self):
        """Check the rules a library file follows (SCHEMA_LIBRARY_INVALID).

        Some rules depend on the file form, which ``HedSchema.unmerged_libraries`` records through loading:
        j: an unmerged partnered library declares no Properties; k: a merged partnered library's Properties
        section equals its partner's. The others hold for every library: l: no element of the library's own
        carries ``reserved``; m: no tag of its own has a reserved tag's name; n (partnered only): no node of its
        own sits under a reserved tag of the partner.

        Notes:
            - A library's own elements are every element of an unpartnered library, and the elements carrying
              ``inLibrary`` in a partnered one (an unmerged file is stamped on loading, a merged file carries
              the attribute). The partner's reserved tags in a merged file are therefore not affected.
            - A merged file keeps its own Properties section, compared entry by entry with the partner's:
              names, descriptions and attributes other than ``inLibrary`` and ``hedId``, which are
              tool bookkeeping. The partner is loaded through the schema cache; when it cannot be loaded the
              comparison is skipped, since compliance never raises.
            - Every other standard schema item a merged file holds (one without ``inLibrary``) is compared with
              the partner's item of that name. Items the file leaves out are not reported.
            - An unpartnered library is self-contained and may declare properties.
            - Reserved names are read from reserved_tags.json through ReservedChecker (the nine structural
              tags) plus its list of the ten organizational ones.
        """
        self.summary.start_check(
            "library_partner_rules",
            "Check a library's Properties section, its copy of its standard schema partner, its use of the "
            "reserved attribute, and its tags that share a reserved tag's name or sit under a reserved tag.",
        )
        issues = []
        library = self.hed_schema.library
        with_standard = self.hed_schema.with_standard
        # Only a partnered library schema has an unmerged form; the value is
        # case-insensitive, and false is valid in any header. In a standard schema header (no library) true is
        # SCHEMA_HEADER_INVALID; in a library header without withStandard it is SCHEMA_LIBRARY_INVALID.
        unmerged_value = str(self.hed_schema.header_attributes.get(UNMERGED_ATTRIBUTE, ""))
        if unmerged_value.casefold() == "true" and not with_standard:
            if library:
                issues += ErrorHandler.format_error(
                    SchemaErrors.SCHEMA_LIBRARY_UNMERGED_WITHOUT_PARTNER, unmerged_value
                )
            else:
                issues += ErrorHandler.format_error(SchemaErrors.SCHEMA_STANDARD_UNMERGED, unmerged_value)
        if library and with_standard:
            unmerged = self.hed_schema.unmerged_libraries
            if unmerged:
                issues += self._check_unmerged_library_rules(unmerged)
                issues += self._check_unmerged_extras_keys(with_standard)
            else:
                issues += self._compare_properties_with_partner(library, with_standard)
                issues += self._compare_standard_items_with_partner(with_standard)
                issues += self._check_library_reserved_attribute(library)
            # A group that mixes merged and unmerged files has rows of both kinds.
            issues += self._check_merged_extras_keys(with_standard)
        elif library:
            issues += self._check_library_reserved_attribute(library)
        if library:
            issues += self._check_library_reserved_names(library)
        self.summary.record_issues(len(issues))
        return issues

    def _is_own_library_entry(self, entry):
        """Return True if *entry* is declared by the library file itself rather than its standard partner."""
        if not self.hed_schema.with_standard:
            return True
        return HedKey.InLibrary in entry.attributes

    def _check_unmerged_library_rules(self, unmerged):
        """Return the reason-j and reason-l issues for the entries declared by unmerged library files."""
        issues = []
        for section_key in HedSectionKey:
            for entry in self.hed_schema[section_key].all_entries:
                library = entry.attributes.get(HedKey.InLibrary)
                if library not in unmerged:
                    continue
                if section_key == HedSectionKey.Properties:
                    issues += self.error_handler.format_error_with_context(
                        SchemaErrors.SCHEMA_LIBRARY_PROPERTIES_DECLARED,
                        entry.name,
                        library=library,
                        with_standard=self.hed_schema.with_standard,
                    )
                if HedKey.Reserved in entry.attributes:
                    issues += self.error_handler.format_error_with_context(
                        SchemaErrors.SCHEMA_LIBRARY_RESERVED, entry.name, library=library, section=section_key.name
                    )
        return issues

    def _check_library_reserved_attribute(self, library):
        """Return the reason-l issues of a merged partnered or an unpartnered library."""
        issues = []
        for section_key in HedSectionKey:
            for entry in self.hed_schema[section_key].all_entries:
                if self._is_own_library_entry(entry) and HedKey.Reserved in entry.attributes:
                    issues += self.error_handler.format_error_with_context(
                        SchemaErrors.SCHEMA_LIBRARY_RESERVED, entry.name, library=library, section=section_key.name
                    )
        return issues

    def _check_library_reserved_names(self, library):
        """Return the reason-m and reason-n issues: own tags with a reserved name or under a reserved tag."""
        from hed.validator.reserved_checker import ReservedChecker  # noqa: PLC0415 (avoids an import cycle)

        # Tag names match without regard to case, so a library 'task' or 'ONSET' is the reserved tag too.
        reserved_names = ReservedChecker.get_instance().reserved_names_casefold
        issues = []
        for entry in self.hed_schema[HedSectionKey.Tags].all_entries:
            if not self._is_own_library_entry(entry):
                continue
            # A '#' entry's short name is its parent's, so it is judged only by its parent below.
            if not entry.name.endswith("/#") and entry.short_tag_name.casefold() in reserved_names:
                issues += self.error_handler.format_error_with_context(
                    SchemaErrors.SCHEMA_LIBRARY_RESERVED_NAME, entry.short_tag_name, library=library
                )
            parent = entry.parent
            if (
                self.hed_schema.with_standard
                and parent is not None
                and not self._is_own_library_entry(parent)
                and parent.short_tag_name.casefold() in reserved_names
            ):
                issues += self.error_handler.format_error_with_context(
                    SchemaErrors.SCHEMA_LIBRARY_UNDER_RESERVED,
                    entry.short_tag_name,
                    library=library,
                    reserved_tag=parent.short_tag_name,
                )
        return issues

    # Standard schema versions in which reserved_tags.json expects an attribute or tag
    # (SCHEMA_RESERVED_INVALID): reserved and Inset arrive in 8.2.0, as does topLevelTagGroup on Delay and
    # Duration; the ten organizational tags carry reserved from 8.3.0.
    _RESERVED_FROM = "8.2.0"
    _ORGANIZATIONAL_RESERVED_FROM = "8.3.0"
    _TAGS_FROM = {"Inset": "8.2.0"}
    _TOP_LEVEL_FROM = {"Delay": "8.2.0", "Duration": "8.2.0"}

    def check_reserved_tags_file(self):
        """Check that a standard schema agrees with reserved_tags.json (SCHEMA_RESERVED_INVALID).

        a: every row of the file's ``tags`` exists (``Inset`` from 8.2.0) with ``topLevelTagGroup`` (on ``Delay``
        and ``Duration`` from 8.2.0) and, from 8.2.0, ``reserved``; ``Def`` and ``Def-expand`` exist and, from
        8.2.0, carry ``reserved``; from 8.3.0 the ten organizational tags carry ``reserved``.
        b: a reserved tag (one with ``reserved``, or one of the nineteen by name, since 8.0.0 and 8.1.0 carry no
        ``reserved``) has no child other than ``#``.

        Notes:
            - Library schemas are not checked here: they may not carry ``reserved`` or define a reserved name
              (check_library_partner_rules, SCHEMA_LIBRARY_INVALID).
            - Only standard schemas >= 8.0.0 are checked, the versions the file applies to.
            - The released standard schemas 8.0.0 to 8.5.0 pass unchanged.
        """
        from hed.validator.reserved_checker import ReservedChecker  # noqa: PLC0415 (avoids an import cycle)

        self.summary.start_check(
            "reserved_tags_file",
            "Check that a standard schema defines the tags of reserved_tags.json with the attributes they rely on.",
        )
        issues = []
        if self.hed_schema.library:
            self.summary.record_issues(0)
            return issues
        version_str = self.hed_schema.version_number
        try:
            version = Version(version_str)
        except ValueError:
            version = None
        # The file applies to standard schema versions >= 8.0.0 only.
        if version is None or version < Version("8.0.0"):
            self.summary.record_issues(0)
            return issues

        def applies(from_version):
            return from_version is None or version >= Version(from_version)

        checker = ReservedChecker.get_instance()
        tags = self.hed_schema[HedSectionKey.Tags]
        self.summary.record_section(HedSectionKey.Tags, len(tags))
        expected = {}  # tag name -> attributes the tag must carry
        for name in sorted(checker.special_names):
            if not applies(self._TAGS_FROM.get(name)):
                continue
            attributes = []
            if applies(self._TOP_LEVEL_FROM.get(name)):
                attributes.append(HedKey.TopLevelTagGroup)
            if applies(self._RESERVED_FROM):
                attributes.append(HedKey.Reserved)
            expected[name] = attributes
        for name in sorted(checker.value_forms.keys() - checker.special_names):
            expected[name] = [HedKey.Reserved] if applies(self._RESERVED_FROM) else []
        if applies(self._ORGANIZATIONAL_RESERVED_FROM):
            for name in sorted(checker.ORGANIZATIONAL_TAGS):
                expected[name] = [HedKey.Reserved]

        for name, attributes in expected.items():
            entry = tags.get(name)
            if entry is None:
                issues += self.error_handler.format_error_with_context(
                    SchemaErrors.SCHEMA_RESERVED_TAG_MISSING, name, version=version_str
                )
                continue
            for attribute in attributes:
                if not entry.has_attribute(attribute):
                    issues += self.error_handler.format_error_with_context(
                        SchemaErrors.SCHEMA_RESERVED_ATTRIBUTE_MISSING, name, attribute=attribute, version=version_str
                    )

        for entry in tags.all_entries:
            parent = entry.parent
            if entry.name.endswith("/#") or parent is None:
                continue
            # By name as well as by attribute, casefolded: 8.0.0 and 8.1.0 carry no reserved attribute, and tag
            # names match without regard to case.
            if (
                parent.has_attribute(HedKey.Reserved)
                or parent.short_tag_name.casefold() in checker.reserved_names_casefold
            ):
                issues += self.error_handler.format_error_with_context(
                    SchemaErrors.SCHEMA_RESERVED_HAS_CHILD, parent.short_tag_name, child=entry.short_tag_name
                )
        self.summary.record_issues(len(issues))
        return issues

    _EXTRAS_SECTION_NAMES = {
        df_constants.SOURCES_KEY: "Sources",
        df_constants.PREFIXES_KEY: "Prefixes",
        df_constants.EXTERNAL_ANNOTATION_KEY: "External annotations",
    }

    def _check_unmerged_extras_keys(self, with_standard):
        """Return the reason-h issues: an unmerged library's extras row with the key of a row of its partner.

        A row is identified by its key: ``source`` in Sources, ``prefix`` in Prefixes,
        and ``prefix`` with ``id`` in External annotations; the other columns do not matter. Both sides were
        recorded on loading: the rows of each unmerged file before they were combined with any other rows, and
        the rows of the partner that load used. When the partner cannot be loaded the check is skipped, since
        compliance never raises.
        """
        partner_keys = self.hed_schema._get_partner_extras_keys()
        if not partner_keys:
            return []
        issues = []
        for library, sections in self.hed_schema._unmerged_extras_keys.items():
            for section_key, keys in sections.items():
                for key in keys:
                    if df_util.extras_key(key) in partner_keys.get(section_key, ()):
                        issues += self.error_handler.format_error_with_context(
                            SchemaErrors.SCHEMA_LIBRARY_EXTRAS_DUPLICATE,
                            ", ".join(key),
                            library=library,
                            with_standard=with_standard,
                            section=self._EXTRAS_SECTION_NAMES[section_key],
                        )
        return issues

    def _check_merged_extras_keys(self, with_standard):
        """Return a SCHEMA_LIBRARY_INVALID issue per row with inLibrary of a merged file that has a partner key.

        The rows of a merged file with inLibrary are the library's, so the rule for an unmerged
        file's rows applies to them, even when the row has the partner row's contents. Loading recorded the
        rows of each merged file, alone or in a group, since it keeps one copy of such a row, the partner's.
        """
        issues = []
        for library, sections in self.hed_schema._merged_rows_with_partner_keys.items():
            for section_key, keys in sections.items():
                for key in keys:
                    issues += self.error_handler.format_error_with_context(
                        SchemaErrors.SCHEMA_LIBRARY_EXTRAS_DUPLICATE,
                        ", ".join(key),
                        library=library,
                        with_standard=with_standard,
                        section=self._EXTRAS_SECTION_NAMES[section_key],
                    )
        return issues

    def _compare_properties_with_partner(self, library, with_standard):
        """Return one reason-k issue per Properties entry that is missing, extra, or differs from the partner's."""
        from hed.schema.hed_schema_io import _load_schema_version  # noqa: PLC0415 (avoids an import cycle)

        try:
            partner = _load_schema_version(xml_version=with_standard)
        except HedFileError:
            return []
        own = {entry.name: entry for entry in self.hed_schema[HedSectionKey.Properties].all_entries}
        theirs = {entry.name: entry for entry in partner[HedSectionKey.Properties].all_entries}
        issues = []
        for name in sorted(set(own) | set(theirs)):
            if name not in theirs:
                difference = "is not a property of the partner"
            elif name not in own:
                difference = "is missing"
            else:
                difference = self._property_difference(own[name], theirs[name])
            if difference:
                issues += self.error_handler.format_error_with_context(
                    SchemaErrors.SCHEMA_LIBRARY_PROPERTIES_MISMATCH,
                    name,
                    library=library,
                    with_standard=with_standard,
                    difference=difference,
                )
        return issues

    @classmethod
    def _property_difference(cls, own, theirs):
        """Say how two same-named Properties entries differ, or return an empty string when they do not."""
        if (own.description or "") != (theirs.description or ""):
            return "has a different description"
        own_attributes = {k: v for k, v in own.attributes.items() if k not in cls._PROPERTY_COMPARE_EXCLUDED}
        their_attributes = {k: v for k, v in theirs.attributes.items() if k not in cls._PROPERTY_COMPARE_EXCLUDED}
        if own_attributes != their_attributes:
            return "has different attributes"
        return ""

    # The sections whose standard schema items are compared with the partner's, with the kind of item named in the
    # message. The Properties section has its own comparison.
    _STANDARD_ITEM_KINDS = {
        HedSectionKey.Tags: "tag",
        HedSectionKey.UnitClasses: "unit class",
        HedSectionKey.Units: "unit",
        HedSectionKey.UnitModifiers: "unit modifier",
        HedSectionKey.ValueClasses: "value class",
        HedSectionKey.Attributes: "schema attribute",
    }

    def _compare_standard_items_with_partner(self, with_standard):
        """Return a SCHEMA_LIBRARY_INVALID issue per difference between a merged file's standard items and the partner's.

        A merged partnered library file holds a copy of standard schema items, those without ``inLibrary``. Each must
        be the partner's item of the same name: the same description, the same attributes and, for a tag, the same
        parent. An item that the file leaves out is not reported, and neither is an attribute that an item lacks
        because the file leaves out the definition of that attribute. Names are matched as the section matches them;
        a name in another case is recorded on loading. When the partner cannot be loaded the comparison is skipped,
        since compliance never raises.
        """
        from hed.schema.hed_schema_io import _load_schema_version  # noqa: PLC0415 (avoids an import cycle)

        try:
            partner = _load_schema_version(xml_version=with_standard)
        except HedFileError:
            return []
        issues = []
        for section_key, kind in self._STANDARD_ITEM_KINDS.items():
            for entry in self.hed_schema[section_key].all_entries:
                if entry.has_attribute(HedKey.InLibrary):
                    continue
                # A tag is looked up by its own name, so that one under another parent is still found.
                name = self._own_tag_name(entry.name) if section_key == HedSectionKey.Tags else entry.name
                partner_entry = partner[section_key].get(name)
                differences = [""] if partner_entry is None else self._standard_item_differences(entry, partner_entry)
                for difference in differences:
                    issues += self.error_handler.format_error_with_context(
                        SchemaErrors.SCHEMA_LIBRARY_STANDARD_ITEM_CHANGED,
                        name,
                        kind=kind,
                        library_version=self.hed_schema.version,
                        with_standard=with_standard,
                        difference=difference,
                    )
        return issues

    @staticmethod
    def _own_tag_name(long_name):
        """Return the last term of a tag's long name, with the term before it for a placeholder (``Label/#``)."""
        terms = long_name.split("/")
        return "/".join(terms[-2:]) if terms[-1] == "#" else terms[-1]

    def _standard_item_differences(self, own, theirs):
        """Say how a merged file's copy of a standard schema item differs from the partner's item, as a list."""
        differences = []
        if (own.description or "") != (theirs.description or ""):
            differences.append("a different description")
        names = sorted((set(own.attributes) | set(theirs.attributes)) - {HedKey.InLibrary})
        changed = [
            name
            for name in names
            if not self._same_attribute_value(name, own, theirs)
            and (name in own.attributes or self._defines_attribute(name))
        ]
        if changed:
            differences.append(f"different attributes ({', '.join(changed)})")
        if own.section_key == HedSectionKey.Tags:
            own_parent, their_parent = (entry.name.rpartition("/")[0].rpartition("/")[2] for entry in (own, theirs))
            if own_parent.casefold() != their_parent.casefold():
                differences.append("a different parent")
        return differences

    def _defines_attribute(self, name):
        """Return True if the schema defines a schema attribute, or a property of schema attributes, of this name."""
        return name in self.hed_schema[HedSectionKey.Attributes] or name in self.hed_schema[HedSectionKey.Properties]

    @staticmethod
    def _same_attribute_value(name, own, theirs):
        """Return True if two items have the same value or values of an attribute, in any order."""
        values = [entry.attributes.get(name) for entry in (own, theirs)]
        if all(isinstance(value, str) for value in values):
            values = [sorted(value.split(",")) for value in values]
        return values[0] == values[1]

    def check_redundant_units(self):
        """Check that no unit is derivable from another unit of the same unit class.

        From HED 8.5.0 a unit class never lists a unit that is already accepted as an SI modifier plus another
        unit of the class (or as another unit's plural): 8.4.0 listed ``uV`` beside ``V``, 8.5.0 does not.
        Such a unit is reported as SCHEMA_DUPLICATE_NODE. The check applies to the standard schema and to
        partnered libraries whose standard version is 8.5.0 or later, and to every unpartnered library
        (which defines its own units and modifiers). Earlier standard versions legitimately carry ``uV``
        and are not checked.
        """
        self.summary.start_check(
            "redundant_units",
            "Check that no unit is derivable from another unit of the same class (HED 8.5.0+).",
        )
        issues = []
        unit_classes = self.hed_schema[HedSectionKey.UnitClasses]
        unit_count = sum(len(unit_class_entry.units) for unit_class_entry in unit_classes.values())
        if not self._redundant_unit_check_applies():
            self.summary.record_section(HedSectionKey.Units, 0, unit_count)
            self.summary.record_issues(0)
            return issues

        self.summary.record_section(HedSectionKey.Units, unit_count)
        for unit_class_entry in unit_classes.values():
            for unit_name, unit_entry in unit_class_entry.units.items():
                derivations = [
                    self._describe_derivation(unit_name, other_entry)
                    for other_entry in unit_class_entry.units.values()
                    if other_entry is not unit_entry and unit_name in other_entry.derivative_units
                ]
                if not derivations:
                    continue
                self.error_handler.push_error_context(ErrorContext.SCHEMA_SECTION, str(HedSectionKey.Units))
                self.error_handler.push_error_context(ErrorContext.SCHEMA_TAG, unit_name)
                issues += self.error_handler.format_error_with_context(
                    SchemaErrors.SCHEMA_REDUNDANT_UNIT,
                    unit_name,
                    unit_class_name=unit_class_entry.name,
                    derivations=derivations,
                )
                self.error_handler.pop_error_context()
                self.error_handler.pop_error_context()
        self.summary.record_issues(len(issues))
        return issues

    def check_placeholders(self):
        """Check that each # placeholder is the only child of its parent and has no children.

        A node that has a # child has no other child, and a # node has no children. Each
        placeholder is reported at most once for each of the two rules (SCHEMA_PLACEHOLDER_INVALID). A second #
        under the same parent is a sibling, although the loader keeps only one entry under that name.
        """
        self.summary.start_check("placeholders", "Check that each # placeholder is an only child with no children.")
        issues = []
        entries = self.hed_schema[HedSectionKey.Tags].all_entries
        children_of = defaultdict(list)
        for entry in entries:
            parent_name = entry.name.rpartition("/")[0]
            if parent_name:
                children_of[parent_name.casefold()].append(entry.name)
        placeholders = [entry for entry in entries if entry.name.endswith("/#")]
        self.summary.record_section(HedSectionKey.Tags, len(placeholders))
        reported = set()
        for entry in placeholders:
            key = entry.name.casefold()
            if key in reported:
                continue
            reported.add(key)
            # Every other child of the parent, a second # included, is a sibling.
            siblings = list(children_of[entry.name[:-2].casefold()])
            siblings.remove(entry.name)
            if siblings:
                issues += ErrorHandler.format_error(SchemaErrors.SCHEMA_INVALID_SIBLING, entry.name, siblings)
            if children_of[key]:
                issues += ErrorHandler.format_error(SchemaErrors.SCHEMA_INVALID_CHILD, entry.name, children_of[key])
        self.error_handler.add_context_and_filter(issues)
        self.summary.record_issues(len(issues))
        return issues

    def check_any_units_class(self):
        """Check that the anyUnits pseudo unit class, when present, lists no units and has no defaultUnits.

        A placeholder with unitClass=anyUnits accepts a unit from every unit class of the
        schema, so the class itself is empty and has no default. Violations are SCHEMA_ATTRIBUTE_INVALID.
        """
        self.summary.start_check(
            "any_units_class", "Check that the anyUnits pseudo unit class lists no units and has no defaultUnits."
        )
        issues = []
        unit_class_entry = self.hed_schema[HedSectionKey.UnitClasses].get(ANY_UNITS_CLASS)
        self.summary.record_section(HedSectionKey.UnitClasses, 1 if unit_class_entry else 0)
        if unit_class_entry is not None:
            self.error_handler.push_error_context(ErrorContext.SCHEMA_SECTION, str(HedSectionKey.UnitClasses))
            self.error_handler.push_error_context(ErrorContext.SCHEMA_TAG, ANY_UNITS_CLASS)
            if unit_class_entry.units:
                issues += self.error_handler.format_error_with_context(
                    SchemaAttributeErrors.SCHEMA_ANY_UNITS_HAS_UNITS,
                    ANY_UNITS_CLASS,
                    ", ".join(unit_class_entry.units),
                )
            default_units = unit_class_entry.attributes.get(HedKey.DefaultUnits)
            if default_units:
                issues += self.error_handler.format_error_with_context(
                    SchemaAttributeErrors.SCHEMA_ANY_UNITS_HAS_DEFAULT, ANY_UNITS_CLASS, default_units
                )
            self.error_handler.pop_error_context()
            self.error_handler.pop_error_context()
        self.summary.record_issues(len(issues))
        return issues

    def check_units_unique_across_classes(self):
        """Check that no unit string is derived by two unit classes without being listed by either.

        A placeholder with unitClass=anyUnits resolves a unit against every class, and a
        string that two classes derive (modifier + unit, plural) but neither lists would be ambiguous. A string
        listed in one class and derived in another is fine: the listed unit wins (dB is the decibel, not d + B).
        A unit name appears at most once in a schema, compared exactly as written, whether in one class or in two
        (SCHEMA_DUPLICATE_NODE); names that differ only in case are different units. Two
        separate entries with the same name are a duplicate name, reported by check_duplicate_names; one entry
        listed by two classes (possible through the JSON loader) is reported here. Violations are
        SCHEMA_DUPLICATE_NODE.
        """
        self.summary.start_check(
            "units_unique_across_classes",
            "Check that no unit string is derived by two unit classes and listed by none.",
        )
        issues = []
        listed_in = defaultdict(set)  # unit name -> classes listing it
        derived_in = defaultdict(set)  # form -> classes deriving it
        derived_from = defaultdict(set)  # form -> listed units it derives from
        unit_classes = self.hed_schema[HedSectionKey.UnitClasses]
        for unit_class_name, unit_class_entry in unit_classes.items():
            for unit_name, unit_entry in unit_class_entry.units.items():
                listed_in[unit_name].add(unit_class_name)
                for form in unit_entry.derivative_units:
                    derived_in[form].add(unit_class_name)
                    derived_from[form].add(unit_name)
        listed = set(listed_in)
        self.summary.record_section(HedSectionKey.UnitClasses, len(unit_classes))
        # A unit listed by two classes through one shared entry (the JSON loader reuses entries by name) is
        # not a duplicate name, so check_duplicate_names does not see it; report the listing itself here.
        # Two separate entries with the same name are left to check_duplicate_names.
        unit_entry_counts = defaultdict(int)
        for unit_entry in self.hed_schema[HedSectionKey.Units].all_entries:
            unit_entry_counts[unit_entry.name] += 1
        for unit_name in sorted(listed_in):
            class_names = listed_in[unit_name]
            if len(class_names) > 1 and unit_entry_counts[unit_name] == 1:
                self.error_handler.push_error_context(ErrorContext.SCHEMA_SECTION, str(HedSectionKey.Units))
                self.error_handler.push_error_context(ErrorContext.SCHEMA_TAG, unit_name)
                issues += self.error_handler.format_error_with_context(
                    SchemaAttributeErrors.SCHEMA_UNIT_IN_TWO_CLASSES, unit_name, ", ".join(sorted(class_names))
                )
                self.error_handler.pop_error_context()
                self.error_handler.pop_error_context()
        for form in sorted(derived_in):
            class_names = derived_in[form]
            # Forms of one unit listed under two classes are the same collision as the duplicate name itself,
            # which check_duplicate_names already reports; only forms of two different units are reported here.
            if len(class_names) > 1 and len(derived_from[form]) > 1 and form not in listed:
                self.error_handler.push_error_context(ErrorContext.SCHEMA_SECTION, str(HedSectionKey.Units))
                self.error_handler.push_error_context(ErrorContext.SCHEMA_TAG, form)
                issues += self.error_handler.format_error_with_context(
                    SchemaAttributeErrors.SCHEMA_UNIT_DERIVED_IN_TWO_CLASSES, form, ", ".join(sorted(class_names))
                )
                self.error_handler.pop_error_context()
                self.error_handler.pop_error_context()
        self.summary.record_issues(len(issues))
        return issues

    def _annotation_check_applies(self):
        """Return True when the annotation grammar applies to this schema.

        The specification scopes SCHEMA_ANNOTATION_INVALID to standard schemas with versions 8.5.0 or
        later and to library schemas partnered with them. An unpartnered library has no standard
        version and falls outside the rule.
        """
        standard_version = schema_version_for_library(self.hed_schema, "")
        if standard_version is None:
            return False
        return Version(standard_version) >= Version("8.5.0")

    def _redundant_unit_check_applies(self):
        """Return True when the redundant-unit rule applies to this schema.

        The rule is keyed to the standard schema version: 8.5.0 or later for the standard schema and for
        partnered libraries. An unpartnered library has no standard version and is always checked.
        """
        standard_version = schema_version_for_library(self.hed_schema, "")
        if standard_version is None:
            return True
        return Version(standard_version) >= Version("8.5.0")

    @staticmethod
    def _describe_derivation(unit_name, other_entry):
        """Say how *unit_name* is derived from *other_entry*, for the error message."""
        for modifier in other_entry.unit_modifiers:
            if unit_name.startswith(modifier.name) and unit_name[len(modifier.name) :] in other_entry.derivative_units:
                base = unit_name[len(modifier.name) :]
                return f"modifier '{modifier.name}' + unit '{base}'"
        return f"a form of unit '{other_entry.name}'"

    def check_extras_columns(self):
        """Validate that all extras DataFrames have non-empty values in required columns.

        For each extras section (Sources, Prefixes, ExternalAnnotations), checks
        that every cell in the required columns defined in
        ``df_constants.extras_column_dict`` has a non-empty value.

        Note:
            Missing columns are automatically added with empty strings during
            schema loading (see ``base2schema.fix_extra``), so only value
            presence needs to be checked here.
        """
        self.summary.start_check(
            "extras_columns",
            "Validate extras sections have non-empty values in required columns.",
        )
        self.summary.add_sub_check("non-empty cell values")

        issues = []
        extras = getattr(self.hed_schema, "extras", {}) or {}
        for section_name, required_cols in df_constants.extras_column_dict.items():
            df = extras.get(section_name)
            if df is None or (isinstance(df, pd.DataFrame) and df.empty):
                # Empty extras are fine — nothing to validate
                continue

            rows_checked = len(df)
            self.summary.record_section(section_name, rows_checked)

            for col in required_cols:
                if col not in df.columns:
                    continue
                mask = df[col].isna() | df[col].astype(str).str.strip().eq("")
                for row_idx in mask[mask].index:
                    issues += ErrorHandler.format_error(
                        SchemaAttributeErrors.SCHEMA_MISSING_EXTRA,
                        section_name=section_name,
                        column_name=col,
                        row_index=row_idx,
                    )

        self.error_handler.add_context_and_filter(issues)
        self.summary.record_issues(len(issues))
        return issues

    def check_annotation_attribute_values(self):
        """Validate that every ``annotation`` attribute value follows the grammar of an annotation value.

        Each value is ``prefix:id`` optionally followed by one space and a value. A failure is a
        SCHEMA_ANNOTATION_INVALID warning for one of five failures:

        - ``prefix`` is not a row of the Prefixes section.
        - ``prefix:id`` is not a row of the External annotations section. A bare external term such
           as ``glotto:afro1255`` falls here; it is written ``skos:exactMatch glotto:afro1255``.
        - A ``dc:source`` value names no row of the Sources section, by name or by a URL under a
           row's link.
        - A value of shape ``prefix:term`` whose prefix is not a row of the Prefixes section, or a
           mapping property (``skos:exactMatch``, ``skos:closeMatch``) whose value is not an external
           term in prefix notation at all.
        - A row of the External annotations section has a ``prefix`` that is not a row of the Prefixes
           section. A partnered library's standard schema rows count as the library's own; they are
           already in the library's extras.

        The rule is scoped as the specification scopes it: standard schemas with versions 8.5.0 or
        later and library schemas partnered with them. Earlier standard schemas wrote bare terms such
        as ``ncit:C25499`` and are not checked, and neither is an unpartnered library.
        """
        self.summary.start_check(
            "annotation_attributes",
            "Validate annotation attribute values against the annotation grammar (HED 8.5.0+).",
        )
        self.summary.add_sub_check("prefix defined in Prefixes")
        self.summary.add_sub_check("prefix:id in ExternalAnnotations")
        self.summary.add_sub_check("dc:source references valid Sources entry")
        self.summary.add_sub_check("external term carries a defined prefix")
        self.summary.add_sub_check("External annotations prefix defined in Prefixes")

        issues = []
        if not self._annotation_check_applies():
            self.summary.record_section("annotation_entries", 0)
            self.summary.record_issues(0)
            return issues

        # Build lookup sets from extras
        extras = getattr(self.hed_schema, "extras", {}) or {}
        # A reference to a key of an extra section (a prefix, a prefix:id pair, a source name) matches
        # the key without regard to case, as the keys themselves are compared. The sets hold comparison keys.
        defined_prefixes = {
            df_util.extras_key([prefix])
            for prefix in self._get_extras_column_values(extras, df_constants.PREFIXES_KEY, df_constants.prefix)
        }
        external_pairs = self._get_external_annotation_pairs(extras)
        external_keys = {df_util.extras_key(pair) for pair in external_pairs}
        defined_sources = self._get_extras_column_values(extras, df_constants.SOURCES_KEY, df_constants.source)
        defined_links = self._get_extras_column_values(extras, df_constants.SOURCES_KEY, df_constants.link)

        # Scan all entries in all sections for the "annotation" attribute
        entries_checked = 0
        for section_key in HedSectionKey:
            self.error_handler.push_error_context(ErrorContext.SCHEMA_SECTION, str(section_key))
            for entry in self.hed_schema[section_key].values():
                annotation_value = entry.attributes.get(HedKey.Annotation)
                if not annotation_value:
                    continue
                entries_checked += 1
                self.error_handler.push_error_context(ErrorContext.SCHEMA_TAG, entry.name)
                # Annotation values can be comma-separated (multiple annotations)
                for single_annotation in annotation_value.split(","):
                    single_annotation = single_annotation.strip()
                    if single_annotation:
                        issues += self._validate_annotation_value(
                            entry,
                            single_annotation,
                            defined_prefixes,
                            external_keys,
                            defined_sources,
                            defined_links,
                        )
                self.error_handler.pop_error_context()
            self.error_handler.pop_error_context()

        issues += self._check_external_annotation_prefixes(external_pairs, defined_prefixes)
        self.summary.record_section("annotation_entries", entries_checked)
        self.summary.record_issues(len(issues))
        return issues

    # -----------------------------------------------------------------------
    # Private helpers — extras / annotation validation
    # -----------------------------------------------------------------------

    def _check_external_annotation_prefixes(self, external_pairs, defined_prefixes):
        """Report each External annotations row whose prefix is not a Prefixes row.

        Parameters:
            external_pairs (set): The (prefix, id) pairs of the External annotations rows, as written.
            defined_prefixes (set): The comparison keys (``df_util.extras_key``) of the prefixes of the Prefixes rows.

        Returns:
            list[dict]: One SCHEMA_ANNOTATION_INVALID warning per such row.
        """
        issues = []
        self.error_handler.push_error_context(ErrorContext.SCHEMA_SECTION, df_constants.EXTERNAL_ANNOTATION_KEY)
        for prefix, annotation_id in sorted(external_pairs):
            if df_util.extras_key([prefix]) not in defined_prefixes:
                issues += self.error_handler.format_error_with_context(
                    SchemaAttributeErrors.SCHEMA_ANNOTATION_INVALID,
                    "",
                    "",
                    reason="external_prefix_unknown",
                    prefix=prefix,
                    annotation_id=annotation_id,
                )
        self.error_handler.pop_error_context()
        return issues

    @staticmethod
    def _get_extras_column_values(extras, section_key, column_name):
        """Return the set of values in a column of an extras DataFrame.

        Parameters:
            extras (dict): The schema extras dictionary.
            section_key (str): Key into the extras dict (e.g. "Prefixes").
            column_name (str): The column whose values to collect.

        Returns:
            set: The set of non-empty string values in that column.
        """
        df = extras.get(section_key)
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return set()
        if column_name not in df.columns:
            return set()
        return {str(v).strip() for v in df[column_name] if pd.notna(v) and str(v).strip()}

    @staticmethod
    def _get_external_annotation_pairs(extras):
        """Return a set of (prefix, id) tuples from the ExternalAnnotations DataFrame.

        Parameters:
            extras (dict): The schema extras dictionary.

        Returns:
            set: Set of (prefix_str, id_str) tuples.
        """
        df = extras.get(df_constants.EXTERNAL_ANNOTATION_KEY)
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return set()
        pairs = set()
        if df_constants.prefix in df.columns and df_constants.id in df.columns:
            for _, row in df.iterrows():
                p = str(row[df_constants.prefix]).strip() if pd.notna(row[df_constants.prefix]) else ""
                i = str(row[df_constants.id]).strip() if pd.notna(row[df_constants.id]) else ""
                if p and i:
                    pairs.add((p, i))
        return pairs

    # Mapping properties whose value must itself be an external term in prefix notation.
    _MAPPING_PROPERTIES = frozenset({("skos:", "exactMatch"), ("skos:", "closeMatch")})

    # A URL token inside free dc:source text, e.g. "Adapted from https://fooddb.example.org/apple".
    _URL_TOKEN_RE = re.compile(r"https?://\S+", re.IGNORECASE)

    @staticmethod
    def _normalize_link(url):
        """Return a URL without its scheme or its trailing slash, for Sources link comparison.

        Parameters:
            url (str): A URL, with or without an http or https scheme.

        Returns:
            str: The URL lowercased, without the scheme and without any trailing slashes.
        """
        without_scheme = re.sub(r"^https?://", "", url.strip(), flags=re.IGNORECASE)
        return without_scheme.rstrip("/").lower()

    @staticmethod
    def _is_prefix_notation(text):
        """Return True if text has the shape 'prefix:term' rather than free text or a bare URL.

        Both parts must be there: a prefix before the colon and a non-empty term after it, all in the
        first whitespace-delimited token. A bare ``foodonto:`` names no term and is not prefix
        notation, and neither is free text whose first word happens to end in a colon.

        Parameters:
            text (str): The value to inspect.

        Returns:
            bool: True if the first token is 'prefix:term' with both parts non-empty.
        """
        if not text or not text.strip():
            return False
        first_token = text.split()[0]
        if first_token.lower().startswith(("http://", "https://")):
            return False
        colon_pos = first_token.find(":")
        if colon_pos < 1:
            return False
        return bool(first_token[colon_pos + 1 :])

    @staticmethod
    def _url_is_under_link(normalized_token, normalized_link):
        """Return True if a normalized URL is a Sources link itself or a path under it.

        The match stops at a path boundary, so a link such as ``fooddb.example.org`` names the row for
        ``fooddb.example.org/apple`` but not for the unrelated host ``fooddb.example.org.evil``.

        Parameters:
            normalized_token (str): A URL from the text, passed through :meth:`_normalize_link`.
            normalized_link (str): A Sources row link, passed through :meth:`_normalize_link`.

        Returns:
            bool: True if the URL belongs to that row.
        """
        if normalized_token == normalized_link:
            return True
        return normalized_token.startswith(normalized_link) and normalized_token[len(normalized_link)] in "/?#"

    @classmethod
    def _source_text_names_row(cls, text, defined_sources, defined_links):
        """Return True if a dc:source text names a Sources row (rule R1 of the annotation rules).

        The text names a row when it begins with the row's source name, compared without regard to case (a source
        name is a key of the Sources section), or when it contains a URL
        that is the row's link or a path under it, compared without the scheme and without a trailing
        slash.

        Parameters:
            text (str): The text following 'dc:source'.
            defined_sources (set): The source names from the Sources section.
            defined_links (set): The links from the Sources section.

        Returns:
            bool: True if the text names a row.
        """
        if not text:
            return False
        if any(source and text.casefold().startswith(source.casefold()) for source in defined_sources):
            return True
        normalized_links = {cls._normalize_link(link) for link in defined_links if link}
        normalized_links.discard("")
        if not normalized_links:
            return False
        for token in cls._URL_TOKEN_RE.findall(text):
            normalized_token = cls._normalize_link(token.rstrip(".),"))
            if any(cls._url_is_under_link(normalized_token, link) for link in normalized_links):
                return True
        return False

    def _annotation_issue(self, tag_name, annotation_value, reason, **kwargs):
        """Report one SCHEMA_ANNOTATION_INVALID failure against an annotation value."""
        return self.error_handler.format_error_with_context(
            SchemaAttributeErrors.SCHEMA_ANNOTATION_INVALID,
            tag_name,
            annotation_value=annotation_value,
            reason=reason,
            **kwargs,
        )

    def _validate_annotation_value(
        self, entry, annotation_value, defined_prefixes, external_keys, defined_sources, defined_links
    ):
        """Validate a single annotation attribute value.

        Parameters:
            entry: The schema entry with the annotation attribute.
            annotation_value (str): The annotation value string.
            defined_prefixes (set): Comparison keys (``df_util.extras_key``) of the prefixes of the Prefixes section.
            external_keys (set): Comparison keys of the (prefix, id) pairs of the External annotations section.
            defined_sources (set): Valid source names from the Sources section.
            defined_links (set): Links of the Sources rows.

        Returns:
            list: A list of issue dicts.
        """
        issues = []
        tag_name = entry.name

        # Parse prefix:id from the annotation value
        # Expected format: "prefix:id rest_of_text" e.g. "dc:source Beniczky ea 2017 Table 2."
        colon_pos = annotation_value.find(":")
        if colon_pos < 1:
            # No colon found - cannot parse prefix:id
            issues += self._annotation_issue(tag_name, annotation_value, "prefix_unknown", prefix="(none)")
            return issues

        ann_prefix = annotation_value[: colon_pos + 1]  # e.g. "dc:"
        remainder = annotation_value[colon_pos + 1 :]  # e.g. "source Beniczky ea 2017 Table 2."

        # Split remainder into id and rest - id is the first whitespace-delimited token
        parts = remainder.split(None, 1)  # split on whitespace, max 1 split
        ann_id = parts[0] if parts else remainder  # e.g. "source"
        rest_text = parts[1].strip() if len(parts) > 1 else ""  # e.g. "Beniczky ea 2017 Table 2."

        # A reference to a key is compared without regard to case, as the keys are.
        property_key = df_util.extras_key([ann_prefix, ann_id])

        # The prefix must be in Prefixes.
        if df_util.extras_key([ann_prefix]) not in defined_prefixes:
            issues += self._annotation_issue(tag_name, annotation_value, "prefix_unknown", prefix=ann_prefix)

        # prefix:id must be in External annotations.
        if property_key not in external_keys:
            issues += self._annotation_issue(
                tag_name, annotation_value, "external_unknown", prefix=ann_prefix, annotation_id=ann_id
            )

        # A dc:source value must name a Sources row, by name or by a URL under its link
        if property_key == df_util.extras_key(["dc:", "source"]):
            if not self._source_text_names_row(rest_text, defined_sources, defined_links):
                issues += self._annotation_issue(tag_name, annotation_value, "source_unknown", source_text=rest_text)

        # A value that is an external term must carry a prefix from the Prefixes section
        if self._is_prefix_notation(rest_text):
            value_prefix = rest_text[: rest_text.find(":") + 1]
            if df_util.extras_key([value_prefix]) not in defined_prefixes:
                issues += self._annotation_issue(
                    tag_name, annotation_value, "term_not_prefixed", prefix=value_prefix, term=rest_text
                )
        elif property_key in {df_util.extras_key(pair) for pair in self._MAPPING_PROPERTIES}:
            # A mapping property's value must be an external term in prefix notation at all.
            issues += self._annotation_issue(tag_name, annotation_value, "term_not_prefixed", term=rest_text)

        for issue in issues:
            issue["severity"] = ErrorSeverity.WARNING
        return issues

    # -----------------------------------------------------------------------
    # Private helpers — attribute validation
    # -----------------------------------------------------------------------

    def _check_entry_attributes(self, entry):
        """Run domain, range, and semantic checks on a single schema entry."""
        issues = []
        # 1. Domain check — report unknown attributes
        issues += self._check_unknown_attributes(entry)
        # 2–4. Per-attribute range + semantic + deprecated checks
        for attribute_name in entry.attributes:
            validators = self._build_validators(attribute_name)
            issues += self._run_validators(entry, attribute_name, validators)
        return issues

    def _check_unknown_attributes(self, entry):
        """Report attributes that are not valid for this entry's section."""
        issues = []
        if entry._unknown_attributes:
            for attr in entry._unknown_attributes:
                issues += self.error_handler.format_error_with_context(
                    SchemaAttributeErrors.SCHEMA_ATTRIBUTE_INVALID,
                    attr,
                    source_tag=entry.name,
                )
        return issues

    def _build_validators(self, attribute_name):
        """Assemble the validator list for *attribute_name*.

        Combines (in order):
        - deprecated-attribute check (always)
        - range validators (from the attribute's definition)
        - semantic validators (hard-coded extras for specific attributes)
        - hedId validator (if attribute is hedId)
        """
        validators = [attribute_validators.attribute_is_deprecated]

        # Range validators — look up the attribute definition to find its range
        attr_entry = self.hed_schema.get_tag_entry(attribute_name, HedSectionKey.Attributes)
        if attr_entry:
            for range_key, range_funcs in self._range_validators.items():
                if attr_entry.has_attribute(range_key):
                    validators.extend(range_funcs)

        # Semantic validators
        # Schema attribute names are case-insensitive.
        folded = attribute_name.casefold()
        validators.extend(
            next((funcs for name, funcs in self._semantic_validators.items() if name.casefold() == folded), [])
        )

        # HedID validator
        if folded == HedKey.HedID.casefold():
            validators.append(self._id_validator.verify_tag_id)

        return validators

    def _run_validators(self, entry, attribute_name, validators):
        """Run a list of validators for one attribute on one entry."""
        issues = []
        for validator in validators:
            self.error_handler.push_error_context(ErrorContext.SCHEMA_ATTRIBUTE, attribute_name)
            new_issues = validator(self.hed_schema, entry, attribute_name)
            self.error_handler.add_context_and_filter(new_issues)
            issues += new_issues
            self.error_handler.pop_error_context()
        return issues
