"""Repo-level manifest fast path for HED schema version discovery.

hed-schemas publishes a single ``schema_versions.json`` at its repository root listing every schema
version (released / prerelease / deprecated) for the standard schema and each library, with each
XML file's git blob SHA. hedtools can read that one file from the raw/CDN host instead of crawling
the GitHub REST API directory listings (which are metered - 60 requests/hour unauthenticated, with
even conditional 304s counting against that cap).

This module is deliberately I/O-light and has no dependency on the rest of ``hed.schema`` (it never
imports :mod:`hed.schema.hed_cache`), so hed_cache can use it as a drop-in fast path while keeping
the REST API crawl as a fallback. The network fetch itself is performed by the caller (hed_cache)
via its existing ETag-aware helper; the functions here only parse an already-loaded manifest dict.

Deprecated versions are recorded in the manifest so that the static HED schema browser can list and
display them directly (no hedtools call involved). hedtools' own compute paths do not operate on
deprecated schemas, so neither the listing nor the load/download helpers here surface them.

Manifest shape (``manifest_format_version`` 1)::

    {
      "manifest_format_version": 1,
      "generated": "<iso timestamp>",
      "repo_commit": "<hed-schemas HEAD sha>",
      "libraries": {
        "":      {"released": [{"version", "file", "sha", "date"}], "prerelease": [...], "deprecated": [...]},
        "score": {...},
        ...
      }
    }

The standard schema is keyed by the empty string ``""`` in the manifest; internally hedtools uses
``None`` for the standard schema, so that mapping is applied here.
"""

from __future__ import annotations

from urllib.parse import urljoin, urlsplit, urlunsplit

from semantic_version import Version

# The manifest is served as raw file content (CDN-backed), not through the REST API, so it is not
# subject to the GitHub REST API rate limit.
RAW_CONTENT_BASE = "https://raw.githubusercontent.com/hed-standard/hed-schemas"
MANIFEST_FILE = "schema_versions.json"
MANIFEST_URL = f"{RAW_CONTENT_BASE}/main/{MANIFEST_FILE}"

# Only this on-disk format is understood; a manifest advertising anything else is ignored so a
# future format change can never be silently misread (the caller falls back to the REST API crawl).
SUPPORTED_MANIFEST_FORMAT_VERSION = 1

_STANDARD_MANIFEST_KEY = ""  # the standard schema's key inside manifest["libraries"]


def is_supported(manifest) -> bool:
    """Return True if ``manifest`` is a dict in a format version this module understands.

    Parameters:
        manifest: The parsed manifest (any type - non-dicts and unknown formats return False).

    Returns:
        bool: True only for a dict whose ``manifest_format_version`` matches the supported version
              and whose ``libraries`` value is a dict (the shape all downstream helpers require).
    """
    return (
        isinstance(manifest, dict)
        and manifest.get("manifest_format_version") == SUPPORTED_MANIFEST_FORMAT_VERSION
        and isinstance(manifest.get("libraries"), dict)
    )


def raw_url_for(file_path: str, ref: str) -> str:
    """Build the raw/CDN URL for a repo-relative file path at a given git ref (commit/branch/tag)."""
    return f"{RAW_CONTENT_BASE}/{ref}/{file_path}"


def content_url_for_manifest(file_path: str, ref: str, manifest_url: str = MANIFEST_URL) -> str:
    """Build a schema-content URL from the location of its manifest.

    Raw GitHub manifests are pinned to ``ref`` in the same owner/repository. Other hosts resolve
    manifest file paths relative to the manifest URL, which supports mirrors that publish the
    manifest and schema tree together.

    Parameters:
        file_path (str): The repository-relative path of the file, as the manifest gives it.
        ref (str): The git ref (commit, branch or tag) to pin a raw GitHub URL to.
        manifest_url (str): The URL the manifest was read from.

    Returns:
        str: The URL of the file.

    Raises:
        ValueError: If ``manifest_url`` is on raw.githubusercontent.com but is not of the form
                    ``https://raw.githubusercontent.com/<owner>/<repo>/<ref>/schema_versions.json``.
    """
    parsed = urlsplit(manifest_url)
    path_parts = [part for part in parsed.path.split("/") if part]
    if parsed.netloc.lower() == "raw.githubusercontent.com":
        if len(path_parts) < 4 or path_parts[-1] != MANIFEST_FILE:
            raise ValueError(f"Invalid raw GitHub manifest URL: {manifest_url}")
        repo_path = "/" + "/".join(path_parts[:2])
        repo_base = urlunsplit((parsed.scheme, parsed.netloc, repo_path, "", ""))
        return f"{repo_base}/{ref}/{file_path}"
    return urljoin(manifest_url, file_path)


def _sort_versions(versions):
    """Sort version strings newest-first using semantic-versioning precedence."""
    return sorted(versions, key=Version, reverse=True)


