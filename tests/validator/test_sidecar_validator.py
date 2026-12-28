import io
import json
import os
import unittest
from unittest import mock

from hed import schema
from hed.errors.error_reporter import ErrorHandler
from hed.errors.error_types import ErrorContext, ErrorSeverity, SidecarErrors
from hed.models import HedString, Sidecar, TabularInput
from hed.validator.sidecar_validator import SidecarValidator


class Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_data_dir = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../data/")
        cls.base_data_dir = base_data_dir
        cls.hed_schema = schema.load_schema_version("8.0.0")
        cls._refs_json_filename = os.path.join(base_data_dir, "sidecar_tests/basic_refs_test.json")
        cls._bad_refs_json_filename = os.path.join(base_data_dir, "sidecar_tests/bad_refs_test2.json")
        cls._malformed_refs_json_filename = os.path.join(base_data_dir, "sidecar_tests/malformed_refs_test.json")
        cls._multiple_category_refs = os.path.join(base_data_dir, "sidecar_tests/multiple_category_refs.json")

    def test_basic_refs(self):
        sidecar = Sidecar(self._refs_json_filename)
        issues = sidecar.validate(self.hed_schema)

        self.assertEqual(len(issues), 0)
        refs = sidecar.get_column_refs()
        self.assertEqual(len(refs), 2)

    def test_multicategory_refs(self):
        sidecar = Sidecar(self._multiple_category_refs)
        issues = sidecar.validate(self.hed_schema)

        # Azure repeats only when cat1 and cat2 are both filled (go with go2, stop with go2). The sidecar
        # check fills one referenced column at a time, so it reports nothing;
        # the repeat is found when a row with those values is assembled.
        self.assertEqual(len(issues), 0)
        refs = sidecar.get_column_refs()
        self.assertEqual(len(refs), 2)

        events = TabularInput(io.StringIO("cat1\tcat2\tcombo\ngo\tgo2\t3\nstop\tstop2\t3\n"), sidecar=sidecar)
        row_issues = events.validate(self.hed_schema)
        self.assertEqual([issue["code"] for issue in row_issues], ["TAG_EXPRESSION_REPEATED"])
        self.assertEqual([issue["ec_row"] for issue in row_issues], [2])

    def test_bad_refs(self):
        sidecar = Sidecar(self._bad_refs_json_filename)
        issues = sidecar.validate(self.hed_schema)

        self.assertEqual(len(issues), 2)

    def test_malformed_refs(self):
        sidecar = Sidecar(self._malformed_refs_json_filename)
        issues = sidecar.validate(self.hed_schema)

        # The {Property/...} reference is an unknown column (any character but a brace may name one), which
        # also makes column1 a reference column that column2 and column4 reference: 3 more issues.
        self.assertEqual(len(issues), 7)

    def test_padded_keys(self):
        # A padded top-level key is SIDECAR_INVALID with or without a "HED" entry; an inner blank is fine.
        sidecar = Sidecar(
            io.StringIO(
                json.dumps(
                    {
                        "trial ": {"HED": {"go": "Event"}},
                        "\tresponse": {"Description": "No HED here."},
                        "trial type": {"HED": {"go": "Event"}},
                    }
                )
            )
        )
        issues = sidecar.validate(self.hed_schema)
        self.assertEqual([issue["code"] for issue in issues], ["SIDECAR_INVALID"] * 2)
        self.assertEqual([issue[ErrorContext.SIDECAR_COLUMN_NAME] for issue in issues], ["trial ", "\tresponse"])
        self.assertIn("'trial '", issues[0]["message"])

    def test_unpadded_keys_pass(self):
        sidecar = Sidecar(io.StringIO(json.dumps({"trial type": {"HED": {"go": "Event"}}, "trial\u00a0": {}})))
        self.assertEqual(sidecar.validate(self.hed_schema), [])

    def test_padded_categorical_keys(self):
        # A key under HED in a categorical entry with leading or trailing whitespace is SIDECAR_INVALID.
        for key in ("go ", " go", "go\t"):
            with self.subTest(key=key):
                sidecar = Sidecar(io.StringIO(json.dumps({"trial": {"HED": {key: "Event", "stop": "Event"}}})))
                issues = sidecar.validate(self.hed_schema)
                self.assertEqual([issue["code"] for issue in issues], ["SIDECAR_INVALID"])
                self.assertEqual(issues[0][ErrorContext.SIDECAR_KEY_NAME], key)
                self.assertIn(repr(key), issues[0]["message"])

    def test_unpadded_categorical_keys_pass(self):
        # An inner blank and a no-break space are not padding; Levels keys are not checked.
        data = {
            "trial": {"HED": {"go now": "Event", "stop\u00a0": "Event"}},
            "response": {"Levels": {"left ": "Left hand"}, "HED": {"left": "Event"}},
        }
        self.assertEqual(Sidecar(io.StringIO(json.dumps(data))).validate(self.hed_schema), [])

    def codes_for_annotation(self, annotation):
        sidecar = Sidecar(io.StringIO(json.dumps({"code": {"HED": {"go": annotation, "stop": "Event"}}})))
        return [issue["code"] for issue in sidecar.validate(self.hed_schema)]

    def test_empty_or_blank_categorical_annotation(self):
        # SIDECAR_INVALID (issue #1508): an annotation that is empty or only blanks.
        for annotation in ("", " ", "   "):
            with self.subTest(annotation=annotation):
                self.assertEqual(self.codes_for_annotation(annotation), ["SIDECAR_INVALID"])

    def test_na_categorical_annotation_passes(self):
        self.assertEqual(self.codes_for_annotation("n/a"), [])

    def test_tab_only_categorical_annotation_is_a_character_error(self):
        # A tab is not a blank: it is a character a HED string may not contain.
        self.assertEqual(self.codes_for_annotation("\t"), ["CHARACTER_INVALID"])

    def test_empty_value_annotation_is_unchanged(self):
        # The empty-annotation error is for categorical entries; a value entry without a # is a placeholder error.
        sidecar = Sidecar(io.StringIO(json.dumps({"code": {"HED": ""}})))
        self.assertEqual([issue["code"] for issue in sidecar.validate(self.hed_schema)], ["PLACEHOLDER_INVALID"])

    def test_empty_braces_beside_malformed_braces(self):
        # Empty braces are reported whatever else is wrong in the string, but not when they are inside other braces.
        cases = {
            "{}, {{b}}": [0],
            "{b{c}}, {}": [8],
            "{}, {b": [0],
            "b}, {}": [4],
            "{}, {}": [0, 4],
            "{{}}": [],
            "{b, {}": [],
        }
        for string, expected in cases.items():
            with self.subTest(string=string):
                self.assertEqual(SidecarValidator._find_empty_braces(string), expected)
        for annotation in ("Red, {}, {{}}", "Red, {{}}, {}"):
            with self.subTest(annotation=annotation):
                self.assertEqual(self.codes_for_annotation(annotation), ["SIDECAR_BRACES_INVALID"] * 2)

    def test_malformed_braces(self):
        hed_strings = [
            "column2}, Event, Action",
            "{column, Event, Action",
            "This is a {malformed {input string}} with extra {opening brackets",
            "{Event{Action}}",
            "Event, Action}",
        ]
        # Nested braces are one problem, whatever closing braces they leave over.
        error_counts = [1, 1, 2, 1, 1]

        for string, error_count in zip(hed_strings, error_counts, strict=False):
            issues = SidecarValidator._find_non_matching_braces(string)

            self.assertEqual(len(issues), error_count)

    def test_bad_structure_na(self):
        sidecar_with_na_json = """
{
  "column3": {
       "HED": {
         "cat1": "Event",
         "n/a": "Description/invalid category name"
       }
   }
}
"""
        sidecar = Sidecar(io.StringIO(sidecar_with_na_json))
        issues = sidecar.validate(self.hed_schema)
        self.assertEqual(len(issues), 1)

    def test_bad_structure_HED_in_ignored(self):
        sidecar_with_na_json = """
    {
      "column3": {
           "other": {
             "HED": "Event",
             "n/a": "Description/invalid category name"
           }
       },
       "HED": {
       },
       "OtherBad": {
           "subbad": ["thing1", "HED", "Other"]
       }
    }
    """
        sidecar = Sidecar(io.StringIO(sidecar_with_na_json))
        issues = sidecar.validate(self.hed_schema)
        self.assertEqual(len(issues), 2)

    def test_bad_pound_signs(self):
        sidecar_json = """
    {
      "columnCat": {
           "HED": {
             "cat1": "Event",
             "cat2": "Weight/# g"
           }
       },
       "columnVal": {
            "HED": "Description/Invalid"
       },
       "columnVal2": {
            "HED": "Description/#, Weight/# g"
       }
    }
    """
        sidecar = Sidecar(io.StringIO(sidecar_json))
        issues = sidecar.validate(self.hed_schema)
        self.assertEqual(len(issues), 3)

    def test_missing_hed(self):
        sidecar_with_hed_missing = """
        {
            "event_code": {
                "HED": {
                    "face": "Statistical-accuracy/0.677, {response}"
                }
            },
            "response": "Label/#",
            "other": "Description"
        }
    """
        sidecar = Sidecar(io.StringIO(sidecar_with_hed_missing))
        issues = sidecar.validate(self.hed_schema)
        self.assertEqual(len(issues), 1)

    def test_invalid_list(self):
        sidecar_json = """
        {
          "columnInvalidList": {
               "HED": ["This", "should", "be", "a", "dictionary", "not", "a", "list"]
           }
        }
        """
        self.run_test(sidecar_json, expected_number_of_issues=1)

    def test_invalid_number(self):
        sidecar_json = """
        {
          "columnInvalidNumber": {
               "HED": 12345
           }
        }
        """
        self.run_test(sidecar_json, expected_number_of_issues=1)

    def test_invalid_boolean(self):
        sidecar_json = """
        {
          "columnInvalidBoolean": {
               "HED": true
           }
        }
        """
        self.run_test(sidecar_json, expected_number_of_issues=1)

    def test_mixed_category(self):
        sidecar_json = """
        {
          "columnMixedCategory": {
               "HED": {
                 "cat1": "Event",
                 "cat2": ["Invalid", "data", "type"]
               }
           }
        }
        """
        self.run_test(sidecar_json, expected_number_of_issues=1)

    def run_test(self, sidecar_json, expected_number_of_issues):
        sidecar = Sidecar(io.StringIO(sidecar_json))
        issues = sidecar.validate(self.hed_schema)
        self.assertEqual(len(issues), expected_number_of_issues)

    def test_validate_without_name_adds_no_filename_context(self):
        """With no name, the validator adds no FILE_NAME context and leaves the caller's context intact."""
        sidecar = Sidecar(io.StringIO('{"event_code": {"HED": {"a": "Event", "b": "InvalidTagXYZ"}}}'))
        error_handler = ErrorHandler()
        error_handler.push_error_context(ErrorContext.TABLE_NAME, "trials")

        issues = SidecarValidator(self.hed_schema).validate(sidecar, error_handler=error_handler)

        self.assertGreater(len(issues), 0)
        for issue in issues:
            self.assertNotIn("ec_filename", issue)
            self.assertEqual(issue.get("ec_table_name"), "trials")
        self.assertEqual(error_handler.error_context, [(ErrorContext.TABLE_NAME, "trials")])

    def test_validate_with_name_keeps_filename_context(self):
        """With a name, every issue carries it as ec_filename, as before."""
        sidecar = Sidecar(io.StringIO('{"event_code": {"HED": {"a": "Event", "b": "InvalidTagXYZ"}}}'))
        error_handler = ErrorHandler()

        issues = SidecarValidator(self.hed_schema).validate(sidecar, name="events.json", error_handler=error_handler)

        self.assertGreater(len(issues), 0)
        self.assertTrue(all(issue.get("ec_filename") == "events.json" for issue in issues))
        self.assertEqual(error_handler.error_context, [])

    def test_validate_pops_context_on_structure_error(self):
        """The early return on a reference error must not leave the FILE_NAME context on the stack."""
        sidecar = Sidecar(io.StringIO('{"event_code": {"HED": {"a": "Event, {missing_column}"}}}'))
        error_handler = ErrorHandler()

        issues = SidecarValidator(self.hed_schema).validate(sidecar, name="events.json", error_handler=error_handler)

        self.assertIn(SidecarErrors.SIDECAR_BRACES_INVALID, {issue["code"] for issue in issues})
        self.assertEqual(error_handler.error_context, [])


