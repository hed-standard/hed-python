import unittest

from hed.schema.hed_schema_entry import HedTagEntry


class MockEntry:
    def __init__(self, attributes, parent=None):
        self.attributes = attributes
        self.takes_value_child_entry = False
        self._parent_tag = parent

    _INHERITED_PAST_VALUE_NODES = HedTagEntry._INHERITED_PAST_VALUE_NODES
    _check_inherited_attribute = HedTagEntry._check_inherited_attribute
    _check_inherited_attribute_internal = HedTagEntry._check_inherited_attribute_internal


class TestMockEntry(unittest.TestCase):
    def setUp(self):
        # Test setup
        self.root_entry = MockEntry({"color": "blue", "size": "large", "is_round": False})
        self.child_entry1 = MockEntry({"color": "green", "shape": "circle", "is_round": True}, parent=self.root_entry)
        self.child_entry2 = MockEntry({"size": "medium", "material": "wood", "number": 5}, parent=self.child_entry1)

    def test_check_inherited_attribute(self):
        self.assertEqual(self.child_entry2._check_inherited_attribute("material", return_value=True), "wood")

        # Test attribute present in the parent but not in the current entry, treat_as_string=True
        self.assertEqual(self.child_entry2._check_inherited_attribute("color", return_value=True), "green,blue")

        # Test attribute present in the current entry and in parents, treat_as_string=True
        self.assertEqual(self.child_entry2._check_inherited_attribute("size", return_value=True), "medium,large")

        # Test attribute not present anywhere
        self.assertIsNone(self.child_entry2._check_inherited_attribute("weight", return_value=True))

        # Test attribute present in the current entry but not in parents, no return value
        self.assertTrue(self.child_entry2._check_inherited_attribute("material", return_value=False))

        # Test attribute not present anywhere, no return value
        self.assertFalse(self.child_entry2._check_inherited_attribute("weight", return_value=False))

    def test_check_inherited_attribute_bool(self):
        # Test boolean attribute present in the current entry but not in parents
        self.assertTrue(self.child_entry2._check_inherited_attribute("is_round", return_value=True))

    def test_check_inherited_attribute_numeric(self):
        # Test numeric attribute present only in the current entry
        self.assertEqual(self.child_entry2._check_inherited_attribute("number", return_value=True), 5)


class TestInheritancePastValueNodes(unittest.TestCase):
    """Inherited tag attributes pass a node with a # child, except extensionAllowed (specification 3.2.5)."""

    INHERITED = {
        "tagGroup": True,
        "topLevelTagGroup": True,
        "unique": True,
        "reserved": True,
        "isPartOf": "Event",
        "relatedTag": "Red",
        "suggestedTag": "Blue",
    }

    @classmethod
    def setUpClass(cls):
        from hed.schema import from_string  # noqa: PLC0415

        w = "'''"
        nodes = []
        for attribute, value in [*cls.INHERITED.items(), ("extensionAllowed", True)]:
            setting = attribute if value is True else f"{attribute}={value}"
            name = attribute[0].upper() + attribute[1:]
            nodes += [
                f"{w}{name}-parent{w} <nowiki>{{{setting}}} [A parent with {attribute}.]</nowiki>",
                f"* {name}-valued <nowiki>[A child that takes a value.]</nowiki>",
                "** # <nowiki>{takesValue} [The value.]</nowiki>",
            ]
        lines = [
            'HED version="1.0.0" library="inhtest" withStandard="8.5.0" unmerged="True"',
            f"{w}Prologue{w}",
            "!# start schema",
            *nodes,
            "!# end schema",
            *(f"{w}{section}{w}" for section in ("Unit classes", "Unit modifiers", "Value classes")),
            *(f"{w}{section}{w}" for section in ("Schema attributes", "Properties", "Epilogue")),
            "!# end hed",
        ]
        cls.tags = from_string("\n".join(lines), schema_format=".mediawiki").tags

    def test_inherited_by_the_value_node_and_its_placeholder(self):
        for attribute, expected in self.INHERITED.items():
            name = attribute[0].upper() + attribute[1:]
            for key in (f"{name}-valued", f"{name}-valued/#"):
                with self.subTest(attribute=attribute, tag=key):
                    self.assertEqual(self.tags[key].has_attribute(attribute, return_value=True), expected)

    def test_extension_allowed_stops_at_the_value_node(self):
        for key in ("ExtensionAllowed-valued", "ExtensionAllowed-valued/#"):
            with self.subTest(tag=key):
                self.assertFalse(self.tags[key].has_attribute("extensionAllowed"))
