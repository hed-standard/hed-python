"""Tests for names written with other capitalization and for the spelling a merge group keeps.

Tag, unit class, value class, schema attribute and schema property names are case-insensitive (specification
3.1.5). A name written with different capitalization in two schemas of a merge group names one element, and the
merged result keeps the spelling of the first schema listed (specification 3.1.2.4). The unmerged header attribute
is a case-insensitive boolean (specification 3.1.2.2).
"""

import os
import shutil
import tempfile
import unittest

from hed import HedString
from hed.schema import hed_cache, load_schema, load_schema_version, set_cache_directory
from hed.schema.hed_schema_io import _load_schema_version
from hed.schema.schema_io import df_constants
from tests.schema.schema_test_helpers import bundled_standard_path, make_xml_folder

FIXTURE_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), "../data/schema_tests/merge_group_tests"))


def codes(schema, text):
    return [issue["code"] for issue in HedString(text, schema).validate()]


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def write(folder, name, text):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


class TestNameCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved_cache_folder = hed_cache.HED_CACHE_DIRECTORY
        cls.empty_cache = tempfile.mkdtemp()
        set_cache_directory(cls.empty_cache)
        _load_schema_version.cache_clear()
        cls.work = tempfile.mkdtemp()
        cls.standard = read(bundled_standard_path("8.5.0"))
        # Folders holding the libraries in their two forms, each with the bundled partner.
        cls.unmerged_folder = make_xml_folder(["8.5.0"], [(FIXTURE_DIR, "")])
        cls.merged_folder = make_xml_folder(["8.5.0"])
        testaux = load_schema(os.path.join(FIXTURE_DIR, "HED_testaux_1.0.0.xml"), xml_folder=cls.unmerged_folder)
        cls.testaux_merged_text = testaux.get_as_xml_string(save_merged=True)
        write(cls.merged_folder, "HED_testaux_1.0.0.xml", cls.testaux_merged_text)

    @classmethod
    def tearDownClass(cls):
        set_cache_directory(cls.saved_cache_folder)
        _load_schema_version.cache_clear()
        for folder in (cls.empty_cache, cls.work, cls.unmerged_folder, cls.merged_folder):
            shutil.rmtree(folder, ignore_errors=True)

    def _group(self, folder, versions):
        _load_schema_version.cache_clear()
        return load_schema_version(versions, xml_folder=folder)

    def _standard_with(self, name, old, new):
        return load_schema(write(self.work, name, self.standard.replace(old, new)))

    # Spelling kept by a merge group

    # Attribute and property names written with other capitalization

    def test_in_library_on_an_extra_row_in_any_capitalization(self):
        row = (
            "<schemaSource><name>Probe-source</name><link>https://example.org/probe</link>"
            "<attribute><name>InLibrary</name><value>testaux</value></attribute></schemaSource>"
        )
        text = self.testaux_merged_text
        text = (
            text.replace("<schemaSources/>", f"<schemaSources>{row}</schemaSources>")
            if "<schemaSources/>" in text
            else text.replace("</schemaSources>", f"{row}</schemaSources>", 1)
        )
        schema = load_schema(write(self.work, "HED_testaux_1.0.0.xml", text))
        sources = schema.get_extras(df_constants.SOURCES_KEY)
        probe = sources[sources[df_constants.source] == "Probe-source"]
        self.assertEqual(list(probe[df_constants.in_library]), ["testaux"])

    # The unmerged header attribute

    def test_unmerged_false_is_a_merged_file(self):
        for value in ("false", "False"):
            text = self.testaux_merged_text.replace(
                'withStandard="8.5.0"', f'withStandard="8.5.0" unmerged="{value}"', 1
            )
            self.assertIn(f'unmerged="{value}"', text)
            schema = load_schema(write(self.work, f"HED_testaux_unmerged_{value}.xml", text))
            self.assertTrue(schema.merged, value)
            self.assertEqual(codes(schema, "Aux-measure/3 bigauxunit, Event"), [], value)


if __name__ == "__main__":
    unittest.main()
