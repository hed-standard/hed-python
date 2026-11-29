import io
import os
import shutil
import unittest

from hed import schema
from hed.errors import ErrorContext, ErrorHandler, HedFileError, ValidationErrors
from hed.models import Sidecar, TabularInput


class Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_output_folder = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../data/tests_output/")
        os.makedirs(base_output_folder, exist_ok=True)

        bids_root_path = os.path.realpath(
            os.path.join(os.path.dirname(os.path.realpath(__file__)), "../data/bids_tests/eeg_ds003645s_hed")
        )
        sidecar1_path = os.path.realpath(os.path.join(bids_root_path, "task-FacePerception_events.json"))
        cls.events_path = os.path.realpath(
            os.path.join(bids_root_path, "sub-002/eeg/sub-002_task-FacePerception_run-1_events.tsv")
        )
        sidecar2_path = os.path.realpath(
            os.path.join(
                os.path.dirname(os.path.realpath(__file__)), "../data/other_tests/task-FacePerceptionSmall_events.json"
            )
        )
        cls.hed_schema = schema.load_schema_version("8.2.0")
        cls.sidecar1 = Sidecar(sidecar1_path, name="face_sub1_json")
        cls.sidecar2 = Sidecar(sidecar2_path, name="face_small_json")
        cls.base_output_folder = base_output_folder

        cls.invalid_inputs = [123, {"key": "value"}, "nonexistent_file.tsv"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base_output_folder)

    def get_tabular(self, events_list, sidecar):
        string = ""
        for event_row in events_list:
            string += "\t".join(str(x) for x in event_row) + "\n"
        file_obj = io.BytesIO(string.encode("utf-8"))
        return TabularInput(file_obj, sidecar=sidecar)

    def test_missing_column_name_issue(self):
        events_path = os.path.realpath(
            os.path.join(
                os.path.dirname(os.path.realpath(__file__)), "../data/validator_tests/bids_events_bad_column_name.tsv"
            )
        )
        json_path = os.path.realpath(
            os.path.join(os.path.dirname(os.path.realpath(__file__)), "../data/validator_tests/bids_events.json")
        )
        sidecar = Sidecar(json_path)
        issues = sidecar.validate(self.hed_schema)
        self.assertEqual(len(issues), 0)
        input_file = TabularInput(events_path, sidecar=sidecar)

        validation_issues = input_file.validate(hed_schema=self.hed_schema)
        self.assertEqual(len(validation_issues), 1)

    def test_expand_column_issues(self):
        events_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/validator_tests/bids_events_bad_category_key.tsv"
        )
        json_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/validator_tests/bids_events.json"
        )
        sidecar = Sidecar(json_path)
        issues = sidecar.validate(hed_schema=self.hed_schema)
        self.assertEqual(len(issues), 0)
        input_file = TabularInput(events_path, sidecar=sidecar)

        validation_issues = input_file.validate(hed_schema=self.hed_schema)
        self.assertEqual(validation_issues[0][ErrorContext.COLUMN], "event-type")
        self.assertEqual(len(validation_issues), 1)

    def test_nan_issues(self):
        events1 = [
            ["onset", "duration", "event-type", "HED"],
            [1.0, 0, "go", "Blue"],
            [2.0, 0, "cue", "(Delay/3.0, (Green))"],
            [3.0, 0, "go", "Red"],
        ]
        events2 = [
            ["onset", "duration", "event-type", "HED"],
            [1.0, 0, "go", "Blue"],
            ["n/a", 0, "cue", "(Delay/3.0, (Green))"],
            [3.0, 0, "go", "Red"],
            ["n/a", 0, "go", "(Duration/5, (Red))"],
        ]
        events3 = [
            ["onset", "duration", "event-type", "HED"],
            [1.0, 0, "go", "Blue"],
            ["n/a", 0, "cue", "(Delay/3.0, (Green)), (Delay/5.0, (Black))"],
            [3.0, 0, "go", "Red"],
            ["n/a", 0, "go", "(Duration/5, (Red))"],
        ]
        json_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/validator_tests/bids_events.json"
        )
        sidecar = Sidecar(json_path)

        error_handler1 = ErrorHandler(check_for_warnings=False)
        tab_input1 = self.get_tabular(events1, sidecar)
        validation_issues = tab_input1.validate(hed_schema=self.hed_schema, error_handler=error_handler1)
        self.assertEqual(len(validation_issues), 0)

        tab_input2 = self.get_tabular(events2, sidecar)
        validation_issues = tab_input2.validate(hed_schema=self.hed_schema, error_handler=error_handler1)
        self.assertEqual(len(validation_issues), 1)

        tab_input3 = self.get_tabular(events3, sidecar)
        validation_issues = tab_input3.validate(hed_schema=self.hed_schema, error_handler=error_handler1)
        self.assertEqual(len(validation_issues), 2)

        # With warnings on: no ONSETS_UNORDERED, since the n/a onsets are not part of the order.
        error_handler2 = ErrorHandler(check_for_warnings=True)
        tab_input3 = self.get_tabular(events3, sidecar)
        validation_issues = tab_input3.validate(hed_schema=self.hed_schema, error_handler=error_handler2)
        self.assertEqual(len(validation_issues), 2)
        self.assertNotIn(ValidationErrors.ONSETS_UNORDERED, [issue["code"] for issue in validation_issues])

    def test_only_empty_and_na_cells_are_missing_in_a_text_file(self):
        """A TSV cell is missing only when it is empty or n/a; nan, NaN, None and NULL are values, as for a
        DataFrame. pandas would otherwise read them as missing."""
        events = [
            ["onset", "duration", "HED"],
            [1.0, 0, "n/a"],
            [2.0, 0, ""],
            [3.0, 0, "nan"],
            [4.0, 0, "NaN"],
            [5.0, 0, "None"],
            [6.0, 0, "NULL"],
            [7.0, 0, "Red"],
        ]
        tab_input = self.get_tabular(events, None)
        self.assertEqual(tab_input.dataframe["HED"].tolist()[:2], ["n/a", "n/a"])
        self.assertEqual(
            tab_input.distinct_values("HED"), {"nan": [2], "NaN": [3], "None": [4], "NULL": [5], "Red": [6]}
        )
        # None is a HED tag (Categorical-class-value/None), so only the other three are invalid tags.
        issues = tab_input.validate(hed_schema=self.hed_schema, error_handler=ErrorHandler(check_for_warnings=False))
        self.assertEqual(sorted(issue[ErrorContext.ROW] for issue in issues), [4, 5, 7])
        self.assertTrue(all(issue["code"] == "TAG_INVALID" for issue in issues))

    def test_blank_and_duplicate_columns(self):
        filepath = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/model_tests/blank_column_name.tsv"
        )

        # A blank name no longer fails loading; validation reports it as TABULAR_INVALID (c) and stops.
        tab_input = TabularInput(filepath)
        self.assertEqual(tab_input.blank_columns, [1])
        self.assertEqual(tab_input.columns, ["onset", "", "HED"])
        issues = tab_input.validate(hed_schema=self.hed_schema)
        self.assertEqual([issue["code"] for issue in issues], ["TABULAR_INVALID"])
        self.assertIn("Column 2 ", issues[0]["message"])

        filepath = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/model_tests/duplicate_column_name.tsv"
        )
        tab_input = TabularInput(filepath)
        self.assertEqual(tab_input.duplicate_columns, ["onset"])

    def test_validate_file_warnings(self):
        issues1 = self.sidecar1.validate(hed_schema=self.hed_schema)
        self.assertFalse(issues1)
        input_file1 = TabularInput(self.events_path, sidecar=self.sidecar1)
        issues1a = input_file1.validate(hed_schema=self.hed_schema)
        self.assertEqual(len(issues1a), 1)
        self.assertEqual(issues1a[0]["code"], "HED_UNKNOWN_COLUMN")
        issues2 = self.sidecar1.validate(hed_schema=self.hed_schema, error_handler=ErrorHandler(False))
        self.assertFalse(issues2)
        input_file2 = TabularInput(self.events_path, sidecar=self.sidecar2)
        issues2a = input_file2.validate(hed_schema=self.hed_schema, error_handler=ErrorHandler(False))
        self.assertEqual(issues2a[0]["code"], "TAG_EXPRESSION_REPEATED")

    def test_invalid_file(self):
        for invalid_input in self.invalid_inputs:
            with self.subTest(input=invalid_input):
                with self.assertRaises(HedFileError):
                    TabularInput(file=invalid_input)

    def test_invalid_sidecar(self):
        for invalid_input in self.invalid_inputs:
            with self.subTest(input=invalid_input):
                with self.assertRaises(HedFileError):
                    # Replace 'valid_path.tsv' with a path to an existing .tsv file
                    TabularInput(file=self.events_path, sidecar=invalid_input)


