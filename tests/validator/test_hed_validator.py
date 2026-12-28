import os
import unittest

from hed import schema

# from hed import
from hed.errors import ErrorContext, ErrorHandler, ErrorSeverity, ValidationErrors
from hed.models import DefinitionDict, HedString, Sidecar, SpreadsheetInput, TabularInput
from hed.validator import HedValidator


# todo: redo all this so we
class Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_hed_input = "Event"
        cls.hed_base_dir = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../data/schema_tests/")
        hed_schema = schema.load_schema_version("8.1.0")
        cls.hed_schema = hed_schema
        cls.hed_validator = HedValidator(hed_schema=hed_schema)
        cls.validation_issues = []
        cls.hed_base_dir = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../data/validator_tests/")
        cls.hed_filepath_with_errors = os.path.join(cls.hed_base_dir, "ExcelMultipleSheets.xlsx")
        cls.hed_file_with_errors = SpreadsheetInput(cls.hed_filepath_with_errors, tag_columns=[1])

        cls.hed_filepath_major_errors = os.path.join(cls.hed_base_dir, "bids_events_invalid.tsv")
        cls.hed_file_with_major_errors = SpreadsheetInput(cls.hed_filepath_major_errors, tag_columns=[1])

        cls.hed_filepath_major_errors_multi_column = os.path.join(cls.hed_base_dir, "bids_events_invalid_columns.tsv")
        cls.hed_file_with_major_errors_multi_column = SpreadsheetInput(
            cls.hed_filepath_major_errors_multi_column, tag_columns=[1, 2]
        )

    def test__validate_input(self):
        test_string_obj = HedString(self.base_hed_input, self.hed_schema)
        validation_issues = test_string_obj.validate(self.hed_schema)
        self.assertIsInstance(validation_issues, list)

        name = "DummyDisplayFilename.txt"
        validation_issues = self.hed_file_with_errors.validate(self.hed_schema, name=name)
        self.assertIsInstance(validation_issues, list)
        self.assertTrue(name in validation_issues[0][ErrorContext.FILE_NAME])

    def test__validate_input_major_errors(self):
        name = "DummyDisplayFilename.txt"
        validation_issues = self.hed_file_with_major_errors.validate(self.hed_schema, name=name)

        self.assertIsInstance(validation_issues, list)
        self.assertTrue(name in validation_issues[0][ErrorContext.FILE_NAME])

    def test__validate_input_major_errors_columns(self):
        name = "DummyDisplayFilename.txt"
        validation_issues = self.hed_file_with_major_errors.validate(self.hed_schema, name=name)
        self.assertIsInstance(validation_issues, list)
        self.assertTrue(name in validation_issues[0][ErrorContext.FILE_NAME])

    def test__validate_input_major_errors_multi_column(self):
        validation_issues = self.hed_file_with_major_errors_multi_column.validate(self.hed_schema)
        self.assertIsInstance(validation_issues, list)
        self.assertEqual(len(validation_issues), 2)

    def test_complex_file_validation_no_index(self):
        events_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/validator_tests/bids_events_no_index.tsv")
        )
        json_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/validator_tests/bids_events.json")
        )
        sidecar = Sidecar(json_path)
        issues = sidecar.validate(self.hed_schema)
        self.assertEqual(len(issues), 0)
        input_file = TabularInput(events_path, sidecar=sidecar)

        validation_issues = input_file.validate(self.hed_schema)
        self.assertEqual(len(validation_issues), 0)

    def test_complex_file_validation_with_index(self):
        events_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/validator_tests/bids_events_no_index.tsv")
        )

        # hed_schema = schema.load_schema(schema_path)
        json_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/validator_tests/bids_events.json")
        )
        sidecar = Sidecar(json_path)
        issues = sidecar.validate(hed_schema=self.hed_schema)
        self.assertEqual(len(issues), 0)
        input_file = TabularInput(events_path, sidecar=sidecar)

        validation_issues = input_file.validate(hed_schema=self.hed_schema)
        self.assertEqual(len(validation_issues), 0)

    def test_complex_file_validation_invalid(self):
        # todo: Update or remove
        schema_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/validator_tests/bids_schema.mediawiki")
        )
        events_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/validator_tests/bids_events_no_index.tsv")
        )

        hed_schema = schema.load_schema(schema_path)
        json_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/validator_tests/bids_events_bad_defs.json")
        )
        sidecar = Sidecar(json_path)
        issues = sidecar.validate(hed_schema)
        filtered_issues = [issue for issue in issues if issue["severity"] < ErrorSeverity.WARNING]
        # Ten definition errors, plus Experimental-condition/# twice: '#' as an extension is PLACEHOLDER_INVALID.
        self.assertEqual(len(filtered_issues), 12)
        input_file = TabularInput(events_path, sidecar=sidecar)

        # The sidecar stage runs first and stops on its errors, so the file's rows are never checked and
        # the sidecar's own issues (12 errors) are all that is reported, once each.
        validation_issues = input_file.validate(hed_schema)
        self.assertEqual(len(validation_issues), 12)
        self.assertEqual(
            sorted(issue["code"] for issue in validation_issues), sorted(issue["code"] for issue in issues)
        )
        self.assertTrue(all(ErrorContext.ROW not in issue for issue in validation_issues))

    def test_complex_file_validation_invalid_definitions_removed(self):
        # todo: update this/remove
        # This verifies definitions are being removed from sidecar strings before being added, or it will produce
        # extra errors.
        schema_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/validator_tests/bids_schema.mediawiki")
        )
        events_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/validator_tests/bids_events_no_index.tsv"
        )

        hed_schema = schema.load_schema(schema_path)
        json_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/validator_tests/bids_events_bad_defs2.json")
        )
        sidecar = Sidecar(json_path)
        issues = sidecar.validate(hed_schema)
        self.assertEqual(len(issues), 8)
        input_file = TabularInput(events_path, sidecar=sidecar)

        # The sidecar stage stops on its 8 errors; nothing is repeated per row.
        validation_issues = input_file.validate(hed_schema)
        self.assertEqual(len(validation_issues), 8)
        self.assertTrue(all(ErrorContext.ROW not in issue for issue in validation_issues))

    def test_file_bad_defs_in_spreadsheet(self):
        events_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/validator_tests/hed3_tags_single_sheet_bad_defs.xlsx"
        )
        hed_schema = schema.load_schema_version("8.0.0")

        prefixed_needed_tag_columns = {
            1: "Property/Informational-property/Label/",
            2: "Property/Informational-property/Description/",
        }
        loaded_file = SpreadsheetInput(
            events_path,
            tag_columns=[3],
            column_prefix_dictionary=prefixed_needed_tag_columns,
            worksheet_name="LKT Events",
        )

        validation_issues = loaded_file.validate(hed_schema=hed_schema)
        # Three DEFINITION_INVALID and one DEF_INVALID from the HED column stage, which stops the run, so
        # the whole-row check that also used to flag row 2's repeated group does not run.
        self.assertEqual(len(validation_issues), 4)
        self.assertEqual(
            sorted(issue["code"] for issue in validation_issues),
            ["DEFINITION_INVALID", "DEFINITION_INVALID", "DEFINITION_INVALID", "DEF_INVALID"],
        )

    def test_tabular_input_with_HED_col_in_json(self):
        schema_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/validator_tests/bids_schema.mediawiki")
        )
        events_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/validator_tests/bids_events_HED.tsv")
        )

        hed_schema = schema.load_schema(schema_path)
        json_path = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/validator_tests/bids_events_HED.json")
        )
        sidecar = Sidecar(json_path)
        issues = sidecar.validate(hed_schema)
        self.assertEqual(len(issues), 1)
        input_file = TabularInput(events_path, sidecar=sidecar)

        validation_issues = input_file.validate(hed_schema)
        self.assertEqual(len(validation_issues), 1)

    def test_error_spans_from_file_and_missing_required_column(self):
        events_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/validator_tests/tag_error_span_test.tsv"
        )

        input_file = SpreadsheetInput(events_path, tag_columns=[0, 1, "error"])
        validation_issues = input_file.validate(hed_schema=self.hed_schema)
        # Indexes into the assembled row string, whose cells are joined with ", " ("Event, Event", "Event, ()").
        self.assertEqual(validation_issues[1]["char_index"], 7)
        self.assertEqual(validation_issues[2]["char_index"], 7)
        self.assertEqual(len(validation_issues), 3)

    # todo: move this test somewhere more appropriate
    def test_org_tag_missing(self):
        test_string_obj = HedString("Event, Item/NotItem", self.hed_schema)
        removed_tag = test_string_obj.tags()[0]
        test_string_obj.remove([removed_tag])
        from hed import HedTag

        source_span = test_string_obj._get_org_span(removed_tag)
        self.assertEqual(source_span, (0, 5))

        source_span = test_string_obj._get_org_span(HedTag("Event", self.hed_schema))
        self.assertEqual(source_span, (None, None))

    def test_duplicate_group_in_definition(self):
        hed_schema = schema.load_schema_version("8.2.0")
        string_with_def = "(Definition/TestDef,(Item,Item))"
        test_string = HedString(string_with_def, hed_schema)
        issues = test_string.validate(hed_schema)
        self.assertEqual(len(issues), 1)

    def test_run_full_string_checks_row_tag_flags(self):
        """The required-tag and unique-tag checks need the whole row; each can be left out for a fragment,
        while the group-level checks always run."""
        schema_path = os.path.join(self.hed_base_dir, "HED8.0.0_added_tests.mediawiki")
        validator = HedValidator(schema.load_schema(schema_path))

        missing_required = HedString("Event, (Onset)", validator._hed_schema)
        codes = [issue["code"] for issue in validator.run_full_string_checks(missing_required)]
        self.assertEqual(codes, ["REQUIRED_TAG_MISSING", "REQUIRED_TAG_MISSING"])
        codes = [issue["code"] for issue in validator.run_full_string_checks(missing_required, required_tags=False)]
        self.assertEqual(codes, ["TEMPORAL_TAG_ERROR"])

        repeated_unique = HedString(
            "Action, Animal-agent, (Event-context, (Red, Blue)), (Event-context, (Green, Yellow))",
            validator._hed_schema,
        )
        codes = [issue["code"] for issue in validator.run_full_string_checks(repeated_unique)]
        self.assertEqual(codes, ["TAG_NOT_UNIQUE"])
        self.assertEqual(validator.run_full_string_checks(repeated_unique, unique_tags=False), [])
        codes = [issue["code"] for issue in validator.run_full_string_checks(repeated_unique, required_tags=False)]
        self.assertEqual(codes, ["TAG_NOT_UNIQUE"])

    def test_severity_enum_not_string_github_hedit_161(self):
        """Regression test for critical bug: severity should be ErrorSeverity enum, not string.

        GitHub issue: Annotation-Garden/HEDit#161
        Bug: Downstream code comparing issue["severity"] == "error" always fails because
        hedtools returns ErrorSeverity.ERROR (enum=1), not the string "error".

        This test verifies:
        1. Invalid HED strings return errors with ErrorSeverity.ERROR (enum), not string
        2. Valid HED strings don't return errors
        3. Severity values can be compared to ErrorSeverity enum
        """
        from hed.errors.error_reporter import check_for_any_errors

        # Test 1: Invalid HED string (bare non-schema tag without extension)
        # "Sky" is invalid because it's not in schema and has no extension
        invalid_string = "Sensory-event, Sky"
        test_string_obj = HedString(invalid_string, self.hed_schema)
        issues = test_string_obj.validate(self.hed_schema)

        # Should have at least one error
        self.assertGreater(len(issues), 0, "Invalid HED string should produce validation errors")

        # Verify severity is enum, not string
        for issue in issues:
            severity = issue.get("severity")
            # Severity should be the ErrorSeverity enum itself, not a plain int or a string.
            # (assertIsInstance(severity, int) would also pass for a bare int, since
            # ErrorSeverity is an IntEnum - that wouldn't actually lock in the enum contract.)
            self.assertIsInstance(
                severity, ErrorSeverity, f"Severity should be ErrorSeverity enum, not {type(severity)}"
            )
            # Should be comparable to ErrorSeverity enum
            self.assertTrue(
                severity == ErrorSeverity.ERROR or severity == ErrorSeverity.WARNING,
                f"Severity {severity} should equal ErrorSeverity.ERROR (1) or ErrorSeverity.WARNING (10)",
            )

        # check_for_any_errors should return True (indicating errors exist)
        self.assertTrue(check_for_any_errors(issues), "check_for_any_errors should return True for invalid HED string")

        # Test 2: Valid HED string
        valid_string = "Event"
        test_string_obj = HedString(valid_string, self.hed_schema)
        issues = test_string_obj.validate(self.hed_schema)

        # Should have no errors
        error_issues = [issue for issue in issues if issue.get("severity", ErrorSeverity.ERROR) <= ErrorSeverity.ERROR]
        self.assertEqual(len(error_issues), 0, "Valid HED string 'Event' should not produce errors")

        # check_for_any_errors should return False (no errors)
        self.assertFalse(check_for_any_errors(issues), "check_for_any_errors should return False for valid HED string")

        # Test 3: Verify downstream consumers can correctly filter errors by severity enum
        invalid_string_obj = HedString("Sensory-event, Sky", self.hed_schema)
        invalid_issues = invalid_string_obj.validate(self.hed_schema)

        # Simulate what downstream code should do (compare to enum, not string)
        error_count = sum(
            1 for issue in invalid_issues if issue.get("severity", ErrorSeverity.ERROR) == ErrorSeverity.ERROR
        )
        self.assertGreater(
            error_count, 0, "Should detect at least one error when comparing to ErrorSeverity.ERROR enum"
        )

        # Show that comparing to string "error" would fail (the bug)
        error_count_string = sum(1 for issue in invalid_issues if issue.get("severity") == "error")
        self.assertEqual(error_count_string, 0, "Comparing to string 'error' incorrectly returns 0 errors (the bug)")


