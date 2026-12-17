import copy
import os
import unittest

import pandas as pd

from hed import load_schema, load_schema_version
from hed.schema import HedKey, HedSectionKey, from_string
from hed.schema.schema_comparer import SchemaComparer
from hed.schema.schema_io.df_constants import EXTERNAL_ANNOTATION_KEY, PREFIXES_KEY, SOURCES_KEY
from tests.schema import util_create_schemas


class TestSchemaComparerConstants(unittest.TestCase):
    """Verify class-level constant dictionaries are complete."""

    def test_section_entry_names_includes_all_extras(self):
        """SECTION_ENTRY_NAMES must contain all three extras string keys."""
        for key in (SchemaComparer.SOURCES, SchemaComparer.PREFIXES, SchemaComparer.ANNOTATION_PROPERTY_EXTERNAL):
            self.assertIn(key, SchemaComparer.SECTION_ENTRY_NAMES, f"Missing key: {key}")

    def test_section_entry_names_plural_includes_all_extras(self):
        """SECTION_ENTRY_NAMES_PLURAL must contain all three extras string keys."""
        for key in (SchemaComparer.SOURCES, SchemaComparer.PREFIXES, SchemaComparer.ANNOTATION_PROPERTY_EXTERNAL):
            self.assertIn(key, SchemaComparer.SECTION_ENTRY_NAMES_PLURAL, f"Missing key: {key}")

    def test_section_entry_names_plural_includes_misc_and_hed_id(self):
        """SECTION_ENTRY_NAMES_PLURAL must contain MISC_SECTION and HED_ID_SECTION."""
        self.assertIn(SchemaComparer.MISC_SECTION, SchemaComparer.SECTION_ENTRY_NAMES_PLURAL)
        self.assertIn(SchemaComparer.HED_ID_SECTION, SchemaComparer.SECTION_ENTRY_NAMES_PLURAL)

    def test_section_entry_names_plural_includes_all_hed_section_keys(self):
        """SECTION_ENTRY_NAMES_PLURAL must cover every HedSectionKey member."""
        for key in HedSectionKey:
            self.assertIn(key, SchemaComparer.SECTION_ENTRY_NAMES_PLURAL, f"Missing HedSectionKey: {key}")


class TestFindMatchingTags(unittest.TestCase):
    """Tests for find_matching_tags."""

    @classmethod
    def setUpClass(cls):
        cls.schema1 = util_create_schemas.load_schema1()
        cls.schema2 = util_create_schemas.load_schema2()
        cls.comp = SchemaComparer(cls.schema1, cls.schema2)

    def test_returns_dict_with_correct_tags(self):
        result = self.comp.find_matching_tags(return_string=False)
        self.assertEqual(len(result[HedSectionKey.Tags]), 3)
        self.assertIn("TestNode", result[HedSectionKey.Tags])
        self.assertIn("TestNode2", result[HedSectionKey.Tags])
        self.assertIn("TestNode3", result[HedSectionKey.Tags])
        self.assertNotIn("TestNode4", result[HedSectionKey.Tags])
        self.assertNotIn("TestNode5", result[HedSectionKey.Tags])

    def test_returns_string_with_section_label(self):
        result = self.comp.find_matching_tags(return_string=True)
        self.assertIsInstance(result, str)
        self.assertIn("Tags:", result)


class TestCompareSchemas(unittest.TestCase):
    """Tests for compare_schemas."""

    @classmethod
    def setUpClass(cls):
        cls.schema1 = util_create_schemas.load_schema1()
        cls.schema2 = util_create_schemas.load_schema2()

    def test_basic_tag_categorisation(self):
        """Tags are correctly sorted into matches, missing-schema1, missing-schema2, unequal."""
        comp = SchemaComparer(self.schema1, self.schema2)
        matches, not_in_1, not_in_2, unequal = comp.compare_schemas()

        self.assertEqual(len(matches[HedSectionKey.Tags]), 2)
        self.assertIn("TestNode", matches[HedSectionKey.Tags])
        self.assertIn("TestNode2", matches[HedSectionKey.Tags])

        self.assertEqual(len(not_in_2[HedSectionKey.Tags]), 1)
        self.assertIn("TestNode4", not_in_2[HedSectionKey.Tags])

        self.assertEqual(len(not_in_1[HedSectionKey.Tags]), 1)
        self.assertIn("TestNode5", not_in_1[HedSectionKey.Tags])

        self.assertEqual(len(unequal[HedSectionKey.Tags]), 1)
        self.assertIn("TestNode3", unequal[HedSectionKey.Tags])

    def test_sections_none_includes_misc_key(self):
        """sections=None causes the MISC_SECTION key to appear in unequal_entries."""
        schema1 = copy.deepcopy(self.schema1)
        schema2 = copy.deepcopy(self.schema1)
        schema2.prologue = "Changed"
        comp = SchemaComparer(schema1, schema2)
        _, _, _, unequal = comp.compare_schemas(attribute_filter=None, sections=None)
        self.assertIn(SchemaComparer.MISC_SECTION, unequal)

    def test_prologue_difference_detected(self):
        """A prologue change produces an entry in MISC_SECTION."""
        schema1 = copy.deepcopy(self.schema1)
        schema2 = copy.deepcopy(self.schema1)
        schema2.prologue = "New prologue"
        comp = SchemaComparer(schema1, schema2)
        _, _, _, unequal = comp.compare_schemas(attribute_filter=None, sections=None)
        self.assertIn("prologue", unequal[SchemaComparer.MISC_SECTION])

    def test_epilogue_difference_detected(self):
        """An epilogue change produces an entry in MISC_SECTION."""
        schema1 = copy.deepcopy(self.schema1)
        schema2 = copy.deepcopy(self.schema1)
        schema2.epilogue = "New epilogue"
        comp = SchemaComparer(schema1, schema2)
        _, _, _, unequal = comp.compare_schemas(attribute_filter=None, sections=None)
        self.assertIn("epilogue", unequal[SchemaComparer.MISC_SECTION])

    def test_header_attributes_difference_detected(self):
        """A header attribute change produces an entry in MISC_SECTION."""
        schema1 = copy.deepcopy(self.schema1)
        schema2 = copy.deepcopy(self.schema1)
        schema2.header_attributes["version"] = "9.9.9"
        comp = SchemaComparer(schema1, schema2)
        _, _, _, unequal = comp.compare_schemas(attribute_filter=None, sections=None)
        self.assertIn("header_attributes", unequal[SchemaComparer.MISC_SECTION])

    def test_attribute_filter_none_includes_all_entries(self):
        """attribute_filter=None compares all entries, not only InLibrary-tagged ones."""
        comp = SchemaComparer(self.schema1, self.schema2)
        matches_filtered, _, _, _ = comp.compare_schemas(attribute_filter=HedKey.InLibrary)
        matches_all, _, _, _ = comp.compare_schemas(attribute_filter=None)
        # Without filter we get at least as many tags (base + library entries visible)
        self.assertGreaterEqual(len(matches_all[HedSectionKey.Tags]), len(matches_filtered[HedSectionKey.Tags]))

    def test_identical_schemas_no_differences(self):
        """Identical schemas produce an empty compare_differences string."""
        schema = load_schema_version("score_1.0.0")
        comp = SchemaComparer(schema, copy.deepcopy(schema))
        self.assertFalse(comp.compare_differences(attribute_filter=HedKey.InLibrary))

    def test_score_lib_version_counts(self):
        """Real-world SCORE 1.0 vs 1.1 produces expected tag-level counts."""
        schema1 = load_schema_version("score_1.0.0")
        schema2 = load_schema_version("score_1.1.0")
        comp = SchemaComparer(schema1, schema2)
        _, not_in_1, not_in_2, unequal = comp.compare_schemas(attribute_filter=HedKey.InLibrary)
        self.assertEqual(len(not_in_1[HedSectionKey.Tags]), 21)
        self.assertEqual(len(not_in_2[HedSectionKey.Tags]), 10)
        # 173, not 80: a tag with a # child inherits suggestedTag from its ancestors like any other tag, so the
        # tags under an ancestor whose suggestedTag changed between the versions differ too.
        self.assertEqual(len(unequal[HedSectionKey.Tags]), 173)


