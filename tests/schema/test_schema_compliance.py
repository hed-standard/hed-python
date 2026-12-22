import os
import unittest

from hed import schema
from hed.errors.error_reporter import ErrorHandler
from hed.errors.error_types import ErrorSeverity
from hed.schema.hed_schema_constants import HedKey, HedSectionKey
from hed.schema.schema_validation.compliance import (
    CONTENT_SECTIONS,
    DOMAIN_TO_SECTION,
    SECTION_TO_DOMAIN,
    SchemaValidator,
)
from hed.schema.schema_validation.compliance_summary import ComplianceSummary


class Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hed_schema = schema.load_schema_version("8.3.0")

    def test_validate_schema(self):
        # Released 8.0.0 has known compliance issues.
        hed_schema = schema.load_schema_version("8.0.0")
        issues = hed_schema.check_compliance()
        self.assertTrue(isinstance(issues, list))
        self.assertTrue(len(issues) > 1)


class TestComplianceSummary(unittest.TestCase):
    """Tests for the ComplianceSummary reporting class."""

    @classmethod
    def setUpClass(cls):
        cls.schema_84 = schema.load_schema_version("8.4.0")

    @staticmethod
    def check_named(issues, name):
        return next(check for check in issues.compliance_summary.check_results if check["name"] == name)

    def test_summary_exists_on_issues(self):
        """The returned issues list should carry a compliance_summary attribute."""
        issues = self.schema_84.check_compliance()
        self.assertTrue(hasattr(issues, "compliance_summary"))
        self.assertIsInstance(issues.compliance_summary, ComplianceSummary)

    def test_summary_is_list(self):
        """The returned object should still behave as a plain list."""
        issues = self.schema_84.check_compliance()
        self.assertIsInstance(issues, list)
        _ = len(issues)
        _ = issues + []
        _ = list(issues)

    def test_has_all_checks(self):
        """Summary should contain every top-level check, in order."""
        issues = self.schema_84.check_compliance()
        summary = issues.compliance_summary
        check_names = [c["name"] for c in summary.check_results]
        expected = [
            "partner_version",
            "prerelease_version",
            "prologue_epilogue",
            "invalid_characters",
            "attributes",
            "duplicate_names",
            "library_partner_rules",
            "reserved_tags_file",
            "redundant_units",
            "any_units_class",
            "placeholders",
            "units_unique_across_classes",
            "duplicate_hed_ids",
            "extras_columns",
            "annotation_attributes",
            "header_attributes",
            "required_sections",
            "load_issues",
        ]
        self.assertEqual(check_names, expected)

    def test_summary_descriptions_non_empty(self):
        """Every check should have a non-empty description."""
        issues = self.schema_84.check_compliance()
        for check in issues.compliance_summary.check_results:
            self.assertTrue(check["description"], f"Check '{check['name']}' has no description")

    def test_summary_counts_match_issues(self):
        """Total issue count in summary should match length of the issues list."""
        issues = self.schema_84.check_compliance()
        self.assertEqual(issues.compliance_summary.total_issues, len(issues))

    def test_summary_entries_checked_positive(self):
        """For a real schema, entries_checked should be positive for char and attribute checks."""
        issues = self.schema_84.check_compliance()
        summary = issues.compliance_summary
        for check in summary.check_results:
            if check["name"] in ("invalid_characters", "attributes", "duplicate_names"):
                self.assertGreater(check["entries_checked"], 0, f"Check '{check['name']}' has no entries checked")

    def test_detects_duplicate_hed_id(self):
        """check_duplicate_hed_ids must fire when two entries share a hedId."""
        import copy

        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_validation.compliance import SchemaValidator

        test_schema = copy.deepcopy(self.schema_84)
        tags = list(test_schema[HedSectionKey.Tags].values())
        shared_id = "HED_0010001"
        tags[0].attributes[HedKey.HedID] = shared_id
        tags[1].attributes[HedKey.HedID] = shared_id

        sv = SchemaValidator(test_schema, ErrorHandler())
        issues = sv.check_duplicate_hed_ids()
        codes = [i["code"] for i in issues]
        self.assertIn("SCHEMA_HED_ID_INVALID", codes)

    def test_summary_sections_tracked(self):
        """Character and attribute checks should list all 7 schema sections."""
        issues = self.schema_84.check_compliance()
        summary = issues.compliance_summary
        for check in summary.check_results:
            if check["name"] in ("invalid_characters", "attributes"):
                self.assertEqual(len(check["sections_checked"]), 7, f"Check '{check['name']}' should cover 7 sections")

    def test_summary_skipped_deprecated_entries(self):
        """The invalid_characters check should report skipped deprecated entries."""
        issues = self.schema_84.check_compliance()
        char_check = self.check_named(issues, "invalid_characters")
        self.assertEqual(char_check["name"], "invalid_characters")
        self.assertGreater(char_check["entries_skipped"], 0, "8.4.0 has deprecated entries that should be skipped")

    def test_summary_sub_checks_present(self):
        """8.3+ schemas should show sub-checks in prologue and char checks."""
        issues = self.schema_84.check_compliance()
        prologue_check = self.check_named(issues, "prologue_epilogue")
        self.assertIn("prologue character validation", prologue_check["sub_checks"])

        char_check = self.check_named(issues, "invalid_characters")
        self.assertIn("tag name capitalization", char_check["sub_checks"])

    def test_summary_attribute_sub_checks(self):
        """Attribute check should show domain, range, and semantic sub-checks."""
        issues = self.schema_84.check_compliance()
        attr_check = self.check_named(issues, "attributes")
        self.assertEqual(attr_check["name"], "attributes")
        self.assertIn("unknown/invalid attribute detection (domain)", attr_check["sub_checks"])
        self.assertIn("range-based value validation", attr_check["sub_checks"])
        self.assertIn("semantic attribute validation", attr_check["sub_checks"])
        self.assertIn("hedId validation", attr_check["sub_checks"])

    def test_summary_get_summary_string(self):
        """get_summary() should return a non-empty string with expected sections."""
        issues = self.schema_84.check_compliance()
        report = issues.compliance_summary.get_summary()
        self.assertIsInstance(report, str)
        self.assertIn("HED Schema Compliance Report", report)
        self.assertIn("prerelease_version", report)
        self.assertIn("Known gaps", report)

    def test_summary_str(self):
        """__str__ should return a non-verbose summary."""
        issues = self.schema_84.check_compliance()
        report = str(issues.compliance_summary)
        self.assertIsInstance(report, str)
        self.assertIn("HED Schema Compliance Report", report)

    def test_summary_with_issues(self):
        """A schema with known issues (released 8.0.0) should show FAIL in the summary."""
        hed_schema = schema.load_schema_version("8.0.0")
        issues = hed_schema.check_compliance()
        summary = issues.compliance_summary
        self.assertGreater(summary.total_issues, 0)
        report = summary.get_summary()
        self.assertIn("FAIL", report)

    def test_summary_schema_metadata(self):
        """Summary should capture schema name and version."""
        issues = self.schema_84.check_compliance()
        summary = issues.compliance_summary
        self.assertEqual(summary.schema_version, "8.4.0")
        self.assertTrue(summary.schema_name)


