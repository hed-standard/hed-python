import io
import json
import os
import shutil
import unittest
from unittest import mock

import pandas as pd

from hed import Sidecar, SpreadsheetInput, TabularInput, load_schema_version
from hed.errors.error_reporter import ErrorHandler
from hed.errors.error_types import ErrorContext, ValidationErrors
from hed.models.column_source import ListColumnSource
from hed.schema.hed_schema_constants import HedKey
from hed.validator import SpreadsheetValidator


class TestSpreadsheetValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = load_schema_version("8.4.0")
        cls.validator = SpreadsheetValidator(cls.schema)
        base = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../data/")
        cls.base_data_dir = base
        cls.hed_schema = load_schema_version("8.0.0")
        default = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/spreadsheet_validator_tests/ExcelMultipleSheets.xlsx"
        )
        cls.default_test_file_name = default
        cls.generic_file_input = SpreadsheetInput(default)
        base_output = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../data/tests_output/")
        cls.base_output_folder = base_output
        os.makedirs(base_output, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base_output_folder)

    def test_basic_validate(self):
        hed_input = self.default_test_file_name
        has_column_names = True
        column_prefix_dictionary = {1: "Label/", 3: "Description"}
        tag_columns = [4]
        worksheet_name = "LKT 8HED3"

        file_input = SpreadsheetInput(
            hed_input,
            has_column_names=has_column_names,
            worksheet_name=worksheet_name,
            tag_columns=tag_columns,
            column_prefix_dictionary=column_prefix_dictionary,
        )

        self.assertTrue(isinstance(file_input.dataframe_a, pd.DataFrame))
        self.assertTrue(isinstance(file_input.series_a, pd.Series))
        self.assertTrue(file_input.dataframe_a.size)

        issues = file_input.validate(self.schema)
        self.assertTrue(len(issues), 1)

    def test_invalid_onset_invalid_column(self):
        def_dict = "(Definition/DefaultOnset, (Event))"
        base_df = pd.DataFrame({"HED": ["Event, (Age/5, Label/Example)", "Age/1, Label/Example", "Age/3, (Event)"]})

        self.df_with_onset = base_df.copy()
        self.df_with_onset["onset"] = [1, 2, 3]
        self.df_without_onset = base_df.copy()

        # No tags in either of these
        issues = self.validator.validate(TabularInput(self.df_without_onset), extra_def_dicts=def_dict)
        self.assertEqual(len(issues), 0)

        issues = self.validator.validate(TabularInput(self.df_with_onset), extra_def_dicts=def_dict)
        self.assertEqual(len(issues), 0)

        base_has_tags_df = pd.DataFrame(
            {
                "HED": [
                    "(Onset, Def/DefaultOnset)",
                    "(Inset, Def/DefaultOnset), (Event, Age/2)",
                    "(Offset, Def/DefaultOnset), (Age/4)",
                ]
            }
        )

        self.df_with_onset_has_tags = base_has_tags_df.copy()
        self.df_with_onset_has_tags["onset"] = [1, 2, 3]
        self.df_without_onset_has_tags = base_has_tags_df.copy()

        issues = self.validator.validate(TabularInput(self.df_without_onset_has_tags), extra_def_dicts=def_dict)
        self.assertEqual(len(issues), 3)
        self.assertEqual(issues[0]["code"], ValidationErrors.TEMPORAL_TAG_ERROR)
        issues = self.validator.validate(TabularInput(self.df_with_onset_has_tags), extra_def_dicts=def_dict)
        self.assertEqual(len(issues), 0)

        base_has_tags_unordered_df = pd.DataFrame(
            {
                "HED": [
                    "(Onset, Def/DefaultOnset)",
                    "(Offset, Def/DefaultOnset), (Age/4)",
                    "(Inset, Def/DefaultOnset), (Event, Age/2)",
                ]
            }
        )
        self.df_with_onset_has_tags_unordered = base_has_tags_unordered_df.copy()
        self.df_with_onset_has_tags_unordered["onset"] = [1, 2, 3]
        self.df_without_onset_has_tags_unordered = base_has_tags_unordered_df.copy()

        issues = self.validator.validate(
            TabularInput(self.df_without_onset_has_tags_unordered), extra_def_dicts=def_dict
        )
        self.assertEqual(len(issues), 3)
        self.assertEqual(issues[0]["code"], ValidationErrors.TEMPORAL_TAG_ERROR)
        issues = self.validator.validate(TabularInput(self.df_with_onset_has_tags_unordered), extra_def_dicts=def_dict)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["code"], ValidationErrors.TEMPORAL_TAG_ERROR)

    def test_empty(self):
        spreadsheet = SpreadsheetInput(
            file=io.StringIO("BadFile"),
            worksheet_name=None,
            file_type=".tsv",
            tag_columns=[3],
            has_column_names=True,
            column_prefix_dictionary=None,
            name="spreadsheets.tsv",
        )
        error_handler = ErrorHandler(check_for_warnings=True)
        issues = self.validator.validate(spreadsheet, error_handler=error_handler)
        self.assertEqual(len(issues), 0)

    def test_tabular_with_hed(self):
        sidecar_hed_json = """
           {
               "event_code": {
                   "HED": {
                        "face": "{HED}",
                        "ball": "Red"
                   }
               }
           }
           """
        sidecar = Sidecar(io.StringIO(sidecar_hed_json))
        issues = sidecar.validate(self.hed_schema)
        self.assertEqual(len(issues), 0)
        data = [["onset", "duration", "event_code", "HED"], [4.5, 0, "face", "Black"], [5.0, 0, "n/a", ""]]
        df = pd.DataFrame(data[1:], columns=data[0])
        my_tab = TabularInput(df, sidecar=sidecar, name="test_no_hed")
        error_handler = ErrorHandler(check_for_warnings=False)
        issues = self.validator.validate(my_tab, error_handler=error_handler)
        self.assertEqual(len(issues), 0)

    def test_tabular_no_hed(self):
        sidecar_hed_json = """
        {
            "event_code": {
                "HED": {
                     "face": "{HED}",
                     "ball": "Red"
                }
            }
        }
        """
        sidecar = Sidecar(io.StringIO(sidecar_hed_json))
        issues = sidecar.validate(self.hed_schema)
        self.assertEqual(len(issues), 0)
        data = [["onset", "duration", "event_code"], [4.5, 0, "face"], [5.0, 0, "ball"]]
        df = pd.DataFrame(data[1:], columns=data[0])
        my_tab = TabularInput(df, sidecar=sidecar, name="test_no_hed")
        error_handler = ErrorHandler(check_for_warnings=False)
        issues = self.validator.validate(my_tab, error_handler=error_handler)
        self.assertEqual(len(issues), 0)

    def test_onset_na(self):
        # Test with no sidecar
        def_dict = "(Definition/Def1, (Event))"
        tsv = {
            "onset": [0.0, 1.2, 1.2, 3.0, "n/a", 3.5, "n/a", 6],
            "duration": [0.5, "n/a", "n/a", "n/a", "n/a", "n/a", "n/a", "n/a"],
            "event_code": ["show", "respond", "show", "respond", "whatever", "show", "whatelse", "respond"],
            "HED": [
                "Age/100",
                "(Def/Def1, Onset)",
                "Red",
                "n/a",
                "Green",
                "(Def/Def1, Offset)",
                "Female,(Def/Def1,Onset)",
                "n/a",
            ],
        }
        df_with_nans = pd.DataFrame(tsv)
        issues = self.validator.validate(TabularInput(df_with_nans), extra_def_dicts=def_dict)
        # The n/a onsets are not out of order (ONSETS_UNORDERED ignores rows without a numeric onset).
        self.assertEqual(len(issues), 2)
        self.assertEqual(issues[1]["code"], ValidationErrors.TEMPORAL_TAG_ERROR)

        # Test with sidecar
        sidecar_dict = {
            "event_code": {
                "HED": {
                    "show": "Sensory-event,Visual-presentation",
                    "respond": "Press",
                    "whatever": "Black",
                    "whatelse": "Purple",
                }
            }
        }

        sidecar1 = Sidecar(io.StringIO(json.dumps(sidecar_dict)))
        issues1 = self.validator.validate(TabularInput(df_with_nans, sidecar=sidecar1), extra_def_dicts=def_dict)
        self.assertEqual(len(issues1), 1)
        self.assertEqual(issues1[0]["code"], ValidationErrors.TEMPORAL_TAG_ERROR)

        # The whatelse does not use the bad HED columns and HED column appears in {} so only when assembled is used.
        sidecar_dict["event_code"]["HED"]["whatever"] = "Black, {HED}"
        sidecar2 = Sidecar(io.StringIO(json.dumps(sidecar_dict)))
        issues2 = self.validator.validate(TabularInput(df_with_nans, sidecar=sidecar2), extra_def_dicts=def_dict)
        self.assertEqual(issues2, [])

    def test_delay_without_conversion_factor(self):
        # 'Delay/3 month' is valid HED but month has no conversionFactor, so the delayed onset cannot be
        # computed. Validation must report this as a TEMPORAL_TAG_ERROR on that row, not raise, and the
        # onset checks must still run for the rest of the file.
        def_dict = "(Definition/Def1, (Event))"
        tsv = {
            "onset": [0.0, 1.0, 2.0, 3.0],
            "duration": ["n/a", "n/a", "n/a", "n/a"],
            "HED": [
                "(Def/Def1, Onset)",
                "(Delay/3 month, (Red))",
                "(Delay/3 s, (Green))",
                "(Def/Def1, Offset)",
            ],
        }
        issues = self.validator.validate(TabularInput(pd.DataFrame(tsv)), extra_def_dicts=def_dict)
        self.assertEqual(len(issues), 1, issues)
        self.assertEqual(issues[0]["code"], ValidationErrors.TEMPORAL_TAG_ERROR)
        self.assertEqual(issues[0][ErrorContext.ROW], 3)  # 1-based, plus the header row
        self.assertIn("Delay/3 month", issues[0]["message"])

        # An unmatched Offset later in the file is still reported, so the onset checks did run.
        tsv["HED"][0] = "Blue"
        issues = self.validator.validate(TabularInput(pd.DataFrame(tsv)), extra_def_dicts=def_dict)
        self.assertEqual(
            [(issue["code"], issue[ErrorContext.ROW]) for issue in issues],
            [(ValidationErrors.TEMPORAL_TAG_ERROR, 3), (ValidationErrors.TEMPORAL_TAG_ERROR, 5)],
        )

    def test_duration_without_conversion_factor_in_timeline_file(self):
        # In a timeline file a Duration gives the end time of its group, so 'Duration/3 year' (year has no
        # conversionFactor) is a TEMPORAL_TAG_ERROR, as is a non-convertible Duration paired with a
        # convertible Delay. Convertible durations pass. The Duration group is reported, not dropped, so the
        # onset checks still see every row.
        def_dict = "(Definition/Def1, (Event))"
        tsv = {
            "onset": [0.0, 1.0, 2.0, 3.0, 4.0],
            "duration": ["n/a", "n/a", "n/a", "n/a", "n/a"],
            "HED": [
                "(Def/Def1, Onset)",
                "(Duration/3 year, (Red))",
                "(Delay/2 s, Duration/1 month, (Green))",
                "(Duration/3 day, (Blue)), (Delay/2 s, Duration/4 hours, (Green))",
                "(Def/Def1, Offset)",
            ],
        }
        issues = self.validator.validate(TabularInput(pd.DataFrame(tsv)), extra_def_dicts=def_dict)
        self.assertEqual(len(issues), 2, issues)
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TEMPORAL_TAG_ERROR] * 2)
        self.assertEqual([issue[ErrorContext.ROW] for issue in issues], [3, 4])  # 1-based, plus the header row
        self.assertIn("Duration/3 year", issues[0]["message"])
        self.assertIn("Duration/1 month", issues[1]["message"])

        # Both halves of a group with a non-convertible Delay and a non-convertible Duration are reported.
        tsv["HED"][2] = "(Delay/2 month, Duration/1 year, (Green))"
        issues = self.validator.validate(TabularInput(pd.DataFrame(tsv)), extra_def_dicts=def_dict)
        messages = " ".join(issue["message"] for issue in issues)
        self.assertEqual(len(issues), 3, issues)
        self.assertIn("Delay/2 month", messages)
        self.assertIn("Duration/1 year", messages)

    def test_duration_any_unit_in_non_timeline_file(self):
        # Without an onset column nothing is placed on a timeline, so Duration may use any valid time unit
        # (participants.tsv style). Delay stays banned there, reported by the existing no-onset check.
        df = pd.DataFrame(
            {"participant_id": ["sub-01", "sub-02"], "HED": ["(Duration/3 year, (Red))", "(Duration/6 month, (Blue))"]}
        )
        issues = self.validator.validate(TabularInput(df))
        self.assertEqual(
            [issue["code"] for issue in issues if issue["code"] != ValidationErrors.HED_UNKNOWN_COLUMN], []
        )

        df = pd.DataFrame({"participant_id": ["sub-01"], "HED": ["(Delay/3 year, (Red))"]})
        issues = self.validator.validate(TabularInput(df))
        codes = [issue["code"] for issue in issues]
        self.assertIn(ValidationErrors.TEMPORAL_TAG_ERROR, codes)

    def _small_events(self):
        return TabularInput(pd.DataFrame({"onset": [1.0, 2.0], "duration": [0, 0], "HED": ["Red", "InvalidTagXYZ"]}))

    def test_validate_without_name_adds_no_filename_context(self):
        """With no name, the validator adds no FILE_NAME context and leaves the caller's context intact."""
        error_handler = ErrorHandler()
        error_handler.push_error_context(ErrorContext.TABLE_NAME, "trials")

        issues = self.validator.validate(self._small_events(), error_handler=error_handler)

        self.assertGreater(len(issues), 0)
        for issue in issues:
            self.assertNotIn("ec_filename", issue)
            self.assertEqual(issue.get("ec_table_name"), "trials")
        self.assertEqual(error_handler.error_context, [(ErrorContext.TABLE_NAME, "trials")])

    def test_validate_with_name_keeps_filename_context(self):
        """With a name, every issue carries it as ec_filename, as before."""
        error_handler = ErrorHandler()

        issues = self.validator.validate(self._small_events(), name="events.tsv", error_handler=error_handler)

        self.assertGreater(len(issues), 0)
        self.assertTrue(all(issue.get("ec_filename") == "events.tsv" for issue in issues))
        self.assertEqual(error_handler.error_context, [])

    def test_tabular_input_validate_empty_name_suppresses_filename_context(self):
        """TabularInput.validate with name="" adds no FILE_NAME context even though the input has a name."""
        named = TabularInput(
            pd.DataFrame({"onset": [1.0], "duration": [0], "HED": ["InvalidTagXYZ"]}), name="events.tsv"
        )

        issues = named.validate(self.schema)
        self.assertGreater(len(issues), 0)
        self.assertTrue(all(issue.get("ec_filename") == "events.tsv" for issue in issues))

        issues = named.validate(self.schema, name="")
        self.assertGreater(len(issues), 0)
        self.assertTrue(all("ec_filename" not in issue for issue in issues))

    def test_validate_pops_context_on_onset_na_early_return(self):
        """The early return on onset n/a issues must not leave the FILE_NAME context on the stack."""
        # A temporal tag on a row whose onset is n/a is reported as TEMPORAL_TAG_ERROR by the assembly
        # stage, which then returns early. The first row's group is fine on its own, so the earlier
        # stages pass and the assembly stage is reached.
        def_dict = "(Definition/MyDef, (Event))"
        tsv = "onset\tduration\tHED\n1.0\t0\t(Red, Blue)\nn/a\t0\t(Onset, Def/MyDef)\n"
        error_handler = ErrorHandler()

        issues = self.validator.validate(
            TabularInput(io.StringIO(tsv)), extra_def_dicts=def_dict, name="events.tsv", error_handler=error_handler
        )

        codes = {issue["code"] for issue in issues}
        # The n/a onset is not out of order: ONSETS_UNORDERED ignores rows without a numeric onset.
        self.assertEqual(codes, {ValidationErrors.TEMPORAL_TAG_ERROR})
        self.assertTrue(all(issue.get("ec_filename") == "events.tsv" for issue in issues))
        self.assertEqual(error_handler.error_context, [])

    def test_hed_column_errors_stop_before_assembly(self):
        """An invalid tag in the HED column stops the run before the assembly stage's onset checks."""
        tsv = "onset\tduration\tHED\n1.0\t0\tInvalidTagXYZ\nn/a\t0\t(Onset, Def/MyDef)\n"
        error_handler = ErrorHandler()

        issues = self.validator.validate(TabularInput(io.StringIO(tsv)), name="events.tsv", error_handler=error_handler)

        codes = {issue["code"] for issue in issues}
        self.assertIn(ValidationErrors.TAG_INVALID, codes)
        self.assertNotIn(ValidationErrors.TEMPORAL_TAG_ERROR, codes)
        self.assertEqual(error_handler.error_context, [])