class TestSameEntryIgnoresInLibrary(unittest.TestCase):
    """_same_entry: the inLibrary stamp is not a difference, on an entry or on the units of a unit class."""

    W = "'''"

    @classmethod
    def _library(cls, header):
        from hed.schema import from_string  # noqa: PLC0415

        w = cls.W
        lines = [
            header,
            f"{w}Prologue{w}",
            "!# start schema",
            f"{w}Cmp-tag{w}",
            "!# end schema",
            f"{w}Unit classes{w}",
            "* cmpUnits",
            "** cmpu",
            f"{w}Unit modifiers{w}",
            f"{w}Value classes{w}",
            f"{w}Schema attributes{w}",
            f"{w}Properties{w}",
            f"{w}Epilogue{w}",
            "!# end hed",
        ]
        return from_string("\n".join(lines), schema_format=".mediawiki")

    def test_unit_class_with_stamped_units_is_the_same_entry(self):
        unpartnered = self._library('HED library="testcmp" version="1.0.0"')
        partnered = self._library('HED library="testcmp" version="1.0.0" withStandard="8.3.0" unmerged="true"')
        class1, class2 = unpartnered.unit_classes["cmpUnits"], partnered.unit_classes["cmpUnits"]
        self.assertFalse(class2.units["cmpu"].attributes.get("inLibrary") is None, "the partnered unit is stamped")
        self.assertNotEqual(class1, class2, "plain equality sees the stamp")
        self.assertTrue(SchemaComparer._same_entry(class1, class2))
        self.assertTrue(SchemaComparer._same_entry(unpartnered.tags["Cmp-tag"], partnered.tags["Cmp-tag"]))


