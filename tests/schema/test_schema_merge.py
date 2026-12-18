"""Tests for combining partnered library schemas with their standard partner (schema_io.schema_merge)."""

import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace

import pandas as pd

from hed import schema
from hed.errors import HedExceptions, HedFileError
from hed.errors.error_types import SchemaAttributeErrors, SchemaErrors
from hed.schema import HedKey, HedSectionKey, from_string, hed_cache, load_schema, load_schema_version
from hed.schema.hed_schema_io import _load_schema_version
from hed.schema.schema_io import df_constants
from hed.schema.schema_io.schema_merge import _extra_row_conflicts, _merge_extras, _target_tag_name, resolve_group
from hed.schema.schema_io.xml2schema import SchemaLoaderXML
from tests.schema.schema_test_helpers import bundled_standard_path, make_xml_folder

FIXTURE_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), "../data/schema_tests/merge_group_tests"))
XML_FOLDER = None  # The fixture libraries plus their bundled partners 8.4.0 and 8.5.0, built in setUpModule.


def setUpModule():
    global XML_FOLDER
    XML_FOLDER = make_xml_folder(["8.4.0", "8.5.0"], [(FIXTURE_DIR, "")])


def tearDownModule():
    shutil.rmtree(XML_FOLDER, ignore_errors=True)


class TestSingleLibraryMerge(unittest.TestCase):
    """An unmerged partnered library loads as library-only, then merges with one copy of its partner."""

    @classmethod
    def setUpClass(cls):
        # Point the cache at an empty folder so every partner must come from xml_folder (hermetic).
        cls.saved_cache_folder = hed_cache.HED_CACHE_DIRECTORY
        cls.empty_cache = tempfile.mkdtemp()
        schema.set_cache_directory(cls.empty_cache)
        _load_schema_version.cache_clear()
        cls.unmerged_path = os.path.join(FIXTURE_DIR, "HED_testconflict_2.0.0.xml")

    @classmethod
    def tearDownClass(cls):
        schema.set_cache_directory(cls.saved_cache_folder)
        _load_schema_version.cache_clear()
        shutil.rmtree(cls.empty_cache, ignore_errors=True)

    def test_loader_returns_library_only_schema(self):
        library_only = SchemaLoaderXML.load(self.unmerged_path)
        self.assertEqual(library_only.header_attributes.get("unmerged"), "True")
        self.assertEqual(library_only.with_standard, "8.5.0")
        self.assertFalse(library_only.merged)
        # Only the library's own elements, all stamped, rooted tag still at the root.
        self.assertLess(len(library_only.tags.all_entries), 30)
        self.assertTrue(all(HedKey.InLibrary in e.attributes for e in library_only.tags.all_entries))
        rooted = library_only.tags.get("Rooted-tag")
        self.assertEqual(rooted.long_tag_name, "Rooted-tag")
        self.assertEqual(rooted.attributes.get(HedKey.Rooted), "Event")
        self.assertIsNone(library_only.tags.get("Red"))

    def test_rooted_descendant_path_matches_the_rooted_tag_in_any_case(self):
        library_only = SchemaLoaderXML.load(self.unmerged_path)
        partner = load_schema(bundled_standard_path("8.5.0"))
        rooted_paths = {}
        rooted = library_only.tags.get("Rooted-tag")
        self.assertEqual(_target_tag_name(partner, library_only, rooted, rooted_paths), "Event/Rooted-tag")
        child = library_only._create_tag_entry("ROOTED-TAG/Rooted-one", HedSectionKey.Tags)
        self.assertEqual(_target_tag_name(partner, library_only, child, rooted_paths), "Event/Rooted-tag/Rooted-one")

    def test_load_schema_combines_with_partner(self):
        loaded = load_schema(self.unmerged_path, xml_folder=XML_FOLDER)
        self.assertNotIn("unmerged", loaded.header_attributes)
        self.assertEqual(
            loaded.header_attributes, {"version": "2.0.0", "library": "testconflict", "withStandard": "8.5.0"}
        )
        self.assertTrue(loaded.merged)
        self.assertEqual(loaded.version, "testconflict_2.0.0")
        self.assertTrue(loaded.can_save())
        self.assertFalse(loaded.has_duplicates())
        # Standard content present, library content placed and stamped.
        self.assertIsNotNone(loaded.get_tag_entry("Red"))
        rooted = loaded.get_tag_entry("Event/Rooted-tag")
        self.assertEqual(rooted.attributes[HedKey.InLibrary], "testconflict")
        self.assertIs(rooted.parent, loaded.get_tag_entry("Event"))
        self.assertEqual(set(rooted.children), {"Rooted-one", "Rooted-two"})
        self.assertIsNotNone(loaded.get_tag_entry("Event/Rooted-tag/Rooted-one/Deep-one"))
        measure = loaded.get_tag_entry("Measure-tag")
        self.assertIsNotNone(measure.takes_value_child_entry)
        self.assertEqual(measure.takes_value_child_entry.attributes[HedKey.InLibrary], "testconflict")
        self.assertEqual(loaded.tags.get("Nested-item").long_tag_name, "Anchor-item/Nested-item")
        self.assertIn("testconflict 2.0.0 partners with", loaded.prologue)

    def test_unmerged_load_equals_merged_file_load(self):
        loaded = load_schema(self.unmerged_path, xml_folder=XML_FOLDER)
        merged_path = os.path.join(self.empty_cache, "HED_testconflict_2.0.0_merged.xml")
        loaded.save_as_xml(merged_path, save_merged=True)
        reloaded = load_schema(merged_path)
        self.assertTrue(reloaded.merged)
        self.assertEqual(loaded, reloaded)
        self.assertEqual(
            [e.long_tag_name for e in loaded.tags.all_entries if HedKey.InLibrary in e.attributes],
            [e.long_tag_name for e in reloaded.tags.all_entries if HedKey.InLibrary in e.attributes],
        )

    def test_load_schema_version_from_unmerged_folder(self):
        by_version = load_schema_version("testconflict_2.0.0", xml_folder=XML_FOLDER)
        by_path = load_schema(self.unmerged_path, xml_folder=XML_FOLDER)
        self.assertEqual(by_version, by_path)
        prefixed = load_schema_version("sc:testconflict_2.0.0", xml_folder=XML_FOLDER)
        self.assertEqual(prefixed.schema_namespace, "sc:")
        self.assertIsNotNone(prefixed.get_tag_entry("sc:Event/Rooted-tag", schema_namespace="sc:"))

    def test_partner_falls_back_to_cache(self):
        # xml_folder holds only the library; the partner is found in the (redirected) cache.
        library_only_dir = tempfile.mkdtemp()
        try:
            shutil.copy(self.unmerged_path, library_only_dir)
            shutil.copy(bundled_standard_path("8.5.0"), self.empty_cache)
            _load_schema_version.cache_clear()
            loaded = load_schema_version("testconflict_2.0.0", xml_folder=library_only_dir)
            self.assertIsNotNone(loaded.get_tag_entry("Event/Rooted-tag"))
        finally:
            os.remove(os.path.join(self.empty_cache, "HED8.5.0.xml"))
            _load_schema_version.cache_clear()
            shutil.rmtree(library_only_dir, ignore_errors=True)

    def test_partner_unavailable_is_library_invalid(self):
        # A partner version that exists nowhere (folder, cache, or GitHub) must surface as
        # SCHEMA_LIBRARY_INVALID, the code single-file loading has always used for this.
        library_only_dir = tempfile.mkdtemp()
        try:
            with open(self.unmerged_path, encoding="utf-8") as fp:
                text = fp.read().replace('withStandard="8.5.0"', 'withStandard="1.2.3"', 1)
            bad_partner_path = os.path.join(library_only_dir, "HED_testconflict_2.0.0.xml")
            with open(bad_partner_path, "w", encoding="utf-8") as fp:
                fp.write(text)
            with self.assertRaises(HedFileError) as context:
                load_schema(bad_partner_path, xml_folder=library_only_dir)
            self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LIBRARY_INVALID)
            self.assertIn("1.2.3", context.exception.message)
        finally:
            shutil.rmtree(library_only_dir, ignore_errors=True)


