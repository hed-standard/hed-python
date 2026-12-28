"""Every failure to load a schema raises HedFileError with SCHEMA_LOAD_FAILED.

A schema that cannot be found (a version, a file path, a URL), a file whose format is invalid in any of the four
formats, a file without a section that holds elements or attributes, a header without a semantic version, and a library
header whose withStandard is not a semantic version all fail to load with that one code. A file without a prologue, an epilogue, or a Sources, Prefixes or External annotations
section loads, and compliance reports SCHEMA_SECTION_MISSING. A section out of order loads and is reported too.
"""

import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import unittest

from hed.errors.exceptions import HedExceptions, HedFileError
from hed.schema import from_dataframes, from_string, load_schema, load_schema_version
from hed.scripts import validate_hed_string

SCHEMA_DATA = os.path.realpath(os.path.join(os.path.dirname(__file__), "../../hed/schema/schema_data"))
FAILED = HedExceptions.SCHEMA_LOAD_FAILED


def _codes(schema):
    return [issue["code"] for issue in schema.check_compliance()]


class LoadCodesBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.mkdtemp()
        cls.schema = load_schema_version("8.5.0")
        with open(os.path.join(SCHEMA_DATA, "HED8.5.0.xml"), encoding="utf-8") as fp:
            cls.xml = fp.read()
        cls.wiki = cls.schema.get_as_mediawiki_string()
        cls.json = cls.schema.get_as_json_string()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.temp_dir)

    def write(self, name, text):
        path = os.path.join(self.temp_dir, name)
        with open(path, "w", encoding="utf-8") as fp:
            fp.write(text)
        return path

    def assert_fails(self, call, *args, message=None, **kwargs):
        with self.assertRaises(HedFileError) as context:
            call(*args, **kwargs)
        self.assertEqual(context.exception.code, FAILED)
        for issue in context.exception.issues:
            self.assertEqual(issue["code"], FAILED)
        if message:
            self.assertIn(message, context.exception.message)
        return context.exception


class TestNotFound(LoadCodesBase):
    def test_paths_and_parameters(self):
        for extension in (".xml", ".mediawiki", ".json", ".tsv"):
            with self.subTest(extension=extension):
                self.assert_fails(load_schema, os.path.join(self.temp_dir, "absent" + extension))
        self.assert_fails(load_schema, "", message="Empty file path")
        self.assert_fails(load_schema, self.write("schema.txt", "text"), message="Unknown schema extension")
        self.assert_fails(from_string, "", message="Empty string")
        self.assert_fails(from_string, "abc", schema_format=".txt", message="Unknown schema format")
        self.assert_fails(from_dataframes, {}, message="from_dataframes")
        self.assert_fails(from_dataframes, "text", message="from_dataframes")

    def test_url_that_cannot_be_read(self):
        # Port 9 on this machine refuses the connection; nothing leaves the machine.
        self.assert_fails(load_schema, "http://127.0.0.1:9/HED8.5.0.xml", message="Cannot read the schema at URL")

    def test_schema_folder_that_is_a_file(self):
        not_a_folder = self.write("not_a_folder", "text")
        for version in ("8.99.0", "mouse_1.0.0"):
            with self.subTest(version=version):
                self.assert_fails(
                    load_schema_version, version, xml_folder=not_a_folder, message="Cannot read the schema cache"
                )

    def test_version_not_semantic(self):
        for version in ("8.5", ["8.5"], "score_2.1", "ts:8.5"):
            with self.subTest(version=version):
                self.assert_fails(load_schema_version, version, message="is not a semantic version")
        self.assert_fails(load_schema_version, '["8.5.0", oops]', message="not valid JSON")

    def test_spaces_around_entries_of_a_string(self):
        # Spaces around the entries of a comma-separated string are ignored.
        expected = load_schema_version("8.4.0,score_2.1.0")
        for version in ("8.4.0, score_2.1.0", " 8.4.0 , score_2.1.0 ", '"8.4.0, score_2.1.0"'):
            with self.subTest(version=version):
                loaded = load_schema_version(version)
                self.assertEqual(loaded.version, expected.version)
                self.assertEqual(loaded, expected)
        self.assertEqual(load_schema_version(" 8.5.0 ").version, "8.5.0")
        self.assertEqual(load_schema_version("sc:8.4.0, score_2.1.0").schema_namespace, "sc:")

    def test_spaces_and_empty_entries_that_are_refused(self):
        # A space inside an entry, any space in an entry of a list, and an empty entry are refused.
        for version in (
            "8.5.0,",
            "8.5.0, ",
            "8.4.0, ,score_2.1.0",
            ["8.5.0", ""],
            "sc: score_2.1.0",
            "8. 5.0",
            ["8.4.0", " score_2.1.0"],
            ["8.4.0, score_2.1.0"],
            '["8.4.0", " score_2.1.0"]',
            ["8.5.0 "],
            [" 8.5.0"],
            "v8.5.0",
            ["v8.5.0"],
        ):
            with self.subTest(version=version):
                self.assert_fails(load_schema_version, version)


