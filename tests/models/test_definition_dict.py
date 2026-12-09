import unittest

from hed import HedTag, load_schema_version
from hed.errors import DefinitionErrors, ErrorHandler, ErrorSeverity, ValidationErrors
from hed.models.definition_dict import DefinitionDict
from hed.models.hed_string import HedString
from tests.validator.test_tag_validator_base import TestHedBase

# The nameClass defaults of HED 8.3.0 and later (specification character_sets.json).
NAME_SETS = "letters, digits, hyphen, underscore, nonascii"


class TestDefBase(TestHedBase):
    @classmethod
    def setUpClass(cls):
        cls.hed_schema = load_schema_version("8.4.0")

    def check_def_base(self, test_strings, expected_issues):
        for test_key in test_strings:
            def_dict = DefinitionDict()
            def_dict.add_definitions("(Definition/OkayDef, (White))", self.hed_schema)
            hed_string_obj = HedString(test_strings[test_key], self.hed_schema)
            test_issues = def_dict.check_for_definitions(hed_string_obj)
            issues = [issue for issue in test_issues if issue["severity"] < ErrorSeverity.WARNING]
            expected_params = expected_issues[test_key]
            expected_issue = self.format_errors_fully(ErrorHandler(), hed_string=hed_string_obj, params=expected_params)
            self.assertCountEqual(issues, expected_issue, HedString(test_strings[test_key], self.hed_schema))


