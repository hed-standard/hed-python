"""Schema compliance: property attributes, the prologue comma, error severities and repeated extras rows.

Issues #1511 (specification 3.1.4.8), #1505 (Appendix B SCHEMA_CHARACTER_INVALID d), #1515 (Appendix B
SCHEMA_CHARACTER_INVALID and SCHEMA_ATTRIBUTE_VALUE_INVALID are errors) and #1504 (Appendix B
SCHEMA_LIBRARY_INVALID h).
"""

import os
import shutil
import tempfile
import unittest

import hed
from hed.errors import ErrorSeverity
from hed.schema import from_string, load_schema, load_schema_version

PROPERTY_SCHEMA = """HED version="1.1.0" library="score"
'''Prologue'''
!# start schema
'''BaseTag'''
!# end schema
'''Unit classes'''
'''Unit modifiers'''
'''Value classes'''
'''Schema attributes'''
{attributes}* deprecatedFrom {{elementProperty, stringRange}}
* hedId {{elementProperty, stringRange}}
* extensionAllowed {{boolRange}}
'''Properties'''
{prop}
* elementProperty
* stringRange
* boolRange
'''Epilogue'''
!# end hed
"""

LIBRARY_SCHEMA = """HED version="1.0.0" library="testlib" withStandard="8.5.0" unmerged="true"
'''Prologue'''
{prologue}
!# start schema
{tag}
!# end schema
'''Unit classes'''
'''Unit modifiers'''
'''Value classes'''
'''Schema attributes'''
'''Properties'''
'''Epilogue'''
{epilogue}
!# end hed
"""


def compliance(text):
    """Return (code, severity) of each issue, without the prerelease warning of a test library."""
    schema = from_string(text, schema_format=".mediawiki")
    return sorted(
        (issue["code"], issue["severity"])
        for issue in schema.check_compliance()
        if issue["code"] != "SCHEMA_PRERELEASE_VERSION_USED"
    )


def property_schema(prop, attributes=""):
    return PROPERTY_SCHEMA.format(prop=prop, attributes=attributes)


def library_schema(prologue="P.", epilogue="E.", tag="'''Tag-one'''"):
    return LIBRARY_SCHEMA.format(prologue=prologue, epilogue=epilogue, tag=tag)


class TestSchemaPropertyAttributes(unittest.TestCase):
    INVALID = [("SCHEMA_ATTRIBUTE_INVALID", ErrorSeverity.ERROR)]

    def test_deprecated_from_on_a_property_is_attribute_invalid(self):
        for label, attributes in [
            ("unused", ""),
            ("used by a live attribute", "* myAttribute {myProperty}\n"),
            ("used by a deprecated attribute", "* myAttribute {myProperty, deprecatedFrom=1.0.0}\n"),
        ]:
            with self.subTest(label):
                text = property_schema("* myProperty {deprecatedFrom=1.0.0}", attributes)
                self.assertEqual(compliance(text), self.INVALID)

    def test_other_attributes_on_a_property(self):
        self.assertEqual(compliance(property_schema("* myProperty {extensionAllowed}")), self.INVALID)
        self.assertEqual(compliance(property_schema("* myProperty {madeUp}")), self.INVALID)
        self.assertEqual(compliance(property_schema("* myProperty {hedId=HED_0040799}")), [])
        self.assertEqual(compliance(property_schema("* myProperty")), [])

    def test_the_attribute_still_loads_and_is_written_back(self):
        schema = from_string(property_schema("* myProperty {deprecatedFrom=1.0.0}"), schema_format=".mediawiki")
        self.assertEqual(schema.properties["myProperty"].attributes.get("deprecatedFrom"), "1.0.0")
        for text in (schema.get_as_mediawiki_string(), schema.get_as_xml_string(), schema.get_as_json_string()):
            self.assertIn("deprecatedFrom", text.split("myProperty", 1)[1][:200])


class TestPrologueComma(unittest.TestCase):
    def test_a_comma_is_allowed_in_the_prologue_and_epilogue(self):
        self.assertEqual(compliance(library_schema(prologue="A, B.")), [])
        self.assertEqual(compliance(library_schema(epilogue="A, B.")), [])

    def test_a_double_quote_is_invalid_in_the_prologue_epilogue_and_descriptions(self):
        # The character sets are those of the specification's character_sets.json, where "text" has no double quote
        # (specification 3.1.4.2, 3.1.4.9; Appendix B SCHEMA_CHARACTER_INVALID d, e).
        invalid = [("SCHEMA_CHARACTER_INVALID", ErrorSeverity.ERROR)]
        self.assertEqual(compliance(library_schema(prologue='A "B".')), invalid * 2)
        self.assertEqual(compliance(library_schema(epilogue='A "B".')), invalid * 2)
        self.assertEqual(
            compliance(library_schema(tag="'''Tag-one''' [A \"quoted\" description.]")),
            [("SCHEMA_CHARACTER_INVALID", ErrorSeverity.ERROR)],
        )

    def test_a_period_is_not_a_name_character(self):
        self.assertEqual(
            compliance(library_schema(tag="'''Tag.one'''")), [("SCHEMA_CHARACTER_INVALID", ErrorSeverity.ERROR)]
        )

    def test_another_character_is_still_invalid(self):
        self.assertEqual(
            compliance(library_schema(prologue="A [B].")),
            [("SCHEMA_CHARACTER_INVALID", ErrorSeverity.ERROR)] * 2,
        )


