"""The built-in functions to validate known attributes.

Template for the functions:

All attribute validation functions should follow this signature:
  ``attribute_checker_template(hed_schema, tag_entry, attribute_name)``

Parameters:
  - ``hed_schema (HedSchema)``: The schema to use for validation.
  - ``tag_entry (HedSchemaEntry)``: The schema entry for this tag.
  - ``attribute_name (str)``: The name of this attribute.

Return value:
  ``list[dict]``: A list of issues found validating this attribute.

"""

from semantic_version import Version

from hed.errors.error_reporter import ErrorHandler
from hed.errors.error_types import SchemaAttributeErrors, SchemaErrors, SchemaWarnings, ValidationErrors
from hed.schema.hed_cache import get_hed_versions
from hed.schema.hed_schema_constants import HedKey, HedSectionKey
from hed.schema.hed_schema_entry import parse_conversion_factor
from hed.schema.schema_validation.validation_util import schema_version_for_library


def tag_is_placeholder_check(hed_schema, tag_entry, attribute_name) -> list:
    """Check if comma separated list has valid HedTags.

    Parameters:
        hed_schema (HedSchema): The schema to use for validation
        tag_entry (HedSchemaEntry): The schema entry for this tag.
        attribute_name (str): The name of this attribute.

    Returns:
        list[dict]: A list of issues from validating this attribute.
    """
    issues = []
    if not tag_entry.name.endswith("/#"):
        issues += ErrorHandler.format_error(
            SchemaWarnings.SCHEMA_NON_PLACEHOLDER_HAS_CLASS, tag_entry.name, attribute_name
        )

    if tag_entry.parent:
        other_entries = [child for child in tag_entry.parent.children.values() if child is not tag_entry]
        if len(other_entries) > 0:
            issues += ErrorHandler.format_error(SchemaErrors.SCHEMA_INVALID_SIBLING, tag_entry.name, other_entries)

    if tag_entry.children:
        issues += ErrorHandler.format_error(SchemaErrors.SCHEMA_INVALID_CHILD, tag_entry.name, tag_entry.children)

    return issues


def attribute_is_deprecated(hed_schema, tag_entry, attribute_name) -> list:
    """Check if the attribute is deprecated. It does not check value.

    Parameters:
        hed_schema (HedSchema): The schema to use for validation
        tag_entry (HedSchemaEntry): The schema entry for this tag.
        attribute_name (str): The name of this attribute.

    Returns:
        list[dict]: A list of issues from validating this attribute.
    """
    issues = []
    # A schema property cannot be deprecated (specification 3.1.4.8), so the properties of a schema attribute are
    # not checked here; a property that carries deprecatedFrom is SCHEMA_ATTRIBUTE_INVALID instead.
    if tag_entry.section_key == HedSectionKey.Attributes:
        return issues

    attribute_entry = hed_schema.get_tag_entry(attribute_name, HedSectionKey.Attributes)
    if (
        attribute_entry
        and attribute_entry.has_attribute(HedKey.DeprecatedFrom)
        and not tag_entry.has_attribute(HedKey.DeprecatedFrom)
    ):
        issues += ErrorHandler.format_error(
            SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_DEPRECATED,
            tag_entry.name,
            attribute_entry.name,
            attribute_name,
        )

    return issues