class TestRedundantUnits(unittest.TestCase):
    """check_redundant_units: a unit derivable from another unit of its class is SCHEMA_DUPLICATE_NODE (8.5.0+)."""

    @classmethod
    def setUpClass(cls):
        data_dir = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../data/schema_tests")
        cls.fixture_path = os.path.join(data_dir, "redundant_unit_8.5.0.mediawiki")
        cls.unpart_path = os.path.join(data_dir, "HED_testunpart_1.0.0.mediawiki")
        cls.testlocal_850_path = os.path.join(data_dir, "test_merge", "HED_testlocal_4.0.0.mediawiki")
        cls.schema_84 = schema.load_schema_version("8.4.0")

    @staticmethod
    def _validator(hed_schema):
        return SchemaValidator(hed_schema, ErrorHandler())

    def test_850_fixture_reports_redundant_unit(self):
        """An 8.5.0 schema listing uV beside V reports uV once, as SCHEMA_DUPLICATE_NODE, naming u + V."""
        hed_schema = schema.load_schema(self.fixture_path)
        issues = hed_schema.check_compliance()
        duplicate_issues = [i for i in issues if i["code"] == "SCHEMA_DUPLICATE_NODE"]
        self.assertEqual(len(duplicate_issues), 1)
        message = duplicate_issues[0]["message"]
        self.assertIn("'uV'", message)
        self.assertIn("'electricPotentialUnits'", message)
        self.assertIn("modifier 'u' + unit 'V'", message)
        self.assertEqual(duplicate_issues[0]["severity"], ErrorSeverity.ERROR)
        # No other issue: 8.5.0 is released (no prerelease warning) and the clean timeUnits class is not flagged.
        # The fixture is a fragment without the reserved tags, so SCHEMA_RESERVED_INVALID is set aside.
        other_codes = [
            i["code"] for i in issues if i["code"] not in ("SCHEMA_DUPLICATE_NODE", "SCHEMA_RESERVED_INVALID")
        ]
        self.assertEqual(other_codes, [])

    def test_850_fixture_summary(self):
        """The summary records the check and its one issue."""
        issues = schema.load_schema(self.fixture_path).check_compliance()
        results = {c["name"]: c for c in issues.compliance_summary.check_results}
        self.assertIn("redundant_units", results)
        self.assertEqual(results["redundant_units"]["issue_count"], 1)

    def test_840_is_gated_out(self):
        """8.4.0 lists uV beside V (derivable), but the rule starts at 8.5.0 so nothing is reported."""
        volt_entry = self.schema_84.get_tag_entry("V", HedSectionKey.Units)
        self.assertIn("uV", volt_entry.derivative_units)
        sv = self._validator(self.schema_84)
        self.assertFalse(sv._redundant_unit_check_applies())
        self.assertEqual(sv.check_redundant_units(), [])

    def test_gate_follows_partnered_standard_version(self):
        """A library partnered with 8.5.0 is checked; one partnered with 8.4.0 is not."""
        sv_850 = self._validator(schema.load_schema(self.testlocal_850_path))
        self.assertTrue(sv_850._redundant_unit_check_applies())
        self.assertEqual(sv_850.check_redundant_units(), [])
        testlocal_840_path = os.path.join(os.path.dirname(self.fixture_path), "HED_testlocal_2.1.0.xml")
        sv_840 = self._validator(schema.load_schema(testlocal_840_path))
        self.assertFalse(sv_840._redundant_unit_check_applies())

    def test_unpartnered_library_is_checked(self):
        """An unpartnered library has no standard version, so the check always runs."""
        sv = self._validator(schema.load_schema(self.unpart_path))
        self.assertTrue(sv._redundant_unit_check_applies())
        self.assertEqual(sv.check_redundant_units(), [])
        # The same fixture re-headed as an unpartnered library reports its uV.
        with open(self.fixture_path, encoding="utf-8") as fp:
            text = fp.read().replace('HED version="8.5.0"', 'HED version="1.0.0" library="testredundant"', 1)
        sv_redundant = self._validator(schema.from_string(text, ".mediawiki"))
        self.assertTrue(sv_redundant._redundant_unit_check_applies())
        issues = sv_redundant.check_redundant_units()
        self.assertEqual([i["code"] for i in issues], ["SCHEMA_DUPLICATE_NODE"])


class TestDomainRangeConstants(unittest.TestCase):
    """Verify the domain/range constant mappings are consistent."""

    def test_domain_to_section_covers_content_sections(self):
        """DOMAIN_TO_SECTION should map all 5 content sections."""
        self.assertEqual(len(DOMAIN_TO_SECTION), 5)
        self.assertEqual(set(DOMAIN_TO_SECTION.values()), CONTENT_SECTIONS)

    def test_section_to_domain_is_reverse(self):
        """SECTION_TO_DOMAIN should be the exact reverse of DOMAIN_TO_SECTION."""
        for domain, section in DOMAIN_TO_SECTION.items():
            self.assertEqual(SECTION_TO_DOMAIN[section], domain)

    def test_content_sections_excludes_attributes_and_properties(self):
        """Content sections should not include Attributes or Properties."""
        self.assertNotIn(HedSectionKey.Attributes, CONTENT_SECTIONS)
        self.assertNotIn(HedSectionKey.Properties, CONTENT_SECTIONS)


class TestDomainRangeValidation(unittest.TestCase):
    """Test that domain and range checking works correctly on real schemas."""

    @classmethod
    def setUpClass(cls):
        cls.schema = schema.load_schema_version("8.4.0")

    def test_all_attributes_have_range(self):
        """Every attribute definition in the schema should have exactly one range property."""
        range_keys = {
            HedKey.BoolRange,
            HedKey.TagRange,
            HedKey.NumericRange,
            HedKey.StringRange,
            HedKey.UnitClassRange,
            HedKey.UnitRange,
            HedKey.ValueClassRange,
        }
        for attr_name, attr_entry in self.schema.attributes.items():
            ranges_found = [r for r in range_keys if attr_entry.has_attribute(r)]
            self.assertEqual(
                len(ranges_found),
                1,
                f"Attribute '{attr_name}' has {len(ranges_found)} range properties (expected 1): {ranges_found}",
            )

    def test_all_attributes_have_domain(self):
        """Every attribute definition should have at least one domain property."""
        domain_keys = set(DOMAIN_TO_SECTION.keys()) | {HedKey.ElementDomain}
        for attr_name, attr_entry in self.schema.attributes.items():
            domains_found = [d for d in domain_keys if attr_entry.has_attribute(d)]
            self.assertGreater(len(domains_found), 0, f"Attribute '{attr_name}' has no domain property")

    def test_range_validator_keys_match_schema(self):
        """The range validator dict should cover all range properties in the schema."""
        from hed.schema.schema_validation.compliance import SchemaValidator

        range_keys_in_validator = set(SchemaValidator._range_validators.keys())
        range_keys = {
            HedKey.BoolRange,
            HedKey.TagRange,
            HedKey.NumericRange,
            HedKey.StringRange,
            HedKey.UnitClassRange,
            HedKey.UnitRange,
            HedKey.ValueClassRange,
        }
        self.assertEqual(range_keys_in_validator, range_keys)

    def test_no_issues_on_840(self):
        """8.4.0 is clean: its bare-term annotations are below the 8.5.0 gate on the grammar."""
        issues = self.schema.check_compliance()
        # Event carries "ncit:C25499" and "rdfs:comment ..." with no External annotations rows for
        # either, but the annotation grammar starts at 8.5.0, so neither is reported.
        self.assertEqual(list(issues), [], f"Got: {issues}")

    def test_build_validators_uses_range(self):
        """_build_validators should pull range validators from attribute definitions."""
        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_validation.compliance import SchemaValidator

        sv = SchemaValidator(self.schema, ErrorHandler())
        # suggestedTag has tagRange — should include item_exists_check
        validators = sv._build_validators(HedKey.SuggestedTag)
        func_names = [getattr(v, "__name__", None) or getattr(v, "func", lambda: None).__name__ for v in validators]
        self.assertIn("item_exists_check", func_names)

    def test_build_validators_includes_semantic(self):
        """_build_validators should include semantic validators for known attributes."""
        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_validation.compliance import SchemaValidator

        sv = SchemaValidator(self.schema, ErrorHandler())
        validators = sv._build_validators(HedKey.TakesValue)
        func_names = [getattr(v, "__name__", None) or getattr(v, "func", lambda: None).__name__ for v in validators]
        self.assertIn("tag_is_placeholder_check", func_names)

    def test_build_validators_includes_hedid(self):
        """_build_validators should include the HedID validator for hedId."""
        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_validation.compliance import SchemaValidator

        sv = SchemaValidator(self.schema, ErrorHandler())
        validators = sv._build_validators(HedKey.HedID)
        func_names = [getattr(v, "__name__", None) or getattr(v, "func", lambda: None).__name__ for v in validators]
        self.assertIn("verify_tag_id", func_names)

    def test_build_validators_always_checks_deprecated(self):
        """Every attribute should always get the attribute_is_deprecated check."""
        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_validation.compliance import SchemaValidator

        sv = SchemaValidator(self.schema, ErrorHandler())
        for attr_name in list(self.schema.attributes.keys())[:5]:
            validators = sv._build_validators(attr_name)
            func_names = [getattr(v, "__name__", None) for v in validators]
            self.assertIn("attribute_is_deprecated", func_names, f"Attribute '{attr_name}' missing deprecated check")