class TestOneReportPerProblem(unittest.TestCase):
    """One problem gives one issue: a misplaced #, a bad Def value, and the span text of a message (HED 8.4.0)."""

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = schema.load_schema_version("8.4.0")
        cls.def_dict = DefinitionDict(
            [
                "(Definition/Acc/#, (Acceleration/# m-per-s^2))",
                "(Definition/Freq/#, (Frequency/# Hz))",
                "(Definition/Num/#, (Item-count/#))",
            ],
            cls.hed_schema,
        )

    def issues(self, hed_string, allow_placeholders=False, error_handler=None):
        validator = HedValidator(self.hed_schema, def_dicts=self.def_dict)
        hed_string_obj = HedString(hed_string, self.hed_schema)
        if error_handler:
            error_handler.push_error_context(ErrorContext.HED_STRING, hed_string_obj)
        return validator.validate(hed_string_obj, allow_placeholders=allow_placeholders, error_handler=error_handler)

    def codes(self, hed_string, allow_placeholders=False):
        return [issue["code"] for issue in self.issues(hed_string, allow_placeholders)]

    def test_misplaced_slashes_of_a_tag_reported_once(self):
        # TAG_INVALID: leading, trailing or consecutive slashes are one defect of the tag.
        for hed_string in ["/Event/", "/ /Def/Acc/4.5/", "Event//Sensory-event//Visual-presentation", "//Event"]:
            with self.subTest(hed_string=hed_string):
                self.assertEqual(self.codes(hed_string), ["TAG_INVALID"])
        issues = self.issues("/ /Def/Acc/4.5/")
        self.assertIn("'/ /'", issues[0]["message"])
        # Each tag with a misplaced slash is still reported.
        self.assertEqual(self.codes("/Event/, Red//Blue"), ["TAG_INVALID", "TAG_INVALID"])

    def test_placeholder_not_allowed_reported_once(self):
        # PLACEHOLDER_INVALID: a # where placeholders are not allowed.
        for hed_string in [
            "Label/#",
            "Label/x#",
            "Item/x#",
            "Acceleration/#",
            "Acceleration/# m-per-s^2",
            "Acceleration/#3 m-per-s^2",
            "Def/Acc/#",
            "Def/Freq/#",
        ]:
            with self.subTest(hed_string=hed_string):
                self.assertEqual(self.codes(hed_string), [ValidationErrors.PLACEHOLDER_INVALID])

    def test_units_after_misplaced_placeholder_still_checked(self):
        # The # and the unknown unit are two problems.
        self.assertEqual(
            self.codes("Acceleration/# fish"), [ValidationErrors.PLACEHOLDER_INVALID, ValidationErrors.UNITS_INVALID]
        )
        self.assertEqual(self.codes("Acceleration/# fish", allow_placeholders=True), [ValidationErrors.UNITS_INVALID])

    def test_namespace_prefix_with_invalid_characters_reported_once(self):
        # A prefix with a digit has no schema either; that is one defect (TAG_NAMESPACE_PREFIX_INVALID).
        for hed_string in ["sc1:Red, Blue", "s1:Red"]:
            with self.subTest(hed_string=hed_string):
                issues = self.issues(hed_string)
                self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TAG_NAMESPACE_PREFIX_INVALID])
                self.assertIn("only contain alpha characters", issues[0]["message"])
        # A prefix of letters with no schema is reported as an unknown namespace.
        issues = self.issues("sca:Red")
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TAG_NAMESPACE_PREFIX_INVALID])
        self.assertIn("unknown namespace", issues[0]["message"])

    def test_namespace_prefix_without_a_tag_is_an_empty_tag(self):
        # TAG_EMPTY: a prefix with no tag after it is an empty tag, reported once.
        ts_schema = schema.load_schema_version("ts:8.4.0")
        validator = HedValidator(ts_schema)
        for hed_string in ["ts:", "ts:Red, ts:", "(ts:Red, (ts:))", "ts: , ts:Red"]:
            with self.subTest(hed_string=hed_string):
                issues = validator.validate(HedString(hed_string, ts_schema), False)
                self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TAG_EMPTY])
                self.assertIn("'ts:' is not followed by a tag", issues[0]["message"])
        self.assertEqual(validator.validate(HedString("ts:Red, (ts:Blue)", ts_schema), False), [])

    def test_invalid_characters_of_a_value_reported_once(self):
        # A value or a string with several invalid characters is reported at the first one only.
        for hed_string in ["Label/a$b$c", "Label/a$b?c", "Label/{x}{y}", "Label/{x}, Black", "[Red], ~Blue"]:
            with self.subTest(hed_string=hed_string):
                self.assertEqual(self.codes(hed_string), [ValidationErrors.CHARACTER_INVALID])
        # Each value of a string is still reported.
        self.assertEqual(self.codes("Label/a$b, Label/c?d"), [ValidationErrors.CHARACTER_INVALID] * 2)

    def test_other_characters_after_misplaced_placeholder_still_checked(self):
        # The # and the ? are two problems: CHARACTER_INVALID in a value, TAG_EXTENSION_INVALID in an extension.
        self.assertEqual(
            self.codes("Label/a#?"), [ValidationErrors.PLACEHOLDER_INVALID, ValidationErrors.CHARACTER_INVALID]
        )
        self.assertEqual(
            self.codes("Item/a#?"), [ValidationErrors.PLACEHOLDER_INVALID, ValidationErrors.TAG_EXTENSION_INVALID]
        )
        issues = self.issues("Label/a#?")
        self.assertIn("U+003F", issues[1]["message"])

    def test_bad_def_value_reported_once_as_def_invalid(self):
        # DEF_INVALID: a Def placeholder value of incorrect format or units.
        for hed_string in ["Def/Freq/3 kHz", "Def/Freq/3 xyz", "Def/Freq/abc", "Def/Num/abc", "Def/Acc/3 m"]:
            with self.subTest(hed_string=hed_string):
                self.assertEqual(self.codes(hed_string), [ValidationErrors.DEF_INVALID])
        self.assertEqual(self.codes("Def/Freq/3"), [])

    def test_bad_character_in_tag_name_reported_once_as_tag_invalid(self):
        # TAG_INVALID: a blank or another non-name character in a tag name.
        for hed_string in [
            "Sensory- event,Green",
            "Sensory -event,Blue",
            "Sensory event",
            "Red Blue",
            "Red Blue/Extra",
            "Sensory$event",
            "Red$",
            "Bl?ech",
            "Red*, Blue",
            "Red#",
            "Label#",
            "Label #",
            "#/x",
        ]:
            with self.subTest(hed_string=hed_string):
                self.assertEqual(self.codes(hed_string), [ValidationErrors.TAG_INVALID])
                self.assertEqual(self.codes(hed_string, allow_placeholders=True), [ValidationErrors.TAG_INVALID])
        self.assertEqual(self.codes("Sensory-event, Green"), [])

    def test_group_attributes_are_inherited_by_value_tags(self):
        # tagGroup and topLevelTagGroup are inherited, also by a descendant that takes a
        # value: Grp-valued/abc has tagGroup from Grp-parent.
        lines = [
            'HED version="1.0.0" library="inhtest" withStandard="8.5.0" unmerged="True"',
            "'''Prologue'''",
            "!# start schema",
            "'''Grp-parent''' <nowiki>{tagGroup} [A tag group parent.]</nowiki>",
            "* Grp-valued <nowiki>[A child that takes a value.]</nowiki>",
            "** # <nowiki>{takesValue} [The value.]</nowiki>",
            "'''Top-parent''' <nowiki>{topLevelTagGroup} [A top-level tag group parent.]</nowiki>",
            "* Top-child <nowiki>[A child.]</nowiki>",
            "* Top-valued <nowiki>[A child that takes a value.]</nowiki>",
            "** # <nowiki>{takesValue} [The value.]</nowiki>",
            "!# end schema",
            "'''Unit classes'''",
            "'''Unit modifiers'''",
            "'''Value classes'''",
            "'''Schema attributes'''",
            "'''Properties'''",
            "'''Epilogue'''",
            "!# end hed",
        ]
        library_schema = schema.from_string("\n".join(lines), schema_format=".mediawiki")
        validator = HedValidator(library_schema)
        cases = [
            ("Grp-valued/abc", [ValidationErrors.TAG_GROUP_ERROR]),
            ("(Grp-valued/abc)", []),
            ("Top-valued/abc", [ValidationErrors.TAG_GROUP_ERROR]),
            ("((Top-valued/abc))", [ValidationErrors.TAG_GROUP_ERROR]),
            ("(Top-child, Top-valued/abc)", [ValidationErrors.TAG_GROUP_ERROR]),
            ("(Top-valued/abc)", []),
        ]
        for hed_string, expected in cases:
            with self.subTest(hed_string=hed_string):
                issues = validator.validate(HedString(hed_string, library_schema), False)
                self.assertEqual([issue["code"] for issue in issues], expected)

    def test_extension_satisfies_require_child(self):
        # TAG_REQUIRES_CHILD: a value, a descendant or an extension satisfies requireChild,
        # so only the tag by itself is reported (hed-python issue #1562). These tags have no # child.
        cases = [
            ("lang_1.2.0", "Language-item-property", [ValidationErrors.TAG_REQUIRES_CHILD]),
            ("lang_1.2.0", "Language-item-property/My-thing", [ValidationErrors.TAG_EXTENDED]),
            ("score_2.2.0", "Sleep-stage-reached/My-stage", [ValidationErrors.TAG_EXTENSION_INVALID]),
            ("score_2.2.0", "Other-episode/abc", []),
        ]
        for version, hed_string, expected in cases:
            with self.subTest(hed_string=hed_string):
                library_schema = schema.load_schema_version(version)
                issues = HedValidator(library_schema).validate(HedString(hed_string, library_schema), False)
                self.assertEqual([issue["code"] for issue in issues], expected)

    def test_def_without_name_reported_once_as_tag_requires_child(self):
        # TAG_REQUIRES_CHILD: Def and Def-expand have requireChild.
        for hed_string in ["Def, Red", "(Blue, Def)", "Def-expand, Red", "(Def-expand, (Red))"]:
            with self.subTest(hed_string=hed_string):
                self.assertEqual(self.codes(hed_string), [ValidationErrors.TAG_REQUIRES_CHILD])
        self.assertEqual(self.codes("Def/Missing"), [ValidationErrors.DEF_INVALID])

    def test_span_text_added_once(self):
        error_handler = ErrorHandler(check_for_warnings=True)
        issues = self.issues("Item/MyExt, Red", error_handler=error_handler)
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TAG_EXTENDED])
        self.assertEqual(issues[0]["message"].count("Problem spans string indexes"), 1)


