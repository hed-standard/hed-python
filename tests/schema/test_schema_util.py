import os
import unittest

from hed import load_schema, load_schema_version
from hed.schema import HedSchemaGroup
from hed.schema.schema_io import schema_util


class Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.default_test_url = (
            """https://raw.githubusercontent.com/hed-standard/hed-schemas/master/standard_schema/hedxml/HED8.0.0.xml"""
        )

    def test_url_to_file(self):
        downloaded_file = schema_util.url_to_file(self.default_test_url)
        self.assertTrue(downloaded_file)
        os.remove(downloaded_file)

    def test_schema_version_greater_equal(self):
        schema1 = load_schema_version("8.0.0")
        self.assertFalse(schema_util.schema_version_greater_equal(schema1, "8.3.0"))

        schema2 = load_schema_version("v:8.2.0")
        self.assertFalse(schema_util.schema_version_greater_equal(schema2, "8.3.0"))

        schema_path = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "../data/schema_tests/schema_utf8.mediawiki"
        )
        schema3 = load_schema(schema_path, schema_namespace="tl:")
        self.assertTrue(schema_util.schema_version_greater_equal(schema3, "8.3.0"))

        schema_group = HedSchemaGroup([schema1, schema2])
        self.assertFalse(schema_util.schema_version_greater_equal(schema_group, "8.3.0"))

        schema_group = HedSchemaGroup([schema2, schema3])
        self.assertTrue(schema_util.schema_version_greater_equal(schema_group, "8.3.0"))


if __name__ == "__main__":
    unittest.main()


class TestGitHubTokenScoping(unittest.TestCase):
    """make_url_request sends the GitHub token only to GitHub hosts over https, and not across redirects."""

    def _sent_request(self, url, **kwargs):
        from unittest import mock  # noqa: PLC0415

        with (
            mock.patch.dict(os.environ, {"HED_GITHUB_TOKEN": "secret-token"}),
            mock.patch("urllib.request.urlopen") as urlopen,
        ):
            schema_util.make_url_request(url, **kwargs)
        return urlopen.call_args.args[0]

    def test_token_sent_to_github_hosts(self):
        for url in (
            "https://api.github.com/repos/hed-standard/hed-schemas/contents/standard_schema/hedxml",
            "https://raw.githubusercontent.com/hed-standard/hed-schemas/main/schema_versions.json",
            "https://API.GitHub.com/repos/hed-standard/hed-schemas",
        ):
            with self.subTest(url=url):
                request = self._sent_request(url)
                self.assertEqual(request.unredirected_hdrs.get("Authorization"), "token secret-token")
                # Not in the headers that urllib copies onto a redirected request.
                self.assertNotIn("Authorization", request.headers)

    def test_token_not_sent_to_other_hosts(self):
        for url in (
            "https://other.example.org/HED8.5.0.xml",
            "https://api.github.com.other.example.org/x.xml",
            "https://other.example.org/?u=https://api.github.com/",
            "https://github.com/hed-standard/hed-schemas",
            "http://api.github.com/repos/hed-standard/hed-schemas",
            "https://user@other.example.org/x.xml",
        ):
            with self.subTest(url=url):
                self.assertFalse(self._sent_request(url).has_header("Authorization"))

    def test_token_not_sent_without_authentication(self):
        request = self._sent_request("https://api.github.com/repos/x", try_authenticate=False)
        self.assertFalse(request.has_header("Authorization"))

    def test_extra_headers_still_sent_to_any_host(self):
        request = self._sent_request("https://other.example.org/x.json", extra_headers={"If-None-Match": '"abc"'})
        self.assertEqual(request.get_header("If-none-match"), '"abc"')
        self.assertFalse(request.has_header("Authorization"))