class TestLibrarySchemaCompliance(unittest.TestCase):
    """Test compliance checking on library/unpartitioned test schemas."""

    def test_testunpart_compliance(self):
        """HED_testunpart_1.0.0 should only have a prerelease warning."""
        schema_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/schema_tests/HED_testunpart_1.0.0.mediawiki"
        )
        hed_schema = schema.load_schema(schema_path)
        issues = hed_schema.check_compliance()
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["code"], "SCHEMA_PRERELEASE_VERSION_USED")

    def test_testlocal_compliance(self):
        """HED_testlocal_4.0.0 should have only its library prerelease warning."""
        schema_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/schema_tests/test_merge/HED_testlocal_4.0.0.mediawiki"
        )
        hed_schema = schema.load_schema(schema_path)
        issues = hed_schema.check_compliance()
        prerelease_issues = [i for i in issues if i["code"] == "SCHEMA_PRERELEASE_VERSION_USED"]
        # Expect exactly 1 prerelease issue, for the library version; its partner 8.5.0 is released
        # (see hed/schema/schema_validation/compliance.py:199-224)
        self.assertEqual(len(prerelease_issues), 1)
        # The merged fixture carries the Prefixes, External annotations, and Sources rows that its
        # annotations need, so the prerelease warning is the whole list.
        self.assertEqual([i["code"] for i in issues], ["SCHEMA_PRERELEASE_VERSION_USED"], f"Got: {issues}")

    def test_testunpart_no_unknown_attributes(self):
        """After loading, no entries in testunpart should have stale _unknown_attributes."""
        schema_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/schema_tests/HED_testunpart_1.0.0.mediawiki"
        )
        hed_schema = schema.load_schema(schema_path)
        for section in hed_schema._sections.values():
            for entry in section.all_entries:
                self.assertFalse(
                    entry._unknown_attributes,
                    f"{section.section_key.name}/{entry.name} has stale _unknown_attributes: {entry._unknown_attributes}",
                )


