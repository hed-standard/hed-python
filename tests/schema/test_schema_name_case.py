"""Tests for names written with other capitalization and for the spelling a merge group keeps.

Tag, unit class, value class, schema attribute and schema property names are case-insensitive (specification
3.1.5). A name written with different capitalization in two schemas of a merge group names one element, and the
merged result keeps the spelling of the first schema listed (specification 3.1.2.4). The unmerged header attribute
is a case-insensitive boolean (specification 3.1.2.2).
"""

import json
import os
import shutil
import tempfile
import unittest

from hed import HedString
from hed.errors import HedExceptions, HedFileError
from hed.errors.error_types import SchemaAttributeErrors
from hed.schema import from_string, hed_cache, load_schema, load_schema_version, set_cache_directory
from hed.schema.hed_schema_constants import HedKey, HedSectionKey
from hed.schema.hed_schema_io import _load_schema_version
from hed.schema.schema_io import df_constants, text_util
from tests.schema.schema_test_helpers import bundled_standard_path, make_xml_folder

FIXTURE_DIR = os.path.realpath(os.path.join(os.path.dirname(__file__), "../data/schema_tests/merge_group_tests"))

# testaux's tag Aux-measure, written AUX-MEASURE, with its unit class written as testclash 26.0.0 writes it.
TAG_CASE_NODE = """      <node>
         <name>AUX-MEASURE</name>
         <description>A tag that takes a value with units of the auxUnits unit class.</description>
         <node>
            <name>#</name>
            <description>Value of Aux-measure.</description>
            <attribute>
               <name>takesValue</name>
            </attribute>
            <attribute>
               <name>unitClass</name>
               <value>AuxUnits</value>
            </attribute>
         </node>
      </node>
"""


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


def node(name, *children, attributes=""):
    """XML for one tag declaration and its children; ``attributes`` is literal attribute XML."""
    return f"<node><name>{name}</name><description>Probe {name.lower()}.</description>{attributes}{''.join(children)}</node>"