class TestDefinitionDict(TestDefBase):
    def_contents_string = "(Item,Red)"
    def_contents_string2 = "(Property, Blue)"
    basic_definition_string = f"(Definition/TestDef,{def_contents_string})"
    label_def_string = "def/TestDef"
    expanded_def_string = f"(Def-expand/TestDef,{def_contents_string})"
    basic_hed_string = "Item/BasicTestTag1,Item/BasicTestTag2"
    basic_hed_string_with_def = f"Item/BasicTestTag1,Item/BasicTestTag2,{label_def_string}"

    placeholder_def_contents = "(Age/#,Event)"
    placeholder_def_string = f"(Definition/TestDefPlaceholder/#,{placeholder_def_contents})"

    def test_check_for_definitions(self):
        def_dict = DefinitionDict()
        original_def_count = len(def_dict.defs)
        hed_string_obj = HedString(self.placeholder_def_string, hed_schema=self.hed_schema)
        def_dict.check_for_definitions(hed_string_obj)
        new_def_count = len(def_dict.defs)
        self.assertGreater(new_def_count, original_def_count)

    def test_check_for_definitions_placeholder(self):
        def_dict = DefinitionDict()
        original_def_count = len(def_dict.defs)
        hed_string_obj = HedString(self.placeholder_def_string, hed_schema=self.hed_schema)
        def_dict.check_for_definitions(hed_string_obj)
        new_def_count = len(def_dict.defs)
        self.assertGreater(new_def_count, original_def_count)

    placeholder_invalid_def_contents = "(Age/#,Item-count/#)"
    placeholder_invalid_def_string = f"(Definition/TestDefPlaceholder/#,{placeholder_invalid_def_contents})"

    def test_identical_duplicate_definitions(self):
        """A repeated definition is accepted when identical and reported when its contents differ."""
        def_dict = DefinitionDict()
        first = HedString("(Definition/Def1, (Item, Red))", self.hed_schema)
        self.assertEqual(def_dict.check_for_definitions(first), [])
        for repeat in [
            "(Definition/Def1, (Item, Red))",
            "(Definition/DEF1, (Red, Item))",
        ]:
            issues = def_dict.check_for_definitions(HedString(repeat, self.hed_schema))
            self.assertEqual(issues, [], repeat)
        self.assertEqual(len(def_dict.defs), 1)
        for differs in [
            "(Definition/Def1, (Item, Blue))",
            "(Definition/Def1, (Item, Red, Blue))",
            "(Definition/Def1/#, (Item, Age/#))",
        ]:
            issues = def_dict.check_for_definitions(HedString(differs, self.hed_schema))
            self.assertEqual([issue["code"] for issue in issues], ["DEFINITION_INVALID"], differs)

    def test_definitions(self):
        test_strings = {
            "noGroupTag": "(Definition/InvalidDef0)",
            "placeholderNoGroupTag": "(Definition/InvalidDef1/#)",
            "placeholderWrongSpot": "(Definition/InvalidDef1#)",
            "twoDefTags": f"(Definition/InvalidDef1,Definition/InvalidDef2,{self.def_contents_string})",
            "twoGroupTags": f"(Definition/InvalidDef1,{self.def_contents_string},{self.def_contents_string2})",
            "extraValidTags": "(Definition/InvalidDefA, Red, Blue)",
            "extraOtherTags": "(Definition/InvalidDef1, Black)",
            "duplicateDef": (f"(Definition/Def1, {self.def_contents_string}), (Definition/Def1, (Green))"),
            "duplicateDef2": (
                f"(Definition/Def1, {self.def_contents_string}), (Definition/Def1/#, {self.placeholder_def_contents})"
            ),
            "defTooManyPlaceholders": self.placeholder_invalid_def_string,
            "invalidPlaceholder": f"(Definition/InvalidDef1/InvalidPlaceholder, {self.def_contents_string})",
            "invalidPlaceholderExtension": f"(Definition/InvalidDef1/this-part-is-not-allowed/#, {self.def_contents_string})",
            "defInGroup": "(Definition/ValidDefName, (Def/OkayDef))",
            "defExpandInGroup": "(Definition/ValidDefName, (Def-expand/OkayDef, (White)))",
            "doublePoundSignPlaceholder": f"(Definition/InvalidDef/##, {self.placeholder_def_contents})",
            "doublePoundSignDiffPlaceholder": "(Definition/InvalidDef/#, (Age/##,Item/TestDef2))",
            "placeholdersWrongSpot": "(Definition/InvalidDef/#, (Age/#,Item/TestDef2))",
        }
        expected_results = {
            "noGroupTag": [],
            "placeholderNoGroupTag": self.format_error(DefinitionErrors.NO_DEFINITION_CONTENTS, "InvalidDef1/#"),
            "placeholderWrongSpot": self.format_error(DefinitionErrors.NO_DEFINITION_CONTENTS, "InvalidDef1#")
            + self.format_error(DefinitionErrors.INVALID_DEFINITION_EXTENSION, tag=0, def_name="InvalidDef1#"),
            "twoDefTags": self.format_error(
                ValidationErrors.HED_RESERVED_TAG_REPEATED,
                "Definition/InvalidDef2",
                "(Definition/InvalidDef1,Definition/InvalidDef2,(Item,Red))",
            ),
            "twoGroupTags": self.format_error(
                ValidationErrors.HED_RESERVED_TAG_GROUP_ERROR,
                "(Definition/InvalidDef1,(Item,Red),(Property,Blue))",
                2,
                ["Definition/InvalidDef1"],
                actual_error=ValidationErrors.DEFINITION_INVALID,
            ),
            "extraValidTags": self.format_error(
                ValidationErrors.HED_TAGS_NOT_ALLOWED, "Red", "(Definition/InvalidDefA,Red,Blue)"
            ),
            "extraOtherTags": self.format_error(
                ValidationErrors.HED_TAGS_NOT_ALLOWED, "Black", "(Definition/InvalidDef1,Black)"
            ),
            "duplicateDef": self.format_error(DefinitionErrors.DUPLICATE_DEFINITION, "Def1"),
            "duplicateDef2": self.format_error(DefinitionErrors.DUPLICATE_DEFINITION, "Def1"),
            "defTooManyPlaceholders": self.format_error(
                DefinitionErrors.WRONG_NUMBER_PLACEHOLDER_TAGS,
                "TestDefPlaceholder",
                expected_count=1,
                tag_list=["Age/#", "Item-count/#"],
            ),
            # The part after the name is not a single '#' (DEFINITION_INVALID l), reported before characters.
            "invalidPlaceholderExtension": self.format_error(
                DefinitionErrors.INVALID_DEFINITION_EXTENSION, tag=0, def_name="InvalidDef1"
            ),
            # The part after the name is not a single '#' (DEFINITION_INVALID l), reported before characters.
            "invalidPlaceholder": self.format_error(
                DefinitionErrors.INVALID_DEFINITION_EXTENSION, tag=0, def_name="InvalidDef1"
            ),
            "defInGroup": self.format_error(
                DefinitionErrors.DEF_TAG_IN_DEFINITION,
                tag=HedTag("Def/OkayDef", self.hed_schema),
                def_name="ValidDefName",
            ),
            "defExpandInGroup": self.format_error(
                DefinitionErrors.DEF_TAG_IN_DEFINITION,
                tag=HedTag("Def-expand/OkayDef", self.hed_schema),
                def_name="ValidDefName",
            ),
            "doublePoundSignPlaceholder": self.format_error(
                DefinitionErrors.INVALID_DEFINITION_EXTENSION, tag=0, def_name="InvalidDef"
            ),
            # A '#' that is not the whole value is PLACEHOLDER_INVALID (reason f), found before the count of
            # placeholder tags is checked.
            "doublePoundSignDiffPlaceholder": self.format_error(
                ValidationErrors.INVALID_TAG_CHARACTER,
                tag=1,
                index_in_tag=4,
                index_in_tag_end=5,
                actual_error=ValidationErrors.PLACEHOLDER_INVALID,
            ),
            "placeholdersWrongSpot": [],
        }

        self.check_def_base(test_strings, expected_results)

    def test_expand_defs(self):
        test_strings = {
            1: "Def/TestDefPlaceholder/2471,Event",
            2: "Event,(Def/TestDefPlaceholder/2471,Event)",
            3: "Def-expand/TestDefPlaceholder/2471,(Age/2471,Item/TestDef2),Event",
        }

        expected_results = {
            1: "(Def-expand/TestDefPlaceholder/2471,(Age/2471,Item/TestDef2)),Event",
            2: "Event,((Def-expand/TestDefPlaceholder/2471,(Age/2471,Item/TestDef2)),Event)",
            # this one shouldn't change as it doesn't have a parent
            3: "Def-expand/TestDefPlaceholder/2471,(Age/2471,Item/TestDef2),Event",
        }
        def_dict = DefinitionDict()
        definition_string = "(Definition/TestDefPlaceholder/#,(Age/#,Item/TestDef2))"
        def_dict.check_for_definitions(HedString(definition_string, hed_schema=self.hed_schema))
        for key, test_string in test_strings.items():
            hed_string = HedString(test_string, hed_schema=self.hed_schema, def_dict=def_dict)
            hed_string.expand_defs()
            self.assertEqual(str(hed_string), expected_results[key])

    def test_altering_definition_contents(self):
        def_dict = DefinitionDict("(Definition/DefName, (Event, Action))", self.hed_schema)
        hed_string1 = HedString("Def/DefName", self.hed_schema, def_dict)
        hed_string2 = HedString("Def/DefName", self.hed_schema, def_dict)
        hed_string1.expand_defs()
        hed_string2.expand_defs()
        hed_string1.remove([hed_string1.get_all_tags()[2]])

        self.assertNotEqual(hed_string1, hed_string2)

    def test_add_definition(self):
        # Bad input string
        def_dict = DefinitionDict()
        def_dict.add_definitions("(Definition/testdefplaceholder,(Acceleration/#,Item/TestDef2,Red))", self.hed_schema)
        self.assertEqual(len(def_dict.issues), 2)
        errors = [issue for issue in def_dict.issues if issue["severity"] < ErrorSeverity.WARNING]
        self.assertEqual(len(errors), 1)
        self.assertEqual(len(def_dict.defs), 0)

        # Good input string
        def_dict2 = DefinitionDict()
        def_dict2.add_definitions(
            "(Definition/testdefplaceholder/#,(Acceleration/#,Item/TestDef2, Red))", self.hed_schema
        )
        self.assertEqual(len(def_dict2.issues), 1)
        self.assertEqual(len(def_dict2.defs), 1)