class TestLibraryPartnerRules(unittest.TestCase):
    """check_library_partner_rules: the SCHEMA_LIBRARY_INVALID rules for a library's Properties section and for
    reserved, and the inLibrary stamp that only unmerged partnered libraries receive.

    The fixtures are the hed-tests SCHEMA_LIBRARY_INVALID cases, trimmed; the partner is HED 8.4.0.
    """

    HEADER_UNMERGED = 'HED version="1.0.0" library="testconflict" withStandard="8.4.0" unmerged="True"'
    HEADER_MERGED = 'HED version="1.0.0" library="testconflict" withStandard="8.4.0"'
    HEADER_UNPARTNERED = 'HED version="1.0.0" library="testconflict"'
    WIKI = "'''"
    # The 8.4.0 items that the reduced merged schemas hold, without the attributes that those schemas do not define.
    EVENT_840 = (
        "'''Event''' <nowiki>[Something that happens at a given time and (typically) place. Elements of this tag "
        "subtree designate the general category in which an event falls.]</nowiki>"
    )
    IN_LIBRARY_840 = (
        "* inLibrary <nowiki>{elementDomain, stringRange} [The named library schema that this schema element is from. "
        "This attribute is added by tools when a library schema is merged into its partnered standard schema.]</nowiki>"
    )
    SUGGESTED_TAG_840 = (
        "* suggestedTag <nowiki>{tagDomain, tagRange} [A tag that is often associated with this tag. This attribute is "
        "used by tagging tools to provide tagging suggestions.]</nowiki>"
    )

    @classmethod
    def setUpClass(cls):
        # The partner's Properties section, written back as mediawiki rows: name and description (hedId is
        # tool bookkeeping and is not compared).
        partner = schema.load_schema_version("8.4.0")
        cls.PROPERTIES_840 = [
            f"* {entry.name} <nowiki>[{entry.description}]</nowiki>" for entry in partner.properties.all_entries
        ]

    @classmethod
    def schema_from(cls, header, tags, properties, attributes=None):
        w = cls.WIKI
        lines = [header, f"{w}Prologue{w}", "!# start schema", *tags, "!# end schema"]
        lines += [f"{w}Unit classes{w}", f"{w}Unit modifiers{w}", f"{w}Value classes{w}", f"{w}Schema attributes{w}"]
        lines += attributes or []
        lines += [f"{w}Properties{w}", *properties, f"{w}Epilogue{w}"]
        lines += [f"{w}Sources{w}", f"{w}Prefixes{w}", f"{w}External annotations{w}", "!# end hed"]
        return schema.from_string("\n".join(lines), schema_format=".mediawiki")

    @classmethod
    def tag(cls, text):
        return f"{cls.WIKI}{text}{cls.WIKI}"

    @classmethod
    def standard_path(cls, name, attributes=""):
        """Return the mediawiki lines of an 8.4.0 tag and its ancestors, with the given attributes on the tag."""
        tags = schema.load_schema_version("8.4.0").tags
        lines = []
        for level, term in enumerate(tags[name].name.split("/")):
            start = f"{'*' * level} {term}" if level else cls.tag(term)
            lines.append(f"{start} <nowiki>{attributes if term == name else ''}[{tags[term].description}]</nowiki>")
        return lines

    @staticmethod
    def library_issues(hed_schema):
        return [i for i in hed_schema.check_compliance() if i["code"] == "SCHEMA_LIBRARY_INVALID"]

    def test_unmerged_library_declaring_a_property(self):
        hed_schema = self.schema_from(self.HEADER_UNMERGED, [self.tag("NewTag") + " {rooted=Event}"], ["* boolRange"])
        messages = [i["message"] for i in self.library_issues(hed_schema)]
        self.assertTrue(
            any("Property 'boolRange' is declared by library 'testconflict'" in m for m in messages), messages
        )
        self.assertTrue(any("an unmerged partnered library has an empty Properties section" in m for m in messages))

    def test_partner_earlier_than_8_2_0(self):
        # Issue #1523: the cause is reported first; the issues an old partner brings with it follow.
        header = self.HEADER_UNMERGED.replace('withStandard="8.4.0"', 'withStandard="8.1.0"')
        hed_schema = self.schema_from(header, [self.tag("NewTag")], [])
        issues = hed_schema.check_compliance()
        library_issues = [i for i in issues if i["code"] == "SCHEMA_LIBRARY_INVALID"]
        self.assertEqual(len(library_issues), 1)
        self.assertIs(issues[0], library_issues[0])
        self.assertIn("partnered with HED 8.1.0, which is earlier than 8.2.0", issues[0]["message"])

    def test_partner_8_2_0_not_reported(self):
        header = self.HEADER_UNMERGED.replace('withStandard="8.4.0"', 'withStandard="8.2.0"')
        hed_schema = self.schema_from(header, [self.tag("NewTag") + " {rooted=Event}"], [])
        self.assertEqual(self.library_issues(hed_schema), [])

    def test_unmerged_library_with_empty_properties_is_clean(self):
        hed_schema = self.schema_from(self.HEADER_UNMERGED, [self.tag("NewTag") + " {rooted=Event}"], [])
        self.assertEqual(self.library_issues(hed_schema), [])

    def _merged(self, properties):
        tags = [
            self.EVENT_840,
            "* Rooted-tag <nowiki>{rooted=Event, inLibrary=testconflict}[A library subtree rooted under Event.]</nowiki>",
        ]
        attributes = [self.IN_LIBRARY_840]
        return self.schema_from(self.HEADER_MERGED, tags, properties, attributes)

    def test_merged_library_properties_equal_to_the_partner_are_clean(self):
        self.assertEqual(self.library_issues(self._merged(self.PROPERTIES_840)), [])

    def test_merged_library_property_with_a_different_description(self):
        shorter = "* boolRange <nowiki>[This schema attribute's value can be true or false.]</nowiki>"
        properties = [shorter if p.startswith("* boolRange") else p for p in self.PROPERTIES_840]
        issues = self.library_issues(self._merged(properties))
        self.assertEqual(len(issues), 1)
        self.assertIn(
            "Property 'boolRange' of library 'testconflict', merged with HED 8.4.0, has a different description",
            issues[0]["message"],
        )
        self.assertIn("identical to its partner", issues[0]["message"])

    def test_merged_library_missing_and_extra_properties(self):
        properties = [p for p in self.PROPERTIES_840 if not p.startswith("* tagRange")]
        properties.append("* extraRange <nowiki>[Not a partner property.]</nowiki>")
        messages = sorted(i["message"] for i in self.library_issues(self._merged(properties)))
        self.assertEqual(len(messages), 2, messages)
        self.assertIn(
            "Property 'extraRange' of library 'testconflict', merged with HED 8.4.0, is not a property", messages[0]
        )
        self.assertIn("Property 'tagRange' of library 'testconflict', merged with HED 8.4.0, is missing", messages[1])

    def _merged_messages(self, tags, attributes=()):
        """Load a reduced merged schema (it must load) and return its SCHEMA_LIBRARY_INVALID messages."""
        attributes = [self.IN_LIBRARY_840, *attributes]
        hed_schema = self.schema_from(self.HEADER_MERGED, tags, self.PROPERTIES_840, attributes)
        return [i["message"] for i in self.library_issues(hed_schema)]

    def test_merged_library_with_unchanged_standard_items(self):
        # Most standard items are left out, and so are the definitions of hedId, annotation and suggestedTag, which
        # Event has in 8.4.0: neither is a changed item.
        self.assertEqual(self._merged_messages([self.EVENT_840]), [])

    def test_merged_library_with_a_changed_description_loads_and_is_reported(self):
        hed_schema = self.schema_from(
            self.HEADER_MERGED,
            [self.tag("Event") + " <nowiki>[Another description.]</nowiki>"],
            self.PROPERTIES_840,
            [self.IN_LIBRARY_840],
        )
        self.assertEqual(hed_schema.tags["Event"].description, "Another description.")
        self.assertEqual(hed_schema.load_issues, [])
        self.assertEqual(
            [i["message"] for i in self.library_issues(hed_schema)],
            [
                "The standard schema tag 'Event' has a different description in merged library schema "
                "'testconflict_1.0.0' than in its standard schema partner '8.4.0'."
            ],
        )

    def test_merged_library_with_changed_attributes(self):
        # The file defines suggestedTag, so an Event without its suggestedTag or with another one is changed.
        for event in (self.EVENT_840, self.EVENT_840.replace("<nowiki>", "<nowiki>{suggestedTag=Event}")):
            messages = self._merged_messages([event], [self.SUGGESTED_TAG_840])
            self.assertEqual(len(messages), 1, messages)
            self.assertIn("The standard schema tag 'Event' has different attributes (suggestedTag)", messages[0])
        # A schema attribute is an item too; this one lacks its tagRange property.
        changed = self.SUGGESTED_TAG_840.replace("tagDomain, tagRange", "tagDomain")
        event = self.EVENT_840.replace("<nowiki>", "<nowiki>{suggestedTag=Task-property}")
        messages = self._merged_messages([event], [changed])
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("schema attribute 'suggestedTag' has different attributes (tagRange)", messages[0])

    def test_merged_library_with_a_tag_the_partner_lacks(self):
        messages = self._merged_messages([self.EVENT_840, "* Not-in-partner <nowiki>[No inLibrary.]</nowiki>"])
        self.assertEqual(
            messages,
            [
                "The tag 'Not-in-partner' of merged library schema 'testconflict_1.0.0' has no inLibrary attribute, but "
                "its standard schema partner '8.4.0' has no such tag."
            ],
        )

    def test_merged_library_with_a_standard_tag_under_another_parent(self):
        partner = schema.load_schema_version("8.4.0")
        item = f"* Item <nowiki>[{partner.tags['Item'].description}]</nowiki>"
        messages = self._merged_messages([self.EVENT_840, item])
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("The standard schema tag 'Item' has a different parent", messages[0])

    def test_merged_library_with_a_respelled_standard_tag_is_reported_once(self):
        messages = self._merged_messages([self.EVENT_840.replace("Event'''", "EVENT'''")])
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("The standard schema tag 'Event' is written 'EVENT'", messages[0])

    def test_reserved_in_a_partnered_library(self):
        hed_schema = self.schema_from(self.HEADER_UNMERGED, [self.tag("NewTag") + " <nowiki>{reserved}</nowiki>"], [])
        issues = self.library_issues(hed_schema)
        self.assertEqual(len(issues), 1)
        self.assertIn(
            "'NewTag' in the Tags section of library 'testconflict' uses the reserved attribute", issues[0]["message"]
        )
        self.assertIn("uses the reserved attribute", issues[0]["message"])

    def test_unpartnered_library_may_declare_properties(self):
        hed_schema = self.schema_from(self.HEADER_UNPARTNERED, [self.tag("NewTag")], ["* boolProperty"])
        issues = hed_schema.check_compliance()
        self.assertEqual([i["code"] for i in issues], ["SCHEMA_PRERELEASE_VERSION_USED"], issues)
        # An unpartnered library's entries carry no inLibrary stamp: there is no partner to be told apart from.
        self.assertFalse(hed_schema.tags["NewTag"].has_attribute("inLibrary"))
        self.assertFalse(hed_schema.properties["boolProperty"].has_attribute("inLibrary"))

    def test_reserved_in_an_unpartnered_library(self):
        # SCHEMA_LIBRARY_INVALID: no library schema, partnered or not, may carry reserved.
        hed_schema = self.schema_from(
            self.HEADER_UNPARTNERED,
            [self.tag("NewTag") + " <nowiki>{reserved}</nowiki>"],
            ["* boolProperty"],
            ["* reserved <nowiki>{boolProperty}</nowiki>"],
        )
        issues = self.library_issues(hed_schema)
        self.assertEqual(len(issues), 1, issues)
        self.assertIn(
            "'NewTag' in the Tags section of library 'testconflict' uses the reserved attribute", issues[0]["message"]
        )
        self.assertIn("uses the reserved attribute", issues[0]["message"])

    def test_reserved_on_an_own_element_of_a_merged_file(self):
        # In a merged file the library's own elements are those with inLibrary; the partner's keep reserved.
        tags = [
            self.EVENT_840,
            "* Rooted-tag <nowiki>{rooted=Event, inLibrary=testconflict, reserved}[A library subtree.]</nowiki>",
            *self.standard_path("Def", "{reserved}"),
        ]
        attributes = [self.IN_LIBRARY_840]
        hed_schema = self.schema_from(self.HEADER_MERGED, tags, self.PROPERTIES_840, attributes)
        self.assertEqual(hed_schema.unmerged_libraries, frozenset())
        messages = [i["message"] for i in self.library_issues(hed_schema)]
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("'Event/Rooted-tag' in the Tags section of library 'testconflict'", messages[0])
        self.assertIn("uses the reserved attribute", messages[0])

    def test_unpartnered_library_tag_with_a_reserved_name(self):
        # Structural names come from reserved_tags.json (rows and valueForms), the other ten from the spec list.
        tags = [self.tag("Onset"), self.tag("Def"), self.tag("Task"), self.tag("Ordinary-tag")]
        messages = sorted(
            i["message"] for i in self.library_issues(self.schema_from(self.HEADER_UNPARTNERED, tags, []))
        )
        self.assertEqual(len(messages), 3, messages)
        for name, message in zip(["Def", "Onset", "Task"], messages, strict=True):
            self.assertIn(f"Library 'testconflict' defines the tag '{name}'", message)
            self.assertIn("whose name is a reserved tag", message)

    def test_reserved_name_in_another_case(self):
        # Tag names match without regard to case, so 'task' and 'ONSET' are the reserved tags too.
        tags = [self.tag("task"), self.tag("ONSET"), self.tag("Ordinary-tag")]
        messages = sorted(
            i["message"] for i in self.library_issues(self.schema_from(self.HEADER_UNPARTNERED, tags, []))
        )
        self.assertEqual(len(messages), 2, messages)
        self.assertIn("defines the tag 'ONSET'", messages[0])
        self.assertIn("defines the tag 'task'", messages[1])

    def test_own_tag_of_a_merged_file_with_a_reserved_name(self):
        tags = [
            self.EVENT_840,
            "* Task <nowiki>{rooted=Event, inLibrary=testconflict}[A library tag with a reserved name.]</nowiki>",
        ]
        attributes = [self.IN_LIBRARY_840]
        hed_schema = self.schema_from(self.HEADER_MERGED, tags, self.PROPERTIES_840, attributes)
        messages = [i["message"] for i in self.library_issues(hed_schema)]
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("defines the tag 'Task'", messages[0])
        self.assertIn("whose name is a reserved tag", messages[0])

    def test_unmerged_library_rooted_under_a_reserved_tag(self):
        hed_schema = self.schema_from(self.HEADER_UNMERGED, [self.tag("NewTag") + " {rooted=Onset}"], [])
        messages = [i["message"] for i in self.library_issues(hed_schema)]
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("Library 'testconflict' places 'NewTag' under the reserved tag 'Onset'", messages[0])
        self.assertIn("under the reserved tag", messages[0])

    def test_merged_library_node_under_a_reserved_tag(self):
        onset = self.standard_path("Onset")
        tags = [
            *onset,
            "*" * len(onset)
            + " Library-child <nowiki>{inLibrary=testconflict}[A library node under a reserved tag.]</nowiki>",
        ]
        attributes = [self.IN_LIBRARY_840]
        hed_schema = self.schema_from(self.HEADER_MERGED, tags, self.PROPERTIES_840, attributes)
        messages = [i["message"] for i in self.library_issues(hed_schema)]
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("places 'Library-child' under the reserved tag 'Onset'", messages[0])

    def test_unmerged_library_rooted_under_a_reserved_tag_in_another_case(self):
        hed_schema = self.schema_from(self.HEADER_UNMERGED, [self.tag("NewTag") + " {rooted=onset}"], [])
        messages = [i["message"] for i in self.library_issues(hed_schema)]
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("under the reserved tag", messages[0])

    def test_unmerged_library_rooted_under_an_ordinary_tag_is_clean(self):
        hed_schema = self.schema_from(self.HEADER_UNMERGED, [self.tag("NewTag") + " {rooted=Event}"], [])
        self.assertEqual(self.library_issues(hed_schema), [])

    def test_merged_file_property_carrying_in_library_is_an_extra_property(self):
        # In a merged file an inLibrary property is not a declared property (that is the
        # unmerged form); it is an extra property.
        properties = self.PROPERTIES_840 + [
            "* extraRange <nowiki>{inLibrary=testconflict}[Not a partner property.]</nowiki>"
        ]
        issues = self.library_issues(self._merged(properties))
        self.assertEqual(len(issues), 1, issues)
        self.assertIn(
            "Property 'extraRange' of library 'testconflict', merged with HED 8.4.0, is not a property",
            issues[0]["message"],
        )
        self.assertNotIn("is declared by library", issues[0]["message"])

    def test_unmerged_libraries_records_the_source_form(self):
        unmerged = self.schema_from(self.HEADER_UNMERGED, [self.tag("NewTag") + " {rooted=Event}"], [])
        self.assertEqual(unmerged.unmerged_libraries, frozenset({"testconflict"}))
        self.assertTrue(unmerged.merged, "after loading, the combined schema's header reads as merged")
        self.assertEqual(self._merged(self.PROPERTIES_840).unmerged_libraries, frozenset())
        unpartnered = self.schema_from(self.HEADER_UNPARTNERED, [self.tag("NewTag")], [])
        self.assertEqual(unpartnered.unmerged_libraries, frozenset())
        self.assertEqual(schema.load_schema_version("8.4.0").unmerged_libraries, frozenset())

    def test_unmerged_partnered_library_entries_are_stamped(self):
        hed_schema = self.schema_from(self.HEADER_UNMERGED, [self.tag("NewTag") + " {rooted=Event}"], [])
        self.assertEqual(hed_schema.tags["NewTag"].attributes.get("inLibrary"), "testconflict")


