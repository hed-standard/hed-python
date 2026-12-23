import os
import unittest

from hed import load_schema
from hed.errors import HedExceptions, HedFileError


class TestHedSchema(unittest.TestCase):
    base_schema_dir = "../data/schema_tests/wiki_tests/"

    @classmethod
    def setUpClass(cls):
        cls.full_base_folder = os.path.join(os.path.dirname(os.path.realpath(__file__)), cls.base_schema_dir)
        cls.files_and_errors = {
            "HED_schema_no_start.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "HED_schema_no_end.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "HED_hed_no_end.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "HED_separator_invalid.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "HED_header_missing.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "HED_header_invalid.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "empty_file.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "HED_header_invalid_version.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "HED_header_missing_version.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            # No version: the invalid library name alone would load, the missing version does not.
            "HED_header_bad_library.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "HED_schema_out_of_order.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "empty_node.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "malformed_line.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "malformed_line2.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "malformed_line3.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "malformed_line4.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "malformed_line5.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "malformed_line6.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "malformed_line7.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "empty_node.xml": HedExceptions.SCHEMA_LOAD_FAILED,
            "nowiki_end_only.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "nowiki_start_only.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "asterisk_only_line.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
            "unit_before_class.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
        }

        cls.expected_count = {
            "empty_node.mediawiki": 1,
            "malformed_line.mediawiki": 1,
            "malformed_line2.mediawiki": 2,
            "malformed_line3.mediawiki": 2,
            "malformed_line4.mediawiki": 1,
            "malformed_line5.mediawiki": 1,
            "malformed_line6.mediawiki": 2,
            "malformed_line7.mediawiki": 2,
            "HED_schema_no_start.mediawiki": 1,
        }
        cls.expected_line_numbers = {
            "empty_node.mediawiki": [9],
            "malformed_line.mediawiki": [9],
            "malformed_line2.mediawiki": [9, 9],
            "malformed_line3.mediawiki": [9, 9],
            "malformed_line4.mediawiki": [9],
            "malformed_line5.mediawiki": [9],
            "malformed_line6.mediawiki": [9, 10],
            "malformed_line7.mediawiki": [9, 10],
            "nowiki_end_only.mediawiki": [9],
            "nowiki_start_only.mediawiki": [9],
            "asterisk_only_line.mediawiki": [9],
            "unit_before_class.mediawiki": [20],
        }

    def test_invalid_schema(self):
        for filename, _error in self.files_and_errors.items():
            full_filename = self.full_base_folder + filename
            with self.assertRaises(HedFileError) as context:
                load_schema(full_filename)
                # all of these should produce exceptions.
            from hed.errors import ErrorContext, get_printable_issue_string

            # Verify basic properties of exception
            expected_line_numbers = self.expected_line_numbers.get(filename, [])
            if expected_line_numbers:
                for issue, expected in zip(context.exception.issues, expected_line_numbers, strict=False):
                    self.assertEqual(issue[ErrorContext.ROW], expected)
            issues = context.exception.issues
            # Each line error carries the one code of the failure, with its own row and message.
            for issue in issues:
                self.assertEqual(issue["code"], HedExceptions.SCHEMA_LOAD_FAILED, filename)

            self.assertIsInstance(get_printable_issue_string(issues), str)
            self.assertEqual(
                context.exception.args[0], self.files_and_errors[filename], f"Error message mismatch for {filename}"
            )
            self.assertTrue(context.exception.filename == full_filename)

    def test_merging_errors_schema(self):
        for filename, error in self.files_and_errors.items():
            full_filename = self.full_base_folder + filename
            with self.assertRaises(HedFileError) as context:
                load_schema(full_filename)
                # all of these should produce exceptions.
            from hed.errors import ErrorContext, ErrorHandler, get_printable_issue_string
            from hed.errors.error_types import SchemaAttributeErrors

            # Verify basic properties of exception
            expected_line_numbers = self.expected_line_numbers.get(filename, [])
            if expected_line_numbers:
                for issue, expected in zip(context.exception.issues, expected_line_numbers, strict=False):
                    self.assertEqual(issue[ErrorContext.ROW], expected)

            error_handler = ErrorHandler()

            error_handler.push_error_context(ErrorContext.ROW, 1)
            error_handler.push_error_context(ErrorContext.COLUMN, 2)

            issues = error_handler.format_error_with_context(
                SchemaAttributeErrors.SCHEMA_ATTRIBUTE_INVALID, "error_attribute", source_tag="error_tag"
            )
            error_handler.pop_error_context()
            error_handler.pop_error_context()

            issues += context.exception.issues
            self.assertIsInstance(get_printable_issue_string(issues), str)

            self.assertEqual(context.exception.args[0], error, f"Error message mismatch for merged {filename}")
            self.assertEqual(context.exception.filename, full_filename)

    def test_attribute_invalid(self):
        path = os.path.join(self.full_base_folder, "attribute_unknown1.mediawiki")
        schema = load_schema(path)
        # The fixture is a fragment that defines no reserved tags (SCHEMA_RESERVED_INVALID), not the point here.
        issues = [i for i in schema.check_compliance() if i["code"] != "SCHEMA_RESERVED_INVALID"]
        # Seven unknown attributes; the comma in the epilogue is allowed (issue #1505).
        self.assertEqual(len(issues), 7)