class TestGatherSchemaChanges(unittest.TestCase):
    """Tests for gather_schema_changes — verifying change_type values and section routing."""

    @classmethod
    def setUpClass(cls):
        cls.base_data = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../data/schema_tests/")
        cls.base = util_create_schemas.load_schema1()

    @staticmethod
    def _flat_changes(schema1, schema2, **kwargs):
        """Return all change dicts as a flat list."""
        comp = SchemaComparer(schema1, schema2)
        result = comp.gather_schema_changes(**kwargs)
        return [item for items in result.values() for item in items]

    def test_removed_tag_is_major(self):
        """A tag only in schema1 is classified as Major."""
        changes = self._flat_changes(self.base, util_create_schemas.load_schema2())
        removed = [c for c in changes if "TestNode4" in c["tag"]]
        self.assertTrue(removed)
        self.assertTrue(all(c["change_type"] == "Major" for c in removed))

    def test_added_tag_is_minor(self):
        """A tag only in schema2 is classified as Minor."""
        changes = self._flat_changes(self.base, util_create_schemas.load_schema2())
        added = [c for c in changes if "TestNode5" in c["tag"]]
        self.assertTrue(added)
        self.assertTrue(all(c["change_type"] == "Minor" for c in added))

    def test_description_change_is_patch(self):
        """A description change on an existing entry is classified as Patch."""
        schema2 = copy.deepcopy(self.base)
        schema2[HedSectionKey.Tags]["testnode"].description = "Completely different description"
        changes = self._flat_changes(self.base, schema2)
        desc = [c for c in changes if "Description" in c["change"] and "TestNode" in c["tag"]]
        self.assertTrue(desc)
        self.assertTrue(all(c["change_type"] == "Patch" for c in desc))

    def test_prologue_change_appears_in_misc(self):
        """A prologue change appears under MISC_SECTION."""
        schema2 = copy.deepcopy(self.base)
        schema2.prologue = "Changed prologue"
        comp = SchemaComparer(self.base, schema2)
        result = comp.gather_schema_changes()
        self.assertIn(SchemaComparer.MISC_SECTION, result)
        misc = {c["tag"]: c["change"] for c in result[SchemaComparer.MISC_SECTION]}
        self.assertIn("prologue", misc)
        # The message says what changed, line by line, not just that it changed.
        self.assertTrue(misc["prologue"].startswith("prologue changed: "))
        self.assertIn("+ Changed prologue", misc["prologue"])
        for old_line in self.base.prologue.splitlines():
            self.assertIn(f"- {old_line}"[:40], misc["prologue"])
        # A change of indentation alone is shown as it is, not stripped away.
        summary = SchemaComparer._text_change_summary("  indented line", "indented line")
        self.assertIn("-   indented line | + indented line", summary)

    def test_epilogue_change_appears_in_misc(self):
        """An epilogue change appears under MISC_SECTION."""
        schema2 = copy.deepcopy(self.base)
        schema2.epilogue = "Changed epilogue"
        comp = SchemaComparer(self.base, schema2)
        result = comp.gather_schema_changes()
        self.assertIn(SchemaComparer.MISC_SECTION, result)
        misc = {c["tag"]: c["change"] for c in result[SchemaComparer.MISC_SECTION]}
        self.assertIn("epilogue", misc)
        self.assertIn("+ Changed epilogue", misc["epilogue"])

    def test_text_change_summary_limits_its_length(self):
        old = "\n".join(f"line {i}" for i in range(10))
        new = "\n".join(f"line {i}" for i in range(10, 20)) + "\n" + "x" * 300
        summary = SchemaComparer._text_change_summary(old, new)
        self.assertTrue(summary.startswith("10 removed, 11 added; "))
        self.assertIn("- ... 4 more", summary)
        self.assertIn("+ ... 5 more", summary)
        self.assertNotIn("x" * 130, summary)
        self.assertEqual(SchemaComparer._text_change_summary("a\n", "a"), "whitespace only")

    def test_header_attributes_change_appears_in_misc(self):
        """A version change appears under MISC_SECTION."""
        schema2 = copy.deepcopy(self.base)
        schema2.header_attributes["version"] = "9.9.9"
        comp = SchemaComparer(self.base, schema2)
        result = comp.gather_schema_changes()
        self.assertIn(SchemaComparer.MISC_SECTION, result)
        self.assertIn("header_attributes", [c["tag"] for c in result[SchemaComparer.MISC_SECTION]])

    def test_mediawiki_comparison_total_count(self):
        """Known mediawiki schemas produce exactly 30 changes."""
        schema1 = load_schema(os.path.join(self.base_data, "schema_compare.mediawiki"), name="Schema1")
        schema2 = load_schema(os.path.join(self.base_data, "schema_compare2.mediawiki"), name="Schema2")
        result = SchemaComparer(schema1, schema2).gather_schema_changes()
        self.assertEqual(sum(len(v) for v in result.values()), 30)

    def test_changes_sorted_by_severity(self):
        """Each section's change list is ordered Major → Minor → Patch → Unknown."""
        schema1 = load_schema_version("score_1.0.0")
        schema2 = load_schema_version("score_1.1.0")
        result = SchemaComparer(schema1, schema2).gather_schema_changes()
        order = {"Major": 1, "Minor": 2, "Patch": 3, "Unknown": 4}
        for section_changes in result.values():
            positions = [order.get(c["change_type"], 4) for c in section_changes]
            self.assertEqual(positions, sorted(positions), "Section not ordered by severity")

    def test_result_keys_subset_of_section_entry_names(self):
        """All keys returned by gather_schema_changes are in SECTION_ENTRY_NAMES."""
        schema1 = load_schema_version("score_1.0.0")
        schema2 = load_schema_version("score_1.1.0")
        result = SchemaComparer(schema1, schema2).gather_schema_changes()
        for key in result:
            self.assertIn(key, SchemaComparer.SECTION_ENTRY_NAMES)