class TestUnpartneredAndStandardUnchanged(unittest.TestCase):
    """Files without a partner are returned exactly as the loader produced them."""

    def test_unpartnered_library(self):
        loaded = load_schema(os.path.join(FIXTURE_DIR, "HED_testconflict_1.1.0.xml"))
        self.assertEqual(loaded.with_standard, "")
        self.assertEqual(loaded.library, "testconflict")
        self.assertIsNone(loaded.get_tag_entry("Red"))

    def test_standard_schema(self):
        loaded = load_schema(bundled_standard_path("8.4.0"))
        self.assertEqual(loaded.version, "8.4.0")
        self.assertIsNotNone(loaded.get_tag_entry("Red"))


class TestMergeGroups(unittest.TestCase):
    """Merge groups per spec 3.1.2.4, against the hed-tests libraries (unmerged form, hermetic folder)."""

    @classmethod
    def setUpClass(cls):
        cls.saved_cache_folder = hed_cache.HED_CACHE_DIRECTORY
        cls.empty_cache = tempfile.mkdtemp()
        schema.set_cache_directory(cls.empty_cache)
        _load_schema_version.cache_clear()

    @classmethod
    def tearDownClass(cls):
        schema.set_cache_directory(cls.saved_cache_folder)
        _load_schema_version.cache_clear()
        shutil.rmtree(cls.empty_cache, ignore_errors=True)

    def _load(self, versions):
        return load_schema_version(versions, xml_folder=XML_FOLDER)

    def _assert_fails(self, versions, code=HedExceptions.SCHEMA_LOAD_FAILED, mentions=()):
        with self.assertRaises(HedFileError) as context:
            self._load(versions)
        self.assertEqual(context.exception.code, code, context.exception.message)
        for text in mentions:
            self.assertIn(text, context.exception.message)
        return context.exception

    # Merge group rules
    def test_three_libraries_same_partner_load_in_any_order(self):
        forward = self._load(["testconflict_2.1.0", "testclash_1.0.0", "testminimal_2.1.0"])
        reverse = self._load(["testminimal_2.1.0", "testclash_1.0.0", "testconflict_2.1.0"])
        # Same vocabulary either way; only the header lists the libraries in listed order.
        self.assertEqual(forward._sections, reverse._sections)
        self.assertEqual(reverse.header_attributes["library"], "testminimal,testclash,testconflict")
        self.assertEqual(forward.header_attributes["version"], "2.1.0,1.0.0,2.1.0")
        self.assertEqual(forward.header_attributes["library"], "testconflict,testclash,testminimal")
        self.assertEqual(forward.with_standard, "8.5.0")
        self.assertTrue(forward.merged)
        self.assertFalse(forward.can_save())
        self.assertFalse(forward.has_duplicates())
        for tag in ("Red", "Object-one", "Clash-one", "Mini-one"):
            self.assertIsNotNone(forward.get_tag_entry(tag), tag)
        self.assertIn("testconflict 2.1.0", forward.prologue)

    def test_schema_listed_twice_fails(self):
        """A schema name may appear only once in a merge group, even with the same version (spec 3.1.2.4)."""
        self._assert_fails(["testconflict_2.0.0", "testconflict_2.0.0"], mentions=["testconflict", "more than once"])
        self._assert_fails(["8.5.0", "8.5.0"], mentions=["standard schema", "more than once"])
        self._assert_fails(["sc:testconflict_2.0.0", "sc:testconflict_2.0.0"], mentions=["more than once"])
        self.assertIsNotNone(self._load(["testconflict_2.0.0", "sc:testconflict_2.0.0"]))

    def test_two_versions_of_one_library_fail(self):
        self._assert_fails(["testconflict_2.0.0", "testconflict_2.1.0"], mentions=["testconflict", "2.0.0", "2.1.0"])
        self._assert_fails(["testconflict_2.1.0", "testconflict_2.1.1"])
        self._assert_fails(["8.4.0", "8.5.0"], mentions=["standard schema"])

    def test_namespaces_resolve_independently(self):
        group = self._load(["8.4.0", "sc:testconflict_2.1.0", "ts:testminimal_1.0.0"])
        self.assertEqual(sorted(group.valid_prefixes), ["", "sc:", "ts:"])
        self.assertIsNotNone(group.get_tag_entry("sc:Object-one", schema_namespace="sc:"))
        group2 = self._load(["8.5.0", "sc:8.4.0"])
        self.assertEqual(len(group2.valid_prefixes), 2)

    def test_rules_apply_inside_each_namespace(self):
        self._assert_fails(["8.5.0", "sc:testconflict_2.0.0", "sc:testminimal_2.0.0"], mentions=["8.4.0", "8.5.0"])

    # Standard partner rules
    def test_matching_standard_adds_nothing(self):
        alone = self._load(["testconflict_2.0.0"])
        self.assertEqual(self._load(["8.5.0", "testconflict_2.0.0"]), alone)
        self.assertEqual(self._load(["testconflict_2.0.0", "8.5.0"]), alone)

    def test_mismatching_standard_fails(self):
        self._assert_fails(["8.4.0", "testconflict_2.0.0"], mentions=["8.4.0", "8.5.0"])
        self._assert_fails(["testconflict_2.0.0", "8.4.0"])

    def test_different_partners_fail(self):
        self._assert_fails(["testconflict_2.0.0", "testminimal_2.0.0"], mentions=["different partners"])

    # Unpartnered rules
    def test_unpartnered_must_be_alone(self):
        self._assert_fails(["8.5.0", "testconflict_1.1.0"], mentions=["Unpartnered"])
        self._assert_fails(["ts:testconflict_1.1.2", "ts:testminimal_1.0.0"], mentions=["Unpartnered"])
        alone = self._load(["ts:testminimal_1.0.0"])
        self.assertEqual(alone.schema_namespace, "ts:")
        self.assertIsNone(alone.get_tag_entry("ts:Red", schema_namespace="ts:"))

    def test_missing_version_is_file_not_found(self):
        self._assert_fails(["8.5.0", "testconflict_99.0.0"], code=HedExceptions.FILE_NOT_FOUND)

    # Element compatibility
    def test_identical_shared_element_merges_with_both_libraries(self):
        merged = self._load(["testconflict_2.0.0", "testclash_1.0.0"])
        shared = merged.get_tag_entry("Shared-item")
        self.assertEqual(shared.attributes[HedKey.InLibrary], "testconflict,testclash")
        self.assertEqual(len([e for e in merged.tags.all_entries if e.short_tag_name == "Shared-item"]), 1)
        self.assertFalse(merged.has_duplicates())
        codes = {issue["code"] for issue in merged.check_compliance()}
        self.assertNotIn("SCHEMA_IN_LIBRARY_INVALID", codes)

    def test_element_conflicts_fail_with_the_element_named(self):
        cases = {
            "testclash_2.0.0": ("Attribute-item", "attributes differ"),
            "testclash_3.0.0": ("Description-item", "description differs"),
            "testclash_4.0.0": ("Nested-item", "ancestor path differs"),
            "testclash_5.0.0": ("Placeholder-item", "'#' child"),
            "testclash_6.0.0": ("Rooted-tag", "ancestor path differs"),
            "testclash_7.0.0": ("Rooted-tag", "ancestor path differs"),
            "testclash_9.0.0": ("Rooted-one", "description differs"),
            "testclash_12.0.0": ("Deep-one", "description differs"),
        }
        for clash, (element, reason) in cases.items():
            with self.subTest(clash=clash):
                error = self._assert_fails(["testconflict_2.0.0", clash])
                self.assertTrue(error.issues, "issues list should name the element")
                self.assertIn(element, error.issues[0]["message"])
                self.assertIn(reason, error.issues[0]["message"])
                # Order independence of the outcome
                self._assert_fails([clash, "testconflict_2.0.0"])

    def test_shared_element_with_a_different_hed_id_merges(self):
        # hedId, like inLibrary, is not compared: each library numbers its own elements (spec 3.1.2.4).
        merged = self._load(["testconflict_2.0.0", "testclash_21.0.0"])
        shared = merged.get_tag_entry("Shared-item")
        self.assertEqual(shared.attributes[HedKey.InLibrary], "testconflict,testclash")
        self._load(["testclash_21.0.0", "testconflict_2.0.0"])

    def test_shared_unit_in_another_unit_class_fails(self):
        # The unit class is the parent of a unit: a shared unit must be in the same class in each library.
        error = self._assert_fails(["testaux_1.0.0", "testclash_20.0.0"])
        self.assertIn("bigauxunit", error.issues[0]["message"])
        self.assertIn("unit class differs", error.issues[0]["message"])
        self._assert_fails(["testclash_20.0.0", "testaux_1.0.0"])
        # The identical copy in the same class merges.
        merged = self._load(["testaux_1.0.0", "testclash_13.0.0"])
        self.assertIn("bigauxunit", merged.unit_classes["auxUnits"].units)

    def test_identical_extra_rows_are_kept_once(self):
        # Rows of the extra sections with the same key and contents in two libraries are kept once; inLibrary is
        # not compared (spec 3.1.2.4).
        for versions in (["testaux_1.2.0", "testclash_22.0.0"], ["testclash_22.0.0", "testaux_1.2.0"]):
            merged = self._load(versions)
            sources = merged.extras[df_constants.SOURCES_KEY]
            self.assertEqual(list(sources[df_constants.source]).count("Testaux-source"), 1)
            prefixes = merged.extras[df_constants.PREFIXES_KEY]
            self.assertEqual(list(prefixes[df_constants.prefix]).count("tx:"), 1)

    def test_extra_rows_with_the_same_key_and_other_contents_fail(self):
        # Spec 3.1.2.4 and Appendix B SCHEMA_LOAD_FAILED e: a Sources, Prefixes or External annotations row with
        # the key of another library's row must have the same contents.
        for version, section, column in (
            ("testclash_23.0.0", "Sources", "link"),
            ("testclash_24.0.0", "Prefixes", "namespace"),
            ("testclash_25.0.0", "External annotations", "iri"),
        ):
            with self.subTest(version=version):
                error = self._assert_fails(["testaux_1.2.0", version])
                self.assertEqual(len(error.issues), 1)
                self.assertIn(f"The {section} row", error.issues[0]["message"])
                self.assertIn(f"different {column}", error.issues[0]["message"])
                self._assert_fails([version, "testaux_1.2.0"])
                self._load(["testaux_1.2.0", f"cl:{version}"])

    def test_libraries_that_repeat_partner_rows_with_the_same_contents_load(self):
        # lang 1.1.0 and score 2.1.0 repeat rows of their partner with the partner's contents (a compliance error,
        # SCHEMA_LIBRARY_INVALID) and still load, alone and together.
        bundled = os.path.dirname(bundled_standard_path("8.3.0"))
        for versions in (["lang_1.1.0"], ["score_2.1.0"], ["lang_1.1.0", "score_2.1.0"], ["score_2.1.0", "lang_1.1.0"]):
            merged = load_schema_version(versions, xml_folder=bundled)
            self.assertTrue(merged.extras[df_constants.SOURCES_KEY] is not None, versions)

    def test_identical_extra_rows_name_every_library(self):
        # A row kept once names each library that contributes it (spec 3.1.2.4), in either file form.
        folder = make_xml_folder(["8.5.0"], [(os.path.join(FIXTURE_DIR, "HED_testclash_22.0.0.xml"), "")])
        try:
            testaux = load_schema(os.path.join(FIXTURE_DIR, "HED_testaux_1.2.0.xml"), xml_folder=folder)
            for testaux_text in (None, testaux.get_as_xml_string(save_merged=True)):
                if testaux_text is None:
                    shutil.copy(os.path.join(FIXTURE_DIR, "HED_testaux_1.2.0.xml"), folder)
                else:
                    with open(os.path.join(folder, "HED_testaux_1.2.0.xml"), "w", encoding="utf-8") as f:
                        f.write(testaux_text)
                for versions in (["testaux_1.2.0", "testclash_22.0.0"], ["testclash_22.0.0", "testaux_1.2.0"]):
                    _load_schema_version.cache_clear()
                    merged = load_schema_version(versions, xml_folder=folder)
                    sources = merged.extras[df_constants.SOURCES_KEY]
                    marks = list(sources[sources[df_constants.source] == "Testaux-source"][df_constants.in_library])
                    self.assertEqual(len(marks), 1, versions)
                    self.assertEqual(set(marks[0].split(",")), {"testaux", "testclash"}, versions)
        finally:
            _load_schema_version.cache_clear()
            shutil.rmtree(folder, ignore_errors=True)

    def test_rows_of_one_library_with_one_key_are_all_kept_and_compared(self):
        # A key repeated within one file is that file's compliance error; the file still loads with all its rows.
        # In a merge group every row with the key is compared with every row of another library with it, so the
        # order of the rows and of the libraries does not matter.
        def library_text(library, links):
            rows = "".join(
                f"<schemaSource><name>Dup-source</name><link>{link}</link><description>Probe.</description></schemaSource>"
                for link in links
            )
            return (
                f'<?xml version="1.0" ?>\n<HED version="1.0.0" library="{library}" withStandard="8.5.0" '
                f'unmerged="True"><prologue>Probe.</prologue><schema><node><name>Probe-{library}</name>'
                "<description>Probe.</description></node></schema><unitClassDefinitions/><unitModifierDefinitions/>"
                "<valueClassDefinitions/><schemaAttributeDefinitions/><propertyDefinitions/><epilogue>Probe.</epilogue>"
                f"<schemaSources>{rows}</schemaSources></HED>\n"
            )

        def write_library(folder, library, links):
            with open(os.path.join(folder, f"HED_{library}_1.0.0.xml"), "w", encoding="utf-8") as f:
                f.write(library_text(library, links))

        one, two = "https://one.example", "https://two.example"
        folder = make_xml_folder(["8.5.0"])
        try:
            write_library(folder, "probea", [one, two])
            _load_schema_version.cache_clear()
            sources = load_schema_version(["probea_1.0.0"], xml_folder=folder).extras[df_constants.SOURCES_KEY]
            kept = sources[sources[df_constants.source] == "Dup-source"]
            self.assertEqual(
                sorted(zip(kept[df_constants.link], kept[df_constants.in_library], strict=True)),
                [(one, "probea"), (two, "probea")],
            )
            # A row of probeb differs from a row of probea with the key: a conflict, whichever comes first.
            for probeb_links in ([one], [two], [one, two], [two, one]):
                write_library(folder, "probeb", probeb_links)
                for versions in (["probea_1.0.0", "probeb_1.0.0"], ["probeb_1.0.0", "probea_1.0.0"]):
                    _load_schema_version.cache_clear()
                    with self.assertRaises(HedFileError, msg=(probeb_links, versions)) as context:
                        load_schema_version(versions, xml_folder=folder)
                    self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED)
            # A library without the key does not conflict.
            write_library(folder, "probeb", [])
            for versions in (["probea_1.0.0", "probeb_1.0.0"], ["probeb_1.0.0", "probea_1.0.0"]):
                _load_schema_version.cache_clear()
                load_schema_version(versions, xml_folder=folder)
        finally:
            _load_schema_version.cache_clear()
            shutil.rmtree(folder, ignore_errors=True)

    def test_a_key_repeated_in_one_file_is_a_compliance_error(self):
        # SCHEMA_DUPLICATE_NODE: a key appears at most once in its section of a file, compared without regard to case.
        # The file loads with all of its rows, in every format, and the error survives saving and reloading.
        def library_text(rows):
            sources = "".join(
                f"<schemaSource><name>{name}</name><link>{link}</link><description>Probe.</description>"
                f"{mark}</schemaSource>"
                for name, link, mark in rows
            )
            return (
                '<?xml version="1.0" ?>\n<HED version="1.0.0" library="probea" withStandard="8.5.0" unmerged="True">'
                "<prologue>Probe.</prologue><schema><node><name>Probe-node</name><description>Probe.</description>"
                "</node></schema><unitClassDefinitions/><unitModifierDefinitions/><valueClassDefinitions/>"
                "<schemaAttributeDefinitions/><propertyDefinitions/><epilogue>Probe.</epilogue>"
                f"<schemaSources>{sources}</schemaSources></HED>\n"
            )

        def duplicate_issues(schema):
            return [
                issue
                for issue in schema.check_compliance(check_for_warnings=False)
                if issue["code"] == SchemaErrors.SCHEMA_DUPLICATE_NODE and "Sources" in issue["message"]
            ]

        folder = make_xml_folder(["8.5.0"])
        try:
            path = os.path.join(folder, "HED_probea_1.0.0.xml")
            cases = (
                ("two links", [("Dup", "https://one.example", ""), ("Dup", "https://two.example", "")], 1),
                ("identical rows", [("Dup", "https://one.example", ""), ("Dup", "https://one.example", "")], 1),
                ("names differ in case", [("Dup", "https://one.example", ""), ("DUP", "https://one.example", "")], 1),
                ("no repeat", [("Dup", "https://one.example", "")], 0),
            )
            for label, rows, expected in cases:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(library_text(rows))
                library = load_schema(path, xml_folder=folder)
                self.assertEqual(len(duplicate_issues(library)), expected, label)
            # Every format, unmerged and merged, alone and in a group: the repeated key of the first case is reported.
            with open(path, "w", encoding="utf-8") as f:
                f.write(library_text(cases[0][1]))
            library = load_schema(path, xml_folder=folder)
            for merged in (False, True):
                for suffix, text in (
                    ("mediawiki", library.get_as_mediawiki_string(save_merged=merged)),
                    ("json", library.get_as_json_string(save_merged=merged)),
                ):
                    saved = os.path.join(folder, f"saved_{merged}.{suffix}")
                    with open(saved, "w", encoding="utf-8") as f:
                        f.write(text)
                    self.assertEqual(len(duplicate_issues(load_schema(saved, xml_folder=folder))), 1, (suffix, merged))
                tsv = os.path.join(folder, f"tsv_{merged}")
                library.save_as_dataframes(tsv, save_merged=merged)
                self.assertEqual(len(duplicate_issues(load_schema(tsv, xml_folder=folder))), 1, ("tsv", merged))
            _load_schema_version.cache_clear()
            self.assertEqual(len(duplicate_issues(load_schema_version(["probea_1.0.0"], xml_folder=folder))), 1)
            # A standard schema repeats no key.
            self.assertEqual(duplicate_issues(load_schema_version("8.5.0")), [])
        finally:
            _load_schema_version.cache_clear()
            shutil.rmtree(folder, ignore_errors=True)

    def test_a_marked_row_of_an_unmerged_file_loads_as_a_row_of_its_library(self):
        # An unmerged file's rows are all its library's: a mark written on one of them is replaced on loading, in
        # MediaWiki and TSV as in XML and JSON, and a key that a marked and an unmarked row share is a repeated key.
        text = (
            '<?xml version="1.0" ?>\n<HED version="1.0.0" library="probea" withStandard="8.5.0" unmerged="True">'
            "<prologue>P.</prologue><schema><node><name>Probe-node</name><description>P.</description></node>"
            "</schema><unitClassDefinitions/><unitModifierDefinitions/><valueClassDefinitions/>"
            "<schemaAttributeDefinitions/><propertyDefinitions/><epilogue>P.</epilogue><schemaSources>"
            "<schemaSource><name>A</name><link>https://a.example</link><description>P.</description></schemaSource>"
            "<schemaSource><name>B</name><link>https://b.example</link><description>P.</description></schemaSource>"
            "<schemaSource><name>Dup</name><link>https://c.example</link><description>P.</description></schemaSource>"
            "</schemaSources></HED>\n"
        )

        def repeated(schema):
            issues = schema.check_compliance(check_for_warnings=False)
            return [issue for issue in issues if issue["code"] == SchemaErrors.SCHEMA_DUPLICATE_NODE]

        folder = make_xml_folder(["8.5.0"])
        try:
            path = os.path.join(folder, "HED_probea_1.0.0.xml")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            library = load_schema(path, xml_folder=folder)
            wiki = library.get_as_mediawiki_string()
            marked = wiki.replace("* <nowiki>source=A,", "* <nowiki>{inLibrary=probea} source=A,", 1)
            doubled = wiki.replace(
                "* <nowiki>source=Dup,",
                "* <nowiki>{inLibrary=probea} source=Dup,link=https://d.example,description=P.</nowiki>\n"
                "* <nowiki>source=Dup,",
                1,
            )
            self.assertNotEqual(marked, wiki)
            self.assertNotEqual(doubled, wiki)
            loaded = from_string(marked, ".mediawiki")
            sources = loaded.extras[df_constants.SOURCES_KEY]
            self.assertEqual(list(sources.columns).count(df_constants.in_library), 1)
            own = sources[sources[df_constants.source].isin(["A", "B", "Dup"])]
            self.assertEqual(list(own[df_constants.in_library]), ["probea"] * 3)
            self.assertEqual(repeated(loaded), [])
            self.assertEqual(len(repeated(from_string(doubled, ".mediawiki"))), 1)
            tsv = os.path.join(folder, "tsv")
            library.save_as_dataframes(tsv, save_merged=False)
            source_file = next(
                os.path.join(root, name) for root, _, names in os.walk(tsv) for name in names if "Sources" in name
            )
            with open(source_file, encoding="utf-8") as f:
                lines = f.read().rstrip("\n").split("\n")
            header = lines[0].split("\t")
            self.assertIn("Attributes", header)
            row = next(line for line in lines[1:] if line.split("\t")[0] == "Dup").split("\t")
            row[header.index("link")] = "https://d.example"
            row[header.index("Attributes")] = "inLibrary=probea"
            with open(source_file, "w", encoding="utf-8") as f:
                f.write("\n".join([*lines, "\t".join(row)]) + "\n")
            self.assertEqual(len(repeated(load_schema(tsv, xml_folder=folder))), 1)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_an_absent_extra_column_counts_as_empty(self):
        # Two libraries hold the same Sources row; one file also has an extra column, empty on that row. The rows
        # agree, as an absent column counts as empty, so there is no conflict and the row is kept once.
        def member(library, row):
            frame = pd.DataFrame([row])
            return SimpleNamespace(library=library, merged=False, extras={df_constants.SOURCES_KEY: frame})

        row = {df_constants.source: "Probe-source", df_constants.link: "https://probe.example", "description": "Probe."}
        first = member("probea", row)
        second = member("probeb", {**row, "extra": ""})
        for loaded in ([first, second], [second, first]):
            self.assertEqual(_extra_row_conflicts(loaded, {}), [])
        gathered = _merge_extras(second, _merge_extras(first, {}, {}), {})
        kept = gathered[df_constants.SOURCES_KEY]
        self.assertEqual(list(kept[df_constants.in_library]), ["probea,probeb"])

    def test_library_rows_with_a_partner_key(self):
        # Libraries that repeat the key of a partner row with other contents do not load, alone or together, in
        # either file form. With the partner's contents they load, the partner's row is kept, and the repeat is a
        # compliance error of an unmerged library (SCHEMA_LIBRARY_INVALID).
        folder = make_xml_folder(["8.5.0"])
        partner = load_schema(bundled_standard_path("8.5.0")).extras[df_constants.SOURCES_KEY]
        original = partner[partner[df_constants.source] == "Original"].iloc[0]
        same = [("Original", original[df_constants.link], original[df_constants.description])]
        try:
            for contents in ("other", "same"):
                for forms in (
                    ("unmerged", "unmerged"),
                    ("merged", "merged"),
                    ("unmerged", "merged"),
                    ("merged", "unmerged"),
                ):
                    for library, form in zip(("probea", "probeb"), forms, strict=True):
                        rows = same if contents == "same" else [("Original", f"https://{library}.example", "Probe.")]
                        text = (
                            _unmerged_library_text(library, sources=rows)
                            if form == "unmerged"
                            else _merged_library_text(folder, library, sources=rows)
                        )
                        with open(os.path.join(folder, f"HED_{library}_1.0.0.xml"), "w", encoding="utf-8") as f:
                            f.write(text)
                    for versions in (["probea_1.0.0"], ["probea_1.0.0", "probeb_1.0.0"]):
                        _load_schema_version.cache_clear()
                        if contents == "other":
                            with self.assertRaises(HedFileError, msg=(forms, versions)) as context:
                                load_schema_version(versions, xml_folder=folder)
                            self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED)
                            continue
                        loaded = load_schema_version(versions, xml_folder=folder)
                        sources = loaded.extras[df_constants.SOURCES_KEY]
                        kept = sources[sources[df_constants.source] == "Original"]
                        self.assertEqual(list(kept[df_constants.link]), [original[df_constants.link]], forms)
                        marks = kept[df_constants.in_library].fillna("") if df_constants.in_library in kept else [""]
                        self.assertEqual(list(marks), [""], forms)
                        if forms[0] == "unmerged":
                            codes = [issue["code"] for issue in loaded.check_compliance()]
                            self.assertIn(SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY, codes, forms)
        finally:
            _load_schema_version.cache_clear()
            shutil.rmtree(folder, ignore_errors=True)

    def test_shared_hierarchy_with_different_children(self):
        merged = self._load(["testconflict_2.0.0", "testclash_8.0.0"])
        rooted = merged.get_tag_entry("Event/Rooted-tag")
        self.assertEqual(rooted.attributes[HedKey.InLibrary], "testconflict,testclash")
        self.assertEqual(set(rooted.children), {"Rooted-one", "Rooted-two", "Rooted-three"})
        self.assertEqual(rooted.children["Rooted-one"].attributes[HedKey.InLibrary], "testconflict,testclash")
        self.assertEqual(set(rooted.children["Rooted-one"].children), {"Deep-one"})
        disjoint = self._load(["testconflict_2.0.0", "testclash_10.0.0"])
        self.assertEqual(
            set(disjoint.get_tag_entry("Event/Rooted-tag").children), {"Rooted-one", "Rooted-two", "Rooted-four"}
        )
        grandchildren = self._load(["testconflict_2.0.0", "testclash_11.0.0"])
        self.assertEqual(
            set(grandchildren.get_tag_entry("Event/Rooted-tag/Rooted-one").children), {"Deep-one", "Deep-two"}
        )

    def test_unknown_header_attribute_of_later_member_kept(self):
        # Specification 3.1.4.1: an unrecognized header attribute is SCHEMA_HEADER_INVALID from compliance, so the
        # merged header must keep it from every member, not only the first (issue #1510).
        folder = tempfile.mkdtemp()
        try:
            shutil.copy(bundled_standard_path("8.5.0"), folder)
            shutil.copy(os.path.join(FIXTURE_DIR, "HED_testclash_8.0.0.xml"), folder)
            with open(os.path.join(FIXTURE_DIR, "HED_testconflict_2.0.0.xml"), encoding="utf-8") as f:
                text = f.read()
            with open(os.path.join(folder, "HED_testconflict_2.0.0.xml"), "w", encoding="utf-8") as f:
                f.write(text.replace('unmerged="True">', 'unmerged="True" unknownAttribute="other">', 1))
            _load_schema_version.cache_clear()
            loaded = load_schema_version(["testclash_8.0.0", "testconflict_2.0.0"], xml_folder=folder)
            self.assertEqual(loaded.header_attributes.get("unknownAttribute"), "other")
            codes = [issue["code"] for issue in loaded.check_compliance()]
            self.assertIn(SchemaErrors.SCHEMA_HEADER_INVALID, codes)
        finally:
            _load_schema_version.cache_clear()
            shutil.rmtree(folder, ignore_errors=True)

    def test_in_library_lists_contributors_in_listing_order_with_merged_and_unmerged_files(self):
        # The merged file is the base and is merged first wherever it is listed; inLibrary still follows the listing.
        folder = tempfile.mkdtemp()
        try:
            self._load(["testclash_21.0.0"]).save_as_xml(
                os.path.join(folder, "HED_testclash_21.0.0.xml"), save_merged=True
            )
            shutil.copy(os.path.join(FIXTURE_DIR, "HED_testconflict_2.0.0.xml"), folder)
            shutil.copy(bundled_standard_path("8.5.0"), folder)
            for versions in (["testconflict_2.0.0", "testclash_21.0.0"], ["testclash_21.0.0", "testconflict_2.0.0"]):
                _load_schema_version.cache_clear()
                loaded = load_schema_version(versions, xml_folder=folder)
                expected = ",".join(version.partition("_")[0] for version in versions)
                self.assertEqual(loaded.get_tag_entry("Shared-item").attributes[HedKey.InLibrary], expected, versions)
        finally:
            _load_schema_version.cache_clear()
            shutil.rmtree(folder, ignore_errors=True)

    # Load order
    def test_merged_member_is_the_base(self):
        # Save one library in merged form; a group that lists it builds on that file rather than on a separate
        # copy of the standard, wherever it is listed. The members stay in listing order, which decides the
        # spelling of a name written with different capitalization (spec 3.1.2.4).
        folder = tempfile.mkdtemp()
        try:
            merged_path = os.path.join(folder, "HED_testconflict_2.0.0.xml")
            self._load(["testconflict_2.0.0"]).save_as_xml(merged_path, save_merged=True)
            shutil.copy(os.path.join(FIXTURE_DIR, "HED_testclash_8.0.0.xml"), folder)
            unmerged_loader = SchemaLoaderXML(os.path.join(folder, "HED_testclash_8.0.0.xml"))
            merged_loader = SchemaLoaderXML(merged_path)
            spec = resolve_group([merged_loader, unmerged_loader])
            self.assertEqual(spec.partner, "8.5.0")
            self.assertIs(spec.base, merged_loader)
            self.assertEqual([m.schema.library for m in spec.members], ["testconflict", "testclash"])
            spec = resolve_group([unmerged_loader, merged_loader])
            self.assertIs(spec.base, merged_loader)
            self.assertEqual([m.schema.library for m in spec.members], ["testclash", "testconflict"])
            for versions in (["testclash_8.0.0", "testconflict_2.0.0"], ["testconflict_2.0.0", "testclash_8.0.0"]):
                _load_schema_version.cache_clear()
                from_folder = load_schema_version(versions, xml_folder=folder)
                from_fixtures = self._load(versions)
                self.assertEqual(from_folder, from_fixtures, versions)
            # The standard was never needed from the cache or the folder: no HED8.5.0.xml exists in either.
            self.assertFalse(os.path.exists(os.path.join(folder, "HED8.5.0.xml")))
        finally:
            _load_schema_version.cache_clear()
            shutil.rmtree(folder, ignore_errors=True)

    def test_merged_base_sees_unit_modifier_of_later_member(self):
        # A merged-form base was finalized when it was read; finalizing the group must not reuse its cached
        # attribute lookups, or a unit modifier added by a later member never reaches the units.
        library = "\n".join(
            [
                'HED library="testmod" version="1.0.0" withStandard="8.5.0" unmerged="True"',
                "'''Prologue'''",
                "!# start schema",
                "'''Testmod-item''' <nowiki>[A tag of the test library.]</nowiki>",
                "!# end schema",
                "'''Unit classes'''",
                "'''Unit modifiers'''",
                "* huge <nowiki>{SIUnitModifier, conversionFactor=1000}[A test multiple.]</nowiki>",
                "'''Value classes'''",
                "'''Schema attributes'''",
                "'''Properties'''",
                "'''Epilogue'''",
                "!# end hed",
            ]
        )
        folder = tempfile.mkdtemp()
        try:
            from_string(library, schema_format=".mediawiki", xml_folder=XML_FOLDER).save_as_xml(
                os.path.join(folder, "HED_testmod_1.0.0.xml"), save_merged=False
            )
            self._load(["testconflict_2.0.0"]).save_as_xml(
                os.path.join(folder, "HED_testconflict_2.0.0.xml"), save_merged=True
            )
            _load_schema_version.cache_clear()
            merged = load_schema_version(["testconflict_2.0.0", "testmod_1.0.0"], xml_folder=folder)
            modifiers = merged.unit_modifiers.get_entries_with_attribute(HedKey.SIUnitModifier)
            self.assertIn("huge", [entry.name for entry in modifiers])
            self.assertIn("hugesecond", merged.units["second"].derivative_units)
        finally:
            _load_schema_version.cache_clear()
            shutil.rmtree(folder, ignore_errors=True)

    def test_prepass_fails_before_parsing_bodies(self):
        loaders = [
            SchemaLoaderXML(os.path.join(FIXTURE_DIR, "HED_testconflict_2.0.0.xml")),
            SchemaLoaderXML(os.path.join(FIXTURE_DIR, "HED_testminimal_2.0.0.xml")),
        ]
        with self.assertRaises(HedFileError) as context:
            resolve_group(loaders, name="group")
        self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED)
        self.assertEqual(len(context.exception.issues), 1)
        # Nothing was parsed: the loaders still hold only their headers.
        for loader in loaders:
            self.assertEqual(len(loader.schema.tags.all_entries), 0)


