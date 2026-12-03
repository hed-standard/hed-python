"""The known error codes cover every code hedtools reports, and each known code gets an Appendix B link."""

import unittest

from hed.errors.error_reporter import create_doc_link, error_codes, error_functions
from hed.errors.exceptions import HedExceptions
from hed.errors.known_error_codes import known_error_codes

# Codes that hedtools reports but HED specification Appendix B does not define, so they have no documentation link.
HEDTOOLS_OWN_CODES = {
    "AMBIGUOUS_TAG_GROUPING",
    "BLANK_HED_STRING",
    "DUPLICATE_COLUMN_BETWEEN_SOURCES",
    "DUPLICATE_COLUMN_IN_LIST",
    "HED_BLANK_COLUMN",
    "HED_MISSING_REQUIRED_COLUMN",
    "HED_UNKNOWN_COLUMN",
    "IMPROPER_EVENT_GROUPS",
    "MISSING_ACTION_TAG",
    "MISSING_EVENT_TYPE",
    "MISSING_SENSORY_PRESENTATION",
    "MISSING_TASK_ROLE",
    "SCHEMA_INVALID_CAPITALIZATION",
    "SCHEMA_PRERELEASE_VERSION_USED",
    "SIDECAR_AND_OTHER_COLUMNS",
    "UNKNOWN_COLUMN_TYPE",
    "Unknown",
    "WRONG_HED_DATA_TYPE",
}

BASE_URL = "https://www.hedtags.org/hed-specification/Appendix_B.html#"


def _all_known_codes():
    return set(known_error_codes["hed_validation_errors"]) | set(known_error_codes["schema_validation_errors"])


class TestKnownErrorCodes(unittest.TestCase):
    def test_registered_codes_are_known_or_hedtools_own(self):
        # Only types that hedtools defines: other tests register types of their own while the suite runs.
        hed_codes = {t: c for t, c in error_codes.items() if error_functions[t].__module__.startswith("hed.")}
        self.assertTrue(hed_codes, "No error types are registered.")
        known = _all_known_codes()
        for error_type, code in sorted(hed_codes.items()):
            with self.subTest(error_type=error_type, code=code):
                self.assertTrue(
                    code in known or code in HEDTOOLS_OWN_CODES,
                    f"Error type {error_type} reports {code}, which is in neither list: add it to "
                    f"hed/errors/known_error_codes.py if HED specification Appendix B defines it, "
                    f"or to HEDTOOLS_OWN_CODES in this test if it does not.",
                )

    def test_hedtools_own_codes_are_not_known(self):
        self.assertEqual(_all_known_codes() & HEDTOOLS_OWN_CODES, set())

    def test_known_lists_do_not_overlap(self):
        validation = known_error_codes["hed_validation_errors"]
        schema = known_error_codes["schema_validation_errors"]
        self.assertEqual(set(validation) & set(schema), set())
        self.assertEqual(len(validation), len(set(validation)))
        self.assertEqual(len(schema), len(set(schema)))

    def test_doc_link_for_appendix_b_codes(self):
        expected = {
            "ONSETS_UNORDERED": "onsets-unordered",
            "SCHEMA_LOAD_FAILED": "schema-load-failed",
            "TABULAR_INVALID": "tabular-invalid",
            "SCHEMA_ANNOTATION_INVALID": "schema-annotation-invalid",
            "SCHEMA_DEPRECATION_ERROR": "schema-deprecation-error",
            "SCHEMA_HED_ID_INVALID": "schema-hed-id-invalid",
            "SCHEMA_MISSING_EXTRA": "schema-missing-extra",
        }
        for code, anchor in expected.items():
            with self.subTest(code=code):
                self.assertEqual(create_doc_link(code), BASE_URL + anchor)

    def test_no_doc_link_for_hedtools_own_code(self):
        self.assertIsNone(create_doc_link("HED_UNKNOWN_COLUMN"))

    def test_schema_load_failed_is_known(self):
        self.assertIn(HedExceptions.SCHEMA_LOAD_FAILED, _all_known_codes())


if __name__ == "__main__":
    unittest.main()