class TestExtrasChanges(unittest.TestCase):
    """Tests for _add_extras_changes — all diff message types and the in_library guard."""

    @staticmethod
    def _make_schema(extras_dict):
        schema = copy.deepcopy(util_create_schemas.load_schema1())
        schema.extras = extras_dict
        return schema

    @staticmethod
    def _extras_result(schema1, schema2):
        comp = SchemaComparer(schema1, schema2)
        result = comp.gather_schema_changes()
        extras_keys = {SOURCES_KEY, PREFIXES_KEY, EXTERNAL_ANNOTATION_KEY}
        return {k: v for k, v in result.items() if k in extras_keys}

    def test_identical_extras_no_changes(self):
        """Identical extras DataFrames produce zero changes."""
        df = pd.DataFrame({"source": ["src1"], "link": ["http://a.org"], "description": ["d"]})
        schema1 = self._make_schema({SOURCES_KEY: df.copy()})
        schema2 = self._make_schema({SOURCES_KEY: df.copy()})
        changes = self._extras_result(schema1, schema2)
        self.assertEqual(sum(len(v) for v in changes.values()), 0)

    def test_empty_extras_no_changes(self):
        """Both schemas with empty extras dicts produce no extras changes."""
        schema1 = self._make_schema({})
        schema2 = self._make_schema({})
        changes = self._extras_result(schema1, schema2)
        self.assertEqual(sum(len(v) for v in changes.values()), 0)

    def test_section_missing_in_schema1_is_minor(self):
        """An extras section present only in schema2 is Minor."""
        df = pd.DataFrame({"source": ["src1"], "link": ["http://a.org"], "description": ["d"]})
        schema1 = self._make_schema({})
        schema2 = self._make_schema({SOURCES_KEY: df})
        comp = SchemaComparer(schema1, schema2)
        result = comp.gather_schema_changes()
        self.assertIn(SOURCES_KEY, result)
        self.assertEqual(result[SOURCES_KEY][0]["change_type"], "Minor")
        self.assertIn("missing in first schema", result[SOURCES_KEY][0]["change"])

    def test_section_missing_in_schema2_is_minor(self):
        """An extras section present only in schema1 is Minor."""
        df = pd.DataFrame({"source": ["src1"], "link": ["http://a.org"], "description": ["d"]})
        schema1 = self._make_schema({SOURCES_KEY: df})
        schema2 = self._make_schema({})
        comp = SchemaComparer(schema1, schema2)
        result = comp.gather_schema_changes()
        self.assertIn(SOURCES_KEY, result)
        self.assertEqual(result[SOURCES_KEY][0]["change_type"], "Minor")
        self.assertIn("missing in second schema", result[SOURCES_KEY][0]["change"])

    def test_row_added_to_schema2_is_minor(self):
        """A row present in schema2 but not schema1 is Minor."""
        df1 = pd.DataFrame({"source": ["s1"], "link": ["http://a.org"], "description": ["d"]})
        df2 = pd.DataFrame(
            {"source": ["s1", "s2"], "link": ["http://a.org", "http://b.org"], "description": ["d", "e"]}
        )
        schema1 = self._make_schema({SOURCES_KEY: df1})
        schema2 = self._make_schema({SOURCES_KEY: df2})
        comp = SchemaComparer(schema1, schema2)
        result = comp.gather_schema_changes()
        self.assertIn(SOURCES_KEY, result)
        added = [c for c in result[SOURCES_KEY] if "missing in first schema" in c["change"]]
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0]["change_type"], "Minor")

    def test_one_sided_rows_listed_in_key_order(self):
        """Rows present in one schema only are recorded in key order, in either direction."""
        base = pd.DataFrame({"source": ["src1"], "link": ["http://a.org"], "description": ["d"]})
        more = pd.DataFrame(
            {
                "source": ["src1", "src9", "src3", "src5"],
                "link": ["http://a.org", "http://i.org", "http://c.org", "http://e.org"],
                "description": ["d", "i", "c", "e"],
            }
        )
        schema1 = self._make_schema({SOURCES_KEY: base.copy()})
        schema2 = self._make_schema({SOURCES_KEY: more.copy()})
        changes = self._extras_result(schema1, schema2)[SOURCES_KEY]
        self.assertEqual(
            [c["change"] for c in changes],
            [f"Row {key} missing in first schema" for key in ["src3", "src5", "src9"]],
        )

        schema1 = self._make_schema({SOURCES_KEY: more.copy()})
        schema2 = self._make_schema({SOURCES_KEY: base.copy()})
        changes = self._extras_result(schema1, schema2)[SOURCES_KEY]
        self.assertEqual(
            [c["change"] for c in changes],
            [f"Row {key} missing in second schema" for key in ["src3", "src5", "src9"]],
        )

    def test_row_removed_from_schema2_is_minor(self):
        """A row present in schema1 but not schema2 is Minor."""
        df1 = pd.DataFrame(
            {"source": ["s1", "s2"], "link": ["http://a.org", "http://b.org"], "description": ["d", "e"]}
        )
        df2 = pd.DataFrame({"source": ["s1"], "link": ["http://a.org"], "description": ["d"]})
        schema1 = self._make_schema({SOURCES_KEY: df1})
        schema2 = self._make_schema({SOURCES_KEY: df2})
        comp = SchemaComparer(schema1, schema2)
        result = comp.gather_schema_changes()
        self.assertIn(SOURCES_KEY, result)
        removed = [c for c in result[SOURCES_KEY] if "missing in second schema" in c["change"]]
        self.assertEqual(len(removed), 1)
        self.assertEqual(removed[0]["change_type"], "Minor")

    def test_column_value_differs_is_patch(self):
        """Same key row but different non-key column value is Patch."""
        df1 = pd.DataFrame({"source": ["s1"], "link": ["http://a.org"], "description": ["old"]})
        df2 = pd.DataFrame({"source": ["s1"], "link": ["http://a.org"], "description": ["new"]})
        schema1 = self._make_schema({SOURCES_KEY: df1})
        schema2 = self._make_schema({SOURCES_KEY: df2})
        comp = SchemaComparer(schema1, schema2)
        result = comp.gather_schema_changes()
        self.assertIn(SOURCES_KEY, result)
        diffs = [c for c in result[SOURCES_KEY] if "columns differ" in c["change"]]
        self.assertEqual(len(diffs), 1)
        self.assertEqual(diffs[0]["change_type"], "Patch")

    def test_in_library_column_difference_ignored(self):
        """Differing in_library values do not produce any change entries."""
        df1 = pd.DataFrame({"source": ["s1"], "link": ["http://a.org"], "description": ["d"], "in_library": ["lib"]})
        df2 = pd.DataFrame({"source": ["s1"], "link": ["http://a.org"], "description": ["d"], "in_library": [None]})
        schema1 = self._make_schema({SOURCES_KEY: df1})
        schema2 = self._make_schema({SOURCES_KEY: df2})
        changes = self._extras_result(schema1, schema2)
        self.assertEqual(sum(len(v) for v in changes.values()), 0)

    def test_duplicate_keys_is_unknown(self):
        """Duplicate key rows in an extras DataFrame are reported as Unknown."""
        df1 = pd.DataFrame(
            {"source": ["s1", "s1"], "link": ["http://a.org", "http://b.org"], "description": ["d1", "d2"]}
        )
        df2 = pd.DataFrame({"source": ["s1"], "link": ["http://a.org"], "description": ["d1"]})
        schema1 = self._make_schema({SOURCES_KEY: df1})
        schema2 = self._make_schema({SOURCES_KEY: df2})
        comp = SchemaComparer(schema1, schema2)
        result = comp.gather_schema_changes()
        all_changes = [c for v in result.values() for c in v]
        dup = [c for c in all_changes if c["change_type"] == "Unknown" and "Duplicate" in c["change"]]
        self.assertTrue(dup)

    def test_prefixes_extras_compared(self):
        """Prefixes extras section is diffed like Sources."""
        df1 = pd.DataFrame({"prefix": ["hed"], "namespace": ["http://hed.org/"], "description": ["HED"]})
        df2 = pd.DataFrame(
            {
                "prefix": ["hed", "score"],
                "namespace": ["http://hed.org/", "http://score.org/"],
                "description": ["HED", "SCORE"],
            }
        )
        schema1 = self._make_schema({PREFIXES_KEY: df1})
        schema2 = self._make_schema({PREFIXES_KEY: df2})
        comp = SchemaComparer(schema1, schema2)
        result = comp.gather_schema_changes()
        self.assertIn(PREFIXES_KEY, result)
        added = [c for c in result[PREFIXES_KEY] if "missing in first schema" in c["change"]]
        self.assertEqual(len(added), 1)


