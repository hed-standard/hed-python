import json
import math
import os
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import URLError

from semantic_version import Version

from hed import schema
from hed.errors import HedExceptions, HedFileError
from hed.errors.error_types import SchemaErrors
from hed.schema import (
    HedKey,
    HedSchema,
    HedSchemaGroup,
    HedSectionKey,
    hed_cache,
    load_schema,
    load_schema_version,
    schema_version_manifest,
)
from hed.schema.hed_schema_io import _load_schema_version, from_string, parse_version_list
from tests.schema.schema_test_helpers import get_temp_filename, make_xml_folder, with_temp_file
from tests.schema.util_test_schemas import TEST_SCHEMAS_DIR, load_test_schema, test_schemas_available


def _assert_valid_sorted_versions(test_case, versions):
    """Assert every entry is a valid semver string and the list is sorted newest-first.

    Deliberately avoids pinning to any specific version number (e.g. "8.2.0") - upstream can
    prune or add versions at any time, and that shouldn't make this assertion fail as long as
    get_available_hed_versions() is still returning well-formed, correctly ordered data.
    """
    test_case.assertTrue(versions, "expected at least one version")
    for version in versions:
        try:
            Version(version)
        except ValueError:
            test_case.fail(f"{version!r} is not a valid semver string")
    test_case.assertEqual(
        versions,
        sorted(versions, key=Version, reverse=True),
        "versions should be sorted newest-first",
    )