class TestDuplicateColumns(unittest.TestCase):
    """Stage 0: a header that repeats a column name is TABULAR_INVALID and nothing else."""

    @classmethod
    def setUpClass(cls):
        cls.schema = load_schema_version("8.4.0")
        cls.fixture = os.path.realpath(
            os.path.join(os.path.dirname(__file__), "../data/spreadsheet_validator_tests/duplicate_columns.tsv")
        )

    def _validate(self, tabular):
        error_handler = ErrorHandler(check_for_warnings=True)
        issues = tabular.validate(self.schema, error_handler=error_handler)
        self.assertEqual(error_handler.error_context, [])
        return issues

    def test_repeated_hed_columns(self):
        text = "response\tresponse\tHED\tHED\nx\ty\tInvalidTagXYZ\tRed\n"
        issues = self._validate(TabularInput(io.StringIO(text), name="events.tsv"))
        # One issue per repeated name, in order of its second appearance; the invalid tag is never checked.
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID] * 2)
        self.assertEqual([issue[ErrorContext.COLUMN] for issue in issues], ["response", "HED"])
        self.assertEqual([issue[ErrorContext.FILE_NAME] for issue in issues], ["events.tsv"] * 2)
        self.assertNotIn(ErrorContext.ROW, issues[0])
        self.assertIn("'response' appears more than once", issues[0]["message"])

    def test_repeated_column_with_sidecar(self):
        # The sidecar has an invalid tag too; the repeated column is reported before the sidecar stage.
        sidecar = Sidecar(io.StringIO(json.dumps({"trial": {"HED": {"go": "Red", "stop": "InvalidTagXYZ"}}})))
        issues = self._validate(TabularInput(self.fixture, sidecar=sidecar))
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]["code"], ValidationErrors.TABULAR_INVALID)
        self.assertEqual(issues[0][ErrorContext.COLUMN], "trial")
        self.assertEqual(issues[0][ErrorContext.FILE_NAME], self.fixture)

    def test_empty_name_drops_file_context(self):
        tabular = TabularInput(io.StringIO("HED\tHED\nRed\tBlue\n"), name="events.tsv")
        issues = tabular.validate(self.schema, name="")
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID])
        self.assertNotIn(ErrorContext.FILE_NAME, issues[0])

    def test_single_columns_not_reported(self):
        sidecar = Sidecar(io.StringIO(json.dumps({"trial": {"HED": {"go": "Red", "stop": "Blue"}}})))
        text = "onset\tduration\ttrial\ttrial_type\tHED\n1.0\t0\tgo\tx\tGreen\n"
        issues = self._validate(TabularInput(io.StringIO(text), sidecar=sidecar))
        self.assertNotIn(ValidationErrors.TABULAR_INVALID, [issue["code"] for issue in issues])

    def test_list_column_source_unaffected(self):
        source = ListColumnSource({"trial": ["go"], "trial.1": ["stop"], "HED": ["Red"]})
        issues = SpreadsheetValidator(self.schema).validate(
            source, error_handler=ErrorHandler(check_for_warnings=False)
        )
        self.assertEqual(issues, [])