def item_exists_check(hed_schema, tag_entry, attribute_name, section_key) -> list:
    """Check if the list of possible items exists in the schema and are not deprecated.

    Parameters:
        hed_schema (HedSchema): The schema to use for validation
        tag_entry (HedSchemaEntry): The schema entry for this tag.
        attribute_name (str): The name of this attribute
        section_key (HedSectionKey): The section this item should be in.
                                   This is generally passed via functools.partial

    Returns:
        list[dict]: A list of issues from validating this attribute.
    """
    issues = []
    item_values = tag_entry.attributes.get(attribute_name, "")
    split_items = item_values.split(",")

    for item in split_items:
        if not item:
            continue
        # todo: make a dict if any more added
        if section_key == HedSectionKey.Tags:
            item_entry = hed_schema.tags.get(item)
        elif section_key == HedSectionKey.UnitClasses:
            item_entry = hed_schema.unit_classes.get(item)
        elif section_key == HedSectionKey.ValueClasses:
            item_entry = hed_schema.value_classes.get(item)
        else:
            raise ValueError(f"Invalid item type: {section_key}")

        if not item_entry:
            # A rooted value that names no tag is SCHEMA_LIBRARY_INVALID, which the schema loader reports
            # (specification Appendix B, SCHEMA_LIBRARY_INVALID f); it is not reported a second time here.
            if attribute_name == HedKey.Rooted:
                continue
            issues += ErrorHandler.format_error(
                SchemaAttributeErrors.SCHEMA_GENERIC_ATTRIBUTE_VALUE_INVALID, tag_entry.name, item, attribute_name
            )
        elif item_entry.has_attribute(HedKey.DeprecatedFrom) and not tag_entry.has_attribute(HedKey.DeprecatedFrom):
            issues += ErrorHandler.format_error(
                SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_DEPRECATED, tag_entry.name, item, attribute_name
            )

    return issues


def bool_has_no_value_check(hed_schema, tag_entry, attribute_name) -> list:
    """Check that an attribute that has the boolRange property is written without a value.

    Specification 3.1.4.7 rule 11 and Appendix B SCHEMA_ATTRIBUTE_VALUE_INVALID b: in a .mediawiki, .xml or TSV
    schema such an attribute is its name alone (``takesValue``), and the JSON format writes the JSON value
    ``true``. Each of these is loaded as ``True``. ``takesValue=true`` or ``takesValue=false`` is loaded as the
    text after the ``=``; the attribute is read as true whatever that text is, and the value is reported.

    Parameters:
        hed_schema (HedSchema): The schema to use for validation
        tag_entry (HedSchemaEntry): The schema entry for this tag.
        attribute_name (str): The name of this attribute.

    Returns:
        list[dict]: A list of issues from validating this attribute.
    """
    value = tag_entry.attributes.get(attribute_name)
    if value is None or value is True:
        return []
    return ErrorHandler.format_error(
        SchemaAttributeErrors.SCHEMA_BOOL_ATTRIBUTE_HAS_VALUE, tag_entry.name, value, attribute_name
    )


def single_unit_class_check(hed_schema, tag_entry, attribute_name) -> list:
    """Check that a placeholder lists at most one unit class.

    Specification 4.0.0, 3.1.4.4: a `#` placeholder MUST NOT have more than one unit class, so a unit
    string is always checked against exactly one class and conversion to default units is unambiguous.

    Parameters:
        hed_schema (HedSchema): The schema to use for validation (unused, kept for the validator signature).
        tag_entry (HedSchemaEntry): The placeholder entry carrying the unitClass attribute.
        attribute_name (str): The name of this attribute.

    Returns:
        list[dict]: One SCHEMA_ATTRIBUTE_VALUE_INVALID issue when several unit classes are listed, else empty.
    """
    if not tag_entry.name.endswith("/#"):
        return []  # tag_is_placeholder_check reports unitClass on a non-placeholder
    unit_classes = tag_entry.attributes.get(attribute_name, "")
    if isinstance(unit_classes, str) and len([item for item in unit_classes.split(",") if item.strip()]) > 1:
        return ErrorHandler.format_error(SchemaAttributeErrors.SCHEMA_UNIT_CLASS_MULTIPLE, tag_entry.name, unit_classes)
    return []