class TestStringAndPlaceholderChecks(unittest.TestCase):
    """Misnested parentheses and a placeholder that is not the whole value (HED 8.4.0)."""

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = schema.load_schema_version("8.4.0")

    def codes(self, hed_string, allow_placeholders=False):
        validator = HedValidator(self.hed_schema)
        issues = validator.validate(HedString(hed_string, self.hed_schema), allow_placeholders=allow_placeholders)
        return [issue["code"] for issue in issues]

    def test_misnested_parentheses_equal_counts(self):
        for hed_string in ["(Red)), ((Blue)", ")(Red)("]:
            with self.subTest(hed_string=hed_string):
                self.assertIn("PARENTHESES_MISMATCH", self.codes(hed_string))

    def test_nested_parentheses_valid(self):
        self.assertEqual(self.codes("(Red, (Blue)), (Green)"), [])

    def test_unequal_counts_one_issue(self):
        self.assertEqual(self.codes("(Red))").count("PARENTHESES_MISMATCH"), 1)

    def test_placeholder_not_whole_value(self):
        for hed_string in ["Label/x#", "Label/#x", "Frequency/3# Hz", "Age/##"]:
            with self.subTest(hed_string=hed_string):
                self.assertEqual(self.codes(hed_string, allow_placeholders=True), ["PLACEHOLDER_INVALID"])

    def test_placeholder_whole_value_valid(self):
        for hed_string in ["Label/#", "Frequency/# Hz", "Age/#"]:
            with self.subTest(hed_string=hed_string):
                self.assertEqual(self.codes(hed_string, allow_placeholders=True), [])


