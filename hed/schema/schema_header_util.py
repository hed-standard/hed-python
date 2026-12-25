"""Utilities for parsing and validating HED schema header attributes."""

from semantic_version import Version

from hed.errors.exceptions import HedExceptions, HedFileError
from hed.schema import hed_schema_constants as constants


def validate_library_name(library_name):
    """Check the validity of the library name.

    Parameters:
        library_name (str): Name of the library.

    Returns:
        Union[bool, str]:  If not False, string indicates the issue.

    """
    for i, character in enumerate(library_name):
        if not character.isalpha():
            return f"Non alpha character '{character}' at position {i} in library name '{library_name}'"
        if character.isupper():
            return f"Non lowercase character '{character}' at position {i} in library name '{library_name}'"


def validate_version_string(version_string):
    """Check that a value is a semantic version.

    Parameters:
        version_string (str):  A version string. A value that is not a string, as a JSON header may hold, is an issue.

    Returns:
        Union[bool, str]:  If not False, string indicates the issue.

    """
    try:
        Version(version_string)
    except (TypeError, ValueError) as e:
        return str(e)
    return False


header_attribute_validators = {
    constants.VERSION_ATTRIBUTE: (validate_version_string, HedExceptions.SCHEMA_LOAD_FAILED),
    constants.WITH_STANDARD_ATTRIBUTE: (validate_version_string, HedExceptions.SCHEMA_LOAD_FAILED),
    constants.LIBRARY_ATTRIBUTE: (validate_library_name, HedExceptions.SCHEMA_LIBRARY_INVALID),
}


def validate_present_attributes(attrib_dict, name):
    """Validate combinations of attributes

    Parameters:
        attrib_dict (dict): Dictionary of attributes to be evaluated.
        name (str):  File name to use in reporting errors.

    Returns:
        list: List of issues. Each issue is a dictionary.

    Raises:
        HedFileError: If withStandard is found in th header, but a library attribute is not specified.

    """
    if constants.WITH_STANDARD_ATTRIBUTE in attrib_dict and constants.LIBRARY_ATTRIBUTE not in attrib_dict:
        raise HedFileError(
            HedExceptions.SCHEMA_LIBRARY_INVALID,
            "withStandard header attribute found, but no library attribute is present",
            name,
        )


def validate_attributes(attrib_dict, name):
    """Validate attributes in the dictionary.

    Parameters:
        attrib_dict (dict): Dictionary of attributes to be evaluated.
        name (str):  name to use in reporting errors.

    Returns:
        list: The issues a loader loads past (an invalid library name), each a dictionary with ``code`` and
            ``message``. check_compliance reports them (loading assumes a schema is
            compliant).

    Raises:
        HedFileError: If any of the following issues are found:
        - Invalid or missing version (SCHEMA_LOAD_FAILED)
        - A withStandard value that is not a semantic version (SCHEMA_LOAD_FAILED)
        - Invalid combinations of attributes in header

    An attribute the specification does not define is kept, not raised: check_compliance reports it as
    SCHEMA_HEADER_INVALID (issue #1510).
    """
    validate_present_attributes(attrib_dict, name)

    issues = []
    for attribute_name, attribute_value in attrib_dict.items():
        if attribute_name in header_attribute_validators:
            validator, error_code = header_attribute_validators[attribute_name]
            had_error = validator(attribute_value)
            if had_error and attribute_name == constants.LIBRARY_ATTRIBUTE:
                # The name still identifies the schema, so it loads.
                issues.append({"code": error_code, "message": had_error})
            elif had_error:
                raise HedFileError(
                    error_code,
                    f"The header {attribute_name} value {attribute_value!r} is not a semantic version: {had_error}",
                    name,
                )

    if constants.VERSION_ATTRIBUTE not in attrib_dict:
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            "No version attribute found in header: the file is not a HED schema or its header is damaged",
            filename=name,
        )
    return issues
