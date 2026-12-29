"""The checks that compare a version with the released versions.

SCHEMA_PRERELEASE_VERSION_USED: the version of a schema, or of its standard schema partner, is not released.
SCHEMA_DEPRECATION_ERROR: the value of deprecatedFrom is not a released version earlier than the schema.
"""

import json
from pathlib import Path

from hed.errors.error_types import ErrorSeverity
from hed.schema import from_string
from hed.schema.schema_validation.attribute_validators import tag_is_deprecated_check
from tests.schema.util_listing_cache import ListingCacheFixture

CODE = "SCHEMA_PRERELEASE_VERSION_USED"
RELEASED = {"": ["8.5.0", "8.4.0"], "lang": ["1.2.0", "1.1.0"], "newlib": ["1.0.0"], "mylib": []}


class _ReleasedVersionsFixture(ListingCacheFixture):
    """The released versions are those of a local manifest; the local cache is used only when it cannot be read."""

    def setUp(self):
        super().setUp()
        libraries = {
            library: {
                "released": [{"version": version, "file": f"{version}.xml", "sha": "s"} for version in versions],
                "prerelease": [{"version": "9.0.0", "file": "9.0.0.xml", "sha": "s"}],
                "deprecated": [],
            }
            for library, versions in RELEASED.items()
        }
        self.manifest = Path(self.folder, "manifest", "schema_versions.json")
        self.manifest.parent.mkdir()
        self.manifest.write_text(json.dumps({"manifest_format_version": 1, "libraries": libraries}), encoding="utf-8")
        self.hed_cache.set_manifest_url(self.manifest.as_uri())

    def use_missing_manifest(self):
        self.hed_cache.set_manifest_url(Path(self.folder, "missing", "schema_versions.json").as_uri())

    @staticmethod
    def schema(header, tags=()):
        """Return a schema with this header, these tag lines and otherwise empty sections."""
        lines = [f"HED {header}", "'''Prologue'''", "!# start schema", *tags, "!# end schema"]
        sections = ["Unit classes", "Unit modifiers", "Value classes", "Schema attributes", "Properties", "Epilogue"]
        lines += [f"'''{name}'''" for name in sections + ["Sources", "Prefixes", "External annotations"]]
        return from_string("\n".join(lines + ["!# end hed"]), schema_format=".mediawiki")


class TestPrereleaseVersion(_ReleasedVersionsFixture):
    def warnings(self, header):
        """Return the prerelease warnings of a schema with this header."""
        return [issue for issue in self.schema(header).check_compliance() if issue["code"] == CODE]

    def check(self, expected_versions, header):
        """The header gives one warning for each of these versions, in this order."""
        issues = self.warnings(header)
        self.assertEqual([issue["message"].split()[2] for issue in issues], expected_versions, issues)
        self.assertTrue(all(issue["severity"] == ErrorSeverity.WARNING for issue in issues))

    def test_released_versions_have_no_warning(self):
        self.check([], 'version="8.5.0"')
        self.check([], 'version="1.1.0" library="lang" withStandard="8.4.0" unmerged="True"')

    def test_released_version_missing_from_the_cache_has_no_warning(self):
        self.assertEqual(self.hed_cache.get_hed_versions(library_name="newlib"), [])
        self.check([], 'version="1.0.0" library="newlib" withStandard="8.5.0" unmerged="True"')

    def test_unreleased_version(self):
        # Later than every released version, between two of them, earlier than all of them, and a listed prerelease.
        for version in ("99.0.0", "1.1.5", "0.1.0", "9.0.0"):
            with self.subTest(version=version):
                self.check([version], f'version="{version}" library="lang" withStandard="8.5.0" unmerged="True"')
        self.check(["8.4.5"], 'version="8.4.5"')

    def test_unreleased_partner(self):
        for partner in ("99.0.0", "8.4.5"):
            with self.subTest(partner=partner):
                self.check([partner], f'version="1.2.0" library="lang" withStandard="{partner}"')
        self.check(["1.1.5", "99.0.0"], 'version="1.1.5" library="lang" withStandard="99.0.0"')

    def test_library_with_no_released_version(self):
        # The manifest was read, so a copy in the cache does not make the version a released one.
        self.write_local_schema("HED_mylib_1.0.0.xml")
        header = 'version="1.0.0" library="mylib" withStandard="8.5.0" unmerged="True"'
        self.check(["1.0.0"], header)
        self.assertIn("Released versions are: none", self.warnings(header)[0]["message"])

    def test_cache_is_used_when_the_manifest_cannot_be_read(self):
        self.write_local_schema("HED_mylib_1.0.0.xml")
        self.use_missing_manifest()
        self.check([], 'version="1.0.0" library="mylib" withStandard="8.5.0" unmerged="True"')
        self.check(["1.1.5"], 'version="1.1.5" library="lang" withStandard="8.5.0" unmerged="True"')


class TestDeprecatedFromVersion(_ReleasedVersionsFixture):
    def check(self, valid, library, version, deprecated_from):
        """A library of this version accepts, or does not accept, a tag with this deprecatedFrom."""
        header = f'version="{version}" library="{library}" withStandard="8.5.0" unmerged="True"'
        schema = self.schema(header, [f"'''Old-tag''' {{deprecatedFrom={deprecated_from}}}"])
        issues = tag_is_deprecated_check(schema, schema.tags["Old-tag"], "deprecatedFrom")
        self.assertEqual([issue["code"] for issue in issues], [] if valid else ["SCHEMA_DEPRECATION_ERROR"])

    def test_earlier_released_version_is_valid(self):
        self.check(True, "lang", "1.2.0", "1.1.0")
        self.check(True, "lang", "9.0.0", "1.2.0")

    def test_version_of_the_schema_itself_is_invalid(self):
        self.check(False, "lang", "1.2.0", "1.2.0")
        self.check(False, "lang", "9.0.0", "9.0.0")

    def test_later_or_unreleased_version_is_invalid(self):
        self.check(False, "lang", "1.1.0", "1.2.0")
        self.check(False, "lang", "1.2.0", "1.1.5")
        self.check(False, "lang", "1.2.0", "99.0.0")

    def test_released_version_missing_from_the_cache_is_valid(self):
        self.assertEqual(self.hed_cache.get_hed_versions(library_name="newlib"), [])
        self.check(True, "newlib", "2.0.0", "1.0.0")

    def test_cache_is_used_only_when_the_manifest_cannot_be_read(self):
        self.write_local_schema("HED_mylib_1.0.0.xml")
        self.check(False, "mylib", "2.0.0", "1.0.0")
        self.use_missing_manifest()
        self.check(True, "mylib", "2.0.0", "1.0.0")