class TestSidecarFalseNegatives(unittest.TestCase):
    """Sidecar errors that hedtools 1.3.0 did not report (HED 8.4.0)."""

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = schema.load_schema_version("8.4.0")

    def codes(self, sidecar_dict):
        sidecar = Sidecar(io.StringIO(json.dumps(sidecar_dict)))
        return [issue["code"] for issue in sidecar.validate(self.hed_schema)]

    def test_brace_name_with_period_unknown(self):
        self.assertIn("SIDECAR_BRACES_INVALID", self.codes({"cond": {"HED": {"a": "Red, {my.col}"}}}))

    def test_brace_name_with_period_known(self):
        sidecar = {"cond": {"HED": {"a": "Red, {my.col}"}}, "my.col": {"HED": {"b": "Blue"}}}
        self.assertEqual(self.codes(sidecar), [])
        self.assertEqual(Sidecar(io.StringIO(json.dumps(sidecar))).get_column_refs(), ["my.col"])

    def test_brace_name_with_hash_assembled(self):
        # The value fills the template's placeholder only, not a "#" in a referenced column name.
        sidecar = Sidecar(
            io.StringIO(json.dumps({"val": {"HED": "Label/#, {col#1}"}, "col#1": {"HED": {"x": "Blue"}}}))
        )
        tsv = io.StringIO("onset\tval\tcol#1\n1.0\t3\tx\n")
        tabular = TabularInput(tsv, sidecar=sidecar)
        self.assertEqual(tabular.validate(self.hed_schema), [])
        self.assertEqual([str(hed) for hed in tabular.series_a], ["Label/3, Blue"])

    def test_brace_name_with_delimiter_not_a_reference(self):
        # A reference must parse as one tag, so a name holding a comma or a
        # parenthesis is never a reference, even when such a column is annotated.
        for name in ["a,b", "a(b)"]:
            with self.subTest(name=name):
                sidecar = {"cond": {"HED": {"a": "Red, {" + name + "}"}}, name: {"HED": {"b": "Blue"}}}
                self.assertTrue(self.codes(sidecar))
                self.assertEqual(Sidecar(io.StringIO(json.dumps(sidecar))).get_column_refs(), [])

    def test_every_categorical_substitution_checked(self):
        sidecar = {"event_code": {"HED": {"face": "(Red, {color})"}}, "color": {"HED": {"warm": "Red", "cool": "Blue"}}}
        self.assertEqual(self.codes(sidecar), ["TAG_EXPRESSION_REPEATED"])

    def test_definition_beside_tags(self):
        cases = [
            {"cond": {"HED": {"a": "(Definition/MyDef, (Red)), Blue"}}},
            {"val": {"HED": "(Definition/MyDef, (Red)), Label/#"}},
            {"val": {"HED": "(Definition/MyDef, (Red)), Label/#, Age/#"}},
        ]
        for sidecar in cases:
            with self.subTest(sidecar=sidecar):
                self.assertEqual(self.codes(sidecar), ["DEFINITION_INVALID"])

    def test_definitions_alone_valid(self):
        # A dummy entry holds only definitions; its "HED" value is a dictionary of annotations or one HED string
        # A sidecar alone cannot know the table's columns, so any key may be a dummy entry.
        cases = [
            {"defs": {"HED": {"a": "(Definition/MyDef, (Red))", "b": "(Definition/Other, (Blue))"}}},
            {"defs": {"HED": "(Definition/MyDef, (Red)), (Definition/Other/#, (Label/#))"}},
            {"defs": {"HED": "(Definition/MyDef, (Red))"}},
            {"rt": {"HED": "(Definition/MyDef/#, (Label/#))"}},
        ]
        for sidecar in cases:
            with self.subTest(sidecar=sidecar):
                self.assertEqual(self.codes(sidecar), [])

    def test_nested_hed_key(self):
        cases = [
            {"cond": {"HED": {"a": "Red"}, "Levels": {"a": "x", "HED": "Blue"}}},
            {"cond": {"HED": {"a": "Red"}, "extra": {"inner": {"HED": "Blue"}}}},
            {"val": {"HED": "Label/#", "extra": {"HED": "Blue"}}},
        ]
        for sidecar in cases:
            with self.subTest(sidecar=sidecar):
                self.assertEqual(self.codes(sidecar), ["SIDECAR_INVALID"])