class TestFormatInvalid(LoadCodesBase):
    def test_xml(self):
        self.assert_fails(load_schema, self.write("bad.xml", "<HED version='8.5.0'><schema>"), message="well formed")
        self.assert_fails(load_schema, self.write("foo.xml", "<foo/>"), message="not 'HED'")
        self.assert_fails(load_schema, self.write("bare.xml", "<HED/>"), message="No version attribute")
        empty_name = self.xml.replace("<name>Event</name>", "<name></name>", 1)
        self.assert_fails(load_schema, self.write("empty_name.xml", empty_name), message="node is empty")
        for element, text in (("node", "<name>Event</name>"), ("attribute", "<name>suggestedTag</name>")):
            with self.subTest(element=element):
                no_name = self.xml.replace(text, "", 1)
                self.assertNotEqual(no_name, self.xml)
                self.assert_fails(from_string, no_name, message=f"'{element}' element has no 'name' element")

    def test_xml_root_element(self):
        for root in ("HEDX", "hed"):
            with self.subTest(root=root):
                text = self.xml.replace("<HED ", f"<{root} ", 1).replace("</HED>", f"</{root}>")
                self.assert_fails(from_string, text, message=f"The root element is '{root}'")

    def test_json(self):
        self.assert_fails(load_schema, self.write("bad.json", '{"version": '), message="cannot be parsed")
        self.assert_fails(load_schema, self.write("list.json", "[1, 2]"), message="root is not an object")
        self.assert_fails(load_schema, self.write("noversion.json", '{"tags": {}}'), message="no version key")

    def test_mediawiki(self):
        header = self.wiki.split("\n", 1)[0]
        cases = {
            "first line not HED": "Hello\n" + self.wiki,
            "content after the end": self.wiki.rstrip("\n") + "\nextra text\n",
            "section twice": self.wiki.replace("'''Epilogue'''", "'''Epilogue'''\n'''Epilogue'''", 1),
            "unknown separator": self.wiki.replace("!# end schema", "!# end schema\n!# bogus", 1),
            "identifying header attribute malformed": self.wiki.replace(header, 'HED version="8.5.0', 1),
            "tag line skips a level": self.wiki.replace("'''Event'''", "'''Event'''\n*** Too-deep", 1),
        }
        for label, text in cases.items():
            with self.subTest(label=label):
                self.assert_fails(from_string, text, schema_format=".mediawiki")

    def test_mediawiki_text_after_end_schema(self):
        # Only blank lines may be between the end of the tags and the next section.
        end = "!# end schema\n"
        self.assertEqual(self.wiki.count(end), 1)
        text = self.wiki.replace(end, end + "\n'''My-tag'''\n* My-child\n")
        error = self.assert_fails(from_string, text, schema_format=".mediawiki")
        self.assertEqual(len(error.issues), 1)
        self.assertIn("Found text between", error.issues[0]["message"])
        start = "!# start schema\n"
        swapped = self.wiki.replace(end, "?").replace(start, end).replace("?\n", start + "\n")
        self.assertIsNotNone(from_string(self.wiki.replace(end, end + "\n  \n"), schema_format=".mediawiki"))
        self.assert_fails(from_string, swapped, schema_format=".mediawiki")

    def test_mediawiki_line_errors_keep_their_rows(self):
        lines = self.wiki.split("\n")
        event = next(index for index, line in enumerate(lines) if line.startswith("'''Event'''"))
        text = "\n".join(lines[: event + 1] + ["*** Too-deep", "*** Too-deep-too"] + lines[event + 1 :])
        error = self.assert_fails(from_string, text, schema_format=".mediawiki")
        self.assertEqual(len(error.issues), 2)
        self.assertEqual([issue["ec_line"].strip() for issue in error.issues], ["*** Too-deep", "*** Too-deep-too"])

    def test_tsv(self):
        directory = os.path.join(self.temp_dir, "tsv_extra_cells")
        self.schema.save_as_dataframes(directory)
        tag_file = next(os.path.join(directory, f) for f in os.listdir(directory) if f.endswith("_Tag.tsv"))
        with open(tag_file, encoding="utf-8") as fp:
            lines = fp.readlines()
        lines[3] = lines[3].rstrip("\n") + "\tx\ty\tz\n"
        with open(tag_file, "w", encoding="utf-8") as fp:
            fp.writelines(lines)
        self.assert_fails(load_schema, directory, message="Cannot read the schema")