class _NamedColumnSource(ListColumnSource):
    """A column source whose names are given as a list, so it can hold repeated, padded and blank names
    (as an NWB table can); the cells are taken from the first column of that name."""

    def __init__(self, names, columns):
        super().__init__(columns)
        self._names = list(names)

    def column_names(self) -> list:
        return list(self._names)


class TestPaddedAndBlankColumns(unittest.TestCase):
    """Stage 0: padded (b), blank (c) and repeated (a) column names, in that order, and nothing else."""

    @classmethod
    def setUpClass(cls):
        cls.schema = load_schema_version("8.4.0")

    def _validate(self, tabular, **kwargs):
        error_handler = ErrorHandler(check_for_warnings=True)
        issues = tabular.validate(self.schema, error_handler=error_handler, **kwargs)
        self.assertEqual(error_handler.error_context, [])
        return issues

    def test_padded_name_stops_before_sidecar(self):
        # The sidecar has an invalid tag; the padded name is reported first and alone.
        sidecar = Sidecar(io.StringIO(json.dumps({"trial": {"HED": {"go": "InvalidTagXYZ"}}})))
        text = "onset\tduration\ttrial \tHED\n1.0\t0\tgo\tInvalidTagXYZ\n"
        issues = self._validate(TabularInput(io.StringIO(text), sidecar=sidecar, name="events.tsv"))
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID])
        self.assertEqual(issues[0][ErrorContext.COLUMN], "trial ")
        self.assertEqual(issues[0][ErrorContext.FILE_NAME], "events.tsv")
        self.assertIn("'trial '", issues[0]["message"])
        self.assertIn("begins or ends with whitespace", issues[0]["message"])

    def test_blank_name_reported_by_position(self):
        issues = self._validate(TabularInput(io.StringIO("onset\t\tHED\t\n1.0\tx\tRed\ty\n"), name="events.tsv"))
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID] * 2)
        self.assertIn("Column 2 ", issues[0]["message"])
        self.assertIn("Column 4 ", issues[1]["message"])
        self.assertNotIn(ErrorContext.COLUMN, issues[0])

    def test_order_padded_blank_repeated(self):
        text = "trial\ttrial\t\tHED \tonset\n1\t2\t3\tRed\t4\n"
        issues = self._validate(SpreadsheetInput(io.StringIO(text), file_type=".tsv", tag_columns=["HED "]))
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID] * 3)
        self.assertIn("'HED '", issues[0]["message"])
        self.assertIn("Column 3 ", issues[1]["message"])
        self.assertIn("'trial' appears more than once", issues[2]["message"])

    def test_spreadsheet_without_names_not_checked(self):
        text = " a\t\tRed\n b\tx\tBlue\n"
        spreadsheet = SpreadsheetInput(io.StringIO(text), file_type=".tsv", tag_columns=[2], has_column_names=False)
        self.assertEqual(self._validate(spreadsheet), [])

    def test_plain_column_source(self):
        names = ["onset", "trial", "trial", " HED", ""]
        source = _NamedColumnSource(names, {"onset": [1.0], "trial": ["go"], " HED": ["Red"], "": ["x"]})
        issues = SpreadsheetValidator(self.schema).validate(source, error_handler=ErrorHandler(), name="table")
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID] * 3)
        self.assertEqual(issues[0][ErrorContext.COLUMN], " HED")
        self.assertIn("Column 5 ", issues[1]["message"])
        self.assertEqual(issues[2][ErrorContext.COLUMN], "trial")
        self.assertEqual([issue[ErrorContext.FILE_NAME] for issue in issues], ["table"] * 3)

    def test_unnamed_dataframe_label_is_ordinary(self):
        # A DataFrame's labels are taken literally: "Unnamed: 1" is a name, not a blank cell.
        frame = pd.DataFrame({"onset": ["1.0"], "Unnamed: 1": ["x"], "HED": ["Red"]})
        issues = self._validate(TabularInput(frame))
        self.assertNotIn(ValidationErrors.TABULAR_INVALID, [issue["code"] for issue in issues])