class TestReservedTagsFile(unittest.TestCase):
    """check_reserved_tags_file: a standard schema agrees with reserved_tags.json (SCHEMA_RESERVED_INVALID).

    The fixtures are the bundled HED8.4.0.xml with one change each.
    """

    ONSET = (
        "<name>Onset</name>\n"
        "                     <description>Marks the start of an ongoing event of temporal extent.</description>"
    )
    ONSET_TOP_LEVEL = "\n                     <attribute>\n                        <name>topLevelTagGroup</name>\n                     </attribute>"
    TASK = (
        "<name>Task</name>\n"
        "               <description>An assigned piece of work, usually with a time allotment. A tag used to "
        "indicate a linkage the structured activities performed as part of the experiment.</description>"
    )
    TASK_RESERVED = "\n               <attribute>\n                  <name>reserved</name>\n               </attribute>"

    @classmethod
    def setUpClass(cls):
        path = os.path.join(os.path.dirname(schema.__file__), "schema_data", "HED8.4.0.xml")
        with open(path, encoding="utf-8") as file:
            cls.xml_840 = file.read()

    @staticmethod
    def reserved_messages(hed_schema):
        return sorted(i["message"] for i in hed_schema.check_compliance() if i["code"] == "SCHEMA_RESERVED_INVALID")

    def modified(self, old, new):
        self.assertEqual(self.xml_840.count(old), 1, old)
        return schema.from_string(self.xml_840.replace(old, new), schema_format=".xml")

    def test_released_standard_schemas_pass(self):
        for version in ["8.0.0", "8.1.0", "8.2.0", "8.3.0", "8.4.0", "8.5.0"]:
            with self.subTest(version=version):
                self.assertEqual(self.reserved_messages(schema.load_schema_version(version)), [])

    def test_row_tag_missing(self):
        messages = self.reserved_messages(self.modified("<name>Inset</name>", "<name>Inbetween</name>"))
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("Standard schema 8.4.0 does not define 'Inset'", messages[0])
        self.assertIn("does not define", messages[0])

    def test_row_tag_without_top_level_tag_group(self):
        messages = self.reserved_messages(self.modified(self.ONSET + self.ONSET_TOP_LEVEL, self.ONSET))
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("'Onset' lacks the topLevelTagGroup attribute", messages[0])

    def test_organizational_tag_without_reserved(self):
        messages = self.reserved_messages(self.modified(self.TASK + self.TASK_RESERVED, self.TASK))
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("'Task' lacks the reserved attribute", messages[0])

    def test_reserved_tag_with_a_child(self):
        child = "\n<node><name>Onset-detail</name><description>Not allowed.</description></node>"
        messages = self.reserved_messages(self.modified(self.ONSET, self.ONSET + child))
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("The reserved tag 'Onset' has the child 'Onset-detail'", messages[0])
        self.assertIn("has the child", messages[0])

    def test_reserved_tag_in_another_case_with_a_child_in_8_1_0(self):
        # 8.1.0 carries no reserved attribute, so the parent is found by name. A standard file that writes a reserved
        # tag in other case is loaded with the spelling of reserved_tags.json, which the message then uses.
        path = os.path.join(os.path.dirname(schema.__file__), "schema_data", "HED8.1.0.xml")
        with open(path, encoding="utf-8") as file:
            xml_810 = file.read()
        self.assertEqual(xml_810.count("<name>Onset</name>"), 1)
        child = "<node><name>Onset-detail</name><description>Not allowed.</description></node>"
        hed_schema = schema.from_string(
            xml_810.replace("<name>Onset</name>", "<name>ONSET</name>" + child), schema_format=".xml"
        )
        messages = self.reserved_messages(hed_schema)
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("The reserved tag 'Onset' has the child 'Onset-detail'", messages[0])
        self.assertIn("has the child", messages[0])

    def test_version_below_8_0_0_is_not_checked(self):
        # The file applies to standard schemas >= 8.0.0; a fragment below that is not checked.
        w = "'''"
        lines = ['HED version="1.0.0"', f"{w}Prologue{w}", "!# start schema", f"{w}Event{w}", "!# end schema"]
        lines += [f"{w}{name}{w}" for name in ("Unit classes", "Unit modifiers", "Value classes", "Schema attributes")]
        lines += [f"{w}Properties{w}", f"{w}Epilogue{w}", "!# end hed"]
        hed_schema = schema.from_string("\n".join(lines), schema_format=".mediawiki")
        self.assertEqual(self.reserved_messages(hed_schema), [])


class TestExtrasColumnsCompliance(unittest.TestCase):
    """Tests for the check_extras_columns compliance check."""

    @classmethod
    def setUpClass(cls):
        cls.schema_84 = schema.load_schema_version("8.4.0")
        cls.testlocal_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)),
            "../data/schema_tests/test_merge/HED_testlocal_4.0.0.mediawiki",
        )
        cls.testlocal_schema = schema.load_schema(cls.testlocal_path)

    def test_no_missing_values_840(self):
        """8.4.0 extras should have no empty values."""
        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_validation.compliance import SchemaValidator

        sv = SchemaValidator(self.schema_84, ErrorHandler())
        issues = sv.check_extras_columns()
        val_issues = [i for i in issues if i["code"] == "SCHEMA_MISSING_EXTRA"]
        self.assertEqual(len(val_issues), 0, f"Empty values: {val_issues}")

    def test_no_missing_values_testlocal(self):
        """testlocal 4.0.0 extras should have no empty values."""
        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_validation.compliance import SchemaValidator

        sv = SchemaValidator(self.testlocal_schema, ErrorHandler())
        issues = sv.check_extras_columns()
        val_issues = [i for i in issues if i["code"] == "SCHEMA_MISSING_EXTRA"]
        self.assertEqual(len(val_issues), 0, f"Empty values: {val_issues}")

    def test_detects_empty_value(self):
        """Should detect empty cells in extras DataFrames."""
        import copy

        import pandas as pd

        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_io.df_constants import SOURCES_KEY
        from hed.schema.schema_validation.compliance import SchemaValidator

        test_schema = copy.copy(self.schema_84)
        test_schema.extras = dict(self.schema_84.extras)
        test_schema.extras[SOURCES_KEY] = pd.DataFrame(
            {
                "source": ["TestSource", ""],
                "link": ["https://example.com", "https://other.com"],
                "description": ["A test source", "Missing source name"],
            }
        )
        sv = SchemaValidator(test_schema, ErrorHandler())
        issues = sv.check_extras_columns()
        val_issues = [i for i in issues if i["code"] == "SCHEMA_MISSING_EXTRA"]
        self.assertGreater(len(val_issues), 0, "Should detect empty source name")

    def test_detects_nan_value(self):
        """Should detect NaN cells in extras DataFrames."""
        import copy

        import numpy as np
        import pandas as pd

        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_io.df_constants import PREFIXES_KEY
        from hed.schema.schema_validation.compliance import SchemaValidator

        test_schema = copy.copy(self.schema_84)
        test_schema.extras = dict(self.schema_84.extras)
        test_schema.extras[PREFIXES_KEY] = pd.DataFrame(
            {
                "prefix": ["test:"],
                "namespace": [np.nan],
                "description": ["A test prefix"],
            }
        )
        sv = SchemaValidator(test_schema, ErrorHandler())
        issues = sv.check_extras_columns()
        val_issues = [i for i in issues if i["code"] == "SCHEMA_MISSING_EXTRA"]
        self.assertEqual(len(val_issues), 1)
        self.assertIn("namespace", val_issues[0]["message"])

    def test_empty_extras_no_issues(self):
        """An empty extras dict should produce no issues."""
        import copy

        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_validation.compliance import SchemaValidator

        test_schema = copy.copy(self.schema_84)
        test_schema.extras = {}
        sv = SchemaValidator(test_schema, ErrorHandler())
        issues = sv.check_extras_columns()
        self.assertEqual(len(issues), 0)

    def test_summary_includes_extras_check(self):
        """Compliance summary should include the extras_columns check."""
        issues = self.schema_84.check_compliance()
        check_names = [c["name"] for c in issues.compliance_summary.check_results]
        self.assertIn("extras_columns", check_names)