class TestCompareDataFrames(unittest.TestCase):
    """Unit tests for the static _compare_dataframes helper."""

    def test_identical_produces_no_diffs(self):
        df = pd.DataFrame({"key": ["a", "b"], "val": ["x", "y"]})
        self.assertEqual(SchemaComparer._compare_dataframes(df, df.copy(), ["key"]), [])

    def test_row_missing_in_first(self):
        df1 = pd.DataFrame({"key": ["a"], "val": ["x"]})
        df2 = pd.DataFrame({"key": ["a", "b"], "val": ["x", "y"]})
        results = SchemaComparer._compare_dataframes(df1, df2, ["key"])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["message"], "Row missing in first schema")

    def test_row_missing_in_second(self):
        df1 = pd.DataFrame({"key": ["a", "b"], "val": ["x", "y"]})
        df2 = pd.DataFrame({"key": ["a"], "val": ["x"]})
        results = SchemaComparer._compare_dataframes(df1, df2, ["key"])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["message"], "Row missing in second schema")

    def test_column_value_differs(self):
        df1 = pd.DataFrame({"key": ["a"], "val": ["x"]})
        df2 = pd.DataFrame({"key": ["a"], "val": ["z"]})
        results = SchemaComparer._compare_dataframes(df1, df2, ["key"])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["message"], "Column values differ")
        self.assertIn("val", results[0]["cols"])

    def test_duplicate_keys(self):
        df1 = pd.DataFrame({"key": ["a", "a"], "val": ["x", "y"]})
        df2 = pd.DataFrame({"key": ["a"], "val": ["x"]})
        results = SchemaComparer._compare_dataframes(df1, df2, ["key"])
        dup = [r for r in results if r["message"] == "Duplicate keys found"]
        self.assertTrue(dup)

    def test_multiple_key_columns(self):
        """Multi-column composite keys work correctly."""
        df1 = pd.DataFrame({"k1": ["a", "a"], "k2": ["1", "2"], "val": ["x", "y"]})
        df2 = pd.DataFrame({"k1": ["a", "a", "b"], "k2": ["1", "2", "3"], "val": ["x", "changed", "z"]})
        results = SchemaComparer._compare_dataframes(df1, df2, ["k1", "k2"])
        messages = [r["message"] for r in results]
        self.assertIn("Row missing in first schema", messages)
        self.assertIn("Column values differ", messages)

    def test_a_respelled_key_is_one_changed_row(self):
        """Keys are compared without regard to case: a key written in other case is the same row, changed."""
        df1 = pd.DataFrame({"key": ["Original"], "val": ["x"]})
        df2 = pd.DataFrame({"key": ["ORIGINAL"], "val": ["x"]})
        results = SchemaComparer._compare_dataframes(df1, df2, ["key"])
        self.assertEqual(results, [{"row": "ORIGINAL", "cols": ["key"], "message": "Column values differ"}])
        df1 = pd.DataFrame({"k1": ["dc:"], "k2": ["creator"], "val": ["x"]})
        df2 = pd.DataFrame({"k1": ["DC:"], "k2": ["creator"], "val": ["y"]})
        results = SchemaComparer._compare_dataframes(df1, df2, ["k1", "k2"])
        self.assertEqual(
            results, [{"row": ("DC:", "creator"), "cols": ["k1", "val"], "message": "Column values differ"}]
        )

    def test_only_a_repeated_key_is_a_duplicate(self):
        """One key repeated in a frame with composite keys does not make the other rows duplicates."""
        df1 = pd.DataFrame({"k1": ["a", "a", "a", "b"], "k2": ["1", "1", "2", "3"], "val": ["x", "y", "z", "w"]})
        df2 = pd.DataFrame({"k1": ["a", "a", "b"], "k2": ["1", "2", "3"], "val": ["x", "z", "w"]})
        results = SchemaComparer._compare_dataframes(df1, df2, ["k1", "k2"])
        self.assertEqual(results, [{"row": ("a", "1"), "cols": None, "message": "Duplicate keys found"}])
        # A key repeated in other case is a repeated key too.
        df1 = pd.DataFrame({"key": ["a", "A"], "val": ["x", "x"]})
        df2 = pd.DataFrame({"key": ["a"], "val": ["x"]})
        results = SchemaComparer._compare_dataframes(df1, df2, ["key"])
        self.assertEqual([r["message"] for r in results], ["Duplicate keys found"])

    def test_differences_listed_in_key_order(self):
        """The list is in key order whatever order the frames or the hash seed would give, so a generated
        changelog does not reorder between runs."""
        df1 = pd.DataFrame({"key": ["m", "z"], "val": ["x", "old"]})
        df2 = pd.DataFrame({"key": ["z", "c", "a", "b"], "val": ["new", "x", "x", "x"]})
        results = SchemaComparer._compare_dataframes(df1, df2, ["key"])
        self.assertEqual([r["row"] for r in results], ["a", "b", "c", "m", "z"])
        self.assertEqual(
            [r["message"] for r in results],
            ["Row missing in first schema"] * 3 + ["Row missing in second schema", "Column values differ"],
        )

        df1 = pd.DataFrame({"k1": ["b"], "k2": ["1"], "val": ["x"]})
        df2 = pd.DataFrame({"k1": ["b", "a", "b"], "k2": ["1", "2", "0"], "val": ["x", "y", "z"]})
        results = SchemaComparer._compare_dataframes(df1, df2, ["k1", "k2"])
        self.assertEqual([r["row"] for r in results], [("a", "2"), ("b", "0")])


