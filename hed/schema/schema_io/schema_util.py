"""Utilities for writing content to files and for other file manipulation."""

import os
import tempfile
import urllib.parse
import urllib.request
from xml.dom import minidom
from xml.etree import ElementTree

from semantic_version import Version

from hed.errors import ErrorContext, HedExceptions

# you can fill this in locally if you don't want to add it to environ.
github_api_access_token = ""

# The hosts that receive the GitHub access token. A request to any other host never carries it.
GITHUB_TOKEN_HOSTS = frozenset({"api.github.com", "raw.githubusercontent.com"})


def get_api_key():
    """
        Tries to get the GitHub access token from the environment. Defaults to above value if not found.

    Returns:
        srt: A GitHub access key or an empty string.
    """
    try:
        return os.environ["HED_GITHUB_TOKEN"]
    except KeyError:
        try:
            return os.environ["GITHUB_TOKEN"]
        except KeyError:
            return github_api_access_token


def _is_github_token_host(resource_url) -> bool:
    """Return True if the GitHub access token may be sent with a request for this URL.

    Parameters:
        resource_url (str): The url to retrieve.

    Returns:
        bool: True only for an https URL whose host is in GITHUB_TOKEN_HOSTS.
    """
    parts = urllib.parse.urlsplit(resource_url)
    return parts.scheme == "https" and (parts.hostname or "") in GITHUB_TOKEN_HOSTS


def make_url_request(resource_url, try_authenticate=True, extra_headers=None):
    """Make a request, adding the above GitHub access credentials for a GitHub host.

    Parameters:
        resource_url (str): The url to retrieve.
        try_authenticate (bool): If True add the above credentials when the URL is https and its host is in
                                 GITHUB_TOKEN_HOSTS. They are never sent to another host, and are not passed on
                                 when the request is redirected.
        extra_headers (dict or None): Additional request headers, e.g. {"If-None-Match": etag}
                                      to make a conditional request.

    Returns:
        url_request

    Raises:
        urllib.error.HTTPError: For any non-2xx response, including a 304 Not Modified to a
                                conditional request. A caller making a conditional request
                                should catch this and check `e.code == 304` to tell "nothing
                                changed" apart from an actual failure - this function does not
                                make that distinction itself, since it has no way to know
                                whether an unmodified body would have been usable to the caller.

    """
    return urllib.request.urlopen(_build_url_request(resource_url, try_authenticate, extra_headers))


def _build_url_request(resource_url, try_authenticate=True, extra_headers=None) -> urllib.request.Request:
    """Build the request that make_url_request opens.

    Parameters:
        resource_url (str): The url to retrieve.
        try_authenticate (bool): If True add the GitHub access credentials when the URL is https and its host
                                 is in GITHUB_TOKEN_HOSTS, as an unredirected header.
        extra_headers (dict or None): Additional request headers.

    Returns:
        urllib.request.Request: The request, not yet opened.
    """
    request = urllib.request.Request(resource_url)
    if try_authenticate and get_api_key() and _is_github_token_host(resource_url):
        request.add_unredirected_header("Authorization", f"token {get_api_key()}")
    if extra_headers:
        for header_name, header_value in extra_headers.items():
            request.add_header(header_name, header_value)
    return request


def url_to_file(resource_url):
    """Write data from a URL resource into a file. Data is decoded as unicode.

    Parameters:
        resource_url (str): The URL to the resource.

    Returns:
        str: The local temporary filename for the downloaded file,
    """
    url_request = make_url_request(resource_url)
    suffix = os.path.splitext(resource_url)[1]
    url_data = str(url_request.read(), "utf-8")
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False, mode="w", encoding="utf-8") as opened_file:
        opened_file.write(url_data)
        return opened_file.name


def url_to_string(resource_url):
    """Get the data from the specified url as a string.

    Parameters:
        resource_url (str): The URL to the resource.

    Returns:
        str: The data at the target url.
    """
    url_request = make_url_request(resource_url)
    url_data = str(url_request.read(), "utf-8")
    return url_data


def xml_element_2_str(elem):
    """Convert an XML element to an XML string.

    Parameters:
        elem (Element):  An XML element.

    Returns:
        str: An XML string representing the XML element.

    """
    rough_string = ElementTree.tostring(elem, method="xml")
    parsed = minidom.parseString(rough_string)
    xml_string = parsed.toprettyxml(indent="   ", newl="\n")
    return xml_string


def schema_version_greater_equal(hed_schema, target_version):
    """Check if the given schema standard version is above target version

    Parameters:
        hed_schema (HedSchema or HedSchemaGroup): If a schema group, checks if any version is above.
        target_version (str): The semantic version to check against

    Returns:
        bool: True if the version is above target_version
              False if it is not, or it is ambiguous.
    """
    # Do exhaustive checks for now, assuming nothing
    schemas = [hed_schema.schema_for_namespace(schema_namespace) for schema_namespace in hed_schema.valid_prefixes]
    candidate_versions = [schema.with_standard for schema in schemas if schema.with_standard]
    if not candidate_versions:
        # Check for a standard schema(potentially, but unlikely, more than one)
        for schema in schemas:
            if schema.library == "":
                candidate_versions.append(schema.version_number)
    target_version = Version(target_version)
    for version in candidate_versions:
        if Version(version) >= target_version:
            return True

    return False


def format_error(
    row_number,
    row,
    warning_message="Schema term is empty or the line is malformed",
    error_code=HedExceptions.GENERIC_ERROR,
):
    """Format a schema loading problem into a standard error dictionary.

    Parameters:
        row_number (int): Line or row number where the problem was found.
        row (str): The raw line or row content.
        warning_message (str): Human-readable description of the problem.
        error_code (str): HedExceptions error code to assign.

    Returns:
        list[dict]: A one-element list containing the error dictionary.

    """
    error = {
        "code": error_code,
        ErrorContext.ROW: row_number,
        ErrorContext.LINE: str(row),
        "message": f"{warning_message}",
    }

    return [error]