def unit_class_requires_numeric_check(hed_schema, tag_entry, attribute_name) -> list:
    """Check that a placeholder with a unit class has valueClass=numericClass.

    Specification 4.0.0, 3.1.4.4: a value with units is a number to be converted, so a `#` placeholder
    that carries a unit class MUST have `valueClass=numericClass`. Standard schemas before 8.5.0 (and
    libraries partnered with them) are not checked: 8.3.0 and earlier have `Sampling-rate/#` with a unit
    class and no value class. An unpartnered library has no standard version and is not checked either
    (the testunpart fixture carries the same historical omission).

    Parameters:
        hed_schema (HedSchema): The schema to use for validation.
        tag_entry (HedSchemaEntry): The placeholder entry carrying the unitClass attribute.
        attribute_name (str): The name of this attribute.

    Returns:
        list[dict]: One SCHEMA_ATTRIBUTE_VALUE_INVALID issue when the value class is missing or not numericClass.
    """
    if not tag_entry.name.endswith("/#"):
        return []  # tag_is_placeholder_check reports unitClass on a non-placeholder
    standard_version = schema_version_for_library(hed_schema, "")
    if standard_version is None or Version(standard_version) < Version("8.5.0"):
        return []
    value_class = tag_entry.attributes.get(HedKey.ValueClass, "")
    if value_class == "numericClass":
        return []
    return ErrorHandler.format_error(
        SchemaAttributeErrors.SCHEMA_UNIT_CLASS_NOT_NUMERIC,
        tag_entry.name,
        tag_entry.attributes.get(attribute_name, ""),
        f"valueClass '{value_class}'" if value_class else "",
    )


def unit_exists(hed_schema, tag_entry, attribute_name) -> list:
    """Check the given unit is valid, and not deprecated.

    Parameters:
        hed_schema (HedSchema): The schema to use for validation
        tag_entry (HedSchemaEntry): The schema entry for this tag.
        attribute_name (str): The name of this attribute.

    Returns:
        list[dict]: A list of issues from validating this attribute.
    """
    issues = []
    unit = tag_entry.attributes.get(attribute_name, "")
    unit_entry = tag_entry.get_derivative_unit_entry(unit)
    if unit and not unit_entry:
        issues += ErrorHandler.format_error(
            SchemaAttributeErrors.SCHEMA_DEFAULT_UNITS_INVALID, tag_entry.name, unit, tag_entry.units
        )
    elif (
        unit_entry
        and unit_entry.has_attribute(HedKey.DeprecatedFrom)
        and not tag_entry.has_attribute(HedKey.DeprecatedFrom)
    ):
        issues += ErrorHandler.format_error(
            SchemaAttributeErrors.SCHEMA_DEFAULT_UNITS_DEPRECATED, tag_entry.name, unit_entry.name
        )

    return issues


# This is effectively unused and can never fail - The schema would catch these errors and refuse to load
def tag_exists_base_schema_check(hed_schema, tag_entry, attribute_name) -> list:
    """Check if the single tag is a partnered schema tag

    Parameters:
        hed_schema (HedSchema): The schema to use for validation
        tag_entry (HedSchemaEntry): The schema entry for this tag.
        attribute_name (str): The name of this attribute.

    Returns:
        list[dict]: A list of issues from validating this attribute.
    """
    issues = []
    rooted_tag = tag_entry.attributes.get(attribute_name, "")
    if rooted_tag and rooted_tag not in hed_schema.tags:
        issues += ErrorHandler.format_error(
            ValidationErrors.NO_VALID_TAG_FOUND, rooted_tag, index_in_tag=0, index_in_tag_end=len(rooted_tag)
        )

    return issues


def tag_is_deprecated_check(hed_schema, tag_entry, attribute_name) -> list:
    """Check if the element has a valid deprecatedFrom attribute, and that any children have it

    Parameters:
        hed_schema (HedSchema): The schema to use for validation
        tag_entry (HedSchemaEntry): The schema entry for this tag.
        attribute_name (str): The name of this attribute.

    Returns:
        list[dict]: A list of issues from validating this attribute.
    """
    issues = []
    deprecated_version = tag_entry.attributes.get(attribute_name, "")
    library_name = tag_entry.has_attribute(HedKey.InLibrary, return_value=True)
    if not library_name and not hed_schema.with_standard:
        library_name = hed_schema.library
    all_versions = get_hed_versions(library_name=library_name, check_prerelease=False)
    if deprecated_version:
        library_version = schema_version_for_library(hed_schema, library_name)
        # Allow the current schema version even if it's prerelease (not yet in known versions)
        allowed_versions = set(all_versions)
        if library_version:
            allowed_versions.add(library_version)
        # The version must be a known or current version, and not be in the future
        if deprecated_version not in allowed_versions or (
            library_version and Version(library_version) < Version(deprecated_version)
        ):
            issues += ErrorHandler.format_error(
                SchemaAttributeErrors.SCHEMA_DEPRECATED_INVALID, tag_entry.name, deprecated_version
            )

    if hasattr(tag_entry, "children"):
        # Fix up this error message if we ever actually issue it for units
        for child in tag_entry.children.values():
            # Check the child's own attributes, not inherited_attributes,
            # because deprecatedFrom is inheritable and would always be found
            # via has_attribute() on child tags of a deprecated parent.
            if attribute_name not in child.attributes:
                issues += ErrorHandler.format_error(
                    SchemaAttributeErrors.SCHEMA_CHILD_OF_DEPRECATED, tag_entry.name, child.name
                )
    return issues