class TestRemovalSubstitution(unittest.TestCase):
    """A removed reference (its column n/a or blank) is a substitution for the repeat check only (HED 8.4.0).

    For TAG_EXPRESSION_REPEATED the annotation with a
    reference removed is one of the substitutions, for every reference; for {HED} it is the only one.
    """

    COLOR = {"HED": {"warm": "Blue", "cool": "Green"}}

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = schema.load_schema_version("8.4.0")

    def issues(self, sidecar_dict):
        return Sidecar(io.StringIO(json.dumps(sidecar_dict))).validate(self.hed_schema)

    def codes(self, sidecar_dict):
        return [issue["code"] for issue in self.issues(sidecar_dict)]

    def test_hed_reference_removed_repeats(self):
        sidecar = {"event_code": {"HED": {"face": "(Red, {HED}), (Red)"}}}
        self.assertEqual(self.codes(sidecar), ["TAG_EXPRESSION_REPEATED"])

    def test_categorical_reference_removed_repeats(self):
        sidecar = {"event_code": {"HED": {"face": "(Red, {color}), (Red)"}}, "color": self.COLOR}
        self.assertEqual(self.codes(sidecar), ["TAG_EXPRESSION_REPEATED"])

    def test_value_reference_removed_repeats(self):
        sidecar = {"event_code": {"HED": {"face": "(Red, {rt}), (Red)"}}, "rt": {"HED": "Label/#"}}
        self.assertEqual(self.codes(sidecar), ["TAG_EXPRESSION_REPEATED"])

    def test_hed_reference_alone_in_group(self):
        self.assertEqual(self.codes({"event_code": {"HED": {"face": "Red, ({HED})"}}}), [])

    def test_hed_reference_removed_no_repeat(self):
        self.assertEqual(self.codes({"event_code": {"HED": {"face": "(Red, {HED}), (Blue)"}}}), [])

    def test_categorical_reference_removed_no_repeat(self):
        sidecar = {"event_code": {"HED": {"face": "(Red, {color}), (Yellow)"}}, "color": self.COLOR}
        self.assertEqual(self.codes(sidecar), [])

    def test_duration_group_rule_not_checked_with_removal(self):
        # Removing {stim_desc} leaves (Duration/# s) without its inner group; the row with n/a fails when
        # assembled, not the sidecar.
        sidecar = {"dur": {"HED": "(Duration/# s, {stim_desc})"}, "stim_desc": {"HED": {"a": "(Red)", "b": "(Blue)"}}}
        self.assertEqual(self.codes(sidecar), [])

    def test_duration_group_rule_not_checked_for_hed_reference(self):
        self.assertEqual(self.codes({"dur": {"HED": "(Duration/# s, {HED})"}}), [])

    def test_categorical_substitution_repeat_kept(self):
        sidecar = {"event_code": {"HED": {"face": "(Red, {color})"}}, "color": {"HED": {"warm": "Red", "cool": "Blue"}}}
        self.assertEqual(self.codes(sidecar), ["TAG_EXPRESSION_REPEATED"])

    def test_unfilled_placeholders_do_not_repeat(self):
        # The substitution (Label/#, Label/#) can be the row (Label/left, Label/right).
        self.assertEqual(self.codes({"a": {"HED": "(Label/#, {b})"}, "b": {"HED": "Label/#"}}), [])

    def test_groups_with_unfilled_placeholders_do_not_repeat(self):
        self.assertEqual(self.codes({"a": {"HED": "(Label/#, Red), {b}"}, "b": {"HED": "(Label/#, Red)"}}), [])

    def test_repeat_beside_unfilled_placeholders_kept(self):
        self.assertEqual(self.codes({"a": {"HED": "(Label/#, Red, Red)"}}), ["TAG_EXPRESSION_REPEATED"])
        sidecar = {"a": {"HED": "(Label/#, {b}), (Blue), (Blue)"}, "b": {"HED": "Label/#"}}
        self.assertEqual(self.codes(sidecar), ["TAG_EXPRESSION_REPEATED"])

    def test_removal_reports_only_repeats(self):
        # Each removal leaves a group that breaks another rule ((Duration/# s) with no inner group, a lone
        # (Onset)); only the repeat is reported.
        cases = [
            {"dur": {"HED": "(Duration/# s, {HED}), (Red, {HED}), (Red)"}},
            {"event_code": {"HED": {"face": "(Onset, {HED}), (Red, {HED}), (Red)"}}},
            {
                "dur": {"HED": "(Duration/# s, {stim_desc}), (Red, {stim_desc}), (Red)"},
                "stim_desc": {"HED": {"a": "(Blue)", "b": "(Green)"}},
            },
        ]
        for sidecar in cases:
            with self.subTest(sidecar=sidecar):
                self.assertEqual(self.codes(sidecar), ["TAG_EXPRESSION_REPEATED"])

    def test_repeat_reported_once(self):
        # Several substitutions find these repeats; each is reported once.
        cases = [
            ({"event_code": {"HED": {"face": "Red, Red, {color}"}}, "color": self.COLOR}, 1),
            ({"event_code": {"HED": {"face": "(Red, {color}), (Red, {HED})"}}, "color": self.COLOR}, 1),
            (
                {
                    "event_code": {"HED": {"face": "(Red, {color}, {rt}), (Red)"}},
                    "color": self.COLOR,
                    "rt": {"HED": "Label/#"},
                },
                1,
            ),
        ]
        for sidecar, count in cases:
            with self.subTest(sidecar=sidecar):
                self.assertEqual(self.codes(sidecar), ["TAG_EXPRESSION_REPEATED"] * count)

    def test_several_references_cost_is_linear(self):
        # 8 referenced columns of 10 annotations: 81 substitutions, not 11**8 combinations.
        sidecar = {"event_code": {"HED": {"face": ", ".join(f"(Label/G{n}, {{c{n}}})" for n in range(8))}}}
        for n in range(8):
            sidecar[f"c{n}"] = {"HED": {f"k{level}": f"Label/V{n}-{level}" for level in range(10)}}
        strings = []
        original = HedString.__init__

        def counting(hed_string_obj, *args, **kwargs):
            strings.append(1)
            original(hed_string_obj, *args, **kwargs)

        with mock.patch.object(HedString, "__init__", counting):
            self.assertEqual(self.codes(sidecar), [])
        self.assertLess(len(strings), 500)

    def test_two_filled_columns_not_checked_in_sidecar(self):
        # The repeat needs color and shade both filled; it is left to row assembly.
        sidecar = {
            "event_code": {"HED": {"face": "({color}, {shade})"}},
            "color": {"HED": {"warm": "Red"}},
            "shade": {"HED": {"dark": "Red"}},
        }
        self.assertEqual(self.codes(sidecar), [])

    def test_repeated_reference_is_one_substitution(self):
        # Every occurrence of a reference gets the same value, so 20 occurrences are 3 substitutions, not 3**20.
        groups = ", ".join(f"(Label/L{number}, {{color}})" for number in range(20))
        sidecar = {"event_code": {"HED": {"face": groups}}, "color": self.COLOR}
        self.assertEqual(self.codes(sidecar), [])