# todo: speed up these tests
class TestHedSchema(unittest.TestCase):
    def test_load_schema_invalid_parameters(self):
        bad_filename = "this_is_not_a_real_file.xml"
        with self.assertRaises(HedFileError):
            load_schema(bad_filename)

        bad_filename = "https://github.com/hed-standard/hed-python/bad_url.xml"
        with self.assertRaises(HedFileError):
            load_schema(bad_filename)

    def test_load_schema_name(self):
        schema_path = os.path.join(os.path.dirname(schema.__file__), "schema_data", "HED8.2.0.xml")

        hed_schema = load_schema(schema_path, schema_namespace="testspace", name="Test Name")
        self.assertEqual(hed_schema.schema_namespace, "testspace:")
        self.assertEqual(hed_schema.name, "Test Name")

        hed_schema = load_schema(schema_path, schema_namespace="testspace")
        self.assertEqual(hed_schema.schema_namespace, "testspace:")
        self.assertEqual(hed_schema.name, schema_path)

    def test_load_schema_version(self):
        ver1 = "8.0.0"
        schemas1 = load_schema_version(ver1)
        self.assertIsInstance(schemas1, HedSchema, "load_schema_version returns a HedSchema if a string version")
        self.assertEqual(schemas1.version_number, "8.0.0", "load_schema_version has the right version")
        self.assertEqual(schemas1.library, "", "load_schema_version standard schema has no library")
        self.assertEqual(schemas1.name, "8.0.0")
        ver2 = "base:8.0.0"
        schemas2 = load_schema_version(ver2)
        self.assertIsInstance(schemas2, HedSchema, "load_schema_version returns HedSchema version+namespace")
        self.assertEqual(schemas2.version_number, "8.0.0", "load_schema_version has the right version with namespace")
        self.assertEqual(schemas2._namespace, "base:", "load_schema_version has the right version with namespace")
        self.assertEqual(schemas2.name, "base:8.0.0")
        ver3 = ["base:8.0.0"]
        schemas3 = load_schema_version(ver3)
        self.assertIsInstance(schemas3, HedSchema, "load_schema_version returns HedSchema version+namespace")
        self.assertEqual(schemas3.version_number, "8.0.0", "load_schema_version has the right version with namespace")
        self.assertEqual(schemas3._namespace, "base:", "load_schema_version has the right version with namespace")
        self.assertEqual(schemas3.name, "base:8.0.0")

    def test_load_schema_version_merged(self):
        # Two hed-tests libraries partnered with the same standard (8.5.0) form one merged schema.
        ver4 = ["testconflict_2.1.0", "testclash_1.0.0"]
        schemas3 = load_test_schema(ver4)
        issues = schemas3.check_compliance(check_for_warnings=False)
        self.assertIsInstance(schemas3, HedSchema, "load_schema_version returns HedSchema version+namespace")
        self.assertTrue(schemas3.version_number, "load_schema_version has the right version with namespace")
        self.assertEqual(schemas3.schema_namespace, "", "load_schema_version has the right version with namespace")
        self.assertEqual(schemas3.name, "testconflict_2.1.0,testclash_1.0.0")
        self.assertEqual(schemas3.version, "testconflict_2.1.0,testclash_1.0.0")
        self.assertEqual([issue["code"] for issue in issues], [], f"Got: {issues}")

        # Verify this cannot be saved
        with self.assertRaises(HedFileError):
            schemas3.save_as_mediawiki("filename")

    def test_verify_utf8_dupe(self):
        base_dir = os.path.join(os.path.dirname(__file__), "../data/schema_tests")
        schema_path = os.path.join(base_dir, "schema_utf8_dupe.mediawiki")
        schema = load_schema(schema_path)
        # The fixture is a fragment that defines no reserved tags (SCHEMA_RESERVED_INVALID), not the point here.
        issues = [i for i in schema.check_compliance() if i["code"] != "SCHEMA_RESERVED_INVALID"]
        # This can be 1 or 2, depending on if the "pre-release" warning shows up.
        self.assertTrue(1 <= len(issues) <= 2)

        # Note it finds both of these as a duplicate
        self.assertTrue(schema.get_tag_entry("Wßord"))
        self.assertTrue(schema.get_tag_entry("Wssord"))

    def test_load_schema_version_requires_a_version(self):
        """No schema version is chosen for the caller: a missing or empty version is SCHEMA_LOAD_FAILED."""
        for version in (None, "", "  ", [], [""], "ts:", ["8.5.0", ""], ["ts:8.5.0", "ts:"], "8.5.0,", '[""]', "[]"):
            with self.subTest(version=version):
                with self.assertRaises(HedFileError) as context:
                    load_schema_version(version)
                self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED)
                self.assertIn("A schema version must be given", context.exception.message)
        with self.assertRaises(HedFileError) as context:
            load_schema_version()
        self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED)

    def test_get_hed_versions_includes_bundled_score(self):
        """Score library is bundled with hedtools and must always be locally available.

        get_hed_versions() reads only the local cache and the schema_data/ bundle shipped
        inside the package — no network call is made.  This test therefore never skips:
        if it fails, a required bundled schema has gone missing.
        """
        versions = hed_cache.get_hed_versions(library_name="score")
        self.assertIsInstance(versions, list)
        self.assertTrue(versions, "score library schemas must always be present in the bundled schema_data")

    def test_get_hed_versions_falls_back_when_dir_has_only_non_xml_files(self):
        """get_hed_versions() must trigger the bundled-schema fallback even when the cache directory
        exists and is non-empty — provided none of the files match the HED XML pattern.

        This is the scenario that occurs when cache_xml_versions() fails after acquiring its lock:
        the directory is created and cache_lock.lock is written, but no XML schemas are downloaded.
        Before the fix, get_hed_versions() treated any non-empty directory as "already populated"
        and skipped the fallback, returning [].
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            # Plant only a lock file — no XML schema files.
            with open(os.path.join(tmp_dir, "cache_lock.lock"), "w") as f:
                f.write("")

            standard_versions = hed_cache.get_hed_versions(tmp_dir)
            self.assertIsInstance(standard_versions, list)
            self.assertTrue(
                standard_versions, "bundled standard schemas must be found even with only a lock file present"
            )

            score_versions = hed_cache.get_hed_versions(tmp_dir, library_name="score")
            self.assertIsInstance(score_versions, list)
            self.assertTrue(score_versions, "bundled score schemas must be found even with only a lock file present")

    def test_cache_xml_versions_seeds_bundled_schemas_on_github_failure(self):
        """cache_xml_versions() must seed the cache with bundled schemas even when the GitHub
        download fails (network error, rate limit, etc.).

        cache_local_versions() is called unconditionally before the CacheLock context, so the
        cache always contains at least the bundled released schemas. A fresh failure entry for the
        manifest in the listing cache makes the manifest unreadable without the network, so the REST
        crawl, which fails here, is used.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            manifest_failure = {
                schema_version_manifest.MANIFEST_URL: {"etag": None, "body": None, "timestamp": time.time()}
            }
            with open(os.path.join(tmp_dir, hed_cache.AVAILABLE_VERSIONS_CACHE_FILENAME), "w") as f:
                json.dump(manifest_failure, f)
            with patch.object(
                hed_cache, "_get_hed_xml_versions_one_library", side_effect=URLError("simulated failure")
            ):
                result = hed_cache.cache_xml_versions(cache_folder=tmp_dir)

            # GitHub download failed — cache_xml_versions returns -1.
            self.assertEqual(result, -1)

            # Bundled schemas must still be present despite the failure.
            cached_files = os.listdir(tmp_dir)
            xml_files = [f for f in cached_files if hed_cache.version_pattern.match(f)]
            self.assertTrue(xml_files, "bundled schemas must be seeded into the cache even when GitHub download fails")

            standard = hed_cache.get_hed_versions(tmp_dir)
            self.assertTrue(standard, "standard schemas must be in cache after failed cache_xml_versions")
            score = hed_cache.get_hed_versions(tmp_dir, library_name="score")
            self.assertTrue(score, "score schemas must be in cache after failed cache_xml_versions")

    def test_get_hed_version_path_downloads_only_requested_version(self):
        """get_hed_version_path must download only the single requested version, never the full catalog.

        The old implementation fell back to cache_xml_versions() (bulk download of every schema).
        The new implementation calls _download_schema_version() which fetches the listing for
        only the relevant library and downloads only the one file.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            # Patch _download_schema_version so we can verify it's called with the right args,
            # and patch cache_xml_versions to fail the test if it's called at all.
            downloaded_calls = []

            def fake_download(xml_version, library_name, cache_folder):
                downloaded_calls.append((xml_version, library_name))
                return None  # simulates GitHub failure; get_hed_version_path returns None

            with patch.object(hed_cache, "_download_schema_version", side_effect=fake_download):
                with patch.object(hed_cache, "cache_xml_versions") as mock_bulk:
                    with patch.object(hed_cache, "HED_CACHE_DIRECTORY", tmp_dir):
                        # Request a version not in the bundle.
                        hed_cache.get_hed_version_path("7.1.1")

            mock_bulk.assert_not_called()
            self.assertEqual(
                downloaded_calls,
                [("7.1.1", None)],
                "Only the requested version should be downloaded, not the full catalog",
            )

    def test_deprecated_library_folder_is_not_fetched(self):
        """cache_xml_versions must never fetch schemas from a library folder named 'deprecated'.

        DEFAULT_SKIP_FOLDERS = ("deprecated",) causes _get_hed_xml_versions_from_url_all_libraries
        to skip any top-level library subfolder with that name.  The test injects a fake GitHub
        listing that includes both 'score' and 'deprecated' library folders, then confirms only
        score-related URLs are ever requested.
        """
        fake_library_listing = [
            {"type": "dir", "name": "score"},
            {"type": "dir", "name": "deprecated"},
            {"type": "dir", "name": "lang"},
        ]
        fetched_library_names = []

        def fake_get_json(url, *args, **kwargs):
            if url == hed_cache.LIBRARY_HED_URL:
                return fake_library_listing
            # Record which library sub-URLs are actually requested.
            for lib in ("score", "deprecated", "lang"):
                if f"/{lib}" in url:
                    fetched_library_names.append(lib)
            return []

        with patch.object(hed_cache, "_get_json_with_etag", side_effect=fake_get_json):
            hed_cache._get_hed_xml_versions_from_url_all_libraries(hed_cache.LIBRARY_HED_URL)

        self.assertNotIn("deprecated", fetched_library_names, "deprecated library folder must never be fetched")
        self.assertIn("score", fetched_library_names, "score library should be fetched")
        self.assertIn("lang", fetched_library_names, "lang library should be fetched")

    def test_deprecated_subfolder_within_hedxml_is_skipped(self):
        """_get_hed_xml_versions_one_folder must silently skip directory entries.

        A deprecated/ subfolder inside hedxml/ (or any other dir entry in the API response)
        is type='dir'.  The function skips all dir entries, so no deprecated schema stored
        inside a subdirectory can ever be downloaded or cached.
        """
        fake_hedxml_listing = [
            {"type": "file", "name": "HED8.4.0.xml", "sha": "abc", "download_url": ""},
            {"type": "dir", "name": "deprecated"},
        ]

        with patch.object(hed_cache, "_get_json_with_etag", return_value=fake_hedxml_listing):
            result = hed_cache._get_hed_xml_versions_one_folder("https://fake-url/hedxml")

        # Standard schema should be found.
        self.assertIn(None, result)
        self.assertIn("8.4.0", result[None])
        # 'deprecated' must not appear as a library key or a version.
        self.assertNotIn("deprecated", result)
        for lib_versions in result.values():
            self.assertNotIn("deprecated", lib_versions)

    def test_get_available_hed_versions_lists_without_downloading(self):
        """get_available_hed_versions() should list real GitHub versions without caching any content."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch.object(hed_cache, "HED_CACHE_DIRECTORY", tmp_dir):
                versions = hed_cache.get_available_hed_versions()
                if not versions:
                    # get_available_hed_versions() degrades gracefully (returns [] rather than
                    # raising) when GitHub is unreachable or rate-limited. This repo's testing
                    # policy is real network calls, not mocks, so rather than mocking around an
                    # outage, treat "nothing came back" as an environment limitation and skip.
                    self.skipTest("GitHub unreachable or rate-limited in this environment")
                self.assertIsInstance(versions, list)
                _assert_valid_sorted_versions(self, versions)

                versions_all = hed_cache.get_available_hed_versions(library_name="all")
                self.assertIsInstance(versions_all, dict)
                self.assertIn(None, versions_all)
                # Library URLs may be independently rate-limited even when standard-schema URLs
                # succeed.  Only assert score-specific things when the data is actually present;
                # don't skip the whole test — the cache-folder check below is unconditional and
                # must always run.
                score_available = "score" in versions_all
                if score_available:
                    _assert_valid_sorted_versions(self, versions_all["score"])

                versions_with_pre = hed_cache.get_available_hed_versions(check_prerelease=True)
                # Only comparable when the library endpoint was also reachable for the baseline call.
                if score_available:
                    self.assertGreaterEqual(len(versions_with_pre), len(versions))

            # This function only lists what's on GitHub - it should never download or cache
            # actual schema content, unlike cache_xml_versions(). It does write one small
            # listing-metadata file (see test_get_available_hed_versions_caches_result below),
            # so check for the absence of schema files rather than an empty directory.
            cached_files = os.listdir(tmp_dir)
            self.assertTrue(
                all(f == hed_cache.AVAILABLE_VERSIONS_CACHE_FILENAME for f in cached_files),
                f"Unexpected files in cache folder: {cached_files}",
            )

    def test_get_available_hed_versions_caches_result(self):
        """A second call within the threshold should reuse the cached listing; force_refresh bypasses it."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch.object(hed_cache, "HED_CACHE_DIRECTORY", tmp_dir):
                versions = hed_cache.get_available_hed_versions()
                if not versions:
                    self.skipTest("GitHub unreachable or rate-limited in this environment")

                cache_filename = os.path.join(tmp_dir, hed_cache.AVAILABLE_VERSIONS_CACHE_FILENAME)
                self.assertTrue(os.path.exists(cache_filename))
                first_write_time = os.path.getmtime(cache_filename)

                # Within the threshold, a second call should reuse the cache (no new write).
                hed_cache.get_available_hed_versions()
                self.assertEqual(os.path.getmtime(cache_filename), first_write_time)

                # force_refresh=True should bypass the cache and query GitHub again.
                hed_cache.get_available_hed_versions(force_refresh=True)
                self.assertGreaterEqual(os.path.getmtime(cache_filename), first_write_time)

    def test_get_available_hed_versions_conditional_request_after_force_refresh(self):
        """force_refresh should still use a stored ETag and return consistent, correct data.

        This can't assert on which HTTP status GitHub actually returned (304 vs 200) without
        mocking, which this repo's testing policy avoids - real GitHub content could change
        between the two calls, however unlikely in a short test run. What it does verify is that
        force_refresh's conditional revalidation path (see _get_json_with_etag()) round-trips
        correctly against the live API: the second call must return a result at least as
        complete as the first, and the cache must still hold exactly one small metadata file
        rather than a growing pile of one-off cache entries.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch.object(hed_cache, "HED_CACHE_DIRECTORY", tmp_dir):
                first = hed_cache.get_available_hed_versions(library_name="all")
                if not first:
                    self.skipTest("GitHub unreachable or rate-limited in this environment")

                cache_filename = os.path.join(tmp_dir, hed_cache.AVAILABLE_VERSIONS_CACHE_FILENAME)
                with open(cache_filename) as f:
                    cache_after_first = json.load(f)
                # Every URL that was actually reached should have picked up an ETag to send on
                # the next conditional request - if GitHub stopped returning ETags, this needs
                # attention, so fail loudly rather than silently losing the optimization.
                self.assertTrue(cache_after_first, "expected at least one cached URL entry")

                second = hed_cache.get_available_hed_versions(library_name="all", force_refresh=True)
                self.assertIsInstance(second, dict)
                self.assertIn(None, second)
                # Should be the same or better (e.g. a release landed between the two calls) -
                # never worse, which would indicate the conditional-request path lost data.
                self.assertGreaterEqual(len(second[None]), len(first[None]))

                self.assertEqual(os.listdir(tmp_dir), [hed_cache.AVAILABLE_VERSIONS_CACHE_FILENAME])

    def test_get_available_hed_versions_skips_unneeded_urls(self):
        """library_name=None or a specific name should skip fetches whose result is unused.

        Verified by inspecting the on-disk per-URL cache afterward (real network calls, no
        mocks, per this repo's testing policy) - it should only ever contain entries for URLs
        that were actually necessary for the requested library_name, never anything extra.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch.object(hed_cache, "HED_CACHE_DIRECTORY", tmp_dir):
                standard_only = hed_cache.get_available_hed_versions(library_name=None)
                if not standard_only:
                    self.skipTest("GitHub unreachable or rate-limited in this environment")

                cache_filename = os.path.join(tmp_dir, hed_cache.AVAILABLE_VERSIONS_CACHE_FILENAME)
                with open(cache_filename) as f:
                    cached_urls = set(json.load(f).keys())
                self.assertTrue(
                    all("library_schemas" not in url for url in cached_urls),
                    f"library_name=None should never touch library URLs, but cached: {cached_urls}",
                )

        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch.object(hed_cache, "HED_CACHE_DIRECTORY", tmp_dir):
                score_only = hed_cache.get_available_hed_versions(library_name="score")
                if not score_only:
                    self.skipTest("GitHub unreachable or rate-limited in this environment")

                cache_filename = os.path.join(tmp_dir, hed_cache.AVAILABLE_VERSIONS_CACHE_FILENAME)
                with open(cache_filename) as f:
                    cached_urls = set(json.load(f).keys())
                self.assertTrue(
                    all("standard_schema" not in url for url in cached_urls),
                    f"library_name='score' should never touch standard-schema URLs, but cached: {cached_urls}",
                )
                library_base = hed_cache.LIBRARY_HED_URL
                # Besides the actual per-library content URLs, the cache also legitimately holds
                # the one unavoidable "list all libraries" URL and, when the manifest fast path
                # runs, the single global manifest URL - both library-neutral, so both are
                # expected regardless of which library_name was requested.
                from hed.schema import schema_version_manifest as _manifest

                non_library_keys = {
                    library_base,
                    _manifest.MANIFEST_URL,
                }
                for url in cached_urls:
                    if url in non_library_keys:
                        continue  # the one unavoidable "list all libraries" call, or the manifest URL
                    # Trailing slash matters here - without it, a hypothetical library named
                    # e.g. "scoreboard" would incorrectly pass a plain startswith(".../score").
                    self.assertTrue(
                        url.startswith(library_base + "/score/"),
                        f"Unexpected library URL fetched while only 'score' was requested: {url}",
                    )

    def test_get_available_hed_versions_degrades_on_malformed_response(self):
        """A GitHub response shaped differently than expected should degrade gracefully.

        GitHub's contents API returns a JSON *object* (file metadata) for a path that's a
        file, rather than the *list* every parser in this module expects for a directory.
        Pointing hed_library_urls at a real file's contents URL reproduces exactly the
        "unexpected response shape" Copilot's review flagged as unhandled - using a real,
        live URL rather than mocking a bad response, per this repo's testing policy.
        """
        real_file_url = hed_cache.DEFAULT_HED_LIST_VERSIONS_URL + "/hedxml/HED8.2.0.xml"
        try:
            with self.assertWarns(DeprecationWarning):
                result = hed_cache.get_available_hed_versions(
                    hed_base_urls=(),
                    hed_library_urls=(real_file_url,),
                    library_name="all",
                )
        except Exception as ex:
            self.fail(f"get_available_hed_versions() should degrade gracefully, not raise: {ex!r}")
        self.assertEqual(result, {})

    def test_get_available_hed_versions_tolerates_corrupted_cache_entry(self):
        """A non-dict per-URL cache entry should degrade to a cache miss, not raise AttributeError.

        Reproduces the exact scenario Copilot's review flagged in _get_json_with_etag(): a
        corrupted cache file, or one written by an older/newer format, could have an entry that
        isn't the expected {"etag", "body", "timestamp"} dict. Hand-writing such an entry for a
        real URL and confirming get_available_hed_versions() still returns real data (rather than
        crashing on cached_entry.get(...)) covers this without mocking any network response.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch.object(hed_cache, "HED_CACHE_DIRECTORY", tmp_dir):
                cache_filename = os.path.join(tmp_dir, hed_cache.AVAILABLE_VERSIONS_CACHE_FILENAME)
                corrupted_url = hed_cache.DEFAULT_HED_LIST_VERSIONS_URL + hed_cache.hedxml_suffix
                with open(cache_filename, "w") as f:
                    json.dump({corrupted_url: "not-a-dict-entry"}, f)

                try:
                    versions = hed_cache.get_available_hed_versions()
                except AttributeError as ex:
                    self.fail(f"A corrupted cache entry should degrade to a cache miss, not raise: {ex!r}")

                if not versions:
                    self.skipTest("GitHub unreachable or rate-limited in this environment")
                _assert_valid_sorted_versions(self, versions)

    def test_get_json_with_etag_retries_failed_entry_despite_large_threshold(self):
        """A recorded failure should be retried well before a very large cache_time_threshold
        would otherwise allow, even though a successful entry is legitimately allowed to be
        reused for that long.

        A caller can pass an arbitrarily large cache_time_threshold, which for a *successful*
        entry is fine. But a *failed* per-URL entry isn't "known good data" - honoring that same
        large threshold for it would mean a transient rate-limit/network error gets silently
        skipped for far longer than the outage that caused it. Uses a real, guaranteed-unreachable
        address (no mocks, per this repo's testing policy) so the "a retry actually happened"
        assertion reflects a genuine second network attempt, not a mocked one - and works
        regardless of whether GitHub itself is reachable in this environment.
        """
        unreachable_url = "http://127.0.0.1:1/this-will-never-respond"
        etag_cache = {}

        with self.assertRaises(URLError):
            hed_cache._get_json_with_etag(unreachable_url, etag_cache, force_refresh=False, cache_time_threshold=0)

        self.assertIn(unreachable_url, etag_cache)
        first_failure_timestamp = etag_cache[unreachable_url]["timestamp"]

        # Simulate the failure having been recorded a while ago - well past
        # AVAILABLE_VERSIONS_TIME_THRESHOLD, but still comfortably inside the large threshold
        # passed below.
        etag_cache[unreachable_url]["timestamp"] = first_failure_timestamp - (
            hed_cache.AVAILABLE_VERSIONS_TIME_THRESHOLD + 30
        )

        with self.assertRaises(URLError):
            hed_cache._get_json_with_etag(
                unreachable_url, etag_cache, force_refresh=False, cache_time_threshold=math.inf
            )

        # If the large threshold had been honored for this failure, tier 1 would have re-raised
        # immediately from the stale cached entry without touching the network again, and the
        # timestamp would still be the artificially backdated one. Seeing a fresh timestamp
        # proves a real retry happened instead.
        self.assertGreater(etag_cache[unreachable_url]["timestamp"], first_failure_timestamp)

    def test_load_schema_version_empty_with_folder_raises(self):
        """An empty version is SCHEMA_LOAD_FAILED even when xml_folder holds schemas."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            # Copy only a library schema into the temp directory (no standard schemas)
            src = os.path.join(
                os.path.dirname(os.path.realpath(__file__)), "../../hed/schema/schema_data/HED_score_1.0.0.xml"
            )
            shutil.copy(src, tmp_dir)

            with self.assertRaises(HedFileError) as context:
                load_schema_version("", xml_folder=tmp_dir)
            self.assertEqual(context.exception.args[0], "SCHEMA_LOAD_FAILED")
            self.assertIn("A schema version must be given", str(context.exception))

    def test_load_and_verify_tags(self):
        # Load 'testconflict' by itself
        conflict = load_test_schema("testconflict_2.1.0")

        # Load 'testclash' by itself
        clash = load_test_schema("testclash_1.0.0")

        # Load both together
        schemas3 = load_test_schema(["testconflict_2.1.0", "testclash_1.0.0"])

        # Extract the tag names from each library
        conflict_tags = set(conflict.tags.all_names.keys())
        clash_tags = set(clash.tags.all_names.keys())
        merged_tags = set(schemas3.tags.all_names.keys())

        # Verify that all tags in both libraries are in the merged library
        for tag in conflict_tags:
            self.assertIn(tag, merged_tags, f"Tag {tag} from testconflict is missing in the merged schema.")

        for tag in clash_tags:
            self.assertIn(tag, merged_tags, f"Tag {tag} from testclash is missing in the merged schema.")

        # Negative test cases
        # Ensure merged_tags is not a subset of either library's tags
        self.assertFalse(
            merged_tags.issubset(conflict_tags), "The merged tags should not be a subset of testconflict tags."
        )
        self.assertFalse(merged_tags.issubset(clash_tags), "The merged tags should not be a subset of testclash tags.")

        # Ensure there are tags that came uniquely from each library
        unique_conflict_tags = conflict_tags - clash_tags
        unique_clash_tags = clash_tags - conflict_tags

        self.assertTrue(
            any(tag in merged_tags for tag in unique_conflict_tags),
            "There should be unique tags from testconflict in the merged schema.",
        )
        self.assertTrue(
            any(tag in merged_tags for tag in unique_clash_tags),
            "There should be unique tags from testclash in the merged schema.",
        )

    def test_load_schema_version_libraries(self):
        ver1 = "score_1.0.0"
        schemas1 = load_schema_version(ver1)
        self.assertIsInstance(schemas1, HedSchema, "load_schema_version returns a HedSchema if a string version")
        self.assertEqual(schemas1.version_number, "1.0.0", "load_schema_version has the right version")
        self.assertEqual(schemas1.library, "score", "load_schema_version works with single library no namespace")
        self.assertEqual(
            schemas1.get_formatted_version(),
            '"score_1.0.0"',
            "load_schema_version gives correct version_string with single library no namespace",
        )

        ver2 = "base:score_1.0.0"
        schemas2 = load_schema_version(ver2)
        self.assertIsInstance(schemas2, HedSchema, "load_schema_version returns HedSchema version+namespace")
        self.assertEqual(schemas2.version_number, "1.0.0", "load_schema_version has the right version with namespace")
        self.assertEqual(schemas2._namespace, "base:", "load_schema_version has the right version with namespace")
        self.assertEqual(
            schemas2.get_formatted_version(),
            '"base:score_1.0.0"',
            "load_schema_version gives correct version_string with single library with namespace",
        )
        self.assertEqual(schemas2.name, "base:score_1.0.0")
        ver3 = ["8.0.0", "sc:score_1.0.0"]
        schemas3 = load_schema_version(ver3)
        self.assertIsInstance(schemas3, HedSchemaGroup, "load_schema_version returns HedSchema version+namespace")
        self.assertIsInstance(schemas3._schemas, dict, "load_schema_version group keeps dictionary of HED versions")
        self.assertEqual(len(schemas3._schemas), 2, "load_schema_version group dictionary is right length")
        self.assertEqual(schemas3.name, "8.0.0,sc:score_1.0.0")
        s = schemas3._schemas[""]
        self.assertEqual(s.version_number, "8.0.0", "load_schema_version has the right version with namespace")
        self.assertEqual(
            schemas3.get_formatted_version(),
            '["8.0.0", "sc:score_1.0.0"]',
            "load_schema_version gives correct version_string with single library with namespace",
        )
        formatted_list = schemas3.get_formatted_version()
        schemas4 = load_schema_version(formatted_list)
        self.assertIsInstance(schemas4, HedSchemaGroup, "load_schema_version returns HedSchema version+namespace")
        self.assertIsInstance(schemas4._schemas, dict, "load_schema_version group keeps dictionary of HED versions")
        self.assertEqual(len(schemas4._schemas), 2, "load_schema_version group dictionary is right length")
        self.assertEqual(
            schemas4.get_formatted_version(),
            '["8.0.0", "sc:score_1.0.0"]',
            "load_schema_version gives correct version_string with multiple prefixes",
        )
        self.assertEqual(schemas4.name, "8.0.0,sc:score_1.0.0")
        s = schemas4._schemas["sc:"]
        self.assertEqual(s.version_number, "1.0.0", "load_schema_version has the right version with namespace")
        with self.assertRaises(KeyError) as context:
            schemas4._schemas["ts:"]
        self.assertEqual(context.exception.args[0], "ts:")

        with self.assertRaises(HedFileError) as context:
            load_schema_version("[Malformed,,json]")

        # Invalid prefix
        with self.assertRaises(HedFileError) as context:
            load_schema_version("sc1:score_1.0.0")

        with self.assertRaises(HedFileError) as context:
            load_schema_version("sc1:")


class TestBundledSchemasInCache(unittest.TestCase):
    """A schema bundled with hedtools wins over any copy in the default cache, and reaches an older cache."""

    STALE_MARKER = "STALE-COPY-MARKER"

    def setUp(self):
        self.saved_cache_folder = hed_cache.HED_CACHE_DIRECTORY
        self.cache = tempfile.mkdtemp()
        schema.set_cache_directory(self.cache)
        _load_schema_version.cache_clear()

    def tearDown(self):
        schema.set_cache_directory(self.saved_cache_folder)
        _load_schema_version.cache_clear()
        shutil.rmtree(self.cache, ignore_errors=True)

    def _bundled(self, name):
        return os.path.join(hed_cache.INSTALLED_CACHE_LOCATION, name)

    def _write_stale_850(self, folder):
        os.makedirs(folder, exist_ok=True)
        with open(self._bundled("HED8.5.0.xml"), encoding="utf-8") as f:
            text = f.read().replace("</prologue>", self.STALE_MARKER + "</prologue>", 1)
        with open(os.path.join(folder, "HED8.5.0.xml"), "w", encoding="utf-8") as f:
            f.write(text)

    def _fill_as_older_release(self):
        # A cache an older hedtools populated: the released standard schemas up to 8.4.0, nothing newer.
        for version in ("8.0.0", "8.1.0", "8.2.0", "8.3.0", "8.4.0"):
            shutil.copy(self._bundled(f"HED{version}.xml"), self.cache)

    def test_stale_prerelease_copy_does_not_shadow_the_release(self):
        self._fill_as_older_release()
        self._write_stale_850(os.path.join(self.cache, "prerelease"))
        loaded = load_schema_version("8.5.0")
        self.assertNotIn(self.STALE_MARKER, loaded.prologue)

    def test_stale_copy_in_cache_root_does_not_shadow_the_release(self):
        self._fill_as_older_release()
        self._write_stale_850(self.cache)
        self.assertEqual(hed_cache.get_hed_version_path("8.5.0"), self._bundled("HED8.5.0.xml"))
        self.assertNotIn(self.STALE_MARKER, load_schema_version("8.5.0").prologue)

    def test_newly_bundled_schemas_reach_an_older_cache(self):
        self._fill_as_older_release()
        self.assertIn("8.5.0", hed_cache.get_hed_versions())
        self.assertIn("2.2.0", hed_cache.get_hed_versions(library_name="score"))
        highest = hed_cache.get_hed_versions()[0]
        self.assertEqual(load_schema_version(highest).version_number, highest)

    def test_custom_folder_keeps_its_own_file(self):
        folder = tempfile.mkdtemp()
        try:
            self._write_stale_850(folder)
            path = hed_cache.get_hed_version_path("8.5.0", local_hed_directory=folder)
            self.assertEqual(path, os.path.join(folder, "HED8.5.0.xml"))
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class TestHedSchemaUnmerged(unittest.TestCase):
    # Verify the HED cache can handle loading unmerged with_standard schemas in case they are ever used
    @classmethod
    def setUpClass(cls):
        hed_cache_dir = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../schema_cache_test_local_unmerged/"
        )
        if os.path.exists(hed_cache_dir) and os.path.isdir(hed_cache_dir):
            shutil.rmtree(hed_cache_dir)
        _load_schema_version.cache_clear()
        cls.hed_cache_dir = hed_cache_dir
        cls.saved_cache_folder = hed_cache.HED_CACHE_DIRECTORY
        schema.set_cache_directory(cls.hed_cache_dir)

        # Copy source as dupe into cache for easily testing dupe detection
        cls.dupe_library_name = "testscoredupe_1.1.0"
        cls.source_library_name = "score_1.1.0"

        for filename in os.listdir(hed_cache.INSTALLED_CACHE_LOCATION):
            final_filename = os.path.join(hed_cache.INSTALLED_CACHE_LOCATION, filename)
            if os.path.isdir(final_filename):
                continue
            loaded_schema = schema.load_schema(final_filename)
            loaded_schema.save_as_xml(os.path.join(cls.hed_cache_dir, filename), save_merged=False)
            if filename == f"HED_{cls.source_library_name}.xml":
                new_filename = f"HED_{cls.dupe_library_name}.xml"
                loaded_schema.save_as_xml(os.path.join(cls.hed_cache_dir, new_filename), save_merged=False)

        # Also copy two hed-tests libraries and their 8.5.0 partner into the cache, saved unmerged, so the
        # merge tests below can load them by version string the way the cache does.
        if test_schemas_available():
            for filename in ("HED8.5.0.xml", "HED_testconflict_2.1.0.xml", "HED_testclash_1.0.0.xml"):
                loaded_schema = schema.load_schema(os.path.join(TEST_SCHEMAS_DIR, filename))
                loaded_schema.save_as_xml(os.path.join(cls.hed_cache_dir, filename), save_merged=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.hed_cache_dir)
        schema.set_cache_directory(cls.saved_cache_folder)
        _load_schema_version.cache_clear()

    def test_load_schema_version(self):
        ver1 = "8.0.0"
        schemas1 = load_schema_version(ver1)
        self.assertIsInstance(schemas1, HedSchema, "load_schema_version returns a HedSchema if a string version")
        self.assertEqual(schemas1.version_number, "8.0.0", "load_schema_version has the right version")
        self.assertEqual(schemas1.library, "", "load_schema_version standard schema has no library")
        ver2 = "base:8.0.0"
        schemas2 = load_schema_version(ver2)
        self.assertIsInstance(schemas2, HedSchema, "load_schema_version returns HedSchema version+namespace")
        self.assertEqual(schemas2.version_number, "8.0.0", "load_schema_version has the right version with namespace")
        self.assertEqual(schemas2._namespace, "base:", "load_schema_version has the right version with namespace")
        ver3 = ["base:8.0.0"]
        schemas3 = load_schema_version(ver3)
        self.assertIsInstance(schemas3, HedSchema, "load_schema_version returns HedSchema version+namespace")
        self.assertEqual(schemas3.version_number, "8.0.0", "load_schema_version has the right version with namespace")
        self.assertEqual(schemas3._namespace, "base:", "load_schema_version has the right version with namespace")

    def test_load_schema_version_merged(self):
        if not test_schemas_available():
            self.skipTest("spec_tests/hed-tests is not checked out")
        ver4 = ["testconflict_2.1.0", "testclash_1.0.0"]
        schemas3 = load_schema_version(ver4)
        issues = schemas3.check_compliance(check_for_warnings=False)
        self.assertIsInstance(schemas3, HedSchema, "load_schema_version returns HedSchema version+namespace")
        self.assertTrue(schemas3.version_number, "load_schema_version has the right version with namespace")
        self.assertEqual(schemas3._namespace, "", "load_schema_version has the right version with namespace")
        self.assertEqual([issue["code"] for issue in issues], [], f"Got: {issues}")

    def test_load_schema_version_merged_duplicates(self):
        # A schema name may appear only once in a namespace group. testscoredupe_1.1.0 is
        # score_1.1.0 under another file name: its header says library=score, version=1.1.0, so it
        # is the same schema listed twice, exactly as listing score_1.1.0 twice is.
        for versions in (["score_1.1.0", "testscoredupe_1.1.0"], ["score_1.1.0", "score_1.1.0"]):
            with self.assertRaises(HedFileError) as context:
                load_schema_version(versions)
            self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED, versions)
            self.assertIn("listed more than once", context.exception.message, versions)

    def test_load_and_verify_tags(self):
        if not test_schemas_available():
            self.skipTest("spec_tests/hed-tests is not checked out")
        # Load 'testconflict' by itself
        conflict = load_schema_version("testconflict_2.1.0")

        # Load 'testclash' by itself
        clash = load_schema_version("testclash_1.0.0")

        # Load both together
        schemas3 = load_schema_version(["testconflict_2.1.0", "testclash_1.0.0"])

        # Extract the tag names from each library
        conflict_tags = set(conflict.tags.all_names.keys())
        clash_tags = set(clash.tags.all_names.keys())
        merged_tags = set(schemas3.tags.all_names.keys())

        # Verify that all tags in both libraries are in the merged library
        for tag in conflict_tags:
            self.assertIn(tag, merged_tags, f"Tag {tag} from testconflict is missing in the merged schema.")

        for tag in clash_tags:
            self.assertIn(tag, merged_tags, f"Tag {tag} from testclash is missing in the merged schema.")

        # Negative test cases
        # Ensure merged_tags is not a subset of either library's tags
        self.assertFalse(
            merged_tags.issubset(conflict_tags), "The merged tags should not be a subset of testconflict tags."
        )
        self.assertFalse(merged_tags.issubset(clash_tags), "The merged tags should not be a subset of testclash tags.")

        # Ensure there are tags that came uniquely from each library
        unique_conflict_tags = conflict_tags - clash_tags
        unique_clash_tags = clash_tags - conflict_tags

        self.assertTrue(
            any(tag in merged_tags for tag in unique_conflict_tags),
            "There should be unique tags from testconflict in the merged schema.",
        )
        self.assertTrue(
            any(tag in merged_tags for tag in unique_clash_tags),
            "There should be unique tags from testclash in the merged schema.",
        )


class TestHedSchemaMerging(unittest.TestCase):
    # Verify all 5 schemas produce the same results
    base_schema_dir = "../data/schema_tests/merge_tests/"

    @classmethod
    def setUpClass(cls):
        cls.full_base_folder = os.path.join(os.path.dirname(os.path.realpath(__file__)), cls.base_schema_dir)

    def _base_merging_test(self, files):
        import filecmp

        loaded_schema = []
        for filename in files:
            loaded_schema.append(load_schema(os.path.join(self.full_base_folder, filename)))
        for save_merged in [True, False]:
            for i in range(len(files) - 1):
                s1 = loaded_schema[i]
                s2 = loaded_schema[i + 1]
                self.assertEqual(s1, s2, "Loaded schemas are not equal.")
                filename1 = get_temp_filename(".xml")
                filename2 = get_temp_filename(".xml")
                try:
                    s1.save_as_xml(filename1, save_merged=save_merged)
                    s2.save_as_xml(filename2, save_merged=save_merged)
                    result = filecmp.cmp(filename1, filename2)

                    # print(i, files[i], s1.filename)
                    # print(files[i+1], s2.filename)
                    self.assertTrue(result, f"Saved xml {files[i]} and {files[i + 1]} are not equal.")
                    reload1 = load_schema(filename1)
                    reload2 = load_schema(filename2)
                    self.assertEqual(reload1, reload2, f"Reloaded xml {files[i]} and {files[i + 1]} are not equal.")
                except Exception as ex:
                    print(ex)
                    self.assertTrue(False)
                finally:
                    os.remove(filename1)
                    os.remove(filename2)

                try:
                    filename1 = get_temp_filename(".mediawiki")
                    filename2 = get_temp_filename(".mediawiki")
                    s1.save_as_mediawiki(filename1, save_merged=save_merged)
                    s2.save_as_mediawiki(filename2, save_merged=save_merged)
                    result = filecmp.cmp(filename1, filename2)
                    self.assertTrue(result, f"Saved wiki {files[i]} and {files[i + 1]} are not equal.")

                    reload1 = load_schema(filename1)
                    reload2 = load_schema(filename2)
                    self.assertEqual(reload1, reload2, f"Reloaded wiki {files[i]} and {files[i + 1]} are not equal.")
                except Exception as ex:
                    print(ex)
                    self.assertTrue(False)
                finally:
                    os.remove(filename1)
                    os.remove(filename2)

                lines1 = s1.get_as_mediawiki_string(save_merged=save_merged)
                lines2 = s2.get_as_mediawiki_string(save_merged=save_merged)
                self.assertEqual(lines1, lines2, f"Mediawiki string {files[i]} and {files[i + 1]} are not equal.")

                lines1 = s1.get_as_xml_string(save_merged=save_merged)
                lines2 = s2.get_as_xml_string(save_merged=save_merged)
                self.assertEqual(lines1, lines2, f"XML string {files[i]} and {files[i + 1]} are not equal.")

    def test_saving_merged(self):
        files = [
            "HED_score_1.1.0.mediawiki",
            "HED_score_unmerged.mediawiki",
            "HED_score_merged.mediawiki",
            "HED_score_merged.xml",
            "HED_score_unmerged.xml",
        ]

        self._base_merging_test(files)

    def test_saving_merged_rooted(self):
        files = ["basic_root.mediawiki", "basic_root.xml"]
        self._base_merging_test(files)

    def test_saving_merged_rooted_sorting(self):
        files = ["sorted_root.mediawiki", "sorted_root_merged.xml"]
        self._base_merging_test(files)

    @with_temp_file(".mediawiki")
    def test_saving_bad_sort(self, filename):
        loaded_schema = load_schema(os.path.join(self.full_base_folder, "bad_sort_test.mediawiki"))
        loaded_schema.save_as_mediawiki(filename)
        reloaded_schema = load_schema(filename)

        self.assertEqual(loaded_schema, reloaded_schema)

    def _base_added_class_tests(self, schema):
        tag_entry = schema.tags["Modulator"]
        self.assertEqual(tag_entry.attributes["suggestedTag"], "Event")

        tag_entry = schema.tags["Sleep-modulator"]
        self.assertEqual(tag_entry.attributes["relatedTag"], "Sensory-event")

        unit_class_entry = schema.unit_classes["weightUnits"]
        unit_entry = unit_class_entry.units["testUnit"]
        self.assertEqual(unit_entry.attributes[HedKey.ConversionFactor], str(100))

        unit_modifier_entry = schema.unit_modifiers["huge"]
        self.assertEqual(unit_modifier_entry.attributes[HedKey.ConversionFactor], "10^100")
        self.assertTrue(unit_modifier_entry.attributes["customElementAttribute"])

        value_class_entry = schema.value_classes["customValueClass"]
        self.assertEqual(value_class_entry.attributes["customAttribute"], "test_attribute_value")

        attribute_entry = schema.attributes["customAttribute"]
        self.assertTrue(attribute_entry.attributes["valueClassProperty"])

        attribute_entry = schema.attributes["customElementAttribute"]
        self.assertTrue(attribute_entry.attributes["elementProperty"])
        self.assertTrue(attribute_entry.attributes["boolProperty"])

        prop_entry = schema.properties["customProperty"]
        self.assertEqual(prop_entry.attributes["inLibrary"], "score")
        self.assertTrue(prop_entry.attributes["customElementAttribute"])

        # A schema property carries only hedId (issue #1511), so customElementAttribute is
        # valid on every other section and kept on customProperty, but reported there.
        for section_key, section in schema._sections.items():
            if section_key == HedSectionKey.Properties:
                self.assertNotIn("customElementAttribute", section.valid_attributes)
            else:
                self.assertTrue("customElementAttribute" in section.valid_attributes)

        # Only check for non-character-invalid issues (SCORE prologue/epilogue has brackets).
        # The fixture declares customProperty, which a partnered library may not: in the unmerged form it is
        # SCHEMA_LIBRARY_INVALID, and once saved merged and reloaded it is SCHEMA_LIBRARY_INVALID again, an
        # extra property. customProperty also carries customElementAttribute, which a schema property may not
        # (SCHEMA_ATTRIBUTE_INVALID). These two issues are expected and show the property round-trips.
        issues = schema.check_compliance()
        non_char_issues = [i for i in issues if i["code"] != "SCHEMA_CHARACTER_INVALID"]
        self.assertEqual(
            sorted(i["code"] for i in non_char_issues), ["SCHEMA_ATTRIBUTE_INVALID", "SCHEMA_LIBRARY_INVALID"]
        )
        for issue in non_char_issues:
            self.assertIn("customProperty", issue["message"])

    def test_saving_merged2(self):
        s1 = load_schema(os.path.join(self.full_base_folder, "add_all_types.mediawiki"))
        self._base_added_class_tests(s1)
        for save_merged in [True, False]:
            path1 = get_temp_filename(".xml")
            path2 = get_temp_filename(".mediawiki")
            try:
                s1.save_as_xml(path1, save_merged=save_merged)
                s2 = load_schema(path1)
                self.assertEqual(s1, s2)
                self._base_added_class_tests(s2)

                s1.save_as_mediawiki(path2, save_merged=save_merged)
                s2 = load_schema(path2)
                self.assertEqual(s1, s2)
                self._base_added_class_tests(s2)
            finally:
                os.remove(path1)
                os.remove(path2)

    def test_bad_schemas(self):
        """A library that reuses a name of its standard partner cannot be loaded."""
        partner_name_files = [
            "overlapping_tags1",
            "overlapping_tags2",
            "overlapping_tags3",
            "overlapping_tags4",
            "overlapping_unit_classes",
            "overlapping_units",
        ]
        for name in partner_name_files:
            with self.subTest(file=name):
                with self.assertRaises(HedFileError) as context:
                    load_schema(os.path.join(self.full_base_folder, f"issues_tests/{name}.mediawiki"))
                self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED)
                self.assertTrue(
                    any("standard schema partner" in issue["message"] for issue in context.exception.issues),
                    context.exception.issues,
                )

    def test_duplicate_in_one_schema_loads(self):
        """A duplicate node within one schema loads; schema compliance reports it."""
        schema1 = load_schema(os.path.join(self.full_base_folder, "issues_tests/HED_dupesubroot_0.0.1.mediawiki"))
        issue_codes = [i["code"] for i in schema1.check_compliance()]
        self.assertIn(SchemaErrors.SCHEMA_DUPLICATE_NODE, issue_codes)

    def test_cannot_load_schemas(self):
        # A rooted tag that cannot be placed stops the load: its anchor is not in the partner (badroot), or the
        # rooted value is not a string (invalid3). HED_root_wrong_place declares Instrument-sound, a tag of its
        # partner 8.2.0, so it cannot be loaded either.
        files = {
            "issues_tests/HED_badroot_0.0.1.mediawiki": HedExceptions.SCHEMA_LIBRARY_INVALID,
            "issues_tests/HED_root_invalid3.mediawiki": HedExceptions.SCHEMA_LIBRARY_INVALID,
            "issues_tests/HED_root_wrong_place_0.0.1.mediawiki": HedExceptions.SCHEMA_LOAD_FAILED,
        }
        for file, code in files.items():
            with self.subTest(file=file):
                with self.assertRaises(HedFileError) as context:
                    load_schema(os.path.join(self.full_base_folder, file))
                self.assertEqual(context.exception.code, code)

    def test_misplaced_rooted_loads_and_fails_compliance(self):
        # rooted in a standard schema (invalid1) or on a root node of a merged schema (invalid2) is a
        # single-schema error: the schema loads and check_compliance reports it.
        for file in ("issues_tests/HED_root_invalid1.mediawiki", "issues_tests/HED_root_invalid2.mediawiki"):
            with self.subTest(file=file):
                loaded = load_schema(os.path.join(self.full_base_folder, file))
                codes = [issue["code"] for issue in loaded.check_compliance()]
                self.assertIn(HedExceptions.SCHEMA_LIBRARY_INVALID, codes)

    def test_rooted_node_of_a_merged_schema_must_be_a_direct_child_of_its_anchor(self):
        # SCHEMA_LIBRARY_INVALID: in a merged schema a node with rooted=XXX is a direct
        # child of XXX. A node under another parent loads and check_compliance reports it.
        rooted_node = "Rooted-tag <nowiki>{rooted=Event, inLibrary=testconflict}</nowiki>"

        def rooted_issues(*nodes):
            lines = [
                'HED version="1.0.0" library="testconflict" withStandard="8.5.0"',
                "'''Prologue'''",
                "!# start schema",
                *nodes,
                "!# end schema",
                "'''Unit classes'''",
                "'''Unit modifiers'''",
                "'''Value classes'''",
                "'''Schema attributes'''",
                "* rooted <nowiki>{tagDomain, tagRange, annotationProperty}</nowiki>",
                "* inLibrary <nowiki>{elementDomain, stringRange}</nowiki>",
                "'''Properties'''",
                "'''Epilogue'''",
                "!# end hed",
            ]
            issues = from_string("\n".join(lines), schema_format=".mediawiki").check_compliance()
            # A rooted error is SCHEMA_LIBRARY_INVALID only, never also a generic attribute value error.
            self.assertNotIn("SCHEMA_ATTRIBUTE_VALUE_INVALID", [issue["code"] for issue in issues])
            # The schema is otherwise bare; only the reports about where the rooted node is are of interest.
            return [(issue["code"], issue["message"]) for issue in issues if "Found rooted tag" in issue["message"]]

        self.assertEqual(rooted_issues("'''Event'''", f"* {rooted_node}"), [])
        # The anchor may be written in long form, which the anchor lookup also accepts.
        long_form_node = "Rooted-tag <nowiki>{rooted=Event/Sensory-event, inLibrary=testconflict}</nowiki>"
        self.assertEqual(rooted_issues("'''Event'''", "* Sensory-event", f"** {long_form_node}"), [])
        for label, nodes in [
            ("grandchild of the anchor", ["'''Event'''", "* Sensory-event", f"** {rooted_node}"]),
            ("child of another tag", ["'''Event'''", "'''Action'''", f"* {rooted_node}"]),
        ]:
            with self.subTest(label):
                issues = rooted_issues(*nodes)
                self.assertEqual([code for code, _ in issues], [HedExceptions.SCHEMA_LIBRARY_INVALID], issues)
                self.assertIn("must be a direct child of 'Event'", issues[0][1])
        # Misplaced and naming an anchor that is not in the schema: still the one report from the loader.
        issues = rooted_issues("'''Rooted-tag''' " + rooted_node.split(" ", 1)[1])
        self.assertEqual([code for code, _ in issues], [HedExceptions.SCHEMA_LIBRARY_INVALID], issues)

    def test_rooted_checks_apply_to_a_merged_json_schema(self):
        # The JSON loader makes the same rooted checks as the other formats (SCHEMA_LIBRARY_INVALID), so
        # a merged JSON schema whose rooted value names no tag is reported, not passed.
        json_file = os.path.join(self.full_base_folder, "../test_merge/HED_testlocal_4.0.0.json")
        data = json.loads(load_schema(json_file).get_as_json_string())
        rooted_names = []
        for name, tag_data in data["tags"].items():
            for key in ("attributes", "explicitAttributes"):
                if "rooted" in tag_data.get(key, {}):
                    tag_data[key]["rooted"] = "Missing"
                    rooted_names.append(name)
        self.assertTrue(rooted_names)
        issues = from_string(json.dumps(data), schema_format=".json").check_compliance()
        rooted_codes = [issue["code"] for issue in issues if "rooted" in issue["message"]]
        self.assertEqual(rooted_codes, [HedExceptions.SCHEMA_LIBRARY_INVALID] * len(set(rooted_names)), issues)

    def test_rooted_checks_of_a_json_schema_do_not_depend_on_member_order(self):
        # The members of a JSON object have no order: a rooted node listed before its anchor still loads.
        json_file = os.path.join(self.full_base_folder, "../test_merge/HED_testlocal_4.0.0.json")
        data = json.loads(load_schema(json_file).get_as_json_string())
        tags = data["tags"]
        rooted_names = [
            name
            for name, tag_data in tags.items()
            if any("rooted" in tag_data.get(key, {}) for key in ("attributes", "explicitAttributes"))
        ]
        self.assertTrue(rooted_names)
        data["tags"] = {name: tags[name] for name in rooted_names} | {
            name: tag_data for name, tag_data in tags.items() if name not in rooted_names
        }
        reordered = from_string(json.dumps(data), schema_format=".json")
        self.assertEqual([issue for issue in reordered.check_compliance() if "rooted" in issue["message"]], [])
        for name in rooted_names:
            self.assertEqual(reordered.tags[name].long_tag_name, tags[name]["long_form"])

    def test_rooted_tag_not_in_standard_schema(self):
        # HED_badroot_0.0.1.mediawiki has rooted=AlsoNotRealTag which does not exist in the standard schema.
        # This should raise SCHEMA_LIBRARY_INVALID (not LIBRARY_SCHEMA_INVALID).
        bad_root_file = os.path.join(self.full_base_folder, "issues_tests/HED_badroot_0.0.1.mediawiki")
        with self.assertRaises(HedFileError) as context:
            load_schema(bad_root_file)
        self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LIBRARY_INVALID)
        issue_codes = [issue.get("code") for issue in context.exception.issues]
        self.assertIn(HedExceptions.SCHEMA_LIBRARY_INVALID, issue_codes)

    def test_saving_in_library_wiki(self):
        old_score_schema = load_schema_version("score_1.0.0")

        # score 1.0.0 is unpartnered: it has no standard partner to be told apart from, so the loader
        # does not stamp inLibrary on its entries.
        tag_entry = old_score_schema.get_tag_entry("Modulator")
        self.assertFalse(tag_entry.has_attribute(HedKey.InLibrary))

        schema_string = old_score_schema.get_as_mediawiki_string()
        score_count = schema_string.count("inLibrary=score")
        self.assertEqual(score_count, 0, "InLibrary should not be saved to the file")

        # This should make no difference
        schema_string = old_score_schema.get_as_mediawiki_string(save_merged=True)
        score_count = schema_string.count("inLibrary=score")
        self.assertEqual(score_count, 0, "InLibrary should not be saved to the file")

        score_schema = load_schema_version("score_1.1.0")

        tag_entry = score_schema.get_tag_entry("Modulator")
        self.assertTrue(tag_entry.has_attribute(HedKey.InLibrary))
        schema_string = score_schema.get_as_mediawiki_string(save_merged=False)
        score_count = schema_string.count("inLibrary=score")
        self.assertEqual(score_count, 0, "InLibrary should not be saved to the file")

        schema_string = score_schema.get_as_mediawiki_string(save_merged=True)
        score_count = schema_string.count("inLibrary=score")
        self.assertEqual(score_count, 853, "There should be 853 in library entries in the saved score schema")

    def test_saving_in_library_xml(self):
        old_score_schema = load_schema_version("score_1.0.0")

        tag_entry = old_score_schema.get_tag_entry("Modulator")
        self.assertFalse(tag_entry.has_attribute(HedKey.InLibrary))  # unpartnered: no stamp

        schema_string = old_score_schema.get_as_xml_string()
        score_count = schema_string.count("<name>inLibrary</name>")
        self.assertEqual(score_count, 0, "InLibrary should not be saved to the file")

        # This should make no difference
        schema_string = old_score_schema.get_as_xml_string(save_merged=True)
        score_count = schema_string.count("<name>inLibrary</name>")
        self.assertEqual(score_count, 0, "InLibrary should not be saved to the file")

        score_schema = load_schema_version("score_1.1.0")

        tag_entry = score_schema.get_tag_entry("Modulator")
        self.assertTrue(tag_entry.has_attribute(HedKey.InLibrary))
        schema_string = score_schema.get_as_xml_string(save_merged=False)
        score_count = schema_string.count("<name>inLibrary</name>")
        self.assertEqual(score_count, 0, "InLibrary should not be saved to the file")

        schema_string = score_schema.get_as_xml_string(save_merged=True)
        score_count = schema_string.count("<name>inLibrary</name>")
        # One extra because this also finds the attribute definition, whereas in wiki it's a different format.
        self.assertEqual(score_count, 854, "There should be 854 in library entries in the saved score schema")

    def test_save_merged_raises_when_base_schema_unavailable(self):
        """Test that HedFileError is raised when saving merged output with non-existent base schema."""
        # Create a temporary schema file with a non-existent withStandard version.
        # The schema must be syntactically valid and marked as merged (no unmerged="True")
        # to trigger the save_merged code path in schema2base.
        # This validates the fail-fast behavior: when saving merged output, an exception is raised
        # immediately if the base schema cannot be loaded, preventing silent production of partial output.
        temp_schema_content = """HED version="1.1.0" library="score" withStandard="99.99.99"