class TestDerivableUnitRemoval(unittest.TestCase):
    """HED 8.5.0 drops listed SI variants (uV) that stay valid through modifiers: Patch, not Major."""

    @classmethod
    def setUpClass(cls):
        # Remove uV (still derivable as u + V) and mph (not derivable) from 8.4.0 by editing the mediawiki
        # text and reloading, so the derived-unit maps are rebuilt for the smaller unit classes.
        cls.schema1 = load_schema_version("8.4.0")
        lines = cls.schema1.get_as_mediawiki_string().split("\n")
        kept = [line for line in lines if not line.startswith("** uV ") and not line.startswith("** mph ")]
        if len(kept) != len(lines) - 2:
            raise AssertionError(f"expected to drop exactly the uV and mph lines, dropped {len(lines) - len(kept)}")
        cls.schema2 = from_string("\n".join(kept), schema_format=".mediawiki")
        cls.changes = SchemaComparer(cls.schema1, cls.schema2).gather_schema_changes()

    def _changes_for(self, section_key, tag):
        return [item for item in self.changes[section_key] if item["tag"] == tag]

    def test_derivable_unit_removal_is_patch_in_unit_class(self):
        items = [
            item
            for item in self._changes_for(HedSectionKey.UnitClasses, "electricPotentialUnits")
            if "uV" in item["change"]
        ]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["change_type"], "Patch")
        self.assertEqual(items[0]["change"], "Unit uV removed from electricPotentialUnits; still derivable as u + V")

    def test_derivable_unit_removal_is_patch_in_units_section(self):
        items = self._changes_for(HedSectionKey.Units, "uV")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["change_type"], "Patch")
        self.assertEqual(items[0]["change"], "Unit uV deleted from Units; still derivable as u + V")

    def test_non_derivable_unit_removal_unchanged(self):
        class_items = [
            item for item in self._changes_for(HedSectionKey.UnitClasses, "speedUnits") if "mph" in item["change"]
        ]
        self.assertEqual(len(class_items), 1)
        self.assertEqual(class_items[0]["change_type"], "Major")
        self.assertEqual(class_items[0]["change"], "Unit mph removed from speedUnits")
        unit_items = self._changes_for(HedSectionKey.Units, "mph")
        self.assertEqual(len(unit_items), 1)
        self.assertEqual(unit_items[0]["change_type"], "Unknown")
        self.assertEqual(unit_items[0]["change"], "Tag mph deleted from Units")

    def test_still_derivable_wording(self):
        electric = self.schema2.unit_classes["electricPotentialUnits"]
        self.assertEqual(SchemaComparer._still_derivable("uV", electric), "still derivable as u + V")
        self.assertEqual(SchemaComparer._still_derivable("volts", electric), "still a form of volt")
        self.assertIsNone(SchemaComparer._still_derivable("UV", electric))
        self.assertIsNone(SchemaComparer._still_derivable("uV", None))


class TestPrettyPrintChangeDict(unittest.TestCase):
    """Tests for pretty_print_change_dict and compare_differences formatting."""

    @classmethod
    def setUpClass(cls):
        cls.schema1 = util_create_schemas.load_schema1()
        cls.schema2 = util_create_schemas.load_schema2()
        cls.comp = SchemaComparer(cls.schema1, cls.schema2)
        cls.changes = cls.comp.gather_schema_changes()

    def test_empty_dict_returns_empty_string(self):
        self.assertEqual(self.comp.pretty_print_change_dict({}), "")

    def test_markdown_uses_bold_headers_and_bullets(self):
        result = self.comp.pretty_print_change_dict(self.changes, use_markdown=True)
        self.assertIn("**", result)
        self.assertIn("\n- ", result)
        self.assertNotIn("\t", result)

    def test_markdown_layout_matches_prerelease_changes(self):
        # hed-schemas prerelease/PRERELEASE_CHANGES.md: "## title", blank line, "**Section:**", blank line,
        # "- " bullets, blank line before the next section, single trailing newline.
        two_sections = {
            HedSectionKey.Tags: [
                {"change_type": "Minor", "change": "Item Consume added", "tag": "Consume"},
                {"change_type": "Patch", "change": "Description of Event modified", "tag": "Event"},
            ],
            HedSectionKey.Units: [{"change_type": "Minor", "change": "Item ampere added", "tag": "ampere"}],
        }
        result = self.comp.pretty_print_change_dict(two_sections, title="Differences between A and B")
        self.assertEqual(
            result,
            "## Differences between A and B\n\n**Tags:**\n\n- Consume (Minor): Item Consume added\n"
            "- Event (Patch): Description of Event modified\n\n**Units:**\n\n- ampere (Minor): Item ampere added\n",
        )
        lines = result.split("\n")
        self.assertEqual(lines[0], "## Differences between A and B")
        self.assertEqual(lines[1], "")
        self.assertTrue(result.endswith("\n"))
        self.assertFalse(result.endswith("\n\n"))
        headers = [index for index, line in enumerate(lines) if line.startswith("**") and line.endswith(":**")]
        self.assertGreater(len(headers), 1)
        for index in headers:
            self.assertEqual(lines[index + 1], "", "blank line after section header")
            self.assertTrue(lines[index + 2].startswith("- "), "bullets start right after the blank line")
            if index > 0:
                self.assertEqual(lines[index - 1], "", "blank line before section header")
        for line in lines:
            self.assertFalse(line.startswith(" - "), "no leading space before bullets")

    def test_sections_follow_section_entry_names_order(self):
        # A dict built elsewhere may list sections in any order; output follows SECTION_ENTRY_NAMES, then extras.
        reversed_dict = {
            "SomethingElse": [{"change_type": "Unknown", "change": "x", "tag": "x"}],
            HedSectionKey.Units: [{"change_type": "Minor", "change": "Item A added", "tag": "A"}],
            HedSectionKey.Tags: [{"change_type": "Minor", "change": "Item B added", "tag": "B"}],
        }
        result = self.comp.pretty_print_change_dict(reversed_dict, title="")
        self.assertLess(result.index("**Tags:**"), result.index("**Units:**"))
        self.assertLess(result.index("**Units:**"), result.index("**SomethingElse:**"))

    def test_markdown_without_title_has_no_heading(self):
        result = self.comp.pretty_print_change_dict(self.changes, title="")
        self.assertTrue(result.startswith("**"))
        self.assertNotIn("## ", result)

    def test_plain_text_title_is_bare(self):
        result = self.comp.pretty_print_change_dict(self.changes, title="Plain title", use_markdown=False)
        self.assertTrue(result.startswith("Plain title\n\n"))
        self.assertNotIn("## ", result)
        self.assertNotIn("**", result)

    def test_plain_text_uses_tabs_no_bold(self):
        result = self.comp.pretty_print_change_dict(self.changes, use_markdown=False)
        self.assertNotIn("**", result)
        self.assertIn("\t", result)

    def test_change_count_matches_parentheses_pattern(self):
        """Every change line ends with '(<type>): <desc>' — count should equal total changes."""
        result = self.comp.pretty_print_change_dict(self.changes)
        total = sum(len(v) for v in self.changes.values())
        self.assertEqual(result.count("):"), total)

    def test_extras_section_uses_human_readable_name(self):
        """Sources/Prefixes/AnnotationPropertyExternal appear with their display names."""
        schema2 = copy.deepcopy(self.schema1)
        schema2.extras = {SOURCES_KEY: pd.DataFrame({"source": ["s1"], "link": ["http://a.org"], "description": ["d"]})}
        comp = SchemaComparer(self.schema1, schema2)
        changes = comp.gather_schema_changes()
        result = comp.pretty_print_change_dict(changes)
        # Key "Sources" should appear as section header "Sources:", not raw dict key
        self.assertIn("Sources:", result)

    def test_custom_title_appears_in_output(self):
        result = self.comp.compare_differences(title="My Special Title")
        self.assertTrue(result.startswith("## My Special Title\n\n"))
        plain = self.comp.compare_differences(title="My Special Title", use_markdown=False)
        self.assertTrue(plain.startswith("My Special Title\n\n"))

    def test_auto_generated_title_uses_schema_names(self):
        schema1 = load_schema_version("score_1.0.0")
        schema2 = load_schema_version("score_1.1.0")
        comp = SchemaComparer(schema1, schema2)
        result = comp.compare_differences(attribute_filter=HedKey.InLibrary)
        self.assertIn(schema1.name, result)
        self.assertIn(schema2.name, result)

    def test_compare_differences_score_versions_output(self):
        """compare_differences output contains all missing/added tag names."""
        schema1 = load_schema_version("score_1.0.0")
        schema2 = load_schema_version("score_1.1.0")
        comp = SchemaComparer(schema1, schema2)
        _, not_in_1, not_in_2, _ = comp.compare_schemas(attribute_filter=HedKey.InLibrary)
        diff_string = comp.compare_differences(attribute_filter=HedKey.InLibrary)
        self.assertTrue(diff_string)
        for item in not_in_1[HedSectionKey.Tags]:
            self.assertIn(item, diff_string)
        for item in not_in_2[HedSectionKey.Tags]:
            self.assertIn(item, diff_string)