class TestPaddedValues(unittest.TestCase):
    """Stage 2: a padded value in a categorical or value column is TABULAR_INVALID."""

    SIDECAR = {"trial": {"HED": {"go": "Experimental-trial", "stop": "Agent-action"}}, "age": {"HED": "Age/#"}}

    @classmethod
    def setUpClass(cls):
        cls.schema = load_schema_version("8.4.0")

    def _validate(self, rows, header="onset\tduration\ttrial\tage\tHED", warnings=False):
        text = "\n".join([header, *rows]) + "\n"
        tabular = TabularInput(io.StringIO(text), sidecar=Sidecar(io.StringIO(json.dumps(self.SIDECAR))))
        error_handler = ErrorHandler(check_for_warnings=warnings)
        issues = tabular.validate(self.schema, error_handler=error_handler)
        self.assertEqual(error_handler.error_context, [])
        return issues

    def test_padded_categorical_values(self):
        for cell in ("go ", " go", " ", "n/a "):
            with self.subTest(cell=cell):
                issues = self._validate([f"1.0\t0\t{cell}\t30\tRed"], warnings=True)
                # The padded value alone: no SIDECAR_KEY_MISSING warning for it as well.
                self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID])
                self.assertEqual(issues[0][ErrorContext.COLUMN], "trial")
                self.assertEqual(issues[0][ErrorContext.ROW], 2)
                self.assertIn(repr(cell), issues[0]["message"])

    def test_padded_value_column(self):
        for cell in ("30 ", " 30"):
            with self.subTest(cell=cell):
                issues = self._validate([f"1.0\t0\tgo\t{cell}\tRed"])
                # TABULAR_INVALID instead of VALUE_INVALID or UNITS_INVALID.
                self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID])
                self.assertEqual(issues[0][ErrorContext.COLUMN], "age")

    def test_once_per_distinct_value_and_stops_before_the_hed_column(self):
        rows = ["1.0\t0\tgo \t30\tInvalidTagXYZ", "2.0\t0\tgo \t30\tRed", "3.0\t0\tstop \t30\tRed"]
        issues = self._validate(rows)
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID] * 2)
        by_row = {issue[ErrorContext.ROW]: issue["row_count"] for issue in issues}
        self.assertEqual(by_row, {2: 2, 4: 1})

    def test_values_that_pass(self):
        rows = ["1.0\t0\tgo\t30\t Red ", "2.0\t0\tn/a\t\tBlue", "3.0\t0\tgo\u00a0\t30\tGreen"]
        issues = self._validate(rows, warnings=True)
        # The no-break space is not padding: that value only lacks an annotation (a warning).
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.SIDECAR_KEY_MISSING])
        unannotated = self._validate(["1.0\t0\tgo\tx \tRed"], header="onset\tduration\ttrial\tnote\tHED")
        self.assertEqual(unannotated, [])

    def test_column_source(self):
        source = ListColumnSource({"trial": ["go", "go "], "HED": ["Red", "Blue"]})
        sidecar = Sidecar(io.StringIO(json.dumps({"trial": self.SIDECAR["trial"]})))
        issues = SpreadsheetValidator(self.schema).validate(source, sidecar=sidecar, error_handler=ErrorHandler())
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID])
        self.assertEqual(issues[0][ErrorContext.ROW], 1)