class TestAnnotationAttributeCompliance(unittest.TestCase):
    """Tests for the check_annotation_attribute_values compliance check."""

    @classmethod
    def setUpClass(cls):
        cls.schema_84 = schema.load_schema_version("8.4.0")
        cls.testlocal_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)),
            "../data/schema_tests/test_merge/HED_testlocal_4.0.0.mediawiki",
        )
        cls.testlocal_schema = schema.load_schema(cls.testlocal_path)

    def test_annotation_check_gated_out_on_840(self):
        """8.4.0 carries bare terms (ncit:C25499, rdfs:comment) but predates the 8.5.0 grammar."""
        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_validation.compliance import SchemaValidator

        sv = SchemaValidator(self.schema_84, ErrorHandler())
        self.assertEqual(sv.check_annotation_attribute_values(), [])

    def test_annotation_gate_follows_partnered_standard_version(self):
        """testlocal 4.0.0 partners with 8.5.0 and is checked; an unpartnered library is not."""
        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_validation.compliance import SchemaValidator

        self.assertTrue(SchemaValidator(self.testlocal_schema, ErrorHandler())._annotation_check_applies())
        unpart_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/schema_tests/HED_testunpart_1.0.0.mediawiki"
        )
        unpart_schema = schema.load_schema(unpart_path)
        self.assertFalse(SchemaValidator(unpart_schema, ErrorHandler())._annotation_check_applies())

    def test_annotation_prefix_check(self):
        """Should detect when an annotation prefix is not in Prefixes."""
        import pandas as pd

        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.hed_schema_constants import HedSectionKey
        from hed.schema.schema_io.df_constants import PREFIXES_KEY
        from hed.schema.schema_validation.compliance import SchemaValidator

        test_schema = schema.load_schema(self.testlocal_path)
        test_schema.extras = dict(test_schema.extras)
        # Remove all prefixes so nothing is defined
        test_schema.extras[PREFIXES_KEY] = pd.DataFrame(columns=["prefix", "namespace", "description"])
        test_schema[HedSectionKey.Tags]["Event"].attributes["annotation"] = "rdfs:comment A note."
        sv = SchemaValidator(test_schema, ErrorHandler())
        issues = sv.check_annotation_attribute_values()
        prefix_issues = [i for i in issues if "is not in the Prefixes section" in i.get("message", "")]
        self.assertTrue(all(i["code"] == "SCHEMA_ANNOTATION_INVALID" for i in prefix_issues))
        self.assertGreater(len(prefix_issues), 0, "Should detect missing prefix when Prefixes is empty")

    def test_annotation_external_check(self):
        """Should detect when prefix:id is not in ExternalAnnotations."""
        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.hed_schema_constants import HedSectionKey
        from hed.schema.schema_validation.compliance import SchemaValidator

        test_schema = schema.load_schema(self.testlocal_path)
        test_schema[HedSectionKey.Tags]["Event"].attributes["annotation"] = "ncit:C25499"
        sv = SchemaValidator(test_schema, ErrorHandler())
        issues = sv.check_annotation_attribute_values()
        external_issues = [i for i in issues if "External annotations section" in i.get("message", "")]
        self.assertEqual(len(external_issues), 1, f"A bare term is not an External annotations row: {issues}")
        self.assertIn("skos:exactMatch ncit:C25499", external_issues[0]["message"])

    def test_valid_annotations_no_issues(self):
        """Annotations with valid prefix:id should produce no issues."""
        import pandas as pd

        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.schema_io import df_constants
        from hed.schema.schema_validation.compliance import SchemaValidator

        # Create a schema where all annotation values are properly defined
        test_schema = schema.load_schema(self.testlocal_path)
        test_schema.extras = dict(test_schema.extras)

        # Add ncit:C25499 and rdfs:comment to ExternalAnnotations
        ext_df = test_schema.extras[df_constants.EXTERNAL_ANNOTATION_KEY].copy()
        new_rows = pd.DataFrame(
            {
                "prefix": ["ncit:", "rdfs:"],
                "id": ["C25499", "comment"],
                "iri": ["http://ncit/C25499", "http://rdfs/comment"],
                "description": ["Event NCI concept", "RDF comment property"],
            }
        )
        test_schema.extras[df_constants.EXTERNAL_ANNOTATION_KEY] = pd.concat([ext_df, new_rows], ignore_index=True)

        sv = SchemaValidator(test_schema, ErrorHandler())
        issues = sv.check_annotation_attribute_values()
        self.assertEqual(len(issues), 0, f"All annotations should be valid but got: {issues}")

    def test_dc_source_check_valid(self):
        """dc:source annotations with valid source names should pass."""
        import pandas as pd

        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.hed_schema_constants import HedSectionKey
        from hed.schema.schema_io import df_constants
        from hed.schema.schema_validation.compliance import SchemaValidator

        test_schema = schema.load_schema(self.testlocal_path)
        test_schema.extras = dict(test_schema.extras)

        # Add ncit:C25499 and rdfs:comment to ExternalAnnotations
        ext_df = test_schema.extras[df_constants.EXTERNAL_ANNOTATION_KEY].copy()
        new_rows = pd.DataFrame(
            {
                "prefix": ["ncit:", "rdfs:"],
                "id": ["C25499", "comment"],
                "iri": ["http://ncit/C25499", "http://rdfs/comment"],
                "description": ["Event NCI concept", "RDF comment property"],
            }
        )
        test_schema.extras[df_constants.EXTERNAL_ANNOTATION_KEY] = pd.concat([ext_df, new_rows], ignore_index=True)

        # Set annotation to dc:source Wikipedia is great
        test_entry = test_schema[HedSectionKey.Tags]["Event"]
        test_entry.attributes["annotation"] = "dc:source Wikipedia is great"
        sv = SchemaValidator(test_schema, ErrorHandler())
        issues = sv.check_annotation_attribute_values()
        source_issues = [i for i in issues if "names no Sources row" in i.get("message", "")]
        self.assertEqual(len(source_issues), 0, f"Wikipedia is a valid source, should not fail: {source_issues}")

    def test_dc_source_check_invalid(self):
        """dc:source annotations with invalid source names should fail."""
        import pandas as pd

        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.hed_schema_constants import HedSectionKey
        from hed.schema.schema_io import df_constants
        from hed.schema.schema_validation.compliance import SchemaValidator

        test_schema = schema.load_schema(self.testlocal_path)
        test_schema.extras = dict(test_schema.extras)

        # Add ncit:C25499 and rdfs:comment to ExternalAnnotations
        ext_df = test_schema.extras[df_constants.EXTERNAL_ANNOTATION_KEY].copy()
        new_rows = pd.DataFrame(
            {
                "prefix": ["ncit:", "rdfs:"],
                "id": ["C25499", "comment"],
                "iri": ["http://ncit/C25499", "http://rdfs/comment"],
                "description": ["Event NCI concept", "RDF comment property"],
            }
        )
        test_schema.extras[df_constants.EXTERNAL_ANNOTATION_KEY] = pd.concat([ext_df, new_rows], ignore_index=True)

        # Set annotation with invalid source
        test_entry = test_schema[HedSectionKey.Tags]["Event"]
        test_entry.attributes["annotation"] = "dc:source NonExistentSource some details"

        sv = SchemaValidator(test_schema, ErrorHandler())
        issues = sv.check_annotation_attribute_values()
        source_issues = [i for i in issues if "names no Sources row" in i.get("message", "")]
        self.assertEqual(len(source_issues), 1, f"Should detect invalid source name: {issues}")

    def test_comma_separated_annotations(self):
        """Comma-separated annotation values should each be checked independently."""
        import pandas as pd

        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.hed_schema_constants import HedSectionKey
        from hed.schema.schema_io import df_constants
        from hed.schema.schema_validation.compliance import SchemaValidator

        test_schema = schema.load_schema(self.testlocal_path)
        test_schema.extras = dict(test_schema.extras)

        # Add ncit:C25499 and rdfs:comment to ExternalAnnotations
        ext_df = test_schema.extras[df_constants.EXTERNAL_ANNOTATION_KEY].copy()
        new_rows = pd.DataFrame(
            {
                "prefix": ["ncit:", "rdfs:"],
                "id": ["C25499", "comment"],
                "iri": ["http://ncit/C25499", "http://rdfs/comment"],
                "description": ["Event NCI concept", "RDF comment property"],
            }
        )
        test_schema.extras[df_constants.EXTERNAL_ANNOTATION_KEY] = pd.concat([ext_df, new_rows], ignore_index=True)

        # Set two annotations — one valid, one invalid
        test_entry = test_schema[HedSectionKey.Tags]["Event"]
        test_entry.attributes["annotation"] = "dc:source Wikipedia is great,badprefix:unknown"

        sv = SchemaValidator(test_schema, ErrorHandler())
        issues = sv.check_annotation_attribute_values()
        # badprefix: is not in prefixes, badprefix:unknown not in external annotations
        prefix_issues = [i for i in issues if "is not in the Prefixes section" in i.get("message", "")]
        self.assertGreater(len(prefix_issues), 0, "Should detect invalid prefix in second annotation")

    def test_summary_includes_annotation_check(self):
        """Compliance summary should include the annotation_attributes check."""
        issues = self.schema_84.check_compliance()
        check_names = [c["name"] for c in issues.compliance_summary.check_results]
        self.assertIn("annotation_attributes", check_names)

    def test_annotation_no_colon_detected(self):
        """An annotation value without a colon should be flagged."""
        from hed.errors.error_reporter import ErrorHandler
        from hed.schema.hed_schema_constants import HedSectionKey
        from hed.schema.schema_validation.compliance import SchemaValidator

        test_schema = schema.load_schema(self.testlocal_path)
        # Set annotation to a value with no colon
        test_entry = test_schema[HedSectionKey.Tags]["Event"]
        test_entry.attributes["annotation"] = "no_prefix_here"

        sv = SchemaValidator(test_schema, ErrorHandler())
        issues = sv.check_annotation_attribute_values()
        prefix_issues = [i for i in issues if "is not in the Prefixes section" in i.get("message", "")]
        self.assertGreater(len(prefix_issues), 0, "Should detect annotation with no prefix")


