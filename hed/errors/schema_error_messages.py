"""Format templates for HED schema error messages."""

from hed.errors.error_reporter import hed_error
from hed.errors.error_types import ErrorSeverity, SchemaAttributeErrors, SchemaErrors, SchemaWarnings


@hed_error(SchemaErrors.SCHEMA_DUPLICATE_NODE)
def schema_error_hed_duplicate_node(tag, duplicate_tag_list, section):
    tag_join_delimiter = "\n\t"
    return (
        f"Duplicate term '{str(tag)}' used {len(duplicate_tag_list)} places in '{section}' section schema as:"
        + f"{tag_join_delimiter}{tag_join_delimiter.join(duplicate_tag_list)}"
    )


@hed_error(SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
def schema_error_hed_duplicate_from_library(tag, duplicate_tag_list, section):
    tag_join_delimiter = "\n\t"
    return (
        f"Duplicate term '{str(tag)}' found in library and standard schemas in '{section}' section schema as:"
        + f"{tag_join_delimiter}{tag_join_delimiter.join(duplicate_tag_list)}"
    )


@hed_error(SchemaErrors.SCHEMA_REDUNDANT_UNIT, actual_code=SchemaErrors.SCHEMA_DUPLICATE_NODE)
def schema_error_redundant_unit(unit_name, unit_class_name, derivations):
    derivation_text = " or ".join(derivations)
    return (
        f"Unit '{unit_name}' in unit class '{unit_class_name}' must not be listed: it is already accepted as "
        f"{derivation_text}. From HED 8.5.0 a unit class never lists a unit derivable from another unit of the class."
    )


@hed_error(SchemaErrors.SCHEMA_LIBRARY_PROPERTIES_DECLARED, actual_code=SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
def schema_error_library_properties_declared(tag, library, with_standard):
    return (
        f"Property '{tag}' is declared by library '{library}', which is partnered with HED {with_standard} and "
        f"unmerged: an unmerged partnered library has an empty Properties section, since its properties are its "
        f"partner's."
    )


@hed_error(SchemaErrors.SCHEMA_LIBRARY_PROPERTIES_MISMATCH, actual_code=SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
def schema_error_library_properties_mismatch(tag, library, with_standard, difference):
    return (
        f"Property '{tag}' of library '{library}', merged with HED {with_standard}, {difference}: a merged partnered "
        f"library's Properties section is identical to its partner's."
    )


@hed_error(SchemaErrors.SCHEMA_LIBRARY_STANDARD_ITEM_CHANGED, actual_code=SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
def schema_error_library_standard_item_changed(tag, kind, library_version, with_standard, difference=""):
    if not difference:
        return (
            f"The {kind} '{tag}' of merged library schema '{library_version}' has no inLibrary attribute, but its "
            f"standard schema partner '{with_standard}' has no such {kind}."
        )
    return (
        f"The standard schema {kind} '{tag}' has {difference} in merged library schema '{library_version}' than in "
        f"its standard schema partner '{with_standard}'."
    )


@hed_error(SchemaErrors.SCHEMA_LIBRARY_PARTNER_TOO_OLD, actual_code=SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
def schema_error_library_partner_too_old(library, with_standard):
    return (
        f"Library '{library}' is partnered with HED {with_standard}, which is earlier than 8.2.0; a partner must be a "
        f"standard schema version 8.2.0 or later."
    )


@hed_error(SchemaErrors.SCHEMA_LIBRARY_UNMERGED_WITHOUT_PARTNER, actual_code=SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
def schema_error_library_unmerged_without_partner(unmerged_value):
    return (
        f'The library schema header has unmerged="{unmerged_value}" but no withStandard attribute; only a '
        f"partnered library schema has an unmerged form."
    )


@hed_error(SchemaErrors.SCHEMA_STANDARD_UNMERGED, actual_code=SchemaErrors.SCHEMA_HEADER_INVALID)
def schema_error_standard_unmerged(unmerged_value):
    return (
        f'The standard schema header has unmerged="{unmerged_value}"; only a partnered library schema has an '
        f"unmerged form."
    )


@hed_error(SchemaErrors.SCHEMA_LIBRARY_EXTRAS_DUPLICATE, actual_code=SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
def schema_error_library_extras_duplicate(tag, library, with_standard, section):
    return (
        f"The {section} row '{tag}' of library '{library}', which is partnered with HED {with_standard}, has the "
        f"same key as a row of its partner; the rows of a library, in its unmerged or merged file, are only its own."
    )


@hed_error(SchemaErrors.SCHEMA_LIBRARY_RESERVED, actual_code=SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
def schema_error_library_reserved(tag, library, section):
    return (
        f"'{tag}' in the {section} section of library '{library}' uses the reserved attribute; no library schema "
        f"may carry it on its own elements, only a standard schema."
    )


@hed_error(SchemaErrors.SCHEMA_LIBRARY_RESERVED_NAME, actual_code=SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
def schema_error_library_reserved_name(tag, library):
    return f"Library '{library}' defines the tag '{tag}', whose name is a reserved tag of a standard schema."


@hed_error(SchemaErrors.SCHEMA_LIBRARY_UNDER_RESERVED, actual_code=SchemaErrors.SCHEMA_DUPLICATE_FROM_LIBRARY)
def schema_error_library_under_reserved(tag, library, reserved_tag):
    return (
        f"Library '{library}' places '{tag}' under the reserved tag '{reserved_tag}'; a reserved tag has no "
        f"child other than '#'."
    )


@hed_error(SchemaErrors.SCHEMA_HEADER_INVALID)
def schema_error_header_invalid(attribute_name, attribute_value):
    return f'The schema header has the unrecognized attribute {attribute_name}="{attribute_value}".'


@hed_error(SchemaErrors.SCHEMA_SECTION_MISSING)
def schema_error_section_missing(section):
    return f"The required '{section}' section is missing from the schema file; it was loaded as empty."


@hed_error(SchemaErrors.SCHEMA_RESERVED_TAG_MISSING, actual_code=SchemaErrors.SCHEMA_RESERVED_INVALID)
def schema_error_reserved_tag_missing(tag, version):
    return f"Standard schema {version} does not define '{tag}', which reserved_tags.json names for this version."


@hed_error(SchemaErrors.SCHEMA_RESERVED_ATTRIBUTE_MISSING, actual_code=SchemaErrors.SCHEMA_RESERVED_INVALID)
def schema_error_reserved_attribute_missing(tag, attribute, version):
    return (
        f"'{tag}' lacks the {attribute} attribute, which the reserved-tag rules rely on in standard schema {version}."
    )


@hed_error(SchemaErrors.SCHEMA_RESERVED_HAS_CHILD, actual_code=SchemaErrors.SCHEMA_RESERVED_INVALID)
def schema_error_reserved_has_child(tag, child):
    return f"The reserved tag '{tag}' has the child '{child}'; a reserved tag has no child other than '#'."


@hed_error(SchemaErrors.SCHEMA_INVALID_SIBLING, actual_code=SchemaErrors.SCHEMA_PLACEHOLDER_INVALID)
def schema_error_SCHEMA_INVALID_SIBLING(tag, sibling_tag_list):
    tag_join_delimiter = ", "
    return (
        f"Placeholder tag '{str(tag)}' has siblings. Placeholder tags must be an only child. "
        f"Extra tags:" + f"{tag_join_delimiter}{tag_join_delimiter.join(str(n) for n in sibling_tag_list)}"
    )


@hed_error(SchemaErrors.SCHEMA_INVALID_CHILD, actual_code=SchemaErrors.SCHEMA_PLACEHOLDER_INVALID)
def schema_error_SCHEMA_INVALID_CHILD(tag, child_tag_list):
    tag_join_delimiter = ", "
    return (
        f"Placeholder tag '{str(tag)}' has children. Placeholder tags must have no children. "
        f"Extra tags:" + f"{tag_join_delimiter}{tag_join_delimiter.join(str(n) for n in child_tag_list)}"
    )


@hed_error(SchemaAttributeErrors.SCHEMA_ATTRIBUTE_INVALID)
def schema_error_unknown_attribute(attribute_name, source_tag):
    return (
        f"Attribute '{attribute_name}' used by '{source_tag}' "
        + "is not defined in the schema or is not allowed on this kind of entry."
    )


@hed_error(SchemaWarnings.SCHEMA_PRERELEASE_VERSION_USED, default_severity=ErrorSeverity.WARNING)
def schema_error_SCHEMA_PRERELEASE_VERSION_USED(current_version, known_versions):
    return (
        f"Schema version {current_version} used, which is prerelease or unofficial. "
        + f"Released versions are: {', '.join(known_versions) or 'none'}"
    )


@hed_error(
    SchemaWarnings.SCHEMA_PROLOGUE_CHARACTER_INVALID,
    default_severity=ErrorSeverity.ERROR,
    actual_code=SchemaWarnings.SCHEMA_CHARACTER_INVALID,
)
def schema_error_invalid_character_prologue(char_index, source_string, section_name):
    invalid_char = source_string[char_index]
    return (
        f"'{section_name}' has invalid character '{invalid_char}' at "
        + f"position {char_index} of string: {source_string}"
    )


@hed_error(
    SchemaWarnings.SCHEMA_INVALID_CHARACTERS_IN_DESC,
    default_severity=ErrorSeverity.ERROR,
    actual_code=SchemaWarnings.SCHEMA_CHARACTER_INVALID,
)
def schema_warning_invalid_chars_desc(desc_string, tag_name, problem_char, char_index):
    return f"Invalid character '{problem_char}' in desc for '{tag_name}' at position {char_index}. '{desc_string}"


@hed_error(
    SchemaWarnings.SCHEMA_INVALID_CHARACTERS_IN_TAG,
    default_severity=ErrorSeverity.ERROR,
    actual_code=SchemaWarnings.SCHEMA_CHARACTER_INVALID,
)
def schema_warning_invalid_chars_tag(tag_name, problem_char, char_index):
    return f"Invalid character '{problem_char}' in tag '{tag_name}' at position {char_index}."


@hed_error(SchemaWarnings.SCHEMA_INVALID_CAPITALIZATION, default_severity=ErrorSeverity.WARNING)
def schema_warning_SCHEMA_INVALID_CAPITALIZATION(tag_name, problem_char, char_index):
    return (
        "First character must be a capital letter or number. "
        + f"Found character '{problem_char}' in tag '{tag_name}' at position {char_index}."
    )


@hed_error(
    SchemaWarnings.SCHEMA_NON_PLACEHOLDER_HAS_CLASS,
    default_severity=ErrorSeverity.ERROR,
    actual_code=SchemaAttributeErrors.SCHEMA_ATTRIBUTE_INVALID,
)
def schema_warning_non_placeholder_class(tag_name, invalid_attribute_name):
    return (
        "Only placeholder nodes('#') can have a unit class, value class, or takes value."
        + f"Found {invalid_attribute_name} on {tag_name}"
    )


@hed_error(SchemaAttributeErrors.SCHEMA_DEPRECATED_INVALID, actual_code=SchemaAttributeErrors.SCHEMA_DEPRECATION_ERROR)
def schema_error_SCHEMA_DEPRECATED_INVALID(tag_name, invalid_deprecated_version):
    return (
        f"'{tag_name}' has an invalid value in attribute deprecatedFrom: '{invalid_deprecated_version}'. "
        + "The value must be a released version earlier than the version of the schema."
    )


@hed_error(SchemaAttributeErrors.SCHEMA_CHILD_OF_DEPRECATED, actual_code=SchemaAttributeErrors.SCHEMA_DEPRECATION_ERROR)
def schema_error_SCHEMA_CHILD_OF_DEPRECATED(deprecated_tag, non_deprecated_child):
    return f"Deprecated tag '{deprecated_tag}' has a child that is not deprecated: '{non_deprecated_child}'."


@hed_error(
    SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_DEPRECATED, actual_code=SchemaAttributeErrors.SCHEMA_DEPRECATION_ERROR
)
def schema_error_SCHEMA_ATTRIBUTE_VALUE_DEPRECATED(tag, deprecated_suggestion, attribute_name):
    return (
        f"Tag '{tag}' {attribute_name} uses '{deprecated_suggestion}' which has been deprecated "
        + "and an alternative method of tagging should be used."
    )


@hed_error(
    SchemaAttributeErrors.SCHEMA_GENERIC_ATTRIBUTE_VALUE_INVALID,
    actual_code=SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_INVALID,
)
def schema_error_GENERIC_ATTRIBUTE_VALUE_INVALID(tag, invalid_value, attribute_name):
    return f"Element '{tag}' has an invalid {attribute_name}: '{invalid_value}'."


@hed_error(
    SchemaAttributeErrors.SCHEMA_BOOL_ATTRIBUTE_HAS_VALUE,
    actual_code=SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_INVALID,
)
def schema_error_bool_attribute_has_value(tag, invalid_value, attribute_name):
    return (
        f"Element '{tag}' has {attribute_name}={invalid_value}: an attribute that has the boolRange property is "
        f"written as its name alone, '{attribute_name}'. It is read as true whatever value is written."
    )


@hed_error(
    SchemaAttributeErrors.SCHEMA_UNIT_CLASS_MULTIPLE, actual_code=SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_INVALID
)
def schema_error_SCHEMA_UNIT_CLASS_MULTIPLE(tag, unit_classes):
    return (
        f"Placeholder '{tag}' lists more than one unit class: '{unit_classes}'. "
        f"A placeholder has at most one unit class."
    )


@hed_error(
    SchemaAttributeErrors.SCHEMA_UNIT_CLASS_NOT_NUMERIC,
    actual_code=SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_INVALID,
)
def schema_error_SCHEMA_UNIT_CLASS_NOT_NUMERIC(tag, unit_class, value_class):
    value_class = value_class or "no valueClass"
    return (
        f"Placeholder '{tag}' has unitClass '{unit_class}' but {value_class}; "
        f"a placeholder with a unit class must have valueClass=numericClass."
    )


@hed_error(SchemaAttributeErrors.SCHEMA_ANY_UNITS_HAS_UNITS, actual_code=SchemaAttributeErrors.SCHEMA_ATTRIBUTE_INVALID)
def schema_error_SCHEMA_ANY_UNITS_HAS_UNITS(unit_class, units):
    return (
        f"Pseudo unit class '{unit_class}' must not list units; it lists: '{units}'. "
        f"It stands for every unit class of the schema."
    )


@hed_error(
    SchemaAttributeErrors.SCHEMA_ANY_UNITS_HAS_DEFAULT, actual_code=SchemaAttributeErrors.SCHEMA_ATTRIBUTE_INVALID
)
def schema_error_SCHEMA_ANY_UNITS_HAS_DEFAULT(unit_class, default_units):
    return (
        f"Pseudo unit class '{unit_class}' must not have defaultUnits (found '{default_units}'); "
        f"a value without a unit on such a placeholder is valid but has no default unit."
    )


@hed_error(SchemaAttributeErrors.SCHEMA_UNIT_IN_TWO_CLASSES, actual_code=SchemaErrors.SCHEMA_DUPLICATE_NODE)
def schema_error_SCHEMA_UNIT_IN_TWO_CLASSES(unit_name, unit_classes):
    return f"Unit '{unit_name}' is listed by more than one unit class ({unit_classes}); a unit belongs to one class."


@hed_error(SchemaAttributeErrors.SCHEMA_UNIT_DERIVED_IN_TWO_CLASSES, actual_code=SchemaErrors.SCHEMA_DUPLICATE_NODE)
def schema_error_SCHEMA_UNIT_DERIVED_IN_TWO_CLASSES(unit_string, unit_classes):
    return (
        f"Unit string '{unit_string}' is derived by more than one unit class ({unit_classes}) and listed by none, "
        f"so it would be ambiguous on a placeholder that accepts any unit."
    )


@hed_error(
    SchemaAttributeErrors.SCHEMA_ATTRIBUTE_NUMERIC_INVALID,
    actual_code=SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_INVALID,
)
def schema_error_SCHEMA_ATTRIBUTE_NUMERIC_INVALID(tag, invalid_value, attribute_name):
    return f"Element '{tag}' has an invalid {attribute_name}: '{invalid_value}'. Should be numeric."


@hed_error(
    SchemaAttributeErrors.SCHEMA_DEFAULT_UNITS_INVALID, actual_code=SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_INVALID
)
def schema_error_SCHEMA_DEFAULT_UNITS_INVALID(tag, bad_unit, valid_units):
    valid_units = ",".join(valid_units)
    return f"Tag '{tag}' has an invalid defaultUnit '{bad_unit}'. Valid units are: '{valid_units}'."


@hed_error(
    SchemaAttributeErrors.SCHEMA_DEFAULT_UNITS_DEPRECATED, actual_code=SchemaAttributeErrors.SCHEMA_DEPRECATION_ERROR
)
def schema_error_SCHEMA_DEFAULT_UNITS_DEPRECATED(unit_class, bad_unit):
    return f"Unit class '{unit_class}' defaultUnit '{bad_unit}' is deprecated. Please find an alternative default."


@hed_error(
    SchemaAttributeErrors.SCHEMA_CONVERSION_FACTOR_NOT_POSITIVE,
    actual_code=SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_INVALID,
)
def schema_error_SCHEMA_CONVERSION_FACTOR_NOT_POSITIVE(tag, conversion_factor):
    return f"Tag '{tag}' has an invalid conversionFactor '{conversion_factor}'. Conversion factor must be positive."


@hed_error(SchemaAttributeErrors.SCHEMA_HED_ID_INVALID)
def schema_error_SCHEMA_HED_ID_INVALID(
    tag,
    new_id,
    old_id=None,
    valid_min=None,
    valid_max=None,
    duplicate_tag=None,
    duplicate_tag_section=None,
    retired_in=None,
    retired_label="",
):
    if retired_in:
        formerly = f" (formerly '{retired_label}')" if retired_label else ""
        return (
            f"Tag '{tag}' has hedId '{new_id}', which was retired in version {retired_in}{formerly}. "
            f"A retired hedId is never used again."
        )
    if duplicate_tag:
        section_info = f" in the '{duplicate_tag_section}' section" if duplicate_tag_section else ""
        return (
            f"Tag '{tag}' has hedId '{new_id}' which is already used by '{duplicate_tag}'{section_info}. "
            f"Each hedId must be unique across all schema sections."
        )
    if old_id:
        return (
            f"Tag '{tag}' has an invalid hedId '{new_id}'. "
            f"It has changed from the previous schema version. Old value: {old_id}."
        )
    elif valid_min:
        return f"Tag '{tag}' has an invalid hedId '{new_id}'. It must be between {valid_min} and {valid_max}."
    return f"Tag '{tag}' has an invalid hedId '{new_id}'. It must be an integer in the format of HED_XXXXXXX."


@hed_error(
    SchemaAttributeErrors.SCHEMA_ALLOWED_CHARACTERS_INVALID,
    actual_code=SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_INVALID,
)
def schema_error_SCHEMA_ALLOWED_CHARACTERS_INVALID(tag, invalid_character):
    from hed.validator.util.character_sets import CharacterSets

    return (
        f"Tag '{tag}' has an invalid allowedCharacter: '{invalid_character}'. "
        f"Allowed characters are: a single character, "
        f"or one of the following - {', '.join(CharacterSets.load().known_names())}."
    )


@hed_error(
    SchemaAttributeErrors.SCHEMA_IN_LIBRARY_INVALID, actual_code=SchemaAttributeErrors.SCHEMA_ATTRIBUTE_VALUE_INVALID
)
def schema_error_SCHEMA_IN_LIBRARY_INVALID(tag, bad_library):
    return f"Tag '{tag}' has an invalid inLibrary: '{bad_library}'. "


@hed_error(SchemaAttributeErrors.SCHEMA_MISSING_EXTRA, default_severity=ErrorSeverity.WARNING)
def schema_error_SCHEMA_MISSING_EXTRA(section_name, column_name, row_index):
    return f"Extras section '{section_name}' has an empty value in column '{column_name}' at row {row_index}."


@hed_error(
    SchemaAttributeErrors.SCHEMA_ANNOTATION_INVALID,
    default_severity=ErrorSeverity.WARNING,
)
def schema_error_SCHEMA_ANNOTATION_INVALID(
    tag, annotation_value, reason, prefix="", annotation_id="", source_text="", term=""
):
    """Return the message for one reason of SCHEMA_ANNOTATION_INVALID.

    Parameters:
        tag (str): The name of the schema entry carrying the annotation.
        annotation_value (str): The single annotation value being checked.
        reason (str): Which check failed: 'prefix_unknown', 'external_unknown', 'source_unknown',
            'term_not_prefixed' or 'external_prefix_unknown'.
        prefix (str): The prefix at fault, including the colon (all but 'source_unknown').
        annotation_id (str): The id part of the prefix:id ('external_unknown', 'external_prefix_unknown').
        source_text (str): The text following dc:source ('source_unknown').
        term (str): The mapping or property value that should be prefix:term ('term_not_prefixed').

    Returns:
        str: The error message.
    """
    if reason == "external_prefix_unknown":
        return f"External annotations row '{prefix}{annotation_id}': prefix '{prefix}' is not in the Prefixes section."
    prolog = f"Tag '{tag}' annotation '{annotation_value}': "
    if reason == "prefix_unknown":
        return prolog + f"prefix '{prefix}' is not in the Prefixes section."
    if reason == "external_unknown":
        return prolog + (
            f"'{prefix}{annotation_id}' is not in the External annotations section; "
            f"an external term is written 'skos:exactMatch {prefix}{annotation_id}'."
        )
    if reason == "source_unknown":
        return prolog + (
            f"dc:source value '{source_text}' names no Sources row by name or by a URL under a row's link."
        )
    if reason == "term_not_prefixed":
        if prefix:
            return prolog + f"value '{term}' has prefix '{prefix}' that is not in the Prefixes section."
        return prolog + f"value '{term}' is not an external term in prefix notation 'prefix:term'."
    raise ValueError(f"Unknown SCHEMA_ANNOTATION_INVALID reason '{reason}'.")
