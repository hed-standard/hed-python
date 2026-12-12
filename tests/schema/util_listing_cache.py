"""A temporary HED cache folder whose listing cache serves fresh entries, so tests make no network requests."""

import json
import os
import tempfile
import time
import unittest

from hed.schema import hed_cache


class ListingCacheFixture(unittest.TestCase):
    """A temporary HED cache folder with a listing cache file whose entries are fresh, so no network is used.

    Each listing entry is a URL with the body it returns, or None for a recent failure, which
    _get_json_with_etag re-raises without retrying. Local schema files are written to the same folder.
    The folder is the default cache directory while a test runs, and is new for each test, so the
    CacheLock throttle of one test never affects another.
    """

    def setUp(self):
        self.hed_cache = hed_cache
        self._saved_cache_directory = hed_cache.HED_CACHE_DIRECTORY
        self._saved_manifest_url = hed_cache.HED_MANIFEST_URL
        self._folder = tempfile.TemporaryDirectory()
        self.folder = self._folder.name
        hed_cache.set_cache_directory(self.folder)

    def tearDown(self):
        self.hed_cache.HED_CACHE_DIRECTORY = self._saved_cache_directory
        self.hed_cache.HED_MANIFEST_URL = self._saved_manifest_url
        self._folder.cleanup()

    def write_listings(self, listings):
        entries = {url: {"etag": None, "body": body, "timestamp": time.time()} for url, body in listings.items()}
        with open(os.path.join(self.folder, self.hed_cache.AVAILABLE_VERSIONS_CACHE_FILENAME), "w") as f:
            json.dump(entries, f)

    def read_listings(self):
        with open(os.path.join(self.folder, self.hed_cache.AVAILABLE_VERSIONS_CACHE_FILENAME)) as f:
            return json.load(f)

    def write_local_schema(self, filename):
        with open(os.path.join(self.folder, filename), "w") as f:
            f.write("<HED/>")
