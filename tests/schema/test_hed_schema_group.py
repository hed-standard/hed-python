import os
import unittest

from hed.errors import HedExceptions, HedFileError, ValidationErrors
from hed.models import HedString
from hed.schema import HedSchemaGroup, load_schema, load_schema_version


class TestHedSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema_file = "../data/validator_tests/HED8.0.0_added_tests.mediawiki"
        hed_wiki = os.path.join(os.path.dirname(os.path.realpath(__file__)), schema_file)
        hed_schema1 = load_schema(hed_wiki)
        cls.schema1 = hed_schema1
        hed_schema2 = load_schema(hed_wiki, schema_namespace="tl:")
        cls.hed_schema_group = HedSchemaGroup([hed_schema1, hed_schema2])

    def test_schema_compliance(self):
        warnings = self.hed_schema_group.check_compliance(True)
        # The comma is allowed in the prologue and epilogue from specification 4.0.0 (issue #1505), which removes
        # four issues per schema from this fixture. Angle is not a # placeholder, so the only-child rule of
        # specification 3.1.4.3 no longer reports it; that removes two issues per schema.
        self.assertEqual(len(warnings), 12)

    def test_get_tag_entry(self):
        tag_entry = self.hed_schema_group.get_tag_entry("Event", schema_namespace="tl:")
        self.assertTrue(tag_entry)

    def test_bad_prefixes(self):
        schema = self.hed_schema_group
        # x = self.schema1
        # y = self.schema2
        self.assertTrue(self.schema1.get_tag_entry("Event"))
        # self.assertFalse(schema.get_tag_entry("tl:Event"))
        self.assertTrue(self.schema1.get_tag_entry("Event"))
        self.assertFalse(schema.get_tag_entry("sc:Event"))
        self.assertFalse(schema.get_tag_entry("unknown:Event"))
        self.assertFalse(schema.get_tag_entry(":Event"))

        self.assertTrue(schema.get_tag_entry("tl:Event", schema_namespace="tl:"))
        self.assertFalse(schema.get_tag_entry("sc:Event", schema_namespace="tl:"))
        self.assertTrue(schema.get_tag_entry("Event", schema_namespace="tl:"))
        self.assertFalse(schema.get_tag_entry("unknown:Event", schema_namespace="tl:"))
        self.assertFalse(schema.get_tag_entry(":Event", schema_namespace="tl:"))

        self.assertFalse(schema.get_tag_entry("Event", schema_namespace=None))
        self.assertTrue(schema.get_tag_entry("Event", schema_namespace=""))


class TestNamespaceCase(unittest.TestCase):
    """Namespace names are case-insensitive (specification 3.1.1, issue #1530)."""

    @classmethod
    def setUpClass(cls):
        cls.group = load_schema_version(["8.5.0", "ts:8.4.0"])

    def codes(self, hed_string):
        return [issue["code"] for issue in HedString(hed_string, self.group).validate()]

    def test_prefix_in_other_case_found(self):
        self.assertEqual(self.codes("TS:Red"), [])
        self.assertIs(self.group.schema_for_namespace("TS:"), self.group.schema_for_namespace("ts:"))
        self.assertEqual(self.group.valid_prefixes, ["", "ts:"])

    def test_prefix_case_ignored_for_repeats(self):
        self.assertEqual(self.codes("ts:Red, TS:Red"), [ValidationErrors.TAG_EXPRESSION_REPEATED])

    def test_namespace_twice_in_differing_case(self):
        with self.assertRaises(HedFileError) as context:
            load_schema_version(["ts:8.5.0", "TS:8.4.0"])
        self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED)