if __name__ == "__main__":
    unittest.main()


class TestModelFixes(unittest.TestCase):
    """Wrong results and crashes on legal input in the models (2026-10 code review)."""

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = schema.load_schema_version("8.4.0")

    @staticmethod
    def sidecar(sidecar_dict):
        import json

        return Sidecar(io.StringIO(json.dumps(sidecar_dict)))

    def test_curly_braces_with_index_not_starting_at_zero(self):
        import pandas as pd

        sidecar = self.sidecar({"a": {"HED": {"x": "Red, {b}"}}, "b": {"HED": {"y": "Blue"}}})
        frame = pd.DataFrame({"onset": ["1", "2"], "a": ["x", "x"], "b": ["y", "y"]}, index=[5, 7])
        self.assertEqual([str(hed) for hed in TabularInput(frame, sidecar=sidecar).series_a], ["Red, Blue"] * 2)

    def test_assembly_keeps_dataframe_dtypes(self):
        import pandas as pd

        table = TabularInput(
            pd.DataFrame({"onset": ["1"], "a": ["x"]}), sidecar=self.sidecar({"a": {"HED": {"x": "Red"}}})
        )
        before = table.dataframe.dtypes.copy()
        _ = table.series_a
        self.assertTrue(table.dataframe.dtypes.equals(before))

    def test_empty_dataframe_cell_is_missing(self):
        import pandas as pd

        sidecar = self.sidecar({"v": {"HED": "Label/#"}})
        table = TabularInput(pd.DataFrame({"onset": ["1"], "v": [""]}), sidecar=sidecar)
        self.assertEqual(table.dataframe["v"].tolist(), ["n/a"])
        self.assertEqual(table.validate(self.hed_schema), [])

    def test_reset_column_mapper_with_path(self):
        import json
        import tempfile

        import pandas as pd

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.json")
            with open(path, "w", encoding="utf-8") as fp:
                json.dump({"a": {"HED": {"x": "Red"}}}, fp)
            table = TabularInput(pd.DataFrame({"onset": ["1"], "a": ["x"]}))
            table.reset_column_mapper(path)
            self.assertEqual([str(hed) for hed in table.series_a], ["Red"])

    def test_shrink_and_expand_defs(self):
        import pandas as pd

        from hed.models import DefinitionDict

        defs = DefinitionDict("(Definition/D, (Red))", self.hed_schema)
        table = TabularInput(pd.DataFrame({"onset": ["1"], "HED": ["(Def-expand/D, (Red))"]}))
        table.shrink_defs(self.hed_schema)
        self.assertEqual(table.dataframe["HED"].tolist(), ["Def/D"])
        table.expand_defs(self.hed_schema, defs)
        self.assertEqual(table.dataframe["HED"].tolist(), ["(Def-expand/D,(Red))"])