class TestAssembledRows(unittest.TestCase):
    """Assembled-row checks of a timeline file (issue #1481): merged onsets, n/a onsets, Delay context."""

    SIDECAR = {"event_code": {"HED": {"show": "Sensory-event, Visual-presentation", "press": "Agent-action"}}}

    @classmethod
    def setUpClass(cls):
        cls.schema = load_schema_version("8.4.0")

    def validate(self, table, warnings=False, sidecar=True):
        sidecar_obj = Sidecar(io.StringIO(json.dumps(self.SIDECAR))) if sidecar else None
        return SpreadsheetValidator(self.schema).validate(
            TabularInput(pd.DataFrame(table), sidecar=sidecar_obj),
            error_handler=ErrorHandler(check_for_warnings=warnings),
            extra_def_dicts="(Definition/MyDef, (Label/x))",
        )

    def test_repeat_across_merged_rows_is_reported_once(self):
        table = {
            "onset": [1.0, 1.0, 2.0],
            "event_code": ["show", "press", "press"],
            "HED": ["Red", "Sensory-event", "Blue"],
        }
        issues = self.validate(table)
        self.assertEqual(
            [(issue["code"], issue[ErrorContext.ROW]) for issue in issues],
            [(ValidationErrors.TAG_EXPRESSION_REPEATED, 2)],
        )

    def test_na_onset_row_is_checked_wherever_it_sits(self):
        rows = [[1.5, "show", "Red"], [2.5, "press", "Blue"], [3.5, "show", "Green"]]
        for position in (0, 1, 3):
            with self.subTest(position=position):
                table_rows = [list(row) for row in rows]
                table_rows.insert(position, ["n/a", "show", "Sensory-event, Yellow"])
                table = {
                    "onset": [row[0] for row in table_rows],
                    "event_code": [row[1] for row in table_rows],
                    "HED": [row[2] for row in table_rows],
                }
                issues = self.validate(table)
                # Row label plus 2 (the header line and 1-based lines).
                self.assertEqual(
                    [(issue["code"], issue[ErrorContext.ROW]) for issue in issues],
                    [(ValidationErrors.TAG_EXPRESSION_REPEATED, position + 2)],
                )

    def test_onsets_closer_than_the_merge_tolerance_only_are_merged(self):
        # 5e-8 apart is above the 1e-9 merge tolerance of df_util, so the rows are separate events.
        table = {"onset": [1.0, 1.00000005], "HED": ["Sensory-event", "Sensory-event"]}
        self.assertEqual(self.validate(table, sidecar=False), [])
        table = {"onset": [1.0, 1.0000000001], "HED": ["Sensory-event", "Sensory-event"]}
        self.assertEqual(
            [issue["code"] for issue in self.validate(table, sidecar=False)],
            [ValidationErrors.TAG_EXPRESSION_REPEATED],
        )

    def test_na_onsets_do_not_make_the_file_unordered(self):
        table = {"onset": [1.0, "n/a", 2.0, "n/a", 3.0], "HED": ["Red", "Blue", "Green", "Yellow", "Black"]}
        codes = [issue["code"] for issue in self.validate(table, warnings=True, sidecar=False)]
        self.assertNotIn(ValidationErrors.ONSETS_UNORDERED, codes)
        table = {"onset": [2.0, "n/a", 1.0], "HED": ["Red", "Blue", "Green"]}
        codes = [issue["code"] for issue in self.validate(table, warnings=True, sidecar=False)]
        self.assertIn(ValidationErrors.ONSETS_UNORDERED, codes)

    def test_delay_error_keeps_the_delay_in_its_context(self):
        table = {"onset": [1.0, 2.0], "HED": ["(Delay/3 month, (Red))", "Blue"]}
        issues = self.validate(table, sidecar=False)
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TEMPORAL_TAG_ERROR])
        self.assertIn("Delay/3 month", str(issues[0][ErrorContext.HED_STRING]))

    def test_delay_group_is_placed_without_delay_when_a_tag_is_required(self):
        # A required tag outside the Delay group must not make the group look malformed: the group is a
        # fragment of its row. No released schema >= 8.0.0 has a required tag, so one is patched in.
        original = self.schema.get_tags_with_attribute

        def with_required(attribute, *args, **kwargs):
            if attribute == HedKey.Required:
                return ["Agent"]
            return original(attribute, *args, **kwargs)

        table = {"onset": [1.0, 3.0], "HED": ["Agent, (Delay/2 s, (Red))", "Agent, (Red)"]}
        with mock.patch.object(self.schema, "get_tags_with_attribute", side_effect=with_required):
            issues = self.validate(table, sidecar=False)
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TAG_EXPRESSION_REPEATED])

    def test_same_onset_group_twice_at_one_time_is_reported_once(self):
        # One defect, one code: the repeated group. TEMPORAL_TAG_ERROR also fits it, and is
        # reported only when the two groups of the anchor differ.
        repeated = {
            "one row": {"onset": [3.0], "HED": ["(Def/MyDef, Onset), (Def/MyDef, Onset)"]},
            "two rows at one onset": {"onset": [3.0, 3.0], "HED": ["(Def/MyDef, Onset)", "(Onset, Def/MyDef)"]},
            "a delayed group and a row": {
                "onset": [1.0, 3.0],
                "HED": ["(Def/MyDef, Onset, Delay/2 s)", "(Def/MyDef, Onset)"],
            },
            "two delayed groups": {
                "onset": [1.0, 2.0],
                "HED": ["(Def/MyDef, Onset, Delay/2 s)", "(Def/MyDef, Onset, Delay/1 s)"],
            },
        }
        for name, table in repeated.items():
            with self.subTest(name=name):
                codes = [issue["code"] for issue in self.validate(table, sidecar=False)]
                self.assertEqual(codes, [ValidationErrors.TAG_EXPRESSION_REPEATED])
        different = {
            "two rows at one onset": {
                "onset": [3.0, 3.0],
                "HED": ["(Def/MyDef, (Green), Onset)", "(Def/MyDef, Onset)"],
            },
            "a delayed group and a row": {
                "onset": [1.0, 3.0],
                "HED": ["(Def/MyDef, (Green), Onset, Delay/2 s)", "(Def/MyDef, Onset)"],
            },
        }
        for name, table in different.items():
            with self.subTest(name=name, groups="different"):
                codes = [issue["code"] for issue in self.validate(table, sidecar=False)]
                self.assertEqual(codes, [ValidationErrors.TEMPORAL_TAG_ERROR])


