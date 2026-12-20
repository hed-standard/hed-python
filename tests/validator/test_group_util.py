import unittest

from hed.models import HedString
from hed.schema import from_string
from hed.validator import HedValidator

SCHEMA_START = """HED library="mylib" version="1.0.0" withStandard="{standard}" unmerged="true"

'''Prologue'''

!# start schema

"""

SCHEMA_END = """
!# end schema

'''Unit classes'''

'''Unit modifiers'''

'''Value classes'''

'''Schema attributes'''

'''Properties'''

'''Epilogue'''

'''Sources'''

'''Prefixes'''

'''External annotations'''

!# end hed
"""

# No released schema has a unique or topLevelTagGroup tag with a child, so the tests build a library that does.
INHERITING_NODES = [
    "'''Uniq-thing''' <nowiki>{unique}[A unique tag with a child.]</nowiki>",
    "* Uniq-child <nowiki>[A child of a unique tag.]</nowiki>",
    "'''Uniq-thing-other''' <nowiki>[A tag whose name starts with the name of a unique tag.]</nowiki>",
    "'''Top-thing''' <nowiki>{topLevelTagGroup}[A top-level tag with a child.]</nowiki>",
    "* Top-child <nowiki>[A child of a top-level tag.]</nowiki>",
    "'''Top-other''' <nowiki>{topLevelTagGroup}[Another top-level tag.]</nowiki>",
]

# Only standard schemas before 8.3.0 define the required attribute.
REQUIRED_NODES = [
    "'''Req-thing''' <nowiki>{required}[A required tag with a child.]</nowiki>",
    "* Req-child <nowiki>[A child of a required tag.]</nowiki>",
    "'''Req-thing-other''' <nowiki>[A tag whose name starts with the name of a required tag.]</nowiki>",
]


def _load_library(standard, nodes):
    return from_string(SCHEMA_START.format(standard=standard) + "\n".join(nodes) + SCHEMA_END, ".mediawiki")


class TestInheritedGroupAttributes(unittest.TestCase):
    """unique and topLevelTagGroup on a tag that has descendants."""

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = _load_library("8.5.0", INHERITING_NODES)
        cls.validator = HedValidator(cls.hed_schema)

    def _codes(self, hed_string):
        hed_obj = HedString(hed_string, self.hed_schema)
        return [issue["code"] for issue in self.validator.validate(hed_obj, allow_placeholders=False)]

    def _check(self, expected):
        for hed_string, codes in expected.items():
            with self.subTest(hed_string=hed_string):
                self.assertEqual(self._codes(hed_string), codes)

    def test_test_schema_has_no_compliance_errors(self):
        # Warnings are left out: the library is not a released one, which is a warning.
        self.assertEqual(self.hed_schema.check_compliance(check_for_warnings=False), [])

    def test_unique_tag_and_descendants_appear_once(self):
        self._check(
            {
                "Uniq-thing, (Uniq-thing, Red)": ["TAG_NOT_UNIQUE"],
                "Uniq-thing, Uniq-child": ["TAG_NOT_UNIQUE"],
                "Uniq-thing, (Red, (Blue, Uniq-child))": ["TAG_NOT_UNIQUE"],
                # A descendant is reported once, not once for itself and once for its unique ancestor.
                "Uniq-child, (Uniq-child, Red)": ["TAG_NOT_UNIQUE"],
                "uniq-CHILD, UNIQ-thing": ["TAG_NOT_UNIQUE"],
                "Uniq-child, Red": [],
                "Uniq-thing": [],
            }
        )

    def test_unique_issue_names_the_topmost_unique_tag(self):
        hed_obj = HedString("Uniq-child, (Uniq-child, Red)", self.hed_schema)
        issues = self.validator.validate(hed_obj, allow_placeholders=False)
        self.assertEqual(len(issues), 1)
        self.assertIn("'Uniq-thing'", issues[0]["message"])

    def test_unique_is_not_matched_by_name_prefix(self):
        # Uniq-thing-other is a sibling of Uniq-thing, not a descendant.
        self._check(
            {
                "Uniq-thing, Uniq-thing-other": [],
                "Uniq-thing-other, (Uniq-thing-other, Red)": [],
                "Uniq-child, Uniq-thing-other": [],
            }
        )

    def test_top_level_tag_descendant_must_be_in_top_level_group(self):
        self._check(
            {
                "Red, Top-child": ["TAG_GROUP_ERROR"],
                "((Top-child, Red))": ["TAG_GROUP_ERROR"],
                "(Top-child, Red)": [],
                "(Top-thing, Red), (Top-child, Blue)": [],
            }
        )

    def test_one_top_level_tag_in_a_top_level_group(self):
        self._check(
            {
                # A tag and its descendant are two tags.
                "(Top-thing, Top-child)": ["TAG_GROUP_ERROR"],
                "(Top-thing, Top-other)": ["TAG_GROUP_ERROR"],
                "(Top-child, Top-other, Red)": ["TAG_GROUP_ERROR"],
                "(Red, Blue), (Top-other, Top-thing, (Red))": ["TAG_GROUP_ERROR"],
                "(Top-thing, (Red, Blue))": [],
                "(Top-thing, Red), (Top-other, Blue)": [],
            }
        )

    def test_two_top_level_tags_issue_names_both(self):
        hed_obj = HedString("(Top-thing, Top-other, Red)", self.hed_schema)
        issues = self.validator.validate(hed_obj, allow_placeholders=False)
        self.assertEqual(len(issues), 1)
        self.assertIn("Top-thing", issues[0]["message"])
        self.assertIn("Top-other", issues[0]["message"])

    def test_reserved_tags_follow_their_rows(self):
        # Delay may share a group with Duration; a reserved tag allows no schema top-level tag beside it.
        self._check(
            {
                "(Duration/3 s, Delay/2 s, (Red))": [],
                "(Delay/2 s, Duration/3 s, (Red))": [],
                "(Top-thing, Duration/3 s, (Red))": ["TAG_GROUP_ERROR"],
                "(Top-thing, Delay/2 s, (Red))": ["TAG_GROUP_ERROR"],
                "(Event-context, Top-thing)": ["TAG_GROUP_ERROR"],
            }
        )


class TestRequiredTagBoundary(unittest.TestCase):
    """A required tag is satisfied by itself or a descendant, not by a tag whose name starts with its name."""

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = _load_library("8.2.0", REQUIRED_NODES)
        cls.validator = HedValidator(cls.hed_schema)

    def test_required_tag(self):
        expected = {
            "Req-thing, Red": [],
            "Red, (Blue, Req-child)": [],
            "req-THING": [],
            "Req-thing-other": ["REQUIRED_TAG_MISSING"],
            "Red": ["REQUIRED_TAG_MISSING"],
        }
        for hed_string, codes in expected.items():
            with self.subTest(hed_string=hed_string):
                hed_obj = HedString(hed_string, self.hed_schema)
                issues = self.validator.validate(hed_obj, allow_placeholders=False)
                self.assertEqual([issue["code"] for issue in issues], codes)


if __name__ == "__main__":
    unittest.main()