_PARTNER_ORIGINAL = (
    "Original",
    "https://www.hedtags.org",
    "The definition was written by the schema authors and has no external source.",
)


def _extras_xml(sources=(), prefixes=(), externals=(), mark=""):
    """XML rows of the three extra sections, each row a tuple of its fields; ``mark`` adds inLibrary to every row."""
    attribute = f"<attribute><name>inLibrary</name><value>{mark}</value></attribute>" if mark else ""
    return {
        "schemaSources": "".join(
            f"<schemaSource><name>{s}</name><link>{link}</link><description>{d}</description>{attribute}</schemaSource>"
            for s, link, d in sources
        ),
        "schemaPrefixes": "".join(
            f"<schemaPrefix><name>{p}</name><namespace>{n}</namespace><description>{d}</description>{attribute}"
            "</schemaPrefix>"
            for p, n, d in prefixes
        ),
        "externalAnnotations": "".join(
            f"<externalAnnotation><name>{p}</name><id>{i}</id><iri>{iri}</iri><description>{d}</description>"
            f"{attribute}</externalAnnotation>"
            for p, i, iri, d in externals
        ),
    }


def _unmerged_library_text(library, sources=(), prefixes=(), externals=(), tags=""):
    """An unmerged probe library partnered with 8.5.0, with the given rows of the extra sections."""
    rows = _extras_xml(sources, prefixes, externals)
    sections = "".join(f"<{name}>{text}</{name}>" for name, text in rows.items())
    return (
        f'<?xml version="1.0" ?>\n<HED version="1.0.0" library="{library}" withStandard="8.5.0" unmerged="True">'
        f"<prologue>Probe.</prologue><schema><node><name>Probe-{library}</name><description>Probe.</description>"
        f"{tags}</node></schema><unitClassDefinitions/><unitModifierDefinitions/><valueClassDefinitions/>"
        f"<schemaAttributeDefinitions/><propertyDefinitions/><epilogue>Probe.</epilogue>{sections}</HED>\n"
    )