class TestDefinitionErrorsReportedOnce(unittest.TestCase):
    """An error in a sidecar string that holds a definition is reported once (issue #1528)."""

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = schema.load_schema_version("8.4.0")

    def sidecar_json(self, hed_string):
        return json.dumps({"defs": {"HED": {"a": hed_string}}})

    def sidecar_codes(self, hed_string):
        return [
            issue["code"] for issue in Sidecar(io.StringIO(self.sidecar_json(hed_string))).validate(self.hed_schema)
        ]

    def test_error_inside_definition(self):
        for hed_string, code in [
            ("(Definition/Fast/#, (Speed/# furlongs))", "UNITS_INVALID"),
            ("(Definition/Odd, (Blechx))", "TAG_INVALID"),
        ]:
            with self.subTest(hed_string=hed_string):
                self.assertEqual(self.sidecar_codes(hed_string), [code])
                sidecar = Sidecar(io.StringIO(self.sidecar_json(hed_string)))
                table = TabularInput(io.StringIO("onset\tduration\tdefs\n1\t0\ta\n"), sidecar=sidecar)
                self.assertEqual([issue["code"] for issue in table.validate(self.hed_schema)], [code])

    def test_error_beside_definition(self):
        codes = self.sidecar_codes("Blechx, (Definition/X, (Red))")
        self.assertEqual(codes.count("TAG_INVALID"), 1)

    def test_extraction_issues_kept(self):
        # Issues found only while extracting the definitions are still reported.
        self.assertEqual(
            self.sidecar_codes("(Definition/Old, (Red)), (Definition/Old, (Blue))"), ["DEFINITION_INVALID"]
        )
        self.assertEqual(self.sidecar_codes("(Definition/A/B, (Red))"), ["DEFINITION_INVALID"])

    def test_warning_in_definition_string_once(self):
        # Context added twice used to repeat the span text, so the copy from definition extraction no longer
        # matched the issue already reported and both were kept.
        hed_string = "(Definition/D, (Item/OtherExt))"
        sidecar = Sidecar(io.StringIO(self.sidecar_json(hed_string)))
        issues = sidecar.validate(self.hed_schema, error_handler=ErrorHandler(check_for_warnings=True))
        extended = [issue for issue in issues if issue["code"] == "TAG_EXTENDED"]
        self.assertEqual(len(extended), 1)
        self.assertEqual(extended[0]["message"].count("Problem spans string indexes"), 1)


