import copy
import unittest

from hed import load_schema_version
from hed.schema import HedKey, hed_schema_constants
from hed.schema.schema_validation.hed_id_validator import HedIDValidator
from tests.schema.util_test_schemas import load_test_schema

# tests needed:
# 1. Verify HED id(HARDEST, MAY SKIP)
# 4. Json tests


class Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hed_schema = load_schema_version("8.3.0")
        # score is the released library with a version history and a registry entry.
        cls.test_schema = load_schema_version("score_2.1.0")
        cls.hed_schema84 = copy.deepcopy(cls.hed_schema)
        cls.hed_schema84.header_attributes[hed_schema_constants.VERSION_ATTRIBUTE] = "8.4.0"

    def test_constructor(self):
        id_validator = HedIDValidator(self.hed_schema)

        self.assertTrue(id_validator._previous_schemas[""])
        self.assertTrue(id_validator.library_data[""])
        self.assertEqual(id_validator._previous_schemas[""].version_number, "8.2.0")

        id_validator = HedIDValidator(self.test_schema)

        self.assertTrue(id_validator._previous_schemas[""])
        self.assertTrue(id_validator.library_data[""])
        self.assertTrue(id_validator._previous_schemas["score"])
        self.assertEqual(id_validator.library_data["score"]["id_range"], [40000, 59999])
        self.assertEqual(id_validator._previous_schemas["score"].version_number, "2.0.0")
        self.assertEqual(id_validator._previous_schemas[""].version_number, "8.3.0")

        # A library with no published history and no registry entry (a hed-tests test schema).
        id_validator = HedIDValidator(load_test_schema("testconflict_2.1.0"))
        self.assertNotIn("testconflict", id_validator._previous_schemas)
        self.assertEqual(id_validator.library_data.get("testconflict"), None)

    def test_get_previous_version(self):
        self.assertEqual(HedIDValidator._get_previous_version("8.3.0", ""), "8.2.0")
        self.assertEqual(HedIDValidator._get_previous_version("8.2.0", ""), "8.1.0")
        self.assertEqual(HedIDValidator._get_previous_version("8.0.0", ""), None)
        self.assertEqual(HedIDValidator._get_previous_version("2.1.0", "score"), "score_2.0.0")
        # Regression guard: the previous version must come from the full (manifest) version list,
        # not just whatever happens to be in the local cache. This reaches deeper into score's
        # history than the case above, so it fails if the list is ever truncated/incomplete again
        # (the bug that surfaced on a fresh CI runner). score releases: 1.0.0, 1.1.0, 2.0.0, 2.1.0.
        self.assertEqual(HedIDValidator._get_previous_version("1.1.0", "score"), "score_1.0.0")

    def test_verify_tag_id(self):
        event_entry = self.hed_schema84.tags["Event"]
        event_entry.attributes[HedKey.HedID] = "HED_0000000"

        id_validator = HedIDValidator(self.hed_schema84)

        issues = id_validator.verify_tag_id(self.hed_schema84, event_entry, HedKey.HedID)
        self.assertGreater(len(issues), 0)
        messages = [i["message"] for i in issues]
        self.assertTrue(any("It has changed" in m for m in messages))
        self.assertTrue(any("between 10000" in m for m in messages))

    def test_verify_tag_id_invalid_format(self):
        """A non-integer hedId should produce an INVALID format error."""
        schema84 = copy.deepcopy(self.hed_schema)
        schema84.header_attributes[hed_schema_constants.VERSION_ATTRIBUTE] = "8.4.0"
        event_entry = schema84.tags["Event"]
        event_entry.attributes[HedKey.HedID] = "HED_XXXXXXX"

        id_validator = HedIDValidator(schema84)
        issues = id_validator.verify_tag_id(schema84, event_entry, HedKey.HedID)
        self.assertGreater(len(issues), 0)
        self.assertIn("It must be an integer in the format", issues[0]["message"])


class TestUnpartneredLibrary(unittest.TestCase):
    """An unpartnered library's entries carry no inLibrary, so the validator falls back to the schema's library
    name for the previous-version lookup and the id range (PR #1448)."""

    W = "'''"

    @classmethod
    def setUpClass(cls):
        from hed.schema import from_string  # noqa: PLC0415

        w = cls.W
        lines = [
            'HED library="score" version="1.1.0"',
            f"{w}Prologue{w}",
            "!# start schema",
            f"{w}Modulator{w} <nowiki>{{hedId=HED_0045000}}</nowiki>",
            f"{w}Sleep-modulator{w} <nowiki>{{hedId=HED_0012345}}</nowiki>",
            "!# end schema",
            f"{w}Unit classes{w}",
            f"{w}Unit modifiers{w}",
            f"{w}Value classes{w}",
            f"{w}Schema attributes{w}",
            "* hedId <nowiki>{elementProperty, stringRange}</nowiki>",
            f"{w}Properties{w}",
            "* elementProperty",
            "* stringRange",
            f"{w}Epilogue{w}",
            "!# end hed",
        ]
        cls.unpartnered = from_string("\n".join(lines), schema_format=".mediawiki")
        cls.id_validator = HedIDValidator(cls.unpartnered)

    def test_library_name_comes_from_the_schema(self):
        self.assertFalse(self.unpartnered.tags["Modulator"].has_attribute(HedKey.InLibrary))
        self.assertEqual(self.id_validator._previous_schemas["score"].version_number, "1.0.0")
        self.assertEqual(self.id_validator.library_data["score"]["id_range"], [40000, 59999])

    def test_id_in_the_library_range_is_accepted(self):
        entry = self.unpartnered.tags["Modulator"]
        self.assertEqual(self.id_validator.verify_tag_id(self.unpartnered, entry, HedKey.HedID), [])

    def test_id_outside_the_library_range_is_reported(self):
        entry = self.unpartnered.tags["Sleep-modulator"]
        issues = self.id_validator.verify_tag_id(self.unpartnered, entry, HedKey.HedID)
        self.assertEqual(len(issues), 1, issues)
        self.assertIn("between 40000", issues[0]["message"])