class TestAnnotationSourceLinkRule(unittest.TestCase):
    """Tests for rule R1: a dc:source value names a Sources row by name or by a URL under its link."""

    LINKS = {"https://fooddb.example.org", "http://purl.org/linguistics/gold"}
    SOURCES = {"FoodDB", "Original"}

    def test_normalize_link_drops_scheme_and_trailing_slash(self):
        self.assertEqual(SchemaValidator._normalize_link("https://fooddb.example.org/"), "fooddb.example.org")
        self.assertEqual(SchemaValidator._normalize_link("http://fooddb.example.org"), "fooddb.example.org")
        self.assertEqual(SchemaValidator._normalize_link("  https://fooddb.example.org//  "), "fooddb.example.org")

    def test_name_match(self):
        self.assertTrue(SchemaValidator._source_text_names_row("FoodDB fruit table", self.SOURCES, self.LINKS))
        self.assertTrue(SchemaValidator._source_text_names_row("Original", self.SOURCES, self.LINKS))

    def test_url_match_across_schemes(self):
        """A row's https link matches an http URL in the text and the other way round."""
        self.assertTrue(
            SchemaValidator._source_text_names_row(
                "Adapted from http://fooddb.example.org/apple", self.SOURCES, self.LINKS
            )
        )
        self.assertTrue(
            SchemaValidator._source_text_names_row("See https://purl.org/linguistics/gold", self.SOURCES, self.LINKS)
        )

    def test_url_match_trailing_slash_and_path(self):
        self.assertTrue(SchemaValidator._source_text_names_row("https://fooddb.example.org/", set(), self.LINKS))
        self.assertTrue(
            SchemaValidator._source_text_names_row("https://fooddb.example.org/fruit/apple.html", set(), self.LINKS)
        )

    def test_url_punctuation_is_stripped(self):
        self.assertTrue(
            SchemaValidator._source_text_names_row("Adapted from https://fooddb.example.org/apple.", set(), self.LINKS)
        )
        self.assertTrue(SchemaValidator._source_text_names_row("(https://fooddb.example.org/apple)", set(), self.LINKS))

    def test_unrelated_host_does_not_match(self):
        self.assertFalse(
            SchemaValidator._source_text_names_row(
                "Adapted from https://other.example.org/apple", self.SOURCES, self.LINKS
            )
        )

    def test_look_alike_host_does_not_match(self):
        """A host that merely starts with the link text is a different host (PR #1421 review)."""
        for text in (
            "See https://fooddb.example.org.evil/steal",
            "See https://fooddb.example.orgy/apple",
            "See https://fooddb.example.org-not-really/apple",
        ):
            with self.subTest(text=text):
                self.assertFalse(SchemaValidator._source_text_names_row(text, set(), self.LINKS), text)

    def test_link_boundaries_that_do_match(self):
        """The link itself, a path under it, and a query or fragment on it all name the row."""
        for text in (
            "https://fooddb.example.org",
            "https://fooddb.example.org/",
            "https://fooddb.example.org/fruit/apple",
            "https://fooddb.example.org?q=apple",
            "https://fooddb.example.org#apple",
        ):
            with self.subTest(text=text):
                self.assertTrue(SchemaValidator._source_text_names_row(text, set(), self.LINKS), text)

    def test_free_text_does_not_match(self):
        self.assertFalse(SchemaValidator._source_text_names_row("Somebody said so", self.SOURCES, self.LINKS))
        self.assertFalse(SchemaValidator._source_text_names_row("", self.SOURCES, self.LINKS))

    def test_no_links_defined(self):
        self.assertFalse(SchemaValidator._source_text_names_row("https://fooddb.example.org", self.SOURCES, set()))