def library_text(library, nodes, standard="8.5.0"):
    """An unmerged library schema declaring only the given tag nodes."""
    return (
        f'<?xml version="1.0" ?>\n<HED version="1.0.0" library="{library}" withStandard="{standard}" unmerged="True">'
        f"<prologue>Probe library {library}.</prologue><schema>{''.join(nodes)}</schema><unitClassDefinitions/>"
        "<unitModifierDefinitions/><valueClassDefinitions/><schemaAttributeDefinitions/><propertyDefinitions/>"
        "<epilogue>Probe.</epilogue></HED>\n"
    )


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
        cls.merged_folder = make_xml_folder(["8.5.0"], [(os.path.join(FIXTURE_DIR, "HED_testclash_26.0.0.xml"), "")])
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

    def test_unit_class_keeps_the_first_listed_spelling(self):
        for folder in (self.unmerged_folder, self.merged_folder):
            for versions, spelling in (
                (["testclash_26.0.0", "testaux_1.0.0"], "AuxUnits"),
                (["testaux_1.0.0", "testclash_26.0.0"], "auxUnits"),
            ):
                schema = self._group(folder, versions)
                names = [name for name in schema.unit_classes.keys() if name.casefold() == "auxunits"]
                self.assertEqual(names, [spelling], (folder, versions))
                self.assertEqual(codes(schema, "Aux-measure/3 bigauxunit"), [], (folder, versions))

    def test_tag_keeps_the_first_listed_spelling(self):
        # The tag's unitClass value is AuxUnits here and auxUnits in testaux: the same unit class.
        folder = make_xml_folder(["8.5.0"])
        try:
            write(
                folder,
                "HED_testclash_26.0.0.xml",
                read(os.path.join(FIXTURE_DIR, "HED_testclash_26.0.0.xml")).replace(
                    "   </schema>\n", TAG_CASE_NODE + "   </schema>\n", 1
                ),
            )
            for testaux_text in (read(os.path.join(FIXTURE_DIR, "HED_testaux_1.0.0.xml")), self.testaux_merged_text):
                write(folder, "HED_testaux_1.0.0.xml", testaux_text)
                for versions, spelling in (
                    (["testclash_26.0.0", "testaux_1.0.0"], "AUX-MEASURE"),
                    (["testaux_1.0.0", "testclash_26.0.0"], "Aux-measure"),
                ):
                    schema = self._group(folder, versions)
                    self.assertEqual(schema.tags.get("aux-measure").short_tag_name, spelling, versions)
                    self.assertEqual(codes(schema, "aux-MEASURE/3 bigauxunit"), [], versions)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    # Attribute and property names written with other capitalization

    def test_known_attribute_name_is_stored_in_the_code_spelling(self):
        schema = self._standard_with("HED_si.xml", "<name>SIUnit</name>", "<name>SiUnit</name>")
        self.assertEqual(schema.attributes["siunit"].name, "SIUnit")
        self.assertIn("SIUnit", schema.attributes.keys())
        metre = schema.unit_classes.get("physicalLengthUnits").units["metre"]
        self.assertIn("SIUnit", metre.attributes)
        self.assertTrue(metre.has_attribute("siunit"))

    def test_si_unit_defined_with_other_capitalization(self):
        schema = self._standard_with("HED_si.xml", "<name>SIUnit</name>", "<name>SiUnit</name>")
        self.assertEqual(codes(schema, "Distance/3 km"), [])
        self.assertTrue(schema.unit_classes.get("physicalLengthUnits").units["metre"].has_attribute("SIUnit"))

    def test_annotation_property_defined_with_other_capitalization(self):
        original = load_schema(bundled_standard_path("8.5.0"))
        respelled = self._standard_with(
            "HED_annotation.xml", "<name>annotationProperty</name>", "<name>AnnotationProperty</name>"
        )
        self.assertEqual(sorted(respelled.tags.inheritable_attributes), sorted(original.tags.inheritable_attributes))

    def test_in_library_defined_with_other_capitalization_is_not_inherited(self):
        respelled = self._standard_with("HED_inlibrary.xml", "<name>inLibrary</name>", "<name>InLibrary</name>")
        self.assertNotIn("inlibrary", [name.casefold() for name in respelled.tags.inheritable_attributes])

    def test_any_units_defined_with_other_capitalization(self):
        schema = self._standard_with("HED_anyunits.xml", "<name>anyUnits</name>", "<name>AnyUnits</name>")
        self.assertGreater(len(schema.tags.get("Quantity/#").unit_classes), 1)
        self.assertEqual(codes(schema, "Quantity/3 ms"), [])
        self.assertIsNone(HedString("Quantity/3", schema).tags()[0].default_unit)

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

    # Names stored in one spelling at load

    def test_value_class_defined_with_other_capitalization_keeps_its_character_rules(self):
        text = self.standard.replace("<name>numericClass</name>", "<name>NumericClass</name>")
        text = text.replace("<value>numericClass</value>", "<value>NumericClass</value>")
        schema = load_schema(write(self.work, "HED_numeric.xml", text))
        self.assertEqual(schema.value_classes.get("numericclass").name, "numericClass")
        self.assertEqual(schema.tags.get("Item-count/#").attributes[HedKey.ValueClass], "numericClass")
        self.assertEqual(codes(schema, "Item-count/1e"), ["VALUE_INVALID"])
        self.assertEqual(codes(schema, "Item-count/3"), [])

    def test_hed_id_defined_with_other_capitalization_is_a_valid_attribute(self):
        schema = self._standard_with("HED_hedid.xml", "<name>hedId</name>", "<name>HedId</name>")
        self.assertEqual(schema.attributes.get("hedid").name, "hedId")
        codes_found = [issue["code"] for issue in schema.check_compliance()]
        self.assertNotIn("SCHEMA_ATTRIBUTE_INVALID", codes_found)

    def test_repeated_attribute_elements_are_combined(self):
        block = (
            "<attribute>\n                     <name>relatedTag</name>\n                     <value>Move-face</value>\n"
        )
        self.assertIn(block + "                     <value>Move-head</value>", self.standard)
        split = (
            block + "                  </attribute>\n                  <attribute>\n"
            "                     <name>RelatedTag</name>\n                     <value>Move-head</value>"
        )
        schema = load_schema(
            write(
                self.work,
                "HED_related.xml",
                self.standard.replace(block + "                     <value>Move-head</value>", split, 1),
            )
        )
        self.assertEqual(schema.tags.get("Clear-throat").attributes[HedKey.RelatedTag], "Move-face,Move-head")

    def test_repeated_attribute_in_mediawiki_is_combined(self):
        self.assertEqual(
            text_util.parse_attribute_string("relatedTag=Event, RelatedTag=Action, takesValue"),
            {"relatedTag": "Event,Action", "takesValue": True},
        )

    def test_repeated_attribute_in_json_is_combined(self):
        # JSON keys cannot repeat, but two keys that differ only in case name one attribute; both values are kept.
        # Unit names are case-sensitive, so two units that differ only in case stay two units.
        schema = load_schema_version("8.5.0")
        data = json.loads(schema.get_as_json_string())
        tag = data["tags"]["Clear-throat"]
        for key in ("attributes", "explicitAttributes"):
            tag[key]["RelatedTag"] = ["Action"]
        data["unit_classes"]["timeUnits"]["units"].append("S")
        data["units"]["S"] = dict(data["units"]["s"])
        path = write(self.work, "HED_related.json", json.dumps(data))
        loaded = load_schema(path)
        self.assertEqual(
            loaded.tags.get("Clear-throat").attributes[HedKey.RelatedTag].split(","),
            ["Move-face", "Move-head", "Action"],
        )
        self.assertEqual(
            {unit for unit in loaded.unit_classes["timeUnits"].units if unit.casefold() == "s"},
            {"s", "S"},
        )

    def test_in_library_mark_of_an_extra_row_is_read_in_any_case(self):
        # inLibrary is a schema attribute name, so the mark on a Sources, Prefixes or External annotations row of a
        # merged file is read whatever its case, in every format: the marked rows are the library's own.
        source = (
            "<schemaSources><schemaSource><name>Probe-source</name><link>https://probe.example</link>"
            "<description>Probe.</description></schemaSource></schemaSources>"
        )
        text = read(os.path.join(FIXTURE_DIR, "HED_testaux_1.0.0.xml")).replace("<schemaSources/>", source, 1)
        self.assertIn("Probe-source", text)
        library = load_schema(write(self.work, "HED_testaux_1.0.0.xml", text), xml_folder=self.unmerged_folder)

        def marked(schema):
            df = schema.extras[df_constants.SOURCES_KEY]
            rows = df[df[df_constants.source] == "Probe-source"]
            return list(rows[df_constants.in_library].fillna("").astype(str)) if df_constants.in_library in rows else []

        respell = lambda written: written.replace("inLibrary", "InLibrary")  # noqa: E731
        for suffix, written in (
            ("xml", library.get_as_xml_string(save_merged=True)),
            ("mediawiki", library.get_as_mediawiki_string(save_merged=True)),
            ("json", library.get_as_json_string(save_merged=True)),
        ):
            self.assertIn("inLibrary", written, suffix)
            path = write(self.work, f"HED_testaux_1.0.0.{suffix}", respell(written))
            self.assertEqual(marked(load_schema(path, xml_folder=self.unmerged_folder)), ["testaux"], suffix)
        folder = os.path.join(self.work, "tsv_marks")
        library.save_as_dataframes(folder, save_merged=True)
        for root, _, files in os.walk(folder):
            for name in files:
                write(root, name, respell(read(os.path.join(root, name))))
        self.assertEqual(marked(load_schema(folder, xml_folder=self.unmerged_folder)), ["testaux"], "tsv")

    def test_standard_tag_respelled_in_a_merged_copy_takes_the_partner_spelling(self):
        text = self.testaux_merged_text.replace("<name>Delay</name>", "<name>DELAY</name>")
        self.assertIn("<name>DELAY</name>", text)
        schema = load_schema(write(self.work, "HED_testaux_1.0.0.xml", text))
        self.assertEqual(schema.tags.get("Delay").short_tag_name, "Delay")
        self.assertTrue(schema.tags.get("Delay/#").long_tag_name.endswith("/Delay"))
        self.assertEqual(codes(schema, "(Delay/3 s)"), ["TEMPORAL_TAG_ERROR"])
        issues = [issue for issue in schema.check_compliance() if "DELAY" in issue["message"]]
        self.assertEqual([issue["code"] for issue in issues], ["SCHEMA_LIBRARY_INVALID"])

    def test_reserved_tag_respelled_in_a_merged_copy_without_its_partner(self):
        text = self.testaux_merged_text.replace("<name>Delay</name>", "<name>DELAY</name>")
        text = text.replace('withStandard="8.5.0"', 'withStandard="8.9.9"', 1)
        schema = load_schema(write(self.work, "HED_testaux_1.0.0.xml", text))
        self.assertEqual(schema.tags.get("Delay").short_tag_name, "Delay")
        self.assertEqual(codes(schema, "(Delay/3 s)"), ["TEMPORAL_TAG_ERROR"])

    def test_an_attribute_in_other_case_is_inherited_from_a_parent_listed_after_its_child(self):
        # The members of a JSON object carry no order, so a parent may be finalized after its child; the child still
        # inherits the parent's attribute written in other case. testaux without withStandard is unpartnered, which
        # is loaded with one finalizing pass.
        data = json.loads(from_string(self.testaux_merged_text, ".xml").get_as_json_string(save_merged=True))
        data.pop("withStandard")
        for parent_last in (False, True):
            tags = data["tags"]
            event = tags.pop("Event")
            event["attributes"]["AUXATTRIBUTE"] = True
            event["explicitAttributes"]["AUXATTRIBUTE"] = True
            if parent_last:
                tags["Event"] = event
            else:
                data["tags"] = {"Event": event, **tags}
            schema = from_string(json.dumps(data), ".json")
            self.assertTrue(schema.tags.get("Sensory-event").has_attribute("auxAttribute"), parent_last)

    def test_reserved_tag_respelled_in_a_standard_file_takes_the_reserved_spelling(self):
        # The checks of reserved tags compare exact names, so a standard file that writes DELAY or DEFINITION is loaded
        # with the spelling of reserved_tags.json; a merged library file's copy takes it from that partner.
        with open(bundled_standard_path("8.5.0"), encoding="utf-8") as f:
            text = f.read()
        text = text.replace("<name>Delay</name>", "<name>DELAY</name>", 1)
        text = text.replace("<name>Definition</name>", "<name>DEFINITION</name>", 1)
        self.assertIn("<name>DELAY</name>", text)
        self.assertIn("<name>DEFINITION</name>", text)
        standard = load_schema(write(self.work, "HED8.5.0.xml", text))
        self.assertEqual(standard.tags.get("Delay").short_tag_name, "Delay")
        self.assertEqual(standard.tags.get("Definition").short_tag_name, "Definition")
        self.assertTrue(standard.tags.get("Delay/#").long_tag_name.endswith("/Delay"))
        self.assertEqual(codes(standard, "(Delay/3 s)"), ["TEMPORAL_TAG_ERROR"])
        self.assertEqual(
            codes(standard, "(Definition/MyDef, (Definition/Other))"), ["DEFINITION_INVALID", "DEFINITION_INVALID"]
        )
        folder = tempfile.mkdtemp()
        try:
            write(folder, "HED8.5.0.xml", text)
            write(folder, "HED_testaux_1.0.0.xml", self.testaux_merged_text)
            for versions in (["testaux_1.0.0"], ["8.5.0", "testaux_1.0.0"], ["testaux_1.0.0", "8.5.0"]):
                _load_schema_version.cache_clear()
                schema = load_schema_version(versions, xml_folder=folder)
                self.assertEqual(schema.tags.get("Delay").short_tag_name, "Delay", versions)
                self.assertEqual(codes(schema, "(Delay/3 s)"), ["TEMPORAL_TAG_ERROR"], versions)
        finally:
            _load_schema_version.cache_clear()
            shutil.rmtree(folder, ignore_errors=True)

    def test_standard_tag_respelled_in_a_merged_copy_in_a_merge_group(self):
        text = self.testaux_merged_text.replace("<name>Delay</name>", "<name>DELAY</name>")
        folder = make_xml_folder(["8.5.0"], [(os.path.join(FIXTURE_DIR, "HED_testclash_26.0.0.xml"), "")])
        try:
            write(folder, "HED_testaux_1.0.0.xml", text)
            for versions in (["testaux_1.0.0", "testclash_26.0.0"], ["testclash_26.0.0", "testaux_1.0.0"]):
                schema = self._group(folder, versions)
                self.assertEqual(schema.tags.get("Delay").short_tag_name, "Delay", versions)
                self.assertEqual(codes(schema, "(Delay/3 s)"), ["TEMPORAL_TAG_ERROR"], versions)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    # Merge groups with merged and unmerged members

    def _merged(self, folder, text):
        """The merged form of an unmerged library text, made with the partner in ``folder``."""
        return load_schema(write(self.work, "unmerged.xml", text), xml_folder=folder).get_as_xml_string(
            save_merged=True
        )

    def test_a_tag_added_under_a_shared_parent_goes_under_the_kept_spelling(self):
        probea = library_text("probea", [node("Parent", node("Pa-child"))])
        probeb = library_text("probeb", [node("PARENT", node("Leaf"))])
        folder = make_xml_folder(["8.5.0"])
        try:
            write(folder, "HED_probea_1.0.0.xml", probea)
            for probeb_text in (probeb, self._merged(folder, probeb)):
                write(folder, "HED_probeb_1.0.0.xml", probeb_text)
                for versions, parent in (
                    (["probea_1.0.0", "probeb_1.0.0"], "Parent"),
                    (["probeb_1.0.0", "probea_1.0.0"], "PARENT"),
                ):
                    schema = self._group(folder, versions)
                    long_names = {name: schema.tags.get(name).long_tag_name for name in ("Pa-child", "Leaf")}
                    self.assertEqual(long_names, {"Pa-child": f"{parent}/Pa-child", "Leaf": f"{parent}/Leaf"}, versions)
                    self.assertEqual(codes(schema, "Parent/Leaf, PARENT/Pa-child"), [], versions)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_an_unmerged_library_uses_the_standard_inside_a_merged_member(self):
        # Standard 8.9.9 exists only as the copy inside the merged testaux file.
        folder = make_xml_folder([])
        try:
            write(folder, "HED_probea_1.0.0.xml", library_text("probea", [node("Probe-a")], standard="8.9.9"))
            write(
                folder,
                "HED_testaux_1.0.0.xml",
                self.testaux_merged_text.replace('withStandard="8.5.0"', 'withStandard="8.9.9"', 1),
            )
            for versions in (["probea_1.0.0", "testaux_1.0.0"], ["testaux_1.0.0", "probea_1.0.0"]):
                schema = self._group(folder, versions)
                self.assertEqual(codes(schema, "Probe-a, Aux-measure/3 bigauxunit, Event"), [], versions)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_shared_tag_with_related_tags_written_in_other_case_is_one_tag(self):
        related = "<attribute><name>relatedTag</name><value>{}</value></attribute>"
        folder = make_xml_folder(["8.5.0"])
        try:
            write(
                folder,
                "HED_probea_1.0.0.xml",
                library_text("probea", [node("Shared", attributes=related.format("Event"))]),
            )
            write(
                folder,
                "HED_probeb_1.0.0.xml",
                library_text("probeb", [node("Shared", attributes=related.format("EVENT"))]),
            )
            schema = self._group(folder, ["probea_1.0.0", "probeb_1.0.0"])
            self.assertEqual(schema.tags.get("Shared").attributes[HedKey.InLibrary], "probea,probeb")
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_shared_tag_with_a_library_attribute_that_names_tags_is_one_tag(self):
        # Both libraries define refTag with tagRange, so its values are tag names, compared without regard to case.
        definition = (
            "<schemaAttributeDefinitions><schemaAttributeDefinition><name>refTag</name>"
            "<description>A related tag.</description><property><name>tagDomain</name></property>"
            "<property><name>tagRange</name></property></schemaAttributeDefinition></schemaAttributeDefinitions>"
        )
        ref_tag = "<attribute><name>refTag</name><value>{}</value></attribute>"
        folder = make_xml_folder(["8.5.0"])
        try:
            for probea_value, probeb_value in (("Event", "Event"), ("Event", "EVENT")):
                for library, value in (("probea", probea_value), ("probeb", probeb_value)):
                    text = library_text(library, [node("Shared", attributes=ref_tag.format(value))])
                    write(folder, f"HED_{library}_1.0.0.xml", text.replace("<schemaAttributeDefinitions/>", definition))
                for versions in (["probea_1.0.0", "probeb_1.0.0"], ["probeb_1.0.0", "probea_1.0.0"]):
                    schema = self._group(folder, versions)
                    self.assertEqual(
                        set(schema.tags.get("Shared").attributes[HedKey.InLibrary].split(",")),
                        {"probea", "probeb"},
                        (probea_value, probeb_value, versions),
                    )
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_a_tag_under_a_placeholder_stays_under_it(self):
        # A child of '#' is not compliant, but it loads where the file puts it, so validation reports a '#' with a
        # child rather than a '#' with a sibling.
        value = node("#", node("Child-of-value"), attributes="<attribute><name>takesValue</name></attribute>")
        folder = make_xml_folder(["8.5.0"])
        try:
            write(folder, "HED_probea_1.0.0.xml", library_text("probea", [node("Base-tag", value)]))
            schema = self._group(folder, ["probea_1.0.0"])
            self.assertEqual(schema.tags.get("Child-of-value").name, "Base-tag/#/Child-of-value")
            messages = [issue["message"] for issue in schema.check_compliance(check_for_warnings=False)]
            self.assertTrue(any("has children" in message for message in messages), messages)
            self.assertFalse(any("has siblings" in message for message in messages), messages)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    # The unmerged header attribute

    def test_standard_names_respelled_in_a_merged_copy_take_the_partner_spelling(self):
        # Spec 3.1.1.2: the elements of a merged file's copy of the partner have the partner's spelling; a copy that
        # writes one otherwise loads and is reported (SCHEMA_LIBRARY_INVALID p), except a property (reason k's area).
        for name, section, reported in (
            ("timeUnits", HedSectionKey.UnitClasses, True),
            ("takesValue", HedSectionKey.Attributes, True),
            ("numericClass", HedSectionKey.ValueClasses, True),
            ("boolRange", HedSectionKey.Properties, False),
        ):
            respelled = name[0].upper() + name[1:]
            text = self.testaux_merged_text.replace(f"<name>{name}</name>", f"<name>{respelled}</name>")
            self.assertIn(f"<name>{respelled}</name>", text)
            schema = load_schema(write(self.work, "HED_testaux_1.0.0.xml", text))
            self.assertEqual([n for n in schema[section].keys() if n.casefold() == name.casefold()], [name], name)
            self.assertEqual(codes(schema, "Item-count/1e, Duration/3 s"), ["VALUE_INVALID"], name)
            issues = schema.check_compliance()
            reason_p = [issue for issue in issues if f"is written '{respelled}'" in issue["message"]]
            self.assertEqual(
                [issue["code"] for issue in reason_p], ["SCHEMA_LIBRARY_INVALID"] if reported else [], name
            )
            # No other report mentions the respelled name: the partner comparison of Properties sees one name.
            self.assertEqual([issue for issue in issues if respelled in issue["message"]], reason_p, name)

    def test_tag_group_attributes_defined_with_other_capitalization_are_inherited_past_value_nodes(self):
        text = self.standard.replace("<name>topLevelTagGroup</name>", "<name>TopLevelTagGroup</name>")
        text = text.replace("<name>tagGroup</name>", "<name>TagGroup</name>")
        schema = load_schema(write(self.work, "HED_group.xml", text))
        self.assertTrue(schema.tags.get("Duration/#").has_attribute(HedKey.TopLevelTagGroup))
        self.assertEqual(
            codes(schema, "Duration/3 s, (Red)"),
            codes(load_schema(bundled_standard_path("8.5.0")), "Duration/3 s, (Red)"),
        )

    def test_known_names_written_in_other_capitalization_are_saved_in_the_code_spelling(self):
        original = load_schema(bundled_standard_path("8.5.0"))
        text = self.standard
        for name in ("takesValue", "SIUnit", "numericClass", "tagGroup", "boolRange"):
            self.assertIn(f"<name>{name}</name>", text)
            text = text.replace(f"<name>{name}</name>", f"<name>{name.swapcase()}</name>")
        respelled = load_schema(write(self.work, "HED_saved.xml", text))
        self.assertEqual(respelled.get_as_xml_string(), original.get_as_xml_string())
        self.assertEqual(respelled.get_as_mediawiki_string(), original.get_as_mediawiki_string())

    def test_unmerged_false_is_a_merged_file(self):
        for value in ("false", "False"):
            text = self.testaux_merged_text.replace(
                'withStandard="8.5.0"', f'withStandard="8.5.0" unmerged="{value}"', 1
            )
            self.assertIn(f'unmerged="{value}"', text)
            schema = load_schema(write(self.work, f"HED_testaux_unmerged_{value}.xml", text))
            self.assertTrue(schema.merged, value)
            self.assertEqual(codes(schema, "Aux-measure/3 bigauxunit, Event"), [], value)