'''Prologue'''
Test schema for exception handling.

!# start schema

'''Test-tag'''
* Test-subtag

!# end schema

'''Unit classes'''

'''Unit modifiers'''

'''Value classes'''

'''Schema attributes'''

'''Properties'''

'''Epilogue'''

!# end hed
"""
        temp_schema_file = get_temp_filename(".mediawiki")
        with open(temp_schema_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(temp_schema_content)

        try:
            # Load the schema successfully (it's syntactically valid and marked as merged)
            schema_obj = load_schema(temp_schema_file)

            # Attempting to save the merged schema should raise HedFileError because the base schema
            # version (99.99.99) doesn't exist. The fail-fast design in schema2base.__init__
            # intentionally does NOT wrap the load_schema_version() call in try/except, ensuring
            # this error is raised immediately rather than silently producing an incomplete output.
            with self.assertRaises(HedFileError):
                schema_obj.get_as_mediawiki_string(save_merged=True)
        finally:
            # Clean up the temporary schema file
            if os.path.exists(temp_schema_file):
                os.remove(temp_schema_file)


class TestParseVersionList(unittest.TestCase):
    def test_empty_and_single_library(self):
        """Test that an empty list returns an empty dictionary and a single library is handled correctly."""
        self.assertEqual(parse_version_list([]), {})
        self.assertEqual(parse_version_list(["score"]), {"": "score"})

    def test_multiple_libraries_without_and_with_prefix(self):
        """Test that multiple libraries without a prefix and with the same prefix are handled correctly."""
        self.assertEqual(parse_version_list(["score", "mylib"]), {"": "score,mylib"})
        self.assertEqual(parse_version_list(["test:score", "test:mylib"]), {"test": "test:score,mylib"})

    def test_single_and_multiple_libraries_with_different_prefixes(self):
        """Test a single library with a prefix and multiple libraries with different prefixes are handled correctly."""
        self.assertEqual(parse_version_list(["ol:otherlib"]), {"ol": "ol:otherlib"})
        self.assertEqual(
            parse_version_list(["score", "ol:otherlib", "ul:anotherlib"]),
            {"": "score", "ol": "ol:otherlib", "ul": "ul:anotherlib"},
        )

    def test_duplicate_library_is_kept(self):
        """A repeated schema is kept so that loading the group reports it."""
        self.assertEqual(parse_version_list(["score", "score"]), {"": "score,score"})
        self.assertEqual(parse_version_list(["ol:otherlib", "ol:otherlib"]), {"ol": "ol:otherlib,otherlib"})
        self.assertEqual(parse_version_list(["score", "mylib", "score"]), {"": "score,mylib,score"})

    def test_triple_prefixes(self):
        """Test that libraries with triple prefixes are handled correctly."""
        self.assertEqual(
            parse_version_list(["test:score", "ol:otherlib", "test:mylib", "abc:anotherlib"]),
            {"test": "test:score,mylib", "ol": "ol:otherlib", "abc": "abc:anotherlib"},
        )


class TestPrereleaseSchemaLoading(unittest.TestCase):
    """Test that prerelease schemas are always found and loaded correctly.

    Prerelease schemas are now always included in version lookups — there is
    no opt-in flag.  These tests verify that both regular and prerelease
    schemas load successfully from a local xml_folder that mirrors the
    cache layout (regular schemas at the root, prerelease schemas under
    ``prerelease/``).
    """

    @classmethod
    def setUpClass(cls):
        """Set up test fixtures: the bundled 8.2.0 at the root beside the fixture schemas."""
        fixtures = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../data/schema_tests/")
        cls.schema_dir = make_xml_folder(
            ["8.2.0"],
            [
                (os.path.join(fixtures, "HED_testlocal_2.1.0.xml"), ""),
                (os.path.join(fixtures, "prerelease"), "prerelease"),
            ],
        )

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.schema_dir, ignore_errors=True)

    def test_load_regular_schema(self):
        """Test that a regular schema loads correctly."""
        schema = load_schema_version("8.2.0", xml_folder=self.schema_dir)
        self.assertIsInstance(schema, HedSchema)
        self.assertEqual(schema.version_number, "8.2.0")

    def test_load_regular_schema_with_namespace(self):
        """Test that a regular schema loads with a namespace prefix."""
        schema = load_schema_version("test:8.2.0", xml_folder=self.schema_dir)
        self.assertIsInstance(schema, HedSchema)
        self.assertEqual(schema._namespace, "test:")
        self.assertEqual(schema.version_number, "8.2.0")

    def test_nonexistent_version_error(self):
        """Test that a nonexistent version raises HedFileError."""
        with self.assertRaises(HedFileError) as context:
            load_schema_version("99.99.99", xml_folder=self.schema_dir)
        self.assertIn("not found", str(context.exception).lower())

    def test_load_prerelease_schema(self):
        """Test loading a schema that exists only in the prerelease directory."""
        schema = load_schema_version("8.3.0", xml_folder=self.schema_dir)
        self.assertIsInstance(schema, HedSchema)
        self.assertEqual(schema.version_number, "8.3.0")
        self.assertIn("event", schema.tags.all_names)

    def test_load_prerelease_library(self):
        """Test loading a prerelease library schema."""
        schema = load_schema_version("testlocala_2.1.0", xml_folder=self.schema_dir)
        self.assertIsInstance(schema, HedSchema)
        self.assertEqual(schema.version_number, "2.1.0")
        self.assertEqual(schema.library, "testlocala")
        self.assertIn("prerelease-item", schema.tags.all_names)

    def test_mixed_regular_and_prerelease_schemas(self):
        """Test loading a mix of regular and prerelease schemas with different namespaces."""
        schemas = load_schema_version(["base:8.2.0", "test:testlocal_2.1.0"], xml_folder=self.schema_dir)
        self.assertIsInstance(schemas, HedSchemaGroup)
        self.assertEqual(len(schemas._schemas), 2)
        self.assertIn("base:", schemas._schemas)
        self.assertIn("test:", schemas._schemas)


class TestLoadSchemaWithPrereleasePartner(unittest.TestCase):
    """Test that withStandard partner resolution works when the standard schema
    exists only in the prerelease subdirectory of the cache.

    Background
    ----------
    A library schema with ``withStandard="X.Y.Z"`` and ``unmerged="True"`` is a *partnered*
    schema: when loaded, the loader automatically calls ``load_schema_version("X.Y.Z")``
    to fetch the standard schema and merge the library's tags on top of it.

    Since prerelease schemas are now always included in version lookups, these tests
    verify that a prerelease standard schema is found and merged correctly without
    any special flag.

    Fixture design
    --------------
    Source files are kept as human-editable MediaWiki so they are easy to update:

      tests/data/schema_tests/prerelease/HED9.9.9.mediawiki
          A minimal standard schema at version 9.9.9 that exists *only* in the
          prerelease subdirectory.

      tests/data/schema_tests/prerelease/HED_testpre_1.0.0.mediawiki
          A minimal library schema with ``library="testpre"``, ``version="1.0.0"``,
          ``withStandard="9.9.9"``, and ``unmerged="True"``.

    Cache isolation
    ---------------
    A temporary directory is used as the cache root with the standard schema only
    in the ``prerelease/`` subdirectory.  ``HED_CACHE_DIRECTORY`` is patched per-test
    and the LRU cache is cleared in setUp/tearDown.
    """

    @classmethod
    def setUpClass(cls):
        """Build the synthetic cache directory used by all tests in this class."""
        fixture_dir = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../data/schema_tests")

        cls.lib_schema_path = os.path.join(fixture_dir, "prerelease", "HED_testpre_1.0.0.mediawiki")

        standard_wiki_path = os.path.join(fixture_dir, "prerelease", "HED9.9.9.mediawiki")
        standard_schema = load_schema(standard_wiki_path)
        xml_string = standard_schema.get_as_xml_string()

        cls._tmpdir = tempfile.TemporaryDirectory()
        prerelease_dir = os.path.join(cls._tmpdir.name, "prerelease")
        os.makedirs(prerelease_dir)
        with open(os.path.join(prerelease_dir, "HED9.9.9.xml"), "w") as f:
            f.write(xml_string)

        cls._cache_dir = cls._tmpdir.name

    @classmethod
    def tearDownClass(cls):
        """Remove the temp dir and ensure no patched cache entries remain."""
        _load_schema_version.cache_clear()
        cls._tmpdir.cleanup()

    def setUp(self):
        _load_schema_version.cache_clear()

    def tearDown(self):
        _load_schema_version.cache_clear()

    # ------------------------------------------------------------------
    # load_schema() tests
    # ------------------------------------------------------------------

    def test_load_schema_prerelease_partner(self):
        """load_schema() resolves a withStandard partner in the prerelease subdirectory."""
        with patch.object(hed_cache, "HED_CACHE_DIRECTORY", self._cache_dir):
            result = load_schema(self.lib_schema_path)
        self.assertIsInstance(result, HedSchema)
        self.assertEqual(result.library, "testpre")
        self.assertIn("prerelease-partner-only-item", result.tags.all_names)

    # ------------------------------------------------------------------
    # from_string() tests
    # ------------------------------------------------------------------

    def test_from_string_prerelease_partner(self):
        """from_string() resolves a withStandard partner in the prerelease subdirectory."""
        with open(self.lib_schema_path) as f:
            schema_str = f.read()
        with patch.object(hed_cache, "HED_CACHE_DIRECTORY", self._cache_dir):
            result = from_string(schema_str, schema_format=".mediawiki")
        self.assertIsInstance(result, HedSchema)
        self.assertEqual(result.library, "testpre")


class TestVersionSpecificationLoadErrors(unittest.TestCase):
    """SCHEMA_LOAD_FAILED for a namespace or standard version a version specification may not name (issue #1522)."""

    def assert_load_failed(self, version):
        with self.assertRaises(HedFileError) as context:
            load_schema_version(version)
        self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED)

    def test_standard_version_before_8(self):
        self.assert_load_failed("7.2.0")
        self.assert_load_failed(["8.4.0", "7.2.0"])

    def test_namespace_not_ascii_letters(self):
        self.assert_load_failed(["8.4.0", "v2:lang_1.1.0"])
        self.assert_load_failed(["8.4.0", "é:lang_1.1.0"])
        self.assertIsInstance(load_schema_version(["8.4.0", "la:lang_1.1.0"]), HedSchemaGroup)

    def test_empty_namespace_name(self):
        # A namespace name is one or more ASCII letters, so nothing before the colon is not a namespace.
        self.assert_load_failed([":8.4.0"])
        self.assert_load_failed(":8.4.0")
        self.assert_load_failed([":"])
        self.assert_load_failed([":lang_1.1.0"])
        self.assert_load_failed(["8.4.0", ":lang_1.1.0"])
        with self.assertRaises(HedFileError) as context:
            parse_version_list([":8.4.0"])
        self.assertEqual(context.exception.code, HedExceptions.SCHEMA_LOAD_FAILED)

    def test_empty_library_name(self):
        # A library version is the library name, an underscore and the version.
        self.assert_load_failed(["_8.4.0"])
        self.assert_load_failed("_8.4.0")
        self.assert_load_failed(["_"])
        self.assert_load_failed(["la:_8.4.0"])
        self.assert_load_failed(["8.4.0", "_8.4.0"])
        self.assertEqual(load_schema_version(["lang_1.1.0"]).library, "lang")


