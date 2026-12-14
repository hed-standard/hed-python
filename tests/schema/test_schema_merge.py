"""Tests for combining partnered library schemas with their standard partner (schema_io.schema_merge)."""

import os
import shutil
import tempfile
import unittest

from hed import schema
from hed.errors import HedExceptions, HedFileError
from hed.errors.error_types import SchemaErrors
from hed.schema import HedKey, from_string, hed_cache, load_schema, load_schema_version
from hed.schema.hed_schema_io import _load_schema_version
from hed.schema.schema_io import df_constants
from hed.schema.schema_io.schema_merge import resolve_group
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

    def test_rows_that_repeat_a_partner_row_are_not_compared(self):
        # Only rows a library contributes are compared; lang 1.1.0 and score 2.1.0 repeat rows of their partner
        # (a compliance error, SCHEMA_LIBRARY_INVALID h) and still load together.
        bundled = os.path.dirname(bundled_standard_path("8.3.0"))
        merged = load_schema_version(["lang_1.1.0", "score_2.1.0"], xml_folder=bundled)
        self.assertTrue(merged.extras[df_constants.SOURCES_KEY] is not None)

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

    def test_library_rows_with_a_partner_key_keep_the_partner_row(self):
        # Libraries that repeat the key of a partner row with other contents still load together, in both file
        # forms; the partner's row is kept and the repeat is a compliance error (spec 3.1.1.2, Appendix B
        # SCHEMA_LIBRARY_INVALID h).
        def unmerged_text(library):
            return (
                f'<?xml version="1.0" ?>\n<HED version="1.0.0" library="{library}" withStandard="8.5.0" '
                f'unmerged="True"><prologue>Probe.</prologue><schema><node><name>Probe-{library}</name>'
                "<description>Probe.</description></node></schema><unitClassDefinitions/><unitModifierDefinitions/>"
                "<valueClassDefinitions/><schemaAttributeDefinitions/><propertyDefinitions/><epilogue>Probe.</epilogue>"
                f"<schemaSources><schemaSource><name>Original</name><link>https://{library}.example</link>"
                "<description>Probe source.</description></schemaSource></schemaSources></HED>\n"
            )

        def merged_text(library):
            # The merged form of the library without the repeated row, with a marked repeat added after the
            # partner's rows; a merged save would not write it, since the loader drops it.
            plain = unmerged_text(library).replace("<schemaSources>", "<!--").replace("</schemaSources>", "-->")
            path = os.path.join(folder, f"plain_{library}.xml")
            with open(path, "w", encoding="utf-8") as f:
                f.write(plain)
            text = load_schema(path, xml_folder=folder).get_as_xml_string(save_merged=True)
            repeat = (
                f"<schemaSource><name>Original</name><link>https://{library}.example</link>"
                "<description>Probe source.</description><attribute><name>inLibrary</name>"
                f"<value>{library}</value></attribute></schemaSource></schemaSources>"
            )
            self.assertEqual(text.count("</schemaSources>"), 1)
            return text.replace("</schemaSources>", repeat)

        folder = make_xml_folder(["8.5.0"])
        partner = load_schema(bundled_standard_path("8.5.0")).extras[df_constants.SOURCES_KEY]
        partner_link = list(partner[partner[df_constants.source] == "Original"][df_constants.link])
        try:
            for forms in (
                ("unmerged", "unmerged"),
                ("merged", "merged"),
                ("unmerged", "merged"),
                ("merged", "unmerged"),
            ):
                for library, form in zip(("probea", "probeb"), forms, strict=True):
                    text = unmerged_text(library) if form == "unmerged" else merged_text(library)
                    with open(os.path.join(folder, f"HED_{library}_1.0.0.xml"), "w", encoding="utf-8") as f:
                        f.write(text)
                _load_schema_version.cache_clear()
                loaded = load_schema_version(["probea_1.0.0", "probeb_1.0.0"], xml_folder=folder)
                sources = loaded.extras[df_constants.SOURCES_KEY]
                original = sources[sources[df_constants.source] == "Original"]
                self.assertEqual(list(original[df_constants.link]), partner_link, forms)
                self.assertEqual(list(original[df_constants.in_library]), [""], forms)
                if "unmerged" in forms:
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