class TestDefinitionLocation(unittest.TestCase):
    """A misplaced definition in a sidecar breaks one rule or two (DEFINITION_INVALID).

    First rule: a Definition tag not in a top-level group (the group checks, message "...top level group..." or
    "...must be in a group..."). Second rule: a string with a definition holding something other than definition
    groups (message "...only definition groups."), or an entry mixing definitions and other annotations.
    """

    TOP = "top level group"
    IN_GROUP = "must be in a group"
    ONLY_DEFS = "may hold only definition groups"

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = schema.load_schema_version("8.4.0")

    def reasons(self, annotations):
        sidecar = Sidecar(io.StringIO(json.dumps({"defs": {"HED": annotations}})))
        issues = sidecar.validate(self.hed_schema)
        self.assertEqual({issue["code"] for issue in issues} - {"DEFINITION_INVALID"}, set())
        found = []
        for issue in issues:
            reasons = [
                r for r in (self.TOP, self.IN_GROUP, self.ONLY_DEFS, "entry that also holds") if r in issue["message"]
            ]
            # An issue with any other message is kept whole, so an unexpected report makes the comparison fail.
            found.append((str(issue["source_tag"]), reasons[0] if reasons else issue["message"]))
        return sorted(found)

    def test_reason_a_only(self):
        self.assertEqual(self.reasons({"a": "((Definition/TestDef))"}), [("Definition/TestDef", self.TOP)])
        self.assertEqual(self.reasons({"a": "Definition/TestDef"}), [("Definition/TestDef", self.IN_GROUP)])
        # The valid definition beside the nested one is not blamed.
        self.assertEqual(
            self.reasons({"a": "(Definition/A, (Blue)), ((Definition/B, (Red)))"}), [("Definition/B", self.TOP)]
        )

    def test_reason_k_only(self):
        for hed_string in ["Red, (Definition/TestDef)", "(Definition/TestDef), Red"]:
            with self.subTest(hed_string=hed_string):
                self.assertEqual(self.reasons({"a": hed_string}), [("Definition/TestDef", self.ONLY_DEFS)])

    def test_both_reasons(self):
        # Red is not part of a definition, and the definition is not in a top-level group.
        self.assertEqual(
            self.reasons({"a": "(Red, (Definition/In, (Blue)))"}),
            [("Definition/In", self.ONLY_DEFS), ("Definition/In", self.TOP)],
        )

    def test_entry_with_other_annotations(self):
        self.assertEqual(self.reasons({"a": "(Definition/A)", "b": "Red"}), [("Definition/A", "entry that also holds")])

    def test_definition_groups_only_valid(self):
        self.assertEqual(self.reasons({"a": "(Definition/A, (Blue)), (Definition/B)"}), [])