class TestSchemaErrorSeverity(unittest.TestCase):
    def test_a_bad_character_in_a_tag_is_an_error(self):
        self.assertEqual(
            compliance(library_schema(tag="'''Tag$one'''")), [("SCHEMA_CHARACTER_INVALID", ErrorSeverity.ERROR)]
        )

    def test_a_boolean_attribute_written_with_a_value_is_an_error(self):
        # SCHEMA_ATTRIBUTE_VALUE_INVALID b, specification Appendix B and 3.1.4.7 rule 11: an attribute that has
        # the boolRange property is its name alone. It is read as true whatever is written after it.
        invalid = [("SCHEMA_ATTRIBUTE_VALUE_INVALID", ErrorSeverity.ERROR)]
        self.assertEqual(compliance(library_schema(tag="'''Tag-one'''\n* # {takesValue}")), [])
        for value in ("true", "True", "false", "banana"):
            with self.subTest(value=value):
                text = library_schema(tag=f"'''Tag-one'''\n* # {{takesValue={value}}}")
                self.assertEqual(compliance(text), invalid)
                schema = from_string(text, schema_format=".mediawiki")
                self.assertTrue(schema.tags["Tag-one/#"].has_attribute("takesValue"))
        self.assertEqual(compliance(library_schema(tag="'''Tag-one''' {extensionAllowed=true}")), invalid)

    def test_a_unit_class_on_a_non_placeholder_is_an_error(self):
        self.assertEqual(
            compliance(library_schema(tag="'''Tag-one''' {unitClass=timeUnits}")),
            [("SCHEMA_ATTRIBUTE_INVALID", ErrorSeverity.ERROR)],
        )


EXTRAS_SCHEMA = """HED version="1.0.0" library="testlib" withStandard="{standard}" unmerged="true"
'''Prologue'''
P.
!# start schema
'''Tag-one'''
!# end schema
'''Unit classes'''
'''Unit modifiers'''
'''Value classes'''
'''Schema attributes'''
'''Properties'''
'''Epilogue'''
E.
'''Sources'''
{sources}
'''Prefixes'''
{prefixes}
'''External annotations'''
!# end hed
"""
# Repeats of partner rows with the partner's contents: other contents would fail the load, so compliance would not
# be reached.
REPEATED_SOURCE = (
    "* <nowiki>source=Original,link=https://www.hedtags.org,"
    "description=The definition was written by the schema authors and has no external source.</nowiki>"
)
REPEATED_PREFIX = (
    "* <nowiki>prefix=dc:,namespace=http://purl.org/dc/elements/1.1/#,description=The Dublin Core elements</nowiki>"
)
NEW_SOURCE = "* <nowiki>source=Mine,link=https://www.hedtags.org,description=A row of its own.</nowiki>"


def extras_codes(standard, sources="", prefixes=""):
    text = EXTRAS_SCHEMA.format(standard=standard, sources=sources, prefixes=prefixes)
    return compliance(text)


class TestUnmergedLibraryExtrasKeys(unittest.TestCase):
    INVALID = [("SCHEMA_LIBRARY_INVALID", ErrorSeverity.ERROR)]

    def test_a_row_with_the_key_of_a_partner_row_is_invalid(self):
        self.assertEqual(extras_codes("8.5.0", sources=REPEATED_SOURCE), self.INVALID)
        self.assertEqual(extras_codes("8.5.0", prefixes=REPEATED_PREFIX), self.INVALID)
        self.assertEqual(extras_codes("8.4.0", prefixes=REPEATED_PREFIX), self.INVALID)

    def test_a_row_of_its_own_is_valid(self):
        self.assertEqual(extras_codes("8.5.0", sources=NEW_SOURCE), [])

    def test_the_released_libraries_that_repeat_partner_rows_load_but_are_not_compliant(self):
        data = os.path.join(os.path.dirname(hed.__file__), "schema", "schema_data")
        for name in ("HED_lang_1.1.0.xml", "HED_score_2.1.0.xml"):
            with self.subTest(name=name):
                codes = [issue["code"] for issue in load_schema(os.path.join(data, name)).check_compliance()]
                self.assertIn("SCHEMA_LIBRARY_INVALID", codes)

    def test_the_other_bundled_libraries_are_compliant(self):
        data = os.path.join(os.path.dirname(hed.__file__), "schema", "schema_data")
        for name in ("HED_lang_1.2.0.xml", "HED_score_2.2.0.xml"):
            with self.subTest(name=name):
                codes = [issue["code"] for issue in load_schema(os.path.join(data, name)).check_compliance()]
                self.assertNotIn("SCHEMA_LIBRARY_INVALID", codes)