class TestLibraryNameCase(unittest.TestCase):
    """A library name must be written in lowercase (a compliance error otherwise), but loads in any case."""

    def setUp(self):
        _load_schema_version.cache_clear()
        self.folder = make_xml_folder(["8.5.0"])

    def tearDown(self):
        _load_schema_version.cache_clear()
        shutil.rmtree(self.folder, ignore_errors=True)

    def library_text(self, header, node="Probe-node", mark=""):
        attribute = f"<attribute><name>inLibrary</name><value>{mark}</value></attribute>" if mark else ""
        source_mark = attribute if mark else ""
        unmerged = "" if mark else ' unmerged="True"'
        return (
            f'<?xml version="1.0" ?>\n<HED version="1.0.0" library="{header}" withStandard="8.5.0"{unmerged}>'
            f"<prologue>P.</prologue><schema><node><name>{node}</name><description>P.</description>{attribute}"
            "</node></schema><unitClassDefinitions/><unitModifierDefinitions/><valueClassDefinitions/>"
            "<schemaAttributeDefinitions/><propertyDefinitions/><epilogue>P.</epilogue><schemaSources><schemaSource>"
            f"<name>Probe-source</name><link>https://probe.example</link><description>P.</description>{source_mark}"
            "</schemaSource></schemaSources></HED>\n"
        )

    def codes(self, schema):
        return {issue["code"] for issue in schema.check_compliance(check_for_warnings=False)}

    def test_a_header_name_in_another_case_loads_in_lowercase(self):
        path = write(self.folder, "HED_probea_1.0.0.xml", self.library_text("Probea"))
        for loaded in (
            load_schema(path, xml_folder=self.folder),
            load_schema_version("probea_1.0.0", xml_folder=self.folder),
        ):
            self.assertEqual(loaded.library, "probea")
            self.assertEqual(loaded.tags["Probe-node"].attributes[HedKey.InLibrary], "probea")
            self.assertIn(HedExceptions.SCHEMA_LIBRARY_INVALID, self.codes(loaded))
        saved = loaded.get_as_mediawiki_string(save_merged=True)
        self.assertIn('library="probea"', saved)
        self.assertNotIn("Probea", saved)
        # The MediaWiki header is read the same way.
        wiki_text = loaded.get_as_mediawiki_string()
        self.assertIn('library="probea"', wiki_text)
        wiki = write(self.folder, "probea.mediawiki", wiki_text.replace('library="probea"', 'library="PROBEA"'))
        self.assertEqual(load_schema(wiki, xml_folder=self.folder).library, "probea")

    def test_a_version_string_in_another_case_names_the_lowercase_file(self):
        write(self.folder, "HED_probea_1.0.0.xml", self.library_text("probea"))
        for version in ("Probea_1.0.0", "PROBEA_1.0.0"):
            _load_schema_version.cache_clear()
            self.assertEqual(load_schema_version(version, xml_folder=self.folder).library, "probea", version)

    def test_one_library_in_two_cases_is_listed_twice(self):
        write(self.folder, "HED_probea_1.0.0.xml", self.library_text("probea"))
        write(self.folder, "HED_probeb_1.0.0.xml", self.library_text("Probea", node="Probe-other"))
        for versions in (["probea_1.0.0", "Probea_1.0.0"], ["probea_1.0.0", "probeb_1.0.0"]):
            _load_schema_version.cache_clear()
            with self.assertRaises(HedFileError, msg=versions) as context:
                load_schema_version(versions, xml_folder=self.folder)
            self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED, versions)

    def test_an_in_library_mark_in_another_case_is_held_in_lowercase(self):
        path = write(self.folder, "HED_probea_1.0.0.xml", self.library_text("probea", mark="Probea"))
        loaded = load_schema(path, xml_folder=self.folder)
        self.assertEqual(loaded.tags["Probe-node"].attributes[HedKey.InLibrary], "probea")
        sources = loaded.extras[df_constants.SOURCES_KEY]
        marks = sources[sources[df_constants.source] == "Probe-source"][df_constants.in_library]
        self.assertEqual(list(marks), ["probea"])
        issues = [issue for issue in loaded.load_issues if "Probea" in issue["message"]]
        self.assertEqual([issue["code"] for issue in issues], [SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_INVALID])


if __name__ == "__main__":
    unittest.main()