class TestHedValueStructure(unittest.TestCase):
    """The value of a "HED" key is a string or a dictionary whose values are strings (SIDECAR_INVALID)."""

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = schema.load_schema_version("8.5.0")

    def codes(self, sidecar_dict):
        return [issue["code"] for issue in Sidecar(io.StringIO(json.dumps(sidecar_dict))).validate(self.hed_schema)]

    def row_issues(self, sidecar_dict, columns, cells):
        text = "\t".join(columns) + "\n" + "\t".join(cells) + "\n"
        table = TabularInput(io.StringIO(text), sidecar=Sidecar(io.StringIO(json.dumps(sidecar_dict))))
        return table.validate(self.hed_schema, error_handler=ErrorHandler(check_for_warnings=True))

    def test_wrong_type(self):
        for value in (3, 0, True, False, None, [], ["Red"]):
            with self.subTest(hed=value):
                self.assertEqual(self.codes({"a": {"HED": value}}), ["SIDECAR_INVALID"])
        for value in (3, 0, True, False, None, [], ["Red"], {}, {"x": "Red"}):
            with self.subTest(annotation=value):
                self.assertEqual(self.codes({"a": {"HED": {"go": value}}}), ["SIDECAR_INVALID"])

    def test_hed_as_category_key(self):
        self.assertEqual(self.codes({"a": {"HED": {"HED": "Red"}}}), ["SIDECAR_INVALID"])
        self.assertEqual(self.codes({"a": {"HED": {"HED": 3}}}), ["SIDECAR_INVALID"])
        self.assertEqual(self.codes({"a": {"HED": {"hed": "Red"}}}), [])

    def test_empty_dictionary_is_valid(self):
        empty = {"a": {"HED": {}}}
        self.assertEqual(self.codes(empty), [])
        self.assertEqual(self.codes({**empty, "b": {"HED": {"x": "Red, {a}"}}}), [])
        issues = self.row_issues(empty, ["onset", "duration", "a"], ["1.0", "n/a", "go"])
        self.assertEqual([issue["code"] for issue in issues], ["SIDECAR_KEY_MISSING"])
        self.assertEqual(issues[0]["severity"], ErrorSeverity.WARNING)
        self.assertEqual(self.row_issues(empty, ["onset", "duration", "a"], ["1.0", "n/a", "n/a"]), [])

    def test_empty_and_nested_braces(self):
        value_column = {"HED": "Label/#"}
        for text in ("(Red, {})", "{}", "(Red, {{b}})", "(Red, {{}})", "(Red, {b)"):
            with self.subTest(text=text):
                self.assertEqual(self.codes({"a": {"HED": {"x": text}}, "b": value_column}), ["SIDECAR_BRACES_INVALID"])
        self.assertEqual(self.codes({"a": {"HED": {"x": "(Red, {b})"}}, "b": value_column}), [])