class TestNonAsciiByVersion(unittest.TestCase):
    """A textClass value may hold a non-ASCII character under every standard schema version; before 8.3.0 a tag
    extension and a nameClass value are ASCII only."""

    E_ACUTE = "\u00e9"

    def codes(self, version, hed_string):
        hed_schema = schema.load_schema_version(version)
        validator = HedValidator(hed_schema, def_dicts=DefinitionDict(), definitions_allowed=True)
        issues = validator.validate(HedString(hed_string, hed_schema), allow_placeholders=False)
        return [issue["code"] for issue in issues if issue["severity"] == ErrorSeverity.ERROR]

    def test_before_8_3_0(self):
        e = self.E_ACUTE
        self.assertEqual(self.codes("8.2.0", f"Description/caf{e} au lait"), [])
        self.assertEqual(self.codes("8.2.0", "Sensory-event, Description/\u4e2d\u6587"), [])
        self.assertEqual(self.codes("8.2.0", f"Label/caf{e}"), [ValidationErrors.CHARACTER_INVALID])
        self.assertEqual(self.codes("8.2.0", f"(Definition/caf{e}, (Red))"), [ValidationErrors.CHARACTER_INVALID])
        self.assertEqual(self.codes("8.2.0", f"Item/caf{e}"), [ValidationErrors.TAG_EXTENSION_INVALID])
        self.assertEqual(self.codes("8.2.0", f"caf{e}"), [ValidationErrors.TAG_INVALID])

    def test_from_8_3_0(self):
        e = self.E_ACUTE
        for version in ("8.3.0", "8.5.0"):
            for hed_string in [
                f"Description/caf{e} au lait",
                f"Label/caf{e}",
                f"(Definition/caf{e}, (Red))",
                f"Item/caf{e}",
            ]:
                self.assertEqual(self.codes(version, hed_string), [], f"{version}: {hed_string}")
            self.assertEqual(self.codes(version, f"caf{e}"), [ValidationErrors.TAG_INVALID], version)