class TestTabularLines(unittest.TestCase):
    """Stage 0: TABULAR_INVALID for an empty line and a wrong cell count stops the run."""

    @classmethod
    def setUpClass(cls):
        cls.schema = load_schema_version("8.4.0")

    def _validate(self, text, sidecar=None):
        error_handler = ErrorHandler(check_for_warnings=True)
        tabular = TabularInput(io.StringIO(text), sidecar=sidecar, name="events.tsv")
        issues = tabular.validate(self.schema, error_handler=error_handler)
        self.assertEqual(error_handler.error_context, [])
        return issues

    def test_empty_line_reported_and_rows_not_validated(self):
        # The row with an invalid tag is not checked once the file has an empty line.
        issues = self._validate("onset\tHED\n1.0\tInvalidTagXYZ\n\n2.0\tBlue\n")
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID])
        self.assertEqual(issues[0][ErrorContext.ROW], 3)
        self.assertEqual(issues[0][ErrorContext.FILE_NAME], "events.tsv")
        self.assertIn("Line 3 ", issues[0]["message"])
        self.assertIn("empty", issues[0]["message"])

    def test_empty_last_line(self):
        issues = self._validate("onset\tHED\n1.0\tRed\n\n")
        self.assertEqual([issue[ErrorContext.ROW] for issue in issues], [3])

    def test_every_wrong_cell_count_reported(self):
        issues = self._validate("onset\tHED\n1.0\n2.0\tRed\tx\n3.0\tBlue\n")
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID] * 2)
        self.assertEqual([issue[ErrorContext.ROW] for issue in issues], [2, 3])
        self.assertIn("has 1 tab-separated cells", issues[0]["message"])
        self.assertIn("first line has 2", issues[0]["message"])
        self.assertIn("has 3 tab-separated cells", issues[1]["message"])

    def test_empty_line_and_wrong_count_together(self):
        issues = self._validate("onset\tHED\n1.0\n\n2.0\tRed\n")
        self.assertEqual([issue[ErrorContext.ROW] for issue in issues], [2, 3])

    def test_empty_first_line_is_blank_name(self):
        issues = self._validate("\nonset\tHED\n1.0\tRed\n")
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID] * 3)
        self.assertIn("Column 1 ", issues[0]["message"])
        self.assertEqual([issue.get(ErrorContext.ROW) for issue in issues[1:]], [2, 3])

    def test_blanks_only_line_in_one_column_table_is_padded_value(self):
        sidecar = Sidecar(io.StringIO(json.dumps({"trial": {"HED": {"go": "Experimental-trial"}}})))
        issues = self._validate("trial\ngo\n \n", sidecar=sidecar)
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID])
        self.assertIn("begins or ends with whitespace", issues[0]["message"])
        self.assertEqual(issues[0][ErrorContext.ROW], 3)

    def test_clean_files_valid(self):
        for text in [
            "onset\tHED\n1.0\tRed\n",
            "onset\tHED\r\n1.0\tRed\r\n",
            "onset\tHED\n1.0\tRed",
            "onset\tHED\n1.0\t\n",
        ]:
            with self.subTest(text=text):
                self.assertEqual(self._validate(text), [])

    def test_row_numbers_are_file_lines(self):
        issues = self._validate("onset\tHED\n1.0\tRed\n2.0\tInvalidTagXYZ\n")
        self.assertEqual([issue[ErrorContext.ROW] for issue in issues], [3])

    def test_only_a_line_ending_with_annotating_sidecar(self):
        sidecar = Sidecar(io.StringIO(json.dumps({"trial": {"HED": {"go": "Experimental-trial"}}})))
        issues = self._validate("\n", sidecar=sidecar)
        self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.TABULAR_INVALID])
        self.assertIn("Column 1 ", issues[0]["message"])

    def test_lone_cr_does_not_end_a_row(self):
        # The lone CR is inside the value of line 2, so pandas also puts the invalid tag on line 3.
        issues = self._validate("HED\nRed\rBlue\nInvalidTagXYZ\n")
        rows = [issue[ErrorContext.ROW] for issue in issues]
        self.assertNotIn(4, rows)
        self.assertEqual([issue[ErrorContext.ROW] for issue in issues if "InvalidTagXYZ" in issue["message"]], [3])


class TestDefExpandValueColumn(unittest.TestCase):
    """The value of a column whose template is a Def-expand group is checked as for a Def template."""

    def test_rows(self):
        hed_schema = load_schema_version("8.5.0")
        definitions = {"HED": {"d": "(Definition/Acc/#, (Acceleration/# m-per-s^2, Red))"}}
        for template in ("(Def-expand/Acc/#, (Acceleration/# m-per-s^2, Red))", "Def/Acc/#"):
            for value, expected in (("4.5", []), ("abc", ["VALUE_INVALID"]), ("4.5 m", ["UNITS_INVALID"])):
                with self.subTest(template=template, value=value):
                    sidecar = Sidecar(io.StringIO(json.dumps({"defs": definitions, "a": {"HED": template}})))
                    table = TabularInput(io.StringIO(f"onset\tduration\ta\n1.0\tn/a\t{value}\n"), sidecar=sidecar)
                    issues = table.validate(hed_schema, error_handler=ErrorHandler(check_for_warnings=False))
                    self.assertEqual([issue["code"] for issue in issues], expected)