class TestAnnotationPrefixNotationRule(unittest.TestCase):
    """An external term in an annotation value needs a defined prefix."""

    @classmethod
    def setUpClass(cls):
        cls.testlocal_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)),
            "../data/schema_tests/test_merge/HED_testlocal_4.0.0.mediawiki",
        )

    def _schema_with_mapping_rows(self):
        """Load testlocal 4.0.0 and give it the two SKOS mapping properties that 8.5.0 will carry."""
        import pandas as pd

        from hed.schema.schema_io import df_constants

        test_schema = schema.load_schema(self.testlocal_path)
        test_schema.extras = dict(test_schema.extras)
        ext_df = test_schema.extras[df_constants.EXTERNAL_ANNOTATION_KEY].copy()
        new_rows = pd.DataFrame(
            {
                "prefix": ["skos:", "skos:"],
                "id": ["exactMatch", "closeMatch"],
                "iri": [
                    "http://www.w3.org/2004/02/skos/core#exactMatch",
                    "http://www.w3.org/2004/02/skos/core#closeMatch",
                ],
                "description": ["Denotes the same concept.", "Denotes a close concept."],
            }
        )
        test_schema.extras[df_constants.EXTERNAL_ANNOTATION_KEY] = pd.concat([ext_df, new_rows], ignore_index=True)
        return test_schema

    def _issues_for(self, annotation):
        test_schema = self._schema_with_mapping_rows()
        test_schema[HedSectionKey.Tags]["Event"].attributes["annotation"] = annotation
        sv = SchemaValidator(test_schema, ErrorHandler())
        return sv.check_annotation_attribute_values()

    def test_is_prefix_notation(self):
        self.assertTrue(SchemaValidator._is_prefix_notation("foodonto:FOODON_00001234"))
        self.assertFalse(SchemaValidator._is_prefix_notation("C25499"))
        self.assertFalse(SchemaValidator._is_prefix_notation(""))
        self.assertFalse(SchemaValidator._is_prefix_notation("https://example.org/C25499"))
        self.assertFalse(SchemaValidator._is_prefix_notation("Adapted from https://example.org/x"))

    def test_prefix_with_no_term_is_not_prefix_notation(self):
        """A prefix on its own names no term, so it is not an external term (PR #1421 review)."""
        self.assertFalse(SchemaValidator._is_prefix_notation("foodonto:"))
        self.assertFalse(SchemaValidator._is_prefix_notation("foodonto: FOODON_00001234"))
        self.assertFalse(SchemaValidator._is_prefix_notation("   "))
        # Free text whose first word ends in a colon is not prefix notation either.
        self.assertFalse(SchemaValidator._is_prefix_notation("Note: the tag is deprecated."))

    def test_mapping_value_of_bare_prefix_is_reported(self):
        """skos:exactMatch foodonto: must fail even though foodonto: is a defined prefix."""
        for annotation in ("skos:exactMatch foodonto:", "skos:closeMatch foodonto:"):
            with self.subTest(annotation=annotation):
                issues = self._issues_for(annotation)
                self.assertEqual([i["code"] for i in issues], ["SCHEMA_ANNOTATION_INVALID"], annotation)
                self.assertIn("is not an external term in prefix notation", issues[0]["message"])

    def test_mapping_value_with_defined_prefix_passes(self):
        for annotation in ("skos:exactMatch foodonto:FOODON_00001234", "skos:closeMatch foodonto:FOODON_00001234"):
            with self.subTest(annotation=annotation):
                self.assertEqual(self._issues_for(annotation), [], annotation)

    def test_mapping_value_with_undefined_prefix_is_reported(self):
        issues = self._issues_for("skos:exactMatch nowhere:X1")
        self.assertEqual([i["code"] for i in issues], ["SCHEMA_ANNOTATION_INVALID"])
        self.assertIn("value 'nowhere:X1' has prefix 'nowhere:'", issues[0]["message"])

    def test_mapping_value_not_in_prefix_notation_is_reported(self):
        for annotation in ("skos:exactMatch C25499", "skos:closeMatch C25499"):
            with self.subTest(annotation=annotation):
                issues = self._issues_for(annotation)
                self.assertEqual([i["code"] for i in issues], ["SCHEMA_ANNOTATION_INVALID"], annotation)
                self.assertIn("is not an external term in prefix notation", issues[0]["message"])

    def test_mapping_value_that_is_a_bare_url_is_reported(self):
        issues = self._issues_for("skos:exactMatch https://example.org/C25499")
        self.assertEqual([i["code"] for i in issues], ["SCHEMA_ANNOTATION_INVALID"])
        self.assertIn("is not an external term in prefix notation", issues[0]["message"])

    def test_non_mapping_property_keeps_free_text(self):
        """Only a mapping property needs an external term in prefix notation; other values may be free text."""
        self.assertEqual(self._issues_for("rdfs:comment A note."), [])

    def test_non_mapping_property_still_checks_a_prefixed_value(self):
        issues = self._issues_for("rdfs:comment nowhere:X1")
        self.assertEqual([i["code"] for i in issues], ["SCHEMA_ANNOTATION_INVALID"])
        self.assertIn("value 'nowhere:X1' has prefix 'nowhere:'", issues[0]["message"])

    def test_dc_source_url_under_a_sources_link_passes(self):
        self.assertEqual(self._issues_for("dc:source Adapted from https://fooddb.example.org/apple"), [])

    def test_dc_source_url_under_no_link_is_reason_c(self):
        issues = self._issues_for("dc:source Adapted from https://other.example.org/apple")
        self.assertEqual([i["code"] for i in issues], ["SCHEMA_ANNOTATION_INVALID"])
        self.assertIn("names no Sources row", issues[0]["message"])


class TestUnitNameCase(unittest.TestCase):
    """Unit names are case-sensitive in a schema (SCHEMA_DUPLICATE_NODE)."""

    @staticmethod
    def _schema_text(class_a_units, class_b_units=()):
        lines = [
            'HED version="1.0.0" library="testunitcase"',
            "'''Prologue'''",
            "!# start schema",
            "'''Tag'''",
            "!# end schema",
            "'''Unit classes'''",
            f"* classAUnits {{defaultUnits={class_a_units[0]}}}",
        ]
        lines += [f"** {unit} {{SIUnit, conversionFactor=1.0}}" for unit in class_a_units]
        if class_b_units:
            lines.append(f"* classBUnits {{defaultUnits={class_b_units[0]}}}")
            lines += [f"** {unit} {{SIUnit, conversionFactor=1.0}}" for unit in class_b_units]
        lines += [
            "'''Unit modifiers'''",
            "'''Value classes'''",
            "'''Schema attributes'''",
            "* SIUnit {unitProperty}",
            "* conversionFactor {unitProperty}",
            "* defaultUnits {unitClassProperty}",
            "'''Properties'''",
            "* unitProperty",
            "* unitClassProperty",
            "'''Epilogue'''",
            "'''Sources'''",
            "'''Prefixes'''",
            "'''External annotations'''",
            "!# end hed",
        ]
        return "\n".join(lines)

    def _codes(self, class_a_units, class_b_units=()):
        hed_schema = schema.from_string(self._schema_text(class_a_units, class_b_units), ".mediawiki")
        # testunitcase is not a released library, so compliance always adds the prerelease warning.
        issues = hed_schema.check_compliance(check_for_warnings=True)
        return [i["code"] for i in issues if i["code"] != "SCHEMA_PRERELEASE_VERSION_USED"]

    def test_names_differing_in_case_in_one_class_are_allowed(self):
        self.assertEqual(self._codes(["volt", "Volt"]), [])

    def test_names_differing_in_case_in_two_classes_are_allowed(self):
        self.assertEqual(self._codes(["volt"], ["Volt"]), [])

    def test_same_name_twice_in_one_class_is_a_duplicate(self):
        self.assertEqual(self._codes(["volt", "volt"]), ["SCHEMA_DUPLICATE_NODE"])

    def test_same_name_in_two_classes_is_a_duplicate(self):
        self.assertEqual(self._codes(["volt"], ["volt"]), ["SCHEMA_DUPLICATE_NODE"])

    def test_unit_lookup_is_exact(self):
        hed_schema = schema.load_schema_version("8.4.0")
        self.assertEqual(hed_schema.units["hertz"].name, "hertz")
        self.assertIsNone(hed_schema.units["Hertz"])
        self.assertIsNone(hed_schema.units["hz"])
        both = schema.from_string(self._schema_text(["volt", "Volt"]), ".mediawiki")
        self.assertEqual(both.units["volt"].name, "volt")
        self.assertEqual(both.units["Volt"].name, "Volt")


class TestExternalAnnotationPrefix(unittest.TestCase):
    """SCHEMA_ANNOTATION_INVALID: an External annotations row whose prefix is not a Prefixes row."""

    @classmethod
    def setUpClass(cls):
        cls.testlocal_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)),
            "../data/schema_tests/test_merge/HED_testlocal_4.0.0.mediawiki",
        )

    def _issues_with_row(self, prefix):
        import pandas as pd

        from hed.schema.schema_io import df_constants

        test_schema = schema.load_schema(self.testlocal_path)
        test_schema.extras = dict(test_schema.extras)
        external = test_schema.extras[df_constants.EXTERNAL_ANNOTATION_KEY]
        row = dict.fromkeys(external.columns, "")
        row.update({df_constants.prefix: prefix, df_constants.id: "has_thing", "description": "A property."})
        test_schema.extras[df_constants.EXTERNAL_ANNOTATION_KEY] = pd.concat(
            [external, pd.DataFrame([row])], ignore_index=True
        )
        return SchemaValidator(test_schema, ErrorHandler()).check_annotation_attribute_values()

    def test_row_with_undefined_prefix_is_reported(self):
        issues = self._issues_with_row("nowhere:")
        self.assertEqual([i["code"] for i in issues], ["SCHEMA_ANNOTATION_INVALID"])
        self.assertIn("External annotations row 'nowhere:has_thing'", issues[0]["message"])
        self.assertEqual(issues[0]["severity"], ErrorSeverity.WARNING)

    def test_row_with_partner_prefix_is_accepted(self):
        # skos: is a Prefixes row of the 8.5.0 partner, which counts as the library's own.
        self.assertEqual(self._issues_with_row("skos:"), [])

    def test_released_850_has_no_such_row(self):
        hed_schema = schema.load_schema_version("8.5.0")
        self.assertEqual(SchemaValidator(hed_schema, ErrorHandler()).check_annotation_attribute_values(), [])