def _merged_library_text(folder, library, sources=(), prefixes=(), externals=()):
    """The merged form of a probe library whose own rows are written with inLibrary after the partner's rows.

    A merged save drops a library row with the key of a partner row, so the rows are added to the saved text.
    """
    path = os.path.join(folder, f"plain_{library}.xml")
    with open(path, "w", encoding="utf-8") as f:
        f.write(_unmerged_library_text(library))
    text = load_schema(path, xml_folder=folder).get_as_xml_string(save_merged=True)
    for name, rows in _extras_xml(sources, prefixes, externals, mark=library).items():
        if rows:
            assert text.count(f"</{name}>") == 1, name
            text = text.replace(f"</{name}>", rows + f"</{name}>")
    return text


class TestExtraSectionKeys(unittest.TestCase):
    """Keys of Sources, Prefixes and External annotations items are compared without regard to case.

    Loading: items with one key must have the same contents, in two libraries of a group or in a library and its
    standard schema partner; if they do, the item is kept once. Compliance: a key appears once in its section of a
    file, and a partnered library does not repeat a key of its partner.
    """

    @classmethod
    def setUpClass(cls):
        cls.saved_cache_folder = hed_cache.HED_CACHE_DIRECTORY
        cls.empty_cache = tempfile.mkdtemp()
        schema.set_cache_directory(cls.empty_cache)

    @classmethod
    def tearDownClass(cls):
        schema.set_cache_directory(cls.saved_cache_folder)
        _load_schema_version.cache_clear()
        shutil.rmtree(cls.empty_cache, ignore_errors=True)

    def setUp(self):
        _load_schema_version.cache_clear()
        self.folder = make_xml_folder(["8.5.0"])

    def tearDown(self):
        _load_schema_version.cache_clear()
        shutil.rmtree(self.folder, ignore_errors=True)

    def _write(self, library, form="unmerged", **rows):
        text = (
            _unmerged_library_text(library, **rows)
            if form == "unmerged"
            else _merged_library_text(self.folder, library, **rows)
        )
        with open(os.path.join(self.folder, f"HED_{library}_1.0.0.xml"), "w", encoding="utf-8") as f:
            f.write(text)

    def _load(self, versions):
        _load_schema_version.cache_clear()
        return load_schema_version(versions, xml_folder=self.folder)

    def _load_file(self, library):
        return load_schema(os.path.join(self.folder, f"HED_{library}_1.0.0.xml"), xml_folder=self.folder)

    def _assert_load_fails(self, versions):
        with self.assertRaises(HedFileError, msg=versions) as context:
            self._load(versions)
        self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED, context.exception.message)
        return context.exception

    @staticmethod
    def _rows(schema, section, column, folded):
        df = schema.extras[section]
        return df[df[column].astype(str).str.casefold() == folded]

    def _codes(self, schema, code):
        return [issue for issue in schema.check_compliance(check_for_warnings=True) if issue["code"] == code]

    # Loading
    def test_a_key_in_two_spellings_in_one_file_loads(self):
        self._write("probea", sources=[("Dup", "https://one.example", "P."), ("DUP", "https://two.example", "P.")])
        loaded = self._load(["probea_1.0.0"])
        self.assertEqual(len(self._rows(loaded, df_constants.SOURCES_KEY, df_constants.source, "dup")), 2)

    def test_two_libraries_spelling_a_key_differently_with_other_contents_fail(self):
        for form in ("unmerged", "merged"):
            for section, a_rows, b_rows in (
                (
                    "Sources",
                    {"sources": [("Dup", "https://one.example", "P.")]},
                    {"sources": [("DUP", "https://two.example", "P.")]},
                ),
                (
                    "Prefixes",
                    {"prefixes": [("px:", "https://one.example/", "P.")]},
                    {"prefixes": [("PX:", "https://two.example/", "P.")]},
                ),
                (
                    "External annotations",
                    {"externals": [("px:", "thing", "https://one.example/thing", "P.")]},
                    {"externals": [("PX:", "thing", "https://two.example/thing", "P.")]},
                ),
                (
                    "External annotations",
                    {"externals": [("px:", "thing", "https://one.example/thing", "P.")]},
                    {"externals": [("px:", "THING", "https://two.example/thing", "P.")]},
                ),
            ):
                with self.subTest(form=form, section=section, b_rows=b_rows):
                    self._write("probea", form, **a_rows)
                    self._write("probeb", form, **b_rows)
                    for versions in (["probea_1.0.0", "probeb_1.0.0"], ["probeb_1.0.0", "probea_1.0.0"]):
                        error = self._assert_load_fails(versions)
                        self.assertEqual(len(error.issues), 1, error.message)
                        self.assertIn(f"The {section} row", error.issues[0]["message"])
                        # The key columns, which differ only in case, are not reported as a difference.
                        self.assertNotIn("different id", error.issues[0]["message"])
                        self.assertNotIn("prefix,", error.issues[0]["message"])
                        self.assertNotIn("source,", error.issues[0]["message"])

    def test_two_libraries_spelling_a_key_differently_with_the_same_contents_keep_one_row(self):
        for form in ("unmerged", "merged"):
            with self.subTest(form=form):
                self._write("probea", form, sources=[("Dup", "https://one.example", "P.")])
                self._write("probeb", form, sources=[("DUP", "https://one.example", "P.")])
                for versions, spelling in (
                    (["probea_1.0.0", "probeb_1.0.0"], "Dup"),
                    (["probeb_1.0.0", "probea_1.0.0"], "DUP"),
                ):
                    loaded = self._load(versions)
                    kept = self._rows(loaded, df_constants.SOURCES_KEY, df_constants.source, "dup")
                    self.assertEqual(list(kept[df_constants.source]), [spelling], versions)
                    self.assertEqual(set(kept[df_constants.in_library].iloc[0].split(",")), {"probea", "probeb"})

    def test_a_library_row_with_a_partner_key_and_other_contents_fails(self):
        # Whatever the case of the key, in either file form, alone and in a group, in either order.
        for form in ("unmerged", "merged"):
            for key in ("Original", "ORIGINAL"):
                with self.subTest(form=form, key=key):
                    self._write("probea", form, sources=[(key, "https://probea.example", "Probe source.")])
                    self._write("probeb", form, sources=[("Probe-b", "https://probeb.example", "P.")])
                    for versions in (
                        ["probea_1.0.0"],
                        ["probea_1.0.0", "probeb_1.0.0"],
                        ["probeb_1.0.0", "probea_1.0.0"],
                        ["8.5.0", "probea_1.0.0"],
                    ):
                        error = self._assert_load_fails(versions)
                        self.assertIn("standard schema", error.issues[0]["message"])
                    with self.assertRaises(HedFileError) as context:
                        self._load_file("probea")
                    self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED)

    def test_a_partner_key_with_other_contents_fails_for_prefixes_and_external_annotations(self):
        for form in ("unmerged", "merged"):
            for rows in (
                {"prefixes": [("DC:", "https://other.example/", "Another namespace.")]},
                {"externals": [("DC:", "creator", "https://other.example/creator", "Another meaning.")]},
                {"externals": [("dc:", "CREATOR", "https://other.example/creator", "Another meaning.")]},
            ):
                with self.subTest(form=form, rows=rows):
                    self._write("probea", form, **rows)
                    self._assert_load_fails(["probea_1.0.0"])

    def test_a_library_row_with_a_partner_key_and_the_same_contents_keeps_the_partner_row(self):
        for form in ("unmerged", "merged"):
            for key in ("Original", "ORIGINAL"):
                with self.subTest(form=form, key=key):
                    self._write("probea", form, sources=[(key, *_PARTNER_ORIGINAL[1:])])
                    self._write("probeb", form, sources=[(key, *_PARTNER_ORIGINAL[1:])])
                    for loaded in (
                        self._load(["probea_1.0.0"]),
                        self._load(["probea_1.0.0", "probeb_1.0.0"]),
                        self._load(["probeb_1.0.0", "probea_1.0.0"]),
                        self._load_file("probea"),
                    ):
                        kept = self._rows(loaded, df_constants.SOURCES_KEY, df_constants.source, "original")
                        self.assertEqual(list(kept[df_constants.source]), ["Original"])
                        self.assertEqual(list(kept[df_constants.link]), [_PARTNER_ORIGINAL[1]])
                        marks = kept[df_constants.in_library] if df_constants.in_library in kept else [""]
                        self.assertEqual([str(mark) if pd.notna(mark) else "" for mark in marks], [""])

    # Compliance
    def test_a_key_in_two_spellings_in_one_file_is_a_repeated_key(self):
        for section, rows in (
            ("Sources", {"sources": [("Dup", "https://one.example", "P."), ("DUP", "https://one.example", "P.")]}),
            ("Prefixes", {"prefixes": [("px:", "https://one.example/", "P."), ("PX:", "https://one.example/", "P.")]}),
            (
                "External annotations",
                {
                    "prefixes": [("px:", "https://one.example/", "P.")],
                    "externals": [
                        ("px:", "thing", "https://one.example/t", "P."),
                        ("PX:", "THING", "https://one.example/t", "P."),
                    ],
                },
            ),
        ):
            with self.subTest(section=section):
                self._write("probea", **rows)
                issues = self._codes(self._load_file("probea"), SchemaErrors.SCHEMA_DUPLICATE_NODE)
                self.assertEqual(len(issues), 1, issues)
                self.assertIn(section, issues[0]["message"])

    def test_a_library_row_with_a_partner_key_is_library_invalid_in_either_form(self):
        # Provisional for the merged form: its rows with inLibrary are the library's, and a library does not repeat
        # a key of its partner, even with the partner's contents.
        for form in ("unmerged", "merged"):
            for key in ("Original", "ORIGINAL"):
                with self.subTest(form=form, key=key):
                    self._write("probea", form, sources=[(key, *_PARTNER_ORIGINAL[1:])])
                    issues = self._codes(self._load_file("probea"), SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
                    issues = [issue for issue in issues if "Sources" in issue["message"]]
                    self.assertEqual(len(issues), 1, issues)
                    self.assertIn(key, issues[0]["message"])
            with self.subTest(form=form, key=None):
                self._write("probea", form, sources=[("Mine", "https://mine.example", "P.")])
                issues = self._codes(self._load_file("probea"), SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
                self.assertEqual([issue for issue in issues if "Sources" in issue["message"]], [])

    def test_a_library_row_with_a_partner_key_is_library_invalid_in_a_group(self):
        # As for a file loaded alone, in a group with another library, merged or unmerged, listed in either order.
        for form in ("unmerged", "merged"):
            for other_form in ("unmerged", "merged"):
                self._write("probea", form, sources=[("ORIGINAL", *_PARTNER_ORIGINAL[1:])])
                self._write("probeb", other_form, sources=[("Mine", "https://mine.example", "P.")])
                for versions in (["probea_1.0.0", "probeb_1.0.0"], ["probeb_1.0.0", "probea_1.0.0"]):
                    with self.subTest(form=form, other_form=other_form, versions=versions):
                        issues = self._codes(self._load(versions), SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
                        issues = [issue for issue in issues if "Sources" in issue["message"]]
                        self.assertEqual(len(issues), 1, issues)
                        self.assertIn("ORIGINAL", issues[0]["message"])
                        self.assertIn("probea", issues[0]["message"])

    def test_an_in_library_mark_on_a_row_of_an_unmerged_file_is_library_invalid(self):
        # Every row of an unmerged file is its library's; a row that says so with inLibrary is not compliant. The
        # file loads, in every format.
        self._write("probea", sources=[("Mine", "https://mine.example", "P.")])
        path = os.path.join(self.folder, "HED_probea_1.0.0.xml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        marked = text.replace(
            "</description></schemaSource>",
            "</description><attribute><name>inLibrary</name><value>probea</value></attribute></schemaSource>",
        )
        self.assertNotEqual(marked, text)
        with open(path, "w", encoding="utf-8") as f:
            f.write(marked)

        def marked_issues(schema):
            return [
                issue
                for issue in self._codes(schema, SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
                if "inLibrary" in issue["message"]
            ]

        loaded = self._load_file("probea")
        self.assertEqual(len(marked_issues(loaded)), 1)
        wiki = loaded.get_as_mediawiki_string().replace(
            "* <nowiki>source=Mine,", "* <nowiki>{inLibrary=probea} source=Mine,"
        )
        self.assertIn("{inLibrary=probea} source=Mine", wiki)
        self.assertEqual(len(marked_issues(from_string(wiki, ".mediawiki"))), 1)
        self._write("probea", sources=[("Mine", "https://mine.example", "P.")])
        self.assertEqual(marked_issues(self._load_file("probea")), [])

    def test_a_standard_schema_repeating_a_key_on_a_marked_row_is_a_repeated_key(self):
        # Rows with and without inLibrary are counted apart only in a merged partnered library file.
        with open(bundled_standard_path("8.5.0"), encoding="utf-8") as f:
            text = f.read()
        row = (
            "<schemaSource><name>WIKIPEDIA</name><link>https://en.wikipedia.org</link><description>Again."
            "</description><attribute><name>inLibrary</name><value>probea</value></attribute></schemaSource>"
        )
        self.assertEqual(text.count("</schemaSources>"), 1)
        standard = from_string(text.replace("</schemaSources>", row + "</schemaSources>"), ".xml")
        issues = [i for i in self._codes(standard, SchemaErrors.SCHEMA_DUPLICATE_NODE) if "Sources" in i["message"]]
        self.assertEqual(len(issues), 1, issues)

    def test_blank_tsv_rows_are_not_a_repeated_key(self):
        self._write("probea", sources=[("Mine", "https://mine.example", "P.")])
        tsv = os.path.join(self.folder, "tsv")
        self._load_file("probea").save_as_dataframes(tsv, save_merged=False)
        source_file = next(
            os.path.join(root, name) for root, _, names in os.walk(tsv) for name in names if "Sources" in name
        )
        with open(source_file, encoding="utf-8") as f:
            columns = f.readline().count("\t") + 1
        with open(source_file, "a", encoding="utf-8") as f:
            f.write("\t" * (columns - 1) + "\n" + "\t" * (columns - 1) + "\n")
        self.assertEqual(self._codes(load_schema(tsv, xml_folder=self.folder), SchemaErrors.SCHEMA_DUPLICATE_NODE), [])

    def test_every_in_library_value_of_a_repeated_tag_is_lowercase(self):
        # A tag written twice in a merged file is two entries; both have their inLibrary value in lowercase.
        tags = "<node><name>Twice-tag</name><description>One.</description></node>" * 2
        self._write("probea", tags=tags)
        text = self._load_file("probea").get_as_xml_string(save_merged=True)
        self.assertEqual(text.count("<name>Twice-tag</name>"), 2)
        text = text.replace("<value>probea</value>", "<value>Probea</value>")
        loaded = from_string(text, ".xml")
        marks = [
            entry.attributes.get(HedKey.InLibrary)
            for entry in loaded.tags.all_entries
            if entry.short_tag_name.casefold() == "twice-tag"
        ]
        self.assertEqual(marks, ["probea", "probea"])

    def test_references_to_a_key_match_it_in_any_case(self):
        # Provisional: a reference to an extra section key matches the key without regard to case.
        tags = (
            "<node><name>Probe-referring</name><description>Probe.</description><attribute><name>annotation</name>"
            "<value>DC:source PROBEDB table 2</value><value>PX:THING value</value></attribute></node>"
        )
        self._write(
            "probea",
            sources=[("ProbeDB", "https://probedb.example", "P.")],
            prefixes=[("px:", "https://px.example/", "P.")],
            externals=[("PX:", "thing", "https://px.example/thing", "P.")],
            tags=tags,
        )
        issues = self._codes(self._load_file("probea"), SchemaAttributeErrors.SCHEMA_ANNOTATION_INVALID)
        self.assertEqual(issues, [])


class TestPartnerUnitClassRedeclaration(unittest.TestCase):
    """A library names a partner unit class only to add units; anything more is a duplicate (issue #1434)."""

    @staticmethod
    def _library(declaration):
        q = "'''"
        lines = [
            'HED library="unitlib" version="1.0.0" withStandard="8.4.0" unmerged="true"',
            "",
            q + "Prologue" + q,
            "",
            "!# start schema",
            "",
            q + "Lib-tag" + q + " <nowiki>[A library tag.]</nowiki>",
            "",
            "!# end schema",
            "",
            q + "Unit classes" + q,
            declaration,
            "** fortnight <nowiki>{conversionFactor=1209600} [Fourteen days.]</nowiki>",
            "",
        ]
        lines += [q + "Unit modifiers" + q, "", q + "Value classes" + q, "", q + "Schema attributes" + q, ""]
        lines += [q + "Properties" + q, "", q + "Epilogue" + q, "", "!# end hed", ""]
        return from_string("\n".join(lines), schema_format=".mediawiki")

    @staticmethod
    def _time_units_entries(loaded):
        return [entry for entry in loaded.unit_classes.all_entries if entry.name == "timeUnits"]

    def test_bare_redeclaration_adds_units_to_the_partner_class(self):
        loaded = self._library("* timeUnits")
        self.assertEqual(len(self._time_units_entries(loaded)), 1)
        self.assertIn("fortnight", loaded.unit_classes["timeUnits"].units)
        self.assertFalse(loaded.has_duplicates())
        codes = {issue["code"] for issue in loaded.check_compliance(check_for_warnings=False)}
        self.assertNotIn("SCHEMA_LIBRARY_INVALID", codes)

    def test_redeclaration_with_content_cannot_be_loaded(self):
        # Only a bare redeclaration adds units; one with a description or attributes reuses a name of the
        # standard partner, and such a library cannot be loaded (spec 3.1.2.4, 7.4.1).
        cases = {
            "description": "* timeUnits <nowiki>[Units of time.]</nowiki>",
            "attribute": "* timeUnits <nowiki>{defaultUnits=s}</nowiki>",
        }
        for label, declaration in cases.items():
            with self.subTest(content=label):
                with self.assertRaises(HedFileError) as context:
                    self._library(declaration)
                self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED)
                self.assertTrue(any("timeUnits" in issue["message"] for issue in context.exception.issues))


class TestPartnerNameReuse(unittest.TestCase):
    """A partnered library that reuses a name of its standard partner cannot be loaded (spec 3.1.2.4, 7.4.1).

    The tags, unit classes and units are covered by TestHedSchemaMerging.test_bad_schemas
    (tests/schema/test_hed_schema_io.py) and TestPartnerUnitClassRedeclaration; these cover the other element types.
    A schema property is neither a schema element nor a schema attribute: a library that declares one loads, and
    schema compliance reports it (SCHEMA_LIBRARY_INVALID j).
    """

    @staticmethod
    def _library(section, lines):
        q = "'''"
        sections = {"Unit modifiers": [], "Value classes": [], "Schema attributes": [], "Properties": []}
        sections[section] = lines
        text = [
            'HED library="reuselib" version="1.0.0" withStandard="8.4.0" unmerged="true"',
            "",
            q + "Prologue" + q,
            "",
            "!# start schema",
            "",
            q + "Lib-tag" + q + " <nowiki>[A library tag.]</nowiki>",
            "",
            "!# end schema",
            "",
            q + "Unit classes" + q,
            "",
        ]
        for name, body in sections.items():
            text += [q + name + q, *body, ""]
        text += [q + "Epilogue" + q, "", "!# end hed", ""]
        return from_string("\n".join(text), schema_format=".mediawiki")

    def test_partner_name_cannot_be_loaded(self):
        cases = {
            "deca": ("Unit modifiers", ["* deca <nowiki>{SIUnitModifier, conversionFactor=10.0}[Ten.]</nowiki>"]),
            "textClass": ("Value classes", ["* textClass <nowiki>[A library text class.]</nowiki>"]),
            "extensionAllowed": (
                "Schema attributes",
                ["* extensionAllowed <nowiki>{tagDomain, boolRange}[A library attribute.]</nowiki>"],
            ),
        }
        for name, (section, lines) in cases.items():
            with self.subTest(element=name):
                with self.assertRaises(HedFileError) as context:
                    self._library(section, lines)
                self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED)
                messages = [issue["message"] for issue in context.exception.issues]
                self.assertTrue(
                    any(name in message and "standard schema partner" in message for message in messages), messages
                )

    def test_partner_property_loads_and_fails_compliance(self):
        loaded = self._library("Properties", ["* boolRange <nowiki>[A library property.]</nowiki>"])
        issues = loaded.check_compliance(check_for_warnings=False)
        self.assertTrue(
            any(i["code"] == "SCHEMA_LIBRARY_INVALID" and "boolRange" in i["message"] for i in issues),
            [i["message"] for i in issues],
        )


if __name__ == "__main__":
    unittest.main()
