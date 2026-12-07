import unittest

from hed.models import DefinitionDict, HedString
from hed.schema import load_schema_version
from hed.validator.util.dup_util import DuplicateChecker


class TestDuplicateCheckerPlaceholders(unittest.TestCase):
    """A tag with an unfilled # repeats no other tag; a filled one compares by its value (3.2.9.3 rule 10)."""

    @classmethod
    def setUpClass(cls):
        cls.schema = load_schema_version("8.4.0")

    def codes(self, hed_string):
        return [issue["code"] for issue in DuplicateChecker().check_for_duplicates(hed_string)]

    def test_unfilled_placeholders_do_not_repeat(self):
        self.assertEqual(self.codes(HedString("(Label/#, Label/#)", self.schema)), [])
        self.assertEqual(self.codes(HedString("(Label/#, Red), (Label/#, Red)", self.schema)), [])

    def test_repeat_beside_unfilled_placeholder(self):
        self.assertEqual(self.codes(HedString("(Label/#, Red, Red)", self.schema)), ["TAG_EXPRESSION_REPEATED"])

    def test_placeholder_filled_by_expanding_a_definition_repeats(self):
        # The filled tag keeps its # in org_tag, so the check must look at the tag as it now reads.
        def_dict = DefinitionDict("(Definition/MyDef/#, (Label/#, Label/left))", self.schema)
        repeated = HedString("Def/MyDef/left", self.schema, def_dict=def_dict)
        repeated.expand_defs()
        self.assertEqual(str(repeated), "(Def-expand/MyDef/left,(Label/left,Label/left))")
        self.assertEqual(self.codes(repeated), ["TAG_EXPRESSION_REPEATED"])

        different = HedString("Def/MyDef/right", self.schema, def_dict=def_dict)
        different.expand_defs()
        self.assertEqual(self.codes(different), [])


if __name__ == "__main__":
    unittest.main()