class TestMalformedSchemaInput(unittest.TestCase):
    """Malformed or unusual input gives a HedFileError or loads, never an unrelated exception."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(hed_cache.INSTALLED_CACHE_LOCATION, "HED8.4.0.xml"), encoding="utf-8") as fp:
            cls.xml = fp.read()

    def test_schema_location_without_two_tokens(self):
        # Not used for loading: the schema loads and check_compliance reports it.
        bad = self.xml.replace("xsi:noNamespaceSchemaLocation=", "xsi:schemaLocation=", 1)
        loaded = from_string(bad, schema_format=".xml")
        messages = [i["message"] for i in loaded.check_compliance() if i["code"] == HedExceptions.SCHEMA_HEADER_INVALID]
        self.assertTrue(any("schemaLocation" in message for message in messages), messages)

    def test_empty_prologue_and_epilogue(self):
        # An empty prologue or epilogue is allowed (it SHOULD hold an introduction).
        start, end = self.xml.index("<prologue>"), self.xml.index("</prologue>")
        text = self.xml[:start] + "<prologue></prologue>" + self.xml[end + len("</prologue>") :]
        start, end = text.index("<epilogue>"), text.index("</epilogue>")
        text = text[:start] + "<epilogue></epilogue>" + text[end + len("</epilogue>") :]
        loaded = from_string(text, schema_format=".xml")
        self.assertEqual(loaded.prologue, "")
        self.assertEqual(loaded.epilogue, "")
        self.assertNotEqual(loaded, load_schema_version("8.4.0"))
        self.assertIsInstance(loaded.check_compliance(), list)
        reloaded = from_string(loaded.get_as_xml_string(), schema_format=".xml")
        self.assertEqual((reloaded.prologue, reloaded.epilogue), ("", ""))

    def test_cache_url_into_folder_given_with_os_separators(self):
        # The cache folder is taken from the target filename however its separators are written.
        folder = tempfile.mkdtemp()
        try:
            source = os.path.join(hed_cache.INSTALLED_CACHE_LOCATION, "HED8.4.0.xml")
            target = os.path.join(folder, "nested", "HED8.4.0.xml")
            if os.sep == "\\":
                target = target.replace("/", "\\")
            result = hed_cache._cache_specific_url("file:///" + source.replace("\\", "/").lstrip("/"), target)
            self.assertEqual(result, target)
            self.assertTrue(os.path.isfile(target))
        finally:
            shutil.rmtree(folder, ignore_errors=True)