class TestSchemaComparerEmptyExtras(unittest.TestCase):
    """An absent extras section and one present with no rows compare as equal (plan empty_extra_sections T2)."""

    @staticmethod
    def _make_schema(extras_dict):
        schema = copy.deepcopy(util_create_schemas.load_schema1())
        schema.extras = extras_dict
        return schema

    @staticmethod
    def _extras_changes(schema1, schema2):
        result = SchemaComparer(schema1, schema2).gather_schema_changes()
        return {k: v for k, v in result.items() if k in {SOURCES_KEY, PREFIXES_KEY, EXTERNAL_ANNOTATION_KEY}}

    def test_absent_key_equals_empty_frame(self):
        """No key in one schema, an empty DataFrame in the other: no change either way."""
        empty = pd.DataFrame(columns=["source", "link", "description"])
        schema1 = self._make_schema({})
        schema2 = self._make_schema({SOURCES_KEY: empty})
        self.assertEqual(self._extras_changes(schema1, schema2), {})
        self.assertEqual(self._extras_changes(schema2, schema1), {})

    def test_none_value_equals_empty_frame(self):
        """A key mapped to None and a key mapped to an empty DataFrame: no change."""
        empty = pd.DataFrame(columns=["prefix", "namespace", "description"])
        schema1 = self._make_schema({PREFIXES_KEY: None})
        schema2 = self._make_schema({PREFIXES_KEY: empty})
        self.assertEqual(self._extras_changes(schema1, schema2), {})
        self.assertEqual(self._extras_changes(schema2, schema1), {})

    def test_empty_frame_versus_rows_still_reported(self):
        """Emptiness is only equal to emptiness: rows on one side are still a Minor change."""
        empty = pd.DataFrame(columns=["source", "link", "description"])
        rows = pd.DataFrame({"source": ["s1"], "link": ["http://a.org"], "description": ["d"]})
        schema1 = self._make_schema({SOURCES_KEY: empty})
        schema2 = self._make_schema({SOURCES_KEY: rows})
        changes = self._extras_changes(schema1, schema2)
        self.assertEqual(len(changes[SOURCES_KEY]), 1)
        self.assertEqual(changes[SOURCES_KEY][0]["change_type"], "Minor")
        self.assertIn("missing in first schema", changes[SOURCES_KEY][0]["change"])

    def test_regenerated_library_file_shows_no_extras_differences(self):
        """The mouse file without the sections and its regenerated form with empty sections compare equal."""
        base = os.path.normpath(os.path.join(os.path.dirname(__file__), "../data/schema_tests/empty_extras"))
        # Not TSV: a TSV folder without the three files does not load (issue #1513).
        for ext in (".mediawiki", ".xml", ".json"):
            with self.subTest(format=ext):
                old = load_schema(os.path.join(base, "no_sections", "HED_mouse_1.0.0" + ext))
                new = load_schema(os.path.join(base, "empty_sections", "HED_mouse_1.0.0" + ext))
                comp = SchemaComparer(old, new)
                self.assertEqual(self._extras_changes(old, new), {})
                self.assertEqual(comp.compare_differences(attribute_filter=None), "")


