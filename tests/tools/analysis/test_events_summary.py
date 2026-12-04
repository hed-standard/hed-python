import unittest

from hed.schema import load_schema_version
from hed.tools.analysis.events_summary import EventsSummary


class TestEventsSummaryTagLists(unittest.TestCase):
    """Every name in the tag lists of EventsSummary is a tag of the newest bundled standard schema.

    A name that is not a schema tag never matches, so it silently does nothing.
    """

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = load_schema_version("8.5.0")

    def _not_tags(self, names):
        return sorted(name for name in names if not self.hed_schema.get_tag_entry(name))

    def test_term_lists_hold_schema_tags(self):
        # These lists are compared with HedTag.tag_terms, which are lower case.
        for list_name in ("EXCLUDED_PARENTS", "CUTOFF_TAGS", "FILTERED_TAGS"):
            names = getattr(EventsSummary, list_name)
            with self.subTest(list_name=list_name):
                self.assertEqual(
                    self._not_tags(names),
                    [],
                    f"EventsSummary.{list_name} has names that are not tags of schema 8.5.0",
                )
                self.assertEqual(
                    sorted(name for name in names if name != name.lower()),
                    [],
                    f"EventsSummary.{list_name} has names that are not lower case, so they never match a tag term",
                )

    def test_type_lists_hold_schema_tags_as_written(self):
        # These lists are compared with HedTag.short_base_tag, so the case must be that of the schema.
        for list_name in ("MATCH_TYPES", "REMOVE_TYPES"):
            names = getattr(EventsSummary, list_name)
            with self.subTest(list_name=list_name):
                self.assertEqual(
                    self._not_tags(names),
                    [],
                    f"EventsSummary.{list_name} has names that are not tags of schema 8.5.0",
                )
                wrong_case = sorted(
                    name for name in names if self.hed_schema.get_tag_entry(name).short_tag_name != name
                )
                self.assertEqual(wrong_case, [], f"EventsSummary.{list_name} has names not written as in the schema")


if __name__ == "__main__":
    unittest.main()
