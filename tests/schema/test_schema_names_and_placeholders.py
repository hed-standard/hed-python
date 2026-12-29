"""Schema compliance: case-insensitive names, unmerged without withStandard, and the # only-child rule.

Unit class, value class, schema attribute and schema property names are case-insensitive, and unit modifiers are
case-sensitive; SCHEMA_DUPLICATE_NODE (each such name once in its section); SCHEMA_LIBRARY_INVALID and
SCHEMA_HEADER_INVALID (unmerged true needs withStandard in a library header and is not allowed in a standard schema
header); and SCHEMA_PLACEHOLDER_INVALID (a # is an only child and has no children).
"""

import unittest

from hed import HedString
from hed.schema import from_string
from hed.schema.hed_schema_constants import HedSectionKey

LIBRARY = 'HED version="1.0.0" library="score" withStandard="8.5.0" unmerged="True"'
UNPARTNERED = 'HED version="1.0.0"'


def schema_text(header, tags=(), units=(), mods=(), vals=(), attrs=(), props=()):
    lines = [
        header,
        "'''Prologue'''",
        "!# start schema",
        *tags,
        "!# end schema",
        "'''Unit classes'''",
        *units,
        "'''Unit modifiers'''",
        *mods,
        "'''Value classes'''",
        *vals,
        "'''Schema attributes'''",
        *attrs,
        "'''Properties'''",
        *props,
        "'''Epilogue'''",
        "'''Sources'''",
        "'''Prefixes'''",
        "'''External annotations'''",
        "!# end hed",
    ]
    return "\n".join(lines)


def codes(text):
    """Return the sorted codes of the compliance issues of a MediaWiki schema, but not that its version is unreleased."""
    issues = from_string(text, schema_format=".mediawiki").check_compliance()
    return sorted(issue["code"] for issue in issues if issue["code"] != "SCHEMA_PRERELEASE_VERSION_USED")


class TestNamesDifferingOnlyInCase(unittest.TestCase):
    def test_case_only_pairs_are_duplicates(self):
        for section in (
            {"units": ["* testUnits", "* TestUnits"]},
            {"vals": ["* testClass", "* TestClass"]},
            {"attrs": ["* myAttribute", "* MyAttribute"]},
            {"props": ["* myProperty", "* MyProperty"]},
        ):
            with self.subTest(section=section):
                self.assertEqual(
                    codes(schema_text(UNPARTNERED, tags=["'''Tag'''"], **section)), ["SCHEMA_DUPLICATE_NODE"]
                )

    def test_unit_modifiers_differing_in_case_are_two_names(self):
        self.assertEqual(codes(schema_text(UNPARTNERED, tags=["'''Tag'''"], mods=["* m", "* M"])), [])

    def test_names_are_kept_as_defined(self):
        schema = from_string(
            schema_text(UNPARTNERED, tags=["'''Tag'''"], vals=["* testClass"], props=["* myProperty"]),
            schema_format=".mediawiki",
        )
        self.assertEqual(list(schema[HedSectionKey.ValueClasses].keys()), ["testClass"])
        self.assertIs(
            schema[HedSectionKey.ValueClasses].get("TESTCLASS"), schema[HedSectionKey.ValueClasses]["testClass"]
        )
        self.assertIn("MyProperty", schema[HedSectionKey.Properties])


class TestNamesUsedInAnotherCase(unittest.TestCase):
    def test_attributes_written_in_another_case_are_valid(self):
        self.assertEqual(codes(schema_text(LIBRARY, tags=["'''Tag-one''' {ExtensionAllowed}"])), [])
        self.assertEqual(codes(schema_text(LIBRARY, tags=["'''Tag-one'''", "* # {TakesValue}"])), [])

    def test_an_attribute_written_in_another_case_takes_effect(self):
        schema = from_string(
            schema_text(LIBRARY, tags=["'''Tag-one'''", "* # {TakesValue}"]), schema_format=".mediawiki"
        )
        entry = schema[HedSectionKey.Tags].get("Tag-one/#")
        self.assertTrue(entry.has_attribute("takesValue"))
        # The stored key is the defined spelling; lookups in any capitalization find it.
        self.assertIn("takesValue", list(entry.attributes))
        self.assertNotIn("TakesValue", list(entry.attributes))

    def test_unit_and_value_classes_written_in_another_case_are_valid(self):
        placeholder = "* # {takesValue, unitClass=TimeUnits, valueClass=NumericClass}"
        text = schema_text(LIBRARY, tags=["'''Tag-one'''", placeholder])
        self.assertEqual(codes(text), [])
        schema = from_string(text, schema_format=".mediawiki")
        self.assertEqual([issue["code"] for issue in HedString("Tag-one/3 ms", schema).validate()], [])
        self.assertEqual([issue["code"] for issue in HedString("Tag-one/3 Hz", schema).validate()], ["UNITS_INVALID"])

    def test_properties_written_in_another_case_are_valid(self):
        text = schema_text(
            UNPARTNERED,
            tags=["'''Tag-one''' {MyAttribute}"],
            attrs=["* myAttribute {TagDomain, BoolRange}"],
            props=["* tagDomain", "* boolRange"],
        )
        self.assertEqual(codes(text), [])


class TestUnmergedWithoutWithStandard(unittest.TestCase):
    def test_unmerged_true_in_a_library_header_needs_with_standard(self):
        header = 'HED version="1.0.0" library="score" unmerged="true"'
        self.assertEqual(codes(schema_text(header, tags=["'''Tag-one'''"])), ["SCHEMA_LIBRARY_INVALID"])

    def test_unmerged_true_in_a_standard_header_is_a_header_error(self):
        for header in ('HED version="1.0.0" unmerged="True"', 'HED version="1.0.0" unmerged="TRUE"'):
            with self.subTest(header=header):
                self.assertEqual(codes(schema_text(header, tags=["'''Tag-one'''"])), ["SCHEMA_HEADER_INVALID"])

    def test_unmerged_false_is_valid_in_any_header(self):
        for header in ('HED version="1.0.0" unmerged="false"', 'HED version="1.0.0" library="score" unmerged="False"'):
            with self.subTest(header=header):
                self.assertEqual(codes(schema_text(header, tags=["'''Tag-one'''"])), [])


class TestPlaceholderOnlyChild(unittest.TestCase):
    def test_a_placeholder_with_a_sibling_or_a_child(self):
        for tags in (
            ["* Extension", "** # {takesValue}", "** Other-child"],
            ["* Extension", "** Other-child", "** # {takesValue}"],
            ["* Extension", "** # {takesValue}", "** # {takesValue}"],
            ["* Extension", "** # {takesValue}", "*** Child-of-placeholder"],
        ):
            with self.subTest(tags=tags):
                self.assertEqual(
                    codes(schema_text(LIBRARY, tags=["'''BaseTag'''", *tags])), ["SCHEMA_PLACEHOLDER_INVALID"]
                )

    def test_a_placeholder_with_several_attributes_is_reported_once(self):
        tags = ["'''BaseTag'''", "* # {takesValue, unitClass=timeUnits, valueClass=numericClass}", "* Other-child"]
        self.assertEqual(codes(schema_text(LIBRARY, tags=tags)), ["SCHEMA_PLACEHOLDER_INVALID"])

    def test_an_only_child_placeholder_is_valid(self):
        self.assertEqual(codes(schema_text(LIBRARY, tags=["'''BaseTag'''", "* Extension", "** # {takesValue}"])), [])


if __name__ == "__main__":
    unittest.main()