class TestDefinitionDictInput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hed_schema = load_schema_version("8.4.0")

    def test_nested_list_keeps_every_issue(self):
        defs = DefinitionDict([["(Definition/B, (Blechx))", "(Definition/A, (Red))"]], self.hed_schema)
        self.assertEqual(sorted(defs.defs), ["a"])
        self.assertEqual([issue["code"] for issue in defs.issues], [ValidationErrors.TAG_INVALID])

    def test_bad_type_names_the_item(self):
        with self.assertRaises(TypeError) as context:
            DefinitionDict([5], self.hed_schema)
        self.assertIn("int", str(context.exception))

    def test_merged_dictionary_that_differs_is_definition_invalid(self):
        # A definition dictionary merged into another: differing contents get the same code as in one string.
        first = DefinitionDict("(Definition/MyColor, (Blue, Square))", self.hed_schema)
        same = DefinitionDict("(Definition/mycolor, (Square, Blue))", self.hed_schema)
        merged = DefinitionDict([first, same], self.hed_schema)
        self.assertEqual(merged.issues, [])

        different = DefinitionDict("(Definition/MyColor, (Red, Square))", self.hed_schema)
        merged = DefinitionDict([first, different], self.hed_schema)
        self.assertEqual([issue["code"] for issue in merged.issues], [ValidationErrors.DEFINITION_INVALID])
        self.assertIn("mycolor", merged.issues[0]["message"].casefold())

        in_one_string = DefinitionDict(
            ["(Definition/MyColor, (Blue, Square))", "(Definition/MyColor, (Red, Square))"], self.hed_schema
        )
        self.assertEqual([issue["code"] for issue in in_one_string.issues], [ValidationErrors.DEFINITION_INVALID])

    def test_def_inside_definition_is_definition_invalid(self):
        # DEFINITION_INVALID (c), specification Appendix B: whether or not the Def names a known definition.
        known = "(Definition/MyColor, (Label/Pie))"
        for contents in [
            "(Red, Def/MyColor)",
            "(Red, Def/Unknown)",
            "(Red, (Def-expand/MyColor, (Label/Pie)))",
            "(Red, (Def-expand/Unknown, (Label/Pie)))",
            "(Red, Def/MyColor/3)",
        ]:
            for strings in ([f"(Definition/Blech, {contents})"], [known, f"(Definition/Blech, {contents})"]):
                with self.subTest(strings=strings):
                    def_dict = DefinitionDict(strings, self.hed_schema)
                    self.assertEqual(
                        [issue["code"] for issue in def_dict.issues], [ValidationErrors.DEFINITION_INVALID]
                    )
                    self.assertNotIn("blech", def_dict.defs)

    def test_def_inside_definition_is_reported_by_the_string_validator(self):
        # The same single DEFINITION_INVALID when the string is validated directly, with definitions allowed.
        from hed import HedString
        from hed.validator import HedValidator

        known = DefinitionDict(["(Definition/MyColor, (Label/Pie))"], self.hed_schema)
        for contents in ["(Red, Def/MyColor)", "(Red, Def/Unknown)", "(Red, (Def-expand/MyColor, (Label/Pie)))"]:
            with self.subTest(contents=contents):
                validator = HedValidator(self.hed_schema, def_dicts=known, definitions_allowed=True)
                issues = validator.validate(HedString(f"(Definition/Blech, {contents})", self.hed_schema), False)
                self.assertEqual([issue["code"] for issue in issues], [ValidationErrors.DEFINITION_INVALID])


if __name__ == "__main__":
    unittest.main()