class TestOneErrorPerDefect(unittest.TestCase):
    """A string with one defect gives one error."""

    @classmethod
    def setUpClass(cls):
        cls.schema = schema.load_schema_version("8.5.0")
        cls.defs = DefinitionDict(
            [
                "(Definition/MyDef, (Red))",
                "(Definition/Acc/#, (Acceleration/# m-per-s^2, Red))",
                "(Definition/Freq/#, (Frequency/# Hz))",
                "(Definition/Deep/#, ((Acceleration/# m-per-s^2, Red), Blue))",
            ],
            cls.schema,
        )
        cls.validator = HedValidator(cls.schema, def_dicts=cls.defs)

    def codes(self, hed_string):
        string_obj = HedString(hed_string, self.schema, def_dict=self.defs)
        issues = self.validator.run_basic_checks(string_obj, allow_placeholders=False)
        issues += self.validator.run_full_string_checks(string_obj)
        return [issue["code"] for issue in issues]

    def check(self, expected):
        for hed_string, codes in expected.items():
            with self.subTest(hed_string=hed_string):
                self.assertEqual(self.codes(hed_string), codes)

    def test_unmatched_parenthesis_is_not_a_missing_comma(self):
        mismatch, comma = ValidationErrors.PARENTHESES_MISMATCH, ValidationErrors.COMMA_MISSING
        self.check(
            {
                ")Red(": [mismatch],
                ")(Red)(": [mismatch],
                "Description/a(b": [mismatch],
                "Red)Blue": [mismatch],
                "Red (Blue)": [comma],
                "(Red) Blue": [comma],
                "Red (Blue), (Green": [mismatch, comma],
            }
        )

    def test_placeholder(self):
        self.check(
            {
                "(Onset/#, Def/MyDef)": [ValidationErrors.TAG_EXTENSION_INVALID],
                "Item/Blech/# g": [ValidationErrors.PLACEHOLDER_INVALID],
                "(Duration/# s, (Red))": [ValidationErrors.PLACEHOLDER_INVALID],
                "Def/Acc/#": [ValidationErrors.PLACEHOLDER_INVALID],
                "Acceleration/# fish": [ValidationErrors.PLACEHOLDER_INVALID, ValidationErrors.UNITS_INVALID],
            }
        )

    def test_onset_with_a_def_that_has_no_name(self):
        self.check({"(Onset, Def)": [ValidationErrors.TAG_REQUIRES_CHILD]})

    def test_two_def_expand_tags_in_one_group(self):
        # Each bad value is reported at its Def-expand tag only. The group matches neither definition.
        hed_string = "(Def-expand/Acc/abc, Def-expand/Freq/xyz, (Acceleration/abc m-per-s^2, Red), (Frequency/xyz Hz))"
        self.check({hed_string: [ValidationErrors.DEF_EXPAND_INVALID] * 4})

    def test_bad_unit_of_a_definition_without_placeholder(self):
        defs = DefinitionDict("(Definition/Fix, (Acceleration/4.5 m-per-s^2, Red))", self.schema)
        validator = HedValidator(self.schema, def_dicts=defs)
        string_obj = HedString("(Def-expand/Fix, (Acceleration/4.5 m, Red))", self.schema, def_dict=defs)
        codes = [issue["code"] for issue in validator.run_basic_checks(string_obj, allow_placeholders=False)]
        self.assertEqual(codes, [ValidationErrors.UNITS_INVALID])

    def test_def_expand_value(self):
        def_expand = ValidationErrors.DEF_EXPAND_INVALID
        self.check(
            {
                "(Def-expand/Freq/3 Hz, (Frequency/3 Hz))": [def_expand],
                "(Def-expand/Acc/abc, (Acceleration/abc m-per-s^2, Red))": [def_expand],
                "(Def-expand/Deep/abc, ((Acceleration/abc m-per-s^2, Red), Blue))": [def_expand],
                "(Def-expand/Acc/4.5, (Acceleration/4.5 m, Red))": [ValidationErrors.UNITS_INVALID],
                "(Def-expand/Acc/4.5, (Acceleration/4.5 m-per-s^2, Blue))": [def_expand],
                "(Def-expand/Acc/4.5, (Acceleration/4.5 m-per-s^2, Red))": [],
                "(Def-expand/Acc/4.5 m, (Acceleration/4.5 m m-per-s^2, Red))": [def_expand],
                "(Def-expand/Acc/4.5 m, (Acceleration/4.5 m, Red))": [def_expand],
                "(Def-expand/Acc/abc, (Acceleration/abc, Red))": [def_expand],
                # Two defects: units in the group that are not those of the definition, or a name or value that does
                # not fit a definition beside a bad value in the group.
                "(Def-expand/Acc/abc, (Acceleration/abc fish, Red))": [def_expand, ValidationErrors.UNITS_INVALID],
                "(Def-expand/Unknown, (Acceleration/abc m-per-s^2))": [ValidationErrors.VALUE_INVALID, def_expand],
                "(Def-expand/MyDef/3, (Acceleration/abc m-per-s^2))": [ValidationErrors.VALUE_INVALID, def_expand],
                "(Def-expand/Acc, (Acceleration/abc m-per-s^2, Red))": [ValidationErrors.VALUE_INVALID, def_expand],
                # Two defects: a bad value or unit, and other contents that are not those of the definition.
                "(Def-expand/Acc/4.5, (Acceleration/4.5 m, Blue))": [ValidationErrors.UNITS_INVALID, def_expand],
                "(Def-expand/Acc/abc, (Acceleration/abc m-per-s^2, Blue))": [def_expand] * 2,
                "(Def-expand/MyDef, (Red, Acceleration/abc m-per-s^2))": [ValidationErrors.VALUE_INVALID, def_expand],
                # The bad value outside the Def-expand group is another defect.
                "(Def-expand/Acc/abc, (Acceleration/abc m-per-s^2, Red)), Acceleration/abc m-per-s^2": [
                    ValidationErrors.VALUE_INVALID,
                    def_expand,
                ],
            }
        )


if __name__ == "__main__":
    unittest.main()
