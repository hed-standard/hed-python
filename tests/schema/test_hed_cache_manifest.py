"""Tests of the manifest path of cache_xml_versions() and get_available_hed_versions() (issue #1363).

No test reaches the network. Listings and manifests at https URLs are served from fresh entries in
the listing cache (see tests/schema/util_listing_cache.py). A custom manifest, a mirror's schema files
and a custom REST source are real files in a temporary folder, read through file:// URLs. Entries of
the default manifest carry the git blob SHA-1 of a schema bundled with hedtools, which
cache_xml_versions() seeds into the cache first, so a matching file is found and nothing is fetched.
"""

import json
import os
import shutil
import tempfile
import unittest
import warnings
from pathlib import Path

from hed.schema.schema_version_manifest import MANIFEST_FILE, MANIFEST_URL
from tests.schema.util_listing_cache import ListingCacheFixture

FORK_MANIFEST_URL = "https://raw.githubusercontent.com/example/hed-schemas/main/schema_versions.json"
NO_MATCH_SHA = "0" * 40  # matches no file, so the schema must be fetched from its URL


def _entry(version, file, sha):
    return {"version": version, "file": file, "sha": sha, "date": "d"}


def _manifest(libraries, format_version=1):
    return {"manifest_format_version": format_version, "repo_commit": "c0ffee", "libraries": libraries}


UNSUPPORTED_MANIFEST = _manifest({}, format_version=2)