class TestDefinitionInReferencedEntry(unittest.TestCase):
    """An entry that another entry names in curly braces may not hold a definition (DEFINITION_INVALID)."""

    DEFINITION = "(Definition/New, (Red))"

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = schema.load_schema_version("8.5.0")

    def issues(self, sidecar_dict):
        return Sidecar(io.StringIO(json.dumps(sidecar_dict))).validate(self.hed_schema)

    def test_reported_once_per_definition(self):
        entry = {"HED": {"p": self.DEFINITION}}
        for name, sidecar_dict in {
            "alone": {"a": {"HED": {"x": "{b}"}}, "b": entry},
            "beside a tag": {"a": {"HED": {"x": "Blue, {b}"}}, "b": entry},
            "in a group": {"a": {"HED": {"x": "(Blue, {b})"}}, "b": entry},
            "two entries name it": {
                "a": {"HED": {"x": "(Blue, {b})"}},
                "c": {"HED": {"x": "(Green, {b})"}},
                "b": entry,
            },
            "two columns named": {
                "a": {"HED": {"x": "(Blue, {b}), {c}"}},
                "b": entry,
                "c": {"HED": {"p": "Green"}},
            },
            "string entry": {"a": {"HED": {"x": "{b}"}}, "b": {"HED": self.DEFINITION}},
            "beside an annotation": {"a": {"HED": {"x": "{b}"}}, "b": {"HED": {"p": self.DEFINITION, "q": "Green"}}},
            "in one string with a tag": {"a": {"HED": {"x": "{b}"}}, "b": {"HED": {"p": self.DEFINITION + ", Green"}}},
        }.items():
            with self.subTest(name=name):
                issues = self.issues(sidecar_dict)
                self.assertEqual([issue["code"] for issue in issues], ["DEFINITION_INVALID"])
                self.assertEqual(issues[0][ErrorContext.SIDECAR_COLUMN_NAME], "b")

    def test_two_definitions(self):
        entry = {"HED": {"p": self.DEFINITION, "q": "(Definition/Other, (Blue))"}}
        issues = self.issues({"a": {"HED": {"x": "(Blue, {b})"}}, "b": entry})
        self.assertEqual([issue["code"] for issue in issues], ["DEFINITION_INVALID"] * 2)

    def test_entry_not_referenced_is_valid(self):
        sidecar_dict = {"a": {"HED": {"x": "Blue, {c}"}}, "b": {"HED": {"p": self.DEFINITION}}, "c": {"HED": "Label/#"}}
        self.assertEqual(self.issues(sidecar_dict), [])