class TestPartnerOrigin(unittest.TestCase):
    """A partnered library's changes are split into its own entries and those inherited from the partner."""

    @classmethod
    def setUpClass(cls):
        path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/schema_tests/schema_compare.mediawiki"
        )
        with open(path, encoding="utf-8") as fp:
            text = fp.read()
        cls.old = load_schema(path)  # library "compare" partnered with 8.2.0
        # The same library with one tag deleted, partnered with 8.4.0 instead: the partner changes come along.
        new_text = text.replace('withStandard="8.2.0"', 'withStandard="8.4.0"').replace("* Deleting-tag\n", "")
        cls.new = from_string(new_text, schema_format=".mediawiki")
        cls.comparer = SchemaComparer(cls.old, cls.new)

    def test_every_change_of_a_partnered_library_has_an_origin(self):
        changes = self.comparer.gather_schema_changes()
        by_origin = {SchemaComparer.LIBRARY_ORIGIN: [], SchemaComparer.PARTNER_ORIGIN: []}
        for section_changes in changes.values():
            for change in section_changes:
                by_origin[change[SchemaComparer.ORIGIN_KEY]].append(change)
        library_tags = [c["tag"] for c in by_origin[SchemaComparer.LIBRARY_ORIGIN] if c.get("section", None) is None]
        self.assertIn("Deleting-tag", library_tags)
        self.assertIn("header_attributes", library_tags)  # metadata is the library's own
        partner_tags = [c["tag"] for c in by_origin[SchemaComparer.PARTNER_ORIGIN]]
        self.assertTrue(partner_tags)
        self.assertNotIn("Deleting-tag", partner_tags)
        for tag in partner_tags:
            self.assertIsNone(self.old.get_tag_entry(tag) and self.old.get_tag_entry(tag).attributes.get("inLibrary"))

    def test_partner_changes_are_printed_in_their_own_block(self):
        out = self.comparer.compare_differences()
        heading = "### From the partner standard schema (8.2.0 -> 8.4.0)"
        self.assertIn(heading, out)
        library_block, partner_block = out.split(heading)
        self.assertIn("- Deleting-tag (Major): Tag Deleting-tag deleted from Tags", library_block)
        self.assertNotIn("Deleting-tag", partner_block)
        self.assertIn("**Tags:**", partner_block)
        # Plain text has the same two blocks without markdown markers.
        plain = self.comparer.compare_differences(use_markdown=False)
        self.assertIn("From the partner standard schema (8.2.0 -> 8.4.0)", plain)
        self.assertNotIn("###", plain)

    def test_only_partner_changes_says_so(self):
        """A change dictionary with nothing of the library's own prints a line saying so, then the partner block.

        Rendered from a synthetic dictionary: comparing two loads of one library always changes the header
        attributes when the partner version changes, so no fixture pair produces this on its own; it happens
        when the same partner version is re-issued with different content (a prerelease refresh).
        """
        partner_only = {
            HedSectionKey.Tags: [
                {"change_type": "Minor", "change": "Item Quantity added", "tag": "Quantity", "origin": "partner"}
            ]
        }
        out = self.comparer.pretty_print_change_dict(partner_only, title="t")
        self.assertIn("No changes in the library's own entries.", out)
        self.assertIn("### From the partner standard schema (8.2.0 -> 8.4.0)", out)
        self.assertIn("- Quantity (Minor): Item Quantity added", out)
        self.assertEqual(out.count("**Tags:**"), 1)

    def test_standard_schemas_have_no_origin_and_no_partner_block(self):
        comparer = SchemaComparer(load_schema_version("8.3.0"), load_schema_version("8.4.0"))
        changes = comparer.gather_schema_changes()
        self.assertFalse(any(SchemaComparer.ORIGIN_KEY in c for cs in changes.values() for c in cs))
        self.assertNotIn("From the partner standard schema", comparer.compare_differences())


class TestPartnerOriginDetails(unittest.TestCase):
    """The origin follows the entry that changed, not its container, and one-sided extras rows keep theirs."""

    @staticmethod
    def _unit_library(with_fortnight):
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
        ]
        if with_fortnight:
            lines += [
                "* timeUnits",  # a bare redeclaration: the placeholder that adds units to a partner class
                "** fortnight <nowiki>{conversionFactor=1209600} [Fourteen days.]</nowiki>",
            ]
        lines += ["", q + "Unit modifiers" + q, "", q + "Value classes" + q, "", q + "Schema attributes" + q, ""]
        lines += [q + "Properties" + q, "", q + "Epilogue" + q, "", "!# end hed", ""]
        return from_string("\n".join(lines), schema_format=".mediawiki")

    def test_a_library_unit_added_to_a_standard_unit_class_is_the_librarys(self):
        """The class timeUnits is the partner's (no inLibrary); the unit fortnight is the library's."""
        old, new = self._unit_library(False), self._unit_library(True)
        changes = SchemaComparer(old, new).gather_schema_changes()
        unit_changes = [c for c in changes.get(HedSectionKey.UnitClasses, []) if c.get("unit") == "fortnight"]
        self.assertEqual(len(unit_changes), 1)
        self.assertEqual(unit_changes[0]["change"], "Unit fortnight added to timeUnits")
        self.assertEqual(unit_changes[0][SchemaComparer.ORIGIN_KEY], SchemaComparer.LIBRARY_ORIGIN)
        out = SchemaComparer(old, new).compare_differences()
        self.assertNotIn("### From the partner", out)  # same partner version, nothing inherited changed
        self.assertIn("- timeUnits (Patch): Unit fortnight added to timeUnits", out)
        # And removing it again is the library's change too.
        changes = SchemaComparer(new, old).gather_schema_changes()
        removed = [c for c in changes[HedSectionKey.UnitClasses] if c.get("unit") == "fortnight"]
        self.assertEqual(removed[0][SchemaComparer.ORIGIN_KEY], SchemaComparer.LIBRARY_ORIGIN)

    def test_an_extras_section_that_only_the_partner_brought_is_the_partners(self):
        """8.2.0 has no extras; 8.4.0 has Sources, Prefixes and external annotations, all the partner's rows."""
        path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/schema_tests/schema_compare.mediawiki"
        )
        with open(path, encoding="utf-8") as fp:
            text = fp.read()
        old = load_schema(path)
        new = from_string(text.replace('withStandard="8.2.0"', 'withStandard="8.4.0"'), schema_format=".mediawiki")
        comparer = SchemaComparer(old, new)
        changes = comparer.gather_schema_changes()
        for key in (SchemaComparer.SOURCES, SchemaComparer.PREFIXES, SchemaComparer.ANNOTATION_PROPERTY_EXTERNAL):
            self.assertTrue(changes[key], key)
            self.assertTrue(all(c["change"].startswith("Row ") for c in changes[key]), key)
            self.assertTrue(all(c[SchemaComparer.ORIGIN_KEY] == SchemaComparer.PARTNER_ORIGIN for c in changes[key]))
        library_block, partner_block = comparer.compare_differences().split("### From the partner standard schema")
        self.assertNotIn("**Sources:**", library_block)
        self.assertIn("**Sources:**", partner_block)