def conversion_factor(hed_schema, tag_entry, attribute_name) -> list:
    """Check if the conversion_factor on is valid

    Parameters:
        hed_schema (HedSchema): The schema to use for validation
        tag_entry (HedSchemaEntry): The schema entry for this tag.
        attribute_name (str): The name of this attribute.

    Returns:
        list[dict]: A list of issues from validating this attribute.
    """
    issues = []
    cf = parse_conversion_factor(tag_entry.attributes.get(attribute_name, "1.0"))
    if cf is None:
        cf = tag_entry.attributes.get(attribute_name)
    if not isinstance(cf, float) or cf <= 0.0:
        issues += ErrorHandler.format_error(
            SchemaAttributeErrors.SCHEMA_CONVERSION_FACTOR_NOT_POSITIVE, tag_entry.name, cf
        )

    return issues


def allowed_characters_check(hed_schema, tag_entry, attribute_name) -> list:
    """Check allowed character has a valid value

    Parameters:
        hed_schema (HedSchema): The schema to use for validation
        tag_entry (HedSchemaEntry): The schema entry for this tag.
        attribute_name (str): The name of this attribute.

    Returns:
        list[dict]: A list of issues from validating this attribute.
    """
    # The names come from the specification's character_sets.json (section 2.2): a named set, an alias, or a
    # single literal character. Imported here, not at module level, because hed.validator imports hed.schema.
    from hed.validator.util.character_sets import CharacterSets

    issues = []
    character_sets = CharacterSets.load()

    char_string = tag_entry.attributes.get(attribute_name, "")
    characters = char_string.split(",")
    for character in characters:
        if not character_sets.is_known_name(character):
            issues += ErrorHandler.format_error(
                SchemaAttributeErrors.SCHEMA_ALLOWED_CHARACTERS_INVALID, tag_entry.name, character
            )
    return issues


def in_library_check(hed_schema, tag_entry, attribute_name) -> list:
    """Check if the library attribute is a valid schema name

    Parameters:
        hed_schema (HedSchema): The schema to use for validation
        tag_entry (HedSchemaEntry): The schema entry for this tag.
        attribute_name (str): The name of this attribute.

    Returns:
        list[dict]: A list of issues from validating this attribute.
    """
    issues = []

    library = tag_entry.attributes.get(attribute_name, "")
    # An element shared by several libraries of a merge group carries one inLibrary value per library.
    known_libraries = set(hed_schema.library.split(","))
    for library_name in library.split(","):
        if library_name not in known_libraries:
            issues += ErrorHandler.format_error(
                SchemaAttributeErrors.SCHEMA_IN_LIBRARY_INVALID, tag_entry.name, library_name
            )
    return issues


def is_numeric_value(hed_schema, tag_entry, attribute_name) -> list:
    """Check if the attribute is a valid numeric(float) value

    Parameters:
        hed_schema (HedSchema): The schema to use for validation
        tag_entry (HedSchemaEntry): The schema entry for this tag.
        attribute_name (str): The name of this attribute.

    Returns:
        list[dict]: A list of issues from validating this attribute.
    """
    issues = []

    float_str = tag_entry.attributes.get(attribute_name, "")

    try:
        float(float_str)
    except ValueError:
        issues += ErrorHandler.format_error(
            SchemaAttributeErrors.SCHEMA_ATTRIBUTE_NUMERIC_INVALID, tag_entry.name, float_str, attribute_name
        )
    return issues