class _ManifestFixture(ListingCacheFixture):
    """The listing-cache fixture, plus bundled schema SHA-1s and a temporary folder for file:// sources."""

    def setUp(self):
        super().setUp()
        self._source = tempfile.TemporaryDirectory()
        self.source = self._source.name

    def tearDown(self):
        self._source.cleanup()
        super().tearDown()

    def bundled_sha(self, filename):
        return self.hed_cache._calculate_sha1(os.path.join(self.hed_cache.INSTALLED_CACHE_LOCATION, filename))

    def default_manifest(self):
        """A manifest whose released entries all match bundled schemas."""
        return _manifest(
            {
                "": {
                    "released": [
                        _entry("8.4.0", "standard_schema/hedxml/HED8.4.0.xml", self.bundled_sha("HED8.4.0.xml"))
                    ],
                    "prerelease": [],
                    "deprecated": [],
                },
                "score": {
                    "released": [
                        _entry(
                            "2.1.0",
                            "library_schemas/score/hedxml/HED_score_2.1.0.xml",
                            self.bundled_sha("HED_score_2.1.0.xml"),
                        )
                    ],
                    "prerelease": [],
                    "deprecated": [],
                },
            }
        )

    def write_source_file(self, relative_path, text):
        path = Path(self.source, relative_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path.as_uri()

    def cache_path(self, relative_path):
        return os.path.join(self.folder, relative_path)

    def assert_cached(self, relative_path, text):
        path = self.cache_path(relative_path)
        self.assertTrue(os.path.isfile(path), f"{relative_path} should be in the cache")
        with open(path, encoding="utf-8") as f:
            self.assertIn(text, f.read())

    def assert_not_cached(self, relative_path):
        self.assertFalse(os.path.exists(self.cache_path(relative_path)), f"{relative_path} should not be cached")

    def default_rest_listings(self):
        """REST listings of hed-standard, at the default URLs, that differ from every manifest here."""
        base_url = self.hed_cache.DEFAULT_HED_LIST_VERSIONS_URL
        library_url = self.hed_cache.LIBRARY_HED_URL
        return {
            base_url + "/hedxml": [
                {"type": "file", "name": "HED8.2.0.xml", "sha": NO_MATCH_SHA, "download_url": "https://x/HED8.2.0.xml"}
            ],
            base_url + "/prerelease": [],
            library_url: [{"type": "dir", "name": "score"}],
            library_url + "/score/hedxml": [
                {
                    "type": "file",
                    "name": "HED_score_1.0.0.xml",
                    "sha": NO_MATCH_SHA,
                    "download_url": "https://x/HED_score_1.0.0.xml",
                }
            ],
            library_url + "/score/prerelease": [],
        }


class _RestDownloadFixture(_ManifestFixture):
    """REST listings of hed-standard whose standard schema 8.7.0 is fetched from a file:// URL.

    HED8.7.0.xml appears in the cache only if cache_xml_versions() used the REST crawl.
    """

    def rest_listings_with_download(self):
        schema_url = self.write_source_file("rest/HED8.7.0.xml", "<HED from-rest='8.7.0'/>")
        base_url = self.hed_cache.DEFAULT_HED_LIST_VERSIONS_URL
        return {
            base_url + "/hedxml": [
                {"type": "file", "name": "HED8.7.0.xml", "sha": NO_MATCH_SHA, "download_url": schema_url}
            ],
            base_url + "/prerelease": [],
            self.hed_cache.LIBRARY_HED_URL: [],
        }


class TestDefaultManifest(_ManifestFixture):
    """With no arguments, both functions read the default manifest and never crawl the REST API."""

    def setUp(self):
        super().setUp()
        manifest = self.default_manifest()
        # A prerelease whose file is already in the cache, and a deprecated version that would have
        # to be fetched from GitHub (and fail without the network) if it were ever selected.
        os.makedirs(self.cache_path("prerelease"))
        shutil.copy(
            os.path.join(self.hed_cache.INSTALLED_CACHE_LOCATION, "HED8.5.0.xml"),
            self.cache_path("prerelease/HED8.6.0.xml"),
        )
        manifest["libraries"][""]["prerelease"] = [
            _entry("8.6.0", "standard_schema/prerelease/HED8.6.0.xml", self.bundled_sha("HED8.5.0.xml"))
        ]
        manifest["libraries"][""]["deprecated"] = [
            _entry("7.9.9", "standard_schema/hedxml/deprecated/HED7.9.9.xml", NO_MATCH_SHA)
        ]
        self.write_listings({MANIFEST_URL: manifest})

    def test_cache_xml_versions_uses_the_manifest(self):
        self.assertEqual(self.hed_cache.cache_xml_versions(), 0)
        self.assertTrue(os.path.isfile(self.cache_path("last_update.txt")))
        self.assertEqual(set(self.read_listings()), {MANIFEST_URL})

    def test_deprecated_versions_are_not_cached(self):
        self.assertEqual(self.hed_cache.cache_xml_versions(), 0)
        self.assert_not_cached("HED7.9.9.xml")
        self.assert_not_cached("prerelease/HED7.9.9.xml")

    def test_get_available_hed_versions_uses_the_manifest(self):
        self.assertEqual(self.hed_cache.get_available_hed_versions(check_prerelease=True), ["8.6.0", "8.4.0"])
        self.assertEqual(
            self.hed_cache.get_available_hed_versions(library_name="all"), {None: ["8.4.0"], "score": ["2.1.0"]}
        )
        self.assertEqual(set(self.read_listings()), {MANIFEST_URL})


class TestDefaultManifestFallsBackToRest(_RestDownloadFixture):
    """When the default manifest cannot be used, the REST listings of hed-standard answer."""

    def check_rest_answer(self):
        self.assertEqual(self.hed_cache.get_available_hed_versions(), ["8.2.0"])
        self.assertEqual(
            self.hed_cache.get_available_hed_versions(library_name="all"), {None: ["8.2.0"], "score": ["1.0.0"]}
        )
        self.assertEqual(self.hed_cache._available_hed_versions(), (["8.2.0"], False))

    def test_unsupported_default_manifest(self):
        self.write_listings({MANIFEST_URL: UNSUPPORTED_MANIFEST} | self.default_rest_listings())
        self.check_rest_answer()

    def test_unreadable_default_manifest(self):
        self.write_listings({MANIFEST_URL: None} | self.default_rest_listings())
        self.check_rest_answer()

    def test_cache_xml_versions_uses_rest_for_unsupported_default_manifest(self):
        self.write_listings({MANIFEST_URL: UNSUPPORTED_MANIFEST} | self.rest_listings_with_download())
        self.assertEqual(self.hed_cache.cache_xml_versions(), 0)
        self.assert_cached("HED8.7.0.xml", "from-rest='8.7.0'")

    def test_cache_xml_versions_uses_rest_for_unreadable_default_manifest(self):
        self.write_listings({MANIFEST_URL: None} | self.rest_listings_with_download())
        self.assertEqual(self.hed_cache.cache_xml_versions(), 0)
        self.assert_cached("HED8.7.0.xml", "from-rest='8.7.0'")

    def test_cache_xml_versions_fails_when_rest_listing_fails(self):
        listings = {MANIFEST_URL: None} | self.rest_listings_with_download()
        listings[self.hed_cache.LIBRARY_HED_URL] = None
        self.write_listings(listings)
        self.assertEqual(self.hed_cache.cache_xml_versions(), -1)
        self.assertFalse(os.path.exists(self.cache_path("last_update.txt")))


class TestCustomManifest(_ManifestFixture):
    """A custom manifest_url is read instead of the default, and schema files come from its mirror."""

    def setUp(self):
        super().setUp()
        testlib = "library_schemas/testlib"
        self.mirror_manifest = _manifest(
            {
                "": {
                    "released": [
                        _entry("8.4.0", "standard_schema/hedxml/HED8.4.0.xml", self.bundled_sha("HED8.4.0.xml"))
                    ],
                    "prerelease": [],
                    "deprecated": [],
                },
                "testlib": {
                    "released": [_entry("1.0.0", f"{testlib}/hedxml/HED_testlib_1.0.0.xml", NO_MATCH_SHA)],
                    "prerelease": [_entry("1.1.0", f"{testlib}/prerelease/HED_testlib_1.1.0.xml", NO_MATCH_SHA)],
                    "deprecated": [_entry("0.9.0", f"{testlib}/hedxml/deprecated/HED_testlib_0.9.0.xml", NO_MATCH_SHA)],
                },
            }
        )
        self.mirror_url = self.write_source_file(MANIFEST_FILE, json.dumps(self.mirror_manifest))
        for path in (
            f"{testlib}/hedxml/HED_testlib_1.0.0.xml",
            f"{testlib}/prerelease/HED_testlib_1.1.0.xml",
            f"{testlib}/hedxml/deprecated/HED_testlib_0.9.0.xml",
        ):
            self.write_source_file(path, f"<HED from-mirror='{path}'/>")
        # The default manifest lists a version no other source has; it must never be read.
        self.default = _manifest(
            {"testlib": {"released": [_entry("5.0.0", "x/HED_testlib_5.0.0.xml", NO_MATCH_SHA)], "prerelease": []}}
        )
        self.write_listings({MANIFEST_URL: self.default})

    def assert_default_manifest_untouched(self):
        self.assertEqual(self.read_listings()[MANIFEST_URL]["body"], self.default)

    def test_cache_xml_versions_reads_files_from_the_mirror(self):
        self.assertEqual(self.hed_cache.cache_xml_versions(manifest_url=self.mirror_url), 0)
        self.assert_cached("HED_testlib_1.0.0.xml", "hedxml/HED_testlib_1.0.0.xml")
        self.assert_cached("prerelease/HED_testlib_1.1.0.xml", "prerelease/HED_testlib_1.1.0.xml")
        self.assert_not_cached("HED_testlib_0.9.0.xml")
        self.assert_not_cached("HED_testlib_5.0.0.xml")
        self.assertEqual(self.read_listings()[self.mirror_url]["body"], self.mirror_manifest)
        self.assert_default_manifest_untouched()

    def test_get_available_hed_versions_reads_the_custom_manifest(self):
        get = self.hed_cache.get_available_hed_versions
        self.assertEqual(get(manifest_url=self.mirror_url), ["8.4.0"])
        self.assertEqual(
            get(library_name="testlib", check_prerelease=True, manifest_url=self.mirror_url), ["1.1.0", "1.0.0"]
        )
        self.assertEqual(
            self.hed_cache._available_hed_versions(library_name="testlib", manifest_url=self.mirror_url),
            (["1.0.0"], True),
        )
        self.assert_default_manifest_untouched()

    def test_fork_manifest_on_raw_github(self):
        fork_manifest = self.default_manifest()
        self.write_listings({MANIFEST_URL: self.default, FORK_MANIFEST_URL: fork_manifest})
        self.assertEqual(
            self.hed_cache.get_available_hed_versions(library_name="score", manifest_url=FORK_MANIFEST_URL), ["2.1.0"]
        )
        self.assertEqual(self.hed_cache.cache_xml_versions(manifest_url=FORK_MANIFEST_URL), 0)
        self.assert_default_manifest_untouched()

    def test_names_that_are_not_cache_filenames_are_skipped(self):
        # The cache is a subfolder, so a name that climbs out of it would land in self.folder.
        cache_folder = os.path.join(self.folder, "cache")
        self.write_source_file("unsafe/schema.xml", "<HED from-unsafe-manifest='1'/>")
        manifest = _manifest(
            {
                "": {"released": [_entry("8.4.0/../../escaped", "schema.xml", NO_MATCH_SHA)], "prerelease": []},
                "x/../../escaped": {"released": [_entry("1.0.0", "schema.xml", NO_MATCH_SHA)], "prerelease": []},
                "Upper": {"released": [_entry("1.0.0", "schema.xml", NO_MATCH_SHA)], "prerelease": []},
                "testlib": {"released": [_entry("1.0.0", "schema.xml", NO_MATCH_SHA)], "prerelease": []},
            }
        )
        manifest_url = self.write_source_file("unsafe/" + MANIFEST_FILE, json.dumps(manifest))
        self.assertEqual(self.hed_cache.cache_xml_versions(cache_folder=cache_folder, manifest_url=manifest_url), 0)
        self.assertEqual([name for name in os.listdir(self.folder) if "escaped" in name], [])
        self.assertFalse(os.path.exists(os.path.join(cache_folder, "HED_Upper_1.0.0.xml")))
        with open(os.path.join(cache_folder, "HED_testlib_1.0.0.xml"), encoding="utf-8") as f:
            self.assertIn("from-unsafe-manifest", f.read())

    def test_listing_entry_is_reused_by_cache_xml_versions(self):
        self.assertEqual(self.hed_cache.get_available_hed_versions(manifest_url=self.mirror_url), ["8.4.0"])
        os.remove(os.path.join(self.source, MANIFEST_FILE))  # only the listing-cache entry is left
        self.assertEqual(self.hed_cache.cache_xml_versions(manifest_url=self.mirror_url), 0)
        self.assert_cached("HED_testlib_1.0.0.xml", "hedxml/HED_testlib_1.0.0.xml")


class TestCustomManifestHasNoRestFallback(_RestDownloadFixture):
    """A custom manifest that cannot be used ends the call; hed-standard's REST listings are not used."""

    def check_no_answer(self, manifest_url):
        self.assertEqual(self.hed_cache.get_available_hed_versions(manifest_url=manifest_url), [])
        self.assertEqual(self.hed_cache.get_available_hed_versions(library_name="all", manifest_url=manifest_url), {})
        self.assertEqual(self.hed_cache.get_available_hed_versions(library_name="score", manifest_url=manifest_url), [])
        self.assertEqual(self.hed_cache._available_hed_versions(manifest_url=manifest_url), ([], False))

    def test_unreadable_custom_manifest_lists_nothing(self):
        self.write_listings({FORK_MANIFEST_URL: None} | self.default_rest_listings())
        self.check_no_answer(FORK_MANIFEST_URL)

    def test_unsupported_custom_manifest_lists_nothing(self):
        self.write_listings({FORK_MANIFEST_URL: UNSUPPORTED_MANIFEST} | self.default_rest_listings())
        self.check_no_answer(FORK_MANIFEST_URL)

    def test_missing_custom_manifest_file_lists_nothing(self):
        self.write_listings(self.default_rest_listings())
        self.check_no_answer(Path(self.source, MANIFEST_FILE).as_uri())

    def test_cache_xml_versions_fails_for_unreadable_custom_manifest(self):
        self.write_listings(self.rest_listings_with_download())
        missing_url = Path(self.source, MANIFEST_FILE).as_uri()
        self.assertEqual(self.hed_cache.cache_xml_versions(manifest_url=missing_url), -1)
        self.assertFalse(os.path.exists(self.cache_path("last_update.txt")))
        self.assertIsNone(self.read_listings()[missing_url]["body"])
        self.assert_not_cached("HED8.7.0.xml")

    def test_cache_xml_versions_fails_for_unsupported_custom_manifest(self):
        self.write_listings(self.rest_listings_with_download())
        unsupported_url = self.write_source_file(MANIFEST_FILE, json.dumps(UNSUPPORTED_MANIFEST))
        self.assertEqual(self.hed_cache.cache_xml_versions(manifest_url=unsupported_url), -1)
        self.assertFalse(os.path.exists(self.cache_path("last_update.txt")))
        self.assert_not_cached("HED8.7.0.xml")

    def test_cache_xml_versions_fails_for_unreadable_fork_manifest(self):
        self.write_listings({FORK_MANIFEST_URL: None} | self.rest_listings_with_download())
        self.assertEqual(self.hed_cache.cache_xml_versions(manifest_url=FORK_MANIFEST_URL), -1)
        self.assert_not_cached("HED8.7.0.xml")


class TestDeprecatedRestArguments(_ManifestFixture):
    """Custom REST arguments skip the manifest, use the REST crawl, and raise DeprecationWarning."""

    def setUp(self):
        super().setUp()
        self.write_listings({MANIFEST_URL: self.default_manifest()})

    def assert_warning_names(self, caught, names):
        message = str(caught.warning)
        for name in ("hed_base_urls", "hed_library_urls", "skip_folders"):
            if name in names:
                self.assertIn(name, message)
            else:
                self.assertNotIn(name, message)
        self.assertIn("2.0.0", message)
        self.assertIn("manifest_url", message)
        self.assertEqual(os.path.normcase(caught.filename), os.path.normcase(__file__))

    def test_cache_xml_versions_with_custom_urls(self):
        schema_url = self.write_source_file("files/HED8.7.0.xml", "<HED from-rest='8.7.0'/>")
        listing = [{"type": "file", "name": "HED8.7.0.xml", "sha": NO_MATCH_SHA, "download_url": schema_url}]
        self.write_source_file("standard/hedxml", json.dumps(listing))
        self.write_source_file("standard/prerelease", "[]")
        standard_url = Path(self.source, "standard").as_uri()

        with self.assertWarns(DeprecationWarning) as caught:
            result = self.hed_cache.cache_xml_versions(hed_base_urls=standard_url, hed_library_urls=())
        self.assertEqual(result, 0)
        self.assert_cached("HED8.7.0.xml", "from-rest='8.7.0'")
        self.assert_warning_names(caught, {"hed_base_urls", "hed_library_urls"})

    def test_get_available_hed_versions_with_custom_urls(self):
        custom_url = "https://example.org/standard"
        listing = [{"type": "file", "name": "HED8.7.0.xml", "sha": NO_MATCH_SHA, "download_url": "https://x"}]
        self.write_listings(
            {MANIFEST_URL: self.default_manifest(), custom_url + "/hedxml": listing, custom_url + "/prerelease": []}
        )
        with self.assertWarns(DeprecationWarning) as caught:
            versions = self.hed_cache.get_available_hed_versions(hed_base_urls=(custom_url,))
        self.assertEqual(versions, ["8.7.0"])
        self.assert_warning_names(caught, {"hed_base_urls"})

    def test_get_available_hed_versions_with_custom_skip_folders(self):
        self.write_listings({MANIFEST_URL: self.default_manifest()} | self.default_rest_listings())
        with self.assertWarns(DeprecationWarning) as caught:
            versions = self.hed_cache.get_available_hed_versions(
                library_name="all", skip_folders=("deprecated", "score")
            )
        self.assertEqual(versions, {None: ["8.2.0"]})
        self.assert_warning_names(caught, {"skip_folders"})

    def test_defaults_do_not_warn(self):
        explicit_defaults = {
            "hed_base_urls": list(self.hed_cache.DEFAULT_URL_LIST),
            "hed_library_urls": list(self.hed_cache.DEFAULT_LIBRARY_URL_LIST),
            "skip_folders": list(self.hed_cache.DEFAULT_SKIP_FOLDERS),
        }
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            self.assertEqual(self.hed_cache.get_available_hed_versions(), ["8.4.0"])
            self.assertEqual(self.hed_cache.get_available_hed_versions(**explicit_defaults), ["8.4.0"])
            self.assertEqual(self.hed_cache.cache_xml_versions(**explicit_defaults), 0)
        self.assertEqual([str(w.message) for w in caught if issubclass(w.category, DeprecationWarning)], [])


if __name__ == "__main__":
    unittest.main()