class TestHeaderVersion(LoadCodesBase):
    def test_no_version_and_not_semantic(self):
        header = self.wiki.split("\n", 1)[0]
        json_data = json.loads(self.json)
        for label, version_text in (("no version", None), ("version 8.5", "8.5")):
            with self.subTest(label=label, format="xml"):
                new = "" if version_text is None else f'version="{version_text}"'
                self.assert_fails(load_schema, self.write("v.xml", self.xml.replace('version="8.5.0"', new, 1)))
            with self.subTest(label=label, format="mediawiki"):
                new = "HED" if version_text is None else f'HED version="{version_text}"'
                self.assert_fails(from_string, self.wiki.replace(header, new, 1), schema_format=".mediawiki")
            with self.subTest(label=label, format="json"):
                data = dict(json_data)
                if version_text is None:
                    del data["version"]
                else:
                    data["version"] = version_text
                self.assert_fails(from_string, json.dumps(data), schema_format=".json")
            with self.subTest(label=label, format="tsv"):
                frames = self.schema.get_as_dataframes()
                struct = frames["Structure"].copy()
                replacement = "" if version_text is None else f'version="{version_text}"'
                struct["Attributes"] = struct["Attributes"].str.replace('version="8.5.0"', replacement, regex=False)
                frames["Structure"] = struct
                self.assert_fails(from_dataframes, frames)

    def test_version_with_a_prefix_or_spaces(self):
        for version in ("v8.5.0", " 8.5.0 "):
            with self.subTest(version=version):
                text = self.xml.replace('version="8.5.0"', f'version="{version}"', 1)
                self.assert_fails(from_string, text, schema_format=".xml", message=f"version value '{version}'")

    def test_json_version_that_is_not_a_string(self):
        for version in (8.5, None, ["8.5.0"]):
            with self.subTest(version=version):
                text = json.dumps(json.loads(self.json) | {"version": version})
                self.assert_fails(from_string, text, schema_format=".json", message="is not a semantic version")