class TestRetiredHedId(unittest.TestCase):
    """SCHEMA_HED_ID_INVALID e: a retired hedId is forbidden from the version that retired it."""

    @classmethod
    def setUpClass(cls):
        # HED_0011644 was the hedId of uV; library_data.json lists it as retired, removed_in 8.5.0.
        cls.schema_84 = load_schema_version("8.4.0")
        cls.schema_85 = load_schema_version("8.5.0")

    def test_retired_id_in_the_version_that_removed_it_is_reported(self):
        hed_schema = copy.deepcopy(self.schema_85)
        entry = hed_schema.tags["Event"]
        entry.attributes[HedKey.HedID] = "HED_0011644"
        issues = HedIDValidator(hed_schema).verify_tag_id(hed_schema, entry, HedKey.HedID)
        # Event had another hedId in 8.4.0, so the id has also changed (reason d).
        self.assertEqual([i["code"] for i in issues], ["SCHEMA_HED_ID_INVALID", "SCHEMA_HED_ID_INVALID"])
        self.assertIn("changed from the previous schema version", issues[0]["message"])
        self.assertIn("retired in version 8.5.0 (formerly 'uV')", issues[1]["message"])

    def test_retired_id_before_its_removal_is_accepted(self):
        entry = self.schema_84.units["uV"]
        self.assertEqual(entry.attributes[HedKey.HedID], "HED_0011644")
        issues = HedIDValidator(self.schema_84).verify_tag_id(self.schema_84, entry, HedKey.HedID)
        self.assertEqual(issues, [])

    def test_unretired_id_is_accepted(self):
        entry = self.schema_85.tags["Event"]
        issues = HedIDValidator(self.schema_85).verify_tag_id(self.schema_85, entry, HedKey.HedID)
        self.assertEqual(issues, [])


class TestPreviousVersionSource(unittest.TestCase):
    """_get_previous_version uses the local cache only when the manifest could not be read and REST found nothing."""

    def _previous(self, remote, local, version="2.0.0", library="mylib"):
        from unittest import mock  # noqa: PLC0415

        module = "hed.schema.schema_validation.hed_id_validator"
        with (
            mock.patch(f"{module}._available_hed_versions", return_value=remote),
            mock.patch(f"{module}.get_hed_versions", return_value=local) as get_local,
        ):
            return HedIDValidator._get_previous_version(version, library), get_local.called

    def test_manifest_answer_stands_even_when_empty(self):
        self.assertEqual(self._previous(([], True), ["1.0.0"]), (None, False))

    def test_manifest_versions_are_used(self):
        self.assertEqual(self._previous((["1.5.0", "1.0.0"], True), ["1.0.0"]), ("mylib_1.5.0", False))

    def test_rest_versions_are_used(self):
        self.assertEqual(self._previous((["1.5.0", "1.0.0"], False), ["1.0.0"]), ("mylib_1.5.0", False))

    def test_local_cache_used_when_nothing_remote_answered(self):
        self.assertEqual(self._previous(([], False), ["1.0.0"]), ("mylib_1.0.0", True))


class TestAvailableVersionsSource(unittest.TestCase):
    """_available_hed_versions says whether the manifest answered; get_available_hed_versions is unchanged."""

    MANIFEST = {
        "manifest_format_version": 1,
        "libraries": {
            "": {"released": [{"version": "8.4.0", "file": "f", "sha": "s"}], "prerelease": [], "deprecated": []},
            "mylib": {"released": [], "prerelease": [{"version": "1.0.0", "file": "f", "sha": "s"}], "deprecated": []},
        },
    }

    def _call(self, fetch, library_name):
        import tempfile  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415

        from hed.schema import hed_cache  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(hed_cache, "_get_json_with_etag", fetch):
            both = hed_cache._available_hed_versions(library_name=library_name, cache_folder=folder)
            public = hed_cache.get_available_hed_versions(library_name=library_name, cache_folder=folder)
        return both, public

    def test_manifest_read_with_no_released_versions(self):
        both, public = self._call(lambda *args, **kwargs: self.MANIFEST, "mylib")
        self.assertEqual(both, ([], True))
        self.assertEqual(public, [])

    def test_manifest_read_with_versions(self):
        both, public = self._call(lambda *args, **kwargs: self.MANIFEST, None)
        self.assertEqual(both, (["8.4.0"], True))
        self.assertEqual(public, ["8.4.0"])

    def test_nothing_reachable(self):
        def unreachable(*args, **kwargs):
            raise OSError("unreachable")

        both, public = self._call(unreachable, "mylib")
        self.assertEqual(both, ([], False))
        self.assertEqual(public, [])