class TestUnmergedSaveDropsPartnerRows(unittest.TestCase):
    def unmerged_rows(self, schema):
        """Return the Sources and Prefixes keys written by an unmerged mediawiki save."""
        text = schema.get_as_mediawiki_string(save_merged=False)
        return [
            line.split(",", 1)[0][len("* <nowiki>") :] for line in text.splitlines() if line.startswith("* <nowiki>")
        ]

    def test_a_merged_round_trip_writes_only_the_library_rows(self):
        library = from_string(EXTRAS_SCHEMA.format(standard="8.5.0", sources=NEW_SOURCE, prefixes=""), ".mediawiki")
        merged = from_string(library.get_as_xml_string(save_merged=True), schema_format=".xml")
        self.assertIn("prefix=dc:", merged.get_as_mediawiki_string(save_merged=True))
        self.assertEqual(self.unmerged_rows(merged), ["source=Mine"])

    def test_a_repeated_partner_row_is_not_written_back(self):
        text = EXTRAS_SCHEMA.format(standard="8.5.0", sources=REPEATED_SOURCE + "\n" + NEW_SOURCE, prefixes="")
        self.assertEqual(self.unmerged_rows(from_string(text, ".mediawiki")), ["source=Mine"])

    def test_a_released_library_saved_unmerged_is_compliant(self):
        data = os.path.join(os.path.dirname(hed.__file__), "schema", "schema_data")
        released = load_schema(os.path.join(data, "HED_score_2.1.0.xml"))  # repeats 30 partner rows
        resaved = from_string(released.get_as_mediawiki_string(save_merged=False), schema_format=".mediawiki")
        codes = [issue["code"] for issue in resaved.check_compliance()]
        self.assertNotIn("SCHEMA_LIBRARY_INVALID", codes)
        self.assertIn("Beniczky ea 2013", resaved.get_as_mediawiki_string(save_merged=False))


class TestPartnerRowsFromTheLoad(unittest.TestCase):
    """The duplicate-row rule and the unmerged save use the partner and the library rows the load used."""

    DATA = os.path.join(os.path.dirname(hed.__file__), "schema", "schema_data")
    LIBRARIES = os.path.join(os.path.dirname(__file__), "..", "..", "spec_tests", "hed-schemas", "library_schemas")
    MERGED = ("lang/hedxml/HED_lang_1.1.0.xml", "testlib/hedxml/HED_testlib_2.0.0.xml")  # partnered with 8.4.0

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)

    @staticmethod
    def duplicate_rows(schema):
        return sum("partner" in issue["message"] for issue in schema.check_compliance())

    def test_a_later_merged_library_does_not_hide_the_unmerged_rows(self):
        merged = [os.path.join(self.LIBRARIES, path) for path in self.MERGED]
        if not all(os.path.exists(path) for path in merged):
            self.skipTest("hed-schemas submodule not checked out")
        for path in [*merged, os.path.join(self.DATA, "HED8.4.0.xml"), os.path.join(self.DATA, "HED_score_2.1.0.xml")]:
            shutil.copy(path, self.folder)
        # The unmerged score 2.1.0 repeats 30 rows of 8.4.0, whatever the order of the merged libraries.
        for versions in (
            ["score_2.1.0", "lang_1.1.0", "testlib_2.0.0"],
            ["lang_1.1.0", "testlib_2.0.0", "score_2.1.0"],
        ):
            with self.subTest(versions=versions):
                self.assertEqual(self.duplicate_rows(load_schema_version(versions, xml_folder=self.folder)), 30)

    def test_a_partner_found_only_in_xml_folder_is_used(self):
        # 8.4.0 renamed 8.9.0, a version no cache holds, and score 2.1.0 partnered with it.
        for name, old, new in (
            ("HED8.4.0.xml", 'version="8.4.0"', 'version="8.9.0"'),
            ("HED_score_2.1.0.xml", 'withStandard="8.4.0"', 'withStandard="8.9.0"'),
        ):
            with open(os.path.join(self.DATA, name), encoding="utf-8") as source:
                text = source.read().replace(old, new, 1)
            with open(os.path.join(self.folder, name.replace("8.4.0", "8.9.0")), "w", encoding="utf-8") as target:
                target.write(text)
        library = load_schema_version("score_2.1.0", xml_folder=self.folder)
        self.assertEqual(self.duplicate_rows(library), 30)
        self.assertNotIn("prefix=dc:", library.get_as_mediawiki_string(save_merged=False))
        self.assertIn("Beniczky ea 2013", library.get_as_mediawiki_string(save_merged=False))


if __name__ == "__main__":
    unittest.main()