class TestHeaderWithStandard(LoadCodesBase):
    """The withStandard value of a library file, merged and unmerged, in each of the four formats."""

    FORMS = [
        (schema_format, merged) for schema_format in ("xml", "mediawiki", "json", "tsv") for merged in (True, False)
    ]

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        library = load_schema_version("score_2.2.0")
        cls.texts = {}
        for merged in (True, False):
            cls.texts["xml", merged] = library.get_as_xml_string(save_merged=merged)
            cls.texts["mediawiki", merged] = library.get_as_mediawiki_string(save_merged=merged)
            cls.texts["json", merged] = library.get_as_json_string(save_merged=merged)
            cls.texts["tsv", merged] = library.get_as_dataframes(save_merged=merged)

    def load_with(self, schema_format, merged, with_standard):
        """Load the library with another withStandard value in its header."""
        source = self.texts[schema_format, merged]
        if schema_format == "json":
            data = json.loads(source)
            self.assertEqual(data["withStandard"], "8.5.0")
            data["withStandard"] = with_standard
            return from_string(json.dumps(data), schema_format=".json")
        old, new = 'withStandard="8.5.0"', f'withStandard="{with_standard}"'
        if schema_format == "tsv":
            frames = dict(source)
            struct = frames["Structure"].copy()
            self.assertEqual(struct["Attributes"].str.count(old).sum(), 1)
            struct["Attributes"] = struct["Attributes"].str.replace(old, new, regex=False)
            frames["Structure"] = struct
            return from_dataframes(frames)
        self.assertEqual(source.count(old), 1)
        return from_string(source.replace(old, new), schema_format=f".{schema_format}")

    def test_not_semantic_does_not_load(self):
        for schema_format, merged in self.FORMS:
            for value in ("8.5", "v8.5.0", " 8.5.0 ", ""):
                with self.subTest(format=schema_format, merged=merged, value=value):
                    message = f"withStandard value '{value}' is not a semantic version"
                    self.assert_fails(self.load_with, schema_format, merged, value, message=message)

    def test_json_value_that_is_not_a_string_does_not_load(self):
        for merged in (True, False):
            for value in (8.5, None, ["8.5.0"]):
                with self.subTest(merged=merged, value=value):
                    self.assert_fails(self.load_with, "json", merged, value, message="is not a semantic version")

    def test_semantic_but_not_released(self):
        # A merged file holds its own copy of the standard; an unmerged one needs the partner, which is not found.
        for schema_format, merged in self.FORMS:
            with self.subTest(format=schema_format, merged=merged):
                if merged:
                    self.assertEqual(self.load_with(schema_format, merged, "8.9.0").with_standard, "8.9.0")
                else:
                    message = "Cannot load withStandard schema '8.9.0'"
                    self.assert_fails(self.load_with, schema_format, merged, "8.9.0", message=message)

    def test_partner_too_old_loads_and_is_reported(self):
        for schema_format, merged in self.FORMS:
            with self.subTest(format=schema_format, merged=merged):
                loaded = self.load_with(schema_format, merged, "8.1.0")
                self.assertEqual(loaded.with_standard, "8.1.0")
                if schema_format == "xml":
                    messages = [
                        issue["message"]
                        for issue in loaded.check_compliance()
                        if issue["code"] == HedExceptions.SCHEMA_LIBRARY_INVALID
                    ]
                    self.assertTrue(any("earlier than 8.2.0" in message for message in messages), messages[:3])

    def test_released_partner_loads(self):
        for schema_format, merged in self.FORMS:
            with self.subTest(format=schema_format, merged=merged):
                loaded = self.load_with(schema_format, merged, "8.5.0")
                self.assertEqual((loaded.library, loaded.with_standard), ("score", "8.5.0"))