def _versions_for_key(manifest, manifest_key, check_prerelease):
    """Collect (and sort, newest-first) the versions for one manifest library key."""
    categories = manifest.get("libraries", {}).get(manifest_key, {})
    versions = [entry["version"] for entry in categories.get("released", [])]
    if check_prerelease:
        versions += [entry["version"] for entry in categories.get("prerelease", [])]
    # ``deprecated`` is intentionally never included, matching the default skip_folders behavior of
    # the REST API crawl (which skips the ``deprecated`` folder).
    return _sort_versions(versions)


def available_versions(manifest, library_name=None, check_prerelease=False):
    """Return versions from ``manifest`` in the exact shape of get_available_hed_versions().

    Parameters:
        manifest (dict): A supported manifest (see :func:`is_supported`).
        library_name (str or None): None for the standard schema only; "all" for every library as a
                                    dict; or a specific library name.
        check_prerelease (bool): If True, include prerelease versions.

    Returns:
        Union[list, dict]: A list of version strings, or - for "all" - a dict
                           {library_name_or_None: [versions]} with the standard schema under None.
    """
    libraries = manifest.get("libraries", {})
    if library_name == "all":
        result = {}
        for manifest_key in libraries:
            internal_key = None if manifest_key == _STANDARD_MANIFEST_KEY else manifest_key
            versions = _versions_for_key(manifest, manifest_key, check_prerelease)
            if versions:
                result[internal_key] = versions
        return result

    manifest_key = _STANDARD_MANIFEST_KEY if library_name is None else library_name
    return _versions_for_key(manifest, manifest_key, check_prerelease)


def all_version_infos(manifest, check_prerelease=True, manifest_url=MANIFEST_URL):
    """Return manifest entries in the shape used by the schema cache.

    Parameters:
        manifest (dict): A supported manifest (see :func:`is_supported`).
        check_prerelease (bool): If True, include prerelease versions.
        manifest_url (str): Location of the manifest. Schema URLs use the same GitHub repository
                            or resolve relative to this URL for other hosts
                            (see :func:`content_url_for_manifest`).

    Returns:
        dict: ``{library_name_or_None: {version: (sha, download_url, prerelease)}}``.
              Deprecated versions are never included.

    Raises:
        ValueError: If ``manifest_url`` is a malformed raw GitHub URL.
    """
    result = {}
    ref = manifest.get("repo_commit") or "main"
    for manifest_key, categories in manifest.get("libraries", {}).items():
        library_name = None if manifest_key == _STANDARD_MANIFEST_KEY else manifest_key
        version_infos = {}
        selected_categories = [("released", False)]
        if check_prerelease:
            selected_categories.append(("prerelease", True))
        for category, is_prerelease in selected_categories:
            for entry in categories.get(category, []):
                version_infos[entry["version"]] = (
                    entry["sha"],
                    content_url_for_manifest(entry["file"], ref, manifest_url),
                    is_prerelease,
                )
        if version_infos:
            result[library_name] = version_infos
    return result


def find_version_info(manifest, xml_version, library_name, ref=None, manifest_url=MANIFEST_URL):
    """Locate one version in ``manifest`` and return its download info, or None if absent.

    Parameters:
        manifest (dict): A supported manifest.
        xml_version (str): The version string to find.
        library_name (str or None): The library name, None for the standard schema.
        ref (str or None): Git ref for the raw URL. Defaults to the manifest's ``repo_commit`` (so
                           the fetched bytes are immutable and match the recorded SHA), then "main".
        manifest_url (str): Location of the manifest. The schema URL uses the same GitHub repository
                            or resolves relative to this URL for other hosts
                            (see :func:`content_url_for_manifest`).

    Returns:
        tuple or None: ``(sha, download_url, prerelease)`` matching the ``version_info`` shape that
                       hed_cache._cache_hed_version() consumes, or None if the version is not
                       listed as a released or prerelease version.

    Notes:
        - Only ``released`` and ``prerelease`` versions are searched; ``deprecated`` versions are
          intentionally NOT loadable through this path. Deprecated schemas exist only so the static
          HED schema browser can display them (reading them straight from the manifest); hedtools'
          compute paths (validation, etc.) do not operate on deprecated schemas. This also keeps
          behavior consistent with the REST API fallback, whose crawl skips the ``deprecated``
          folder.
    """
    manifest_key = _STANDARD_MANIFEST_KEY if library_name is None else library_name
    categories = manifest.get("libraries", {}).get(manifest_key, {})
    if ref is None:
        ref = manifest.get("repo_commit") or "main"
    for category, is_prerelease in (("released", False), ("prerelease", True)):
        for entry in categories.get(category, []):
            if entry["version"] == xml_version:
                return (entry["sha"], content_url_for_manifest(entry["file"], ref, manifest_url), is_prerelease)
    return None