class TestSections(LoadCodesBase):
    XML_ELEMENTS = {
        "unitModifierDefinitions": True,
        "unitClassDefinitions": True,
        "valueClassDefinitions": True,
        "schemaAttributeDefinitions": True,
        "propertyDefinitions": True,
        "schema": True,
        "prologue": False,
        "epilogue": False,
        "schemaSources": False,
        "schemaPrefixes": False,
        "externalAnnotations": False,
    }

    @staticmethod
    def _without_element(xml, element):
        pattern = re.compile(rf"\s*<{element}>.*?</{element}>|\s*<{element}/>", re.S)
        result, count = pattern.subn("", xml, count=1)
        assert count == 1, element
        return result

    def test_xml_sections(self):
        for element, required in self.XML_ELEMENTS.items():
            with self.subTest(element=element):
                path = self.write("section.xml", self._without_element(self.xml, element))
                if required:
                    self.assert_fails(load_schema, path, message=f"'{element}'")
                    continue
                loaded = load_schema(path)
                self.assertEqual(len(loaded.missing_sections), 1)
                self.assertEqual(_codes(loaded).count(HedExceptions.SCHEMA_SECTION_MISSING), 1)

    def test_xml_section_present_but_empty_loads(self):
        empty = re.sub(
            r"<unitModifierDefinitions>.*?</unitModifierDefinitions>",
            "<unitModifierDefinitions/>",
            self.xml,
            count=1,
            flags=re.S,
        )
        loaded = load_schema(self.write("empty_section.xml", empty))
        self.assertEqual(len(list(loaded.unit_modifiers)), 0)
        self.assertEqual(loaded.missing_sections, [])

    def test_mediawiki_sections(self):
        separators = {
            "'''Unit classes'''": True,
            "'''Unit modifiers'''": True,
            "'''Value classes'''": True,
            "'''Schema attributes'''": True,
            "'''Properties'''": True,
            "!# start schema": True,
            "!# end schema": True,
            "!# end hed": True,
            "'''Prologue'''": False,
            "'''Epilogue'''": False,
        }
        for separator, required in separators.items():
            with self.subTest(separator=separator):
                lines = self.wiki.split("\n")
                start = lines.index(separator)
                end = start + 1
                if not required:
                    # A text section is taken out with its text.
                    while not lines[end].startswith(("'''", "!#")):
                        end += 1
                text = "\n".join(lines[:start] + lines[end:])
                if required:
                    self.assert_fails(from_string, text, schema_format=".mediawiki")
                    continue
                loaded = from_string(text, schema_format=".mediawiki")
                self.assertEqual(loaded.missing_sections, [separator.strip("'").lower()])
                self.assertEqual(_codes(loaded).count(HedExceptions.SCHEMA_SECTION_MISSING), 1)

    def test_mediawiki_text_left_in_a_section_fails(self):
        # Without its separator the epilogue text is read as lines of the Properties section, which cannot be read.
        lines = [line for line in self.wiki.split("\n") if line.strip() != "'''Epilogue'''"]
        self.assert_fails(from_string, "\n".join(lines), schema_format=".mediawiki")

    def test_tsv_prologue_and_epilogue_rows(self):
        for subclass, name in (("HedPrologue", "prologue"), ("HedEpilogue", "epilogue")):
            with self.subTest(section=name):
                frames = self.schema.get_as_dataframes()
                struct = frames["Structure"]
                frames["Structure"] = struct[struct["omn:SubClassOf"] != subclass]
                loaded = from_dataframes(frames)
                self.assertEqual(loaded.missing_sections, [name])

    def test_unmerged_library_section_missing(self):
        library = load_schema_version("score_2.2.0")
        xml = library.get_as_xml_string(save_merged=False)
        self.assert_fails(from_string, self._without_element(xml, "unitClassDefinitions"), schema_format=".xml")
        wiki = library.get_as_mediawiki_string(save_merged=False)
        lines = [line for line in wiki.split("\n") if line.strip() != "'''Unit modifiers'''"]
        self.assert_fails(from_string, "\n".join(lines), schema_format=".mediawiki")
        data = json.loads(library.get_as_json_string(save_merged=False))
        del data["value_classes"]
        self.assert_fails(from_string, json.dumps(data), schema_format=".json", message="'value_classes'")

    def test_writers_write_prologue_and_epilogue(self):
        schema = from_string(self.xml.replace(self._prologue_text(), "", 1), schema_format=".xml")
        schema.epilogue = ""
        self.assertIn("<epilogue", schema.get_as_xml_string())
        self.assertIn("<prologue", schema.get_as_xml_string())
        self.assertEqual(from_string(schema.get_as_xml_string(), schema_format=".xml").missing_sections, [])

    def _prologue_text(self):
        return re.search(r"<prologue>(.*?)</prologue>", self.xml, re.S).group(1)


class TestSectionOrder(LoadCodesBase):
    def test_xml_out_of_order_loads_and_is_reported(self):
        modifiers = re.search(r"\s*<unitModifierDefinitions>.*?</unitModifierDefinitions>", self.xml, re.S).group(0)
        moved = self.xml.replace(modifiers, "", 1).replace("<schema>", modifiers.strip() + "\n<schema>", 1)
        loaded = load_schema(self.write("order.xml", moved))
        self.assertEqual(len(list(loaded.unit_modifiers)), len(list(self.schema.unit_modifiers)))
        messages = [
            i["message"] for i in loaded.check_compliance() if i["code"] == HedExceptions.SCHEMA_SECTION_MISSING
        ]
        # As in MediaWiki, each section found after one it must precede is reported.
        self.assertEqual(len(messages), 2)
        self.assertIn("Found section schema out of order", messages[0])
        self.assertIn("Found section unitClassDefinitions out of order", messages[1])

    def test_xml_in_order_reports_nothing(self):
        self.assertNotIn(
            HedExceptions.SCHEMA_SECTION_MISSING, _codes(load_schema(self.write("in_order.xml", self.xml)))
        )


class TestScriptWithoutVersion(unittest.TestCase):
    def test_empty_schema_version_fails(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.assertEqual(validate_hed_string.main(["Red", "-sv", ""]), 1)
        self.assertIn("SCHEMA_LOAD_FAILED", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
