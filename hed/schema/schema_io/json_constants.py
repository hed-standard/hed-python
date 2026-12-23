"""Constants used for JSON schema format."""

from hed.schema.hed_schema_constants import HedSectionKey

# Top-level JSON keys
VERSION_KEY = "version"
LIBRARY_KEY = "library"
WITH_STANDARD_KEY = "withStandard"
UNMERGED_KEY = "unmerged"
PROLOGUE_KEY = "prologue"
EPILOGUE_KEY = "epilogue"
TAGS_KEY = "tags"
UNITS_KEY = "units"
UNIT_CLASSES_KEY = "unit_classes"
UNIT_MODIFIERS_KEY = "unit_modifiers"
VALUE_CLASSES_KEY = "value_classes"
SCHEMA_ATTRIBUTES_KEY = "schema_attributes"
PROPERTIES_KEY = "properties"

# Extra sections
SOURCES_KEY = "sources"
PREFIXES_KEY = "prefixes"
EXTERNAL_ANNOTATIONS_KEY = "external_annotations"
IN_LIBRARY_KEY = "inLibrary"

# Every one of these keys is written in every JSON schema file, in this order;
# the value is the name of the section reported when the key is absent.
FILE_SECTION_KEYS = {
    PROLOGUE_KEY: "prologue",
    TAGS_KEY: "schema",
    UNITS_KEY: "units",
    UNIT_CLASSES_KEY: "unit classes",
    UNIT_MODIFIERS_KEY: "unit modifiers",
    VALUE_CLASSES_KEY: "value classes",
    SCHEMA_ATTRIBUTES_KEY: "schema attributes",
    PROPERTIES_KEY: "properties",
    EPILOGUE_KEY: "epilogue",
    SOURCES_KEY: "sources",
    PREFIXES_KEY: "prefixes",
    EXTERNAL_ANNOTATIONS_KEY: "external annotations",
}

# A file without one of these keys may still load: the section is read as empty and check_compliance reports
# SCHEMA_SECTION_MISSING. A file without any other key of FILE_SECTION_KEYS does not load.
OPTIONAL_SECTION_KEYS = (PROLOGUE_KEY, EPILOGUE_KEY, SOURCES_KEY, PREFIXES_KEY, EXTERNAL_ANNOTATIONS_KEY)

# Tag entry keys
SHORT_FORM_KEY = "short_form"
LONG_FORM_KEY = "long_form"
DESCRIPTION_KEY = "description"
PARENT_KEY = "parent"
CHILDREN_KEY = "children"
ATTRIBUTES_KEY = "attributes"
EXPLICIT_ATTRIBUTES_KEY = "explicitAttributes"  # Attributes explicitly set on this tag (not inherited)
PLACEHOLDER_KEY = "placeholder"  # Optional key for tags that take values

# Unit class keys
UNITS_LIST_KEY = "units"  # List of unit names belonging to this class
DEFAULT_UNITS_KEY = "default_units"

# Value class keys
ALLOWED_CHARACTERS_KEY = "allowed_characters"

# Attribute keys
ATTRIBUTE_NAME_KEY = "name"
ATTRIBUTE_VALUE_KEY = "value"

# Schema attribute/property keys
PROPERTY_NAME_KEY = "name"
PROPERTY_DESCRIPTION_KEY = "description"
PROPERTY_DOMAIN_KEY = "domain"
PROPERTY_RANGE_KEY = "range"

# Mapping between HedSectionKey and JSON keys
SECTION_KEYS = {
    HedSectionKey.Tags: TAGS_KEY,
    HedSectionKey.Units: UNITS_KEY,
    HedSectionKey.UnitClasses: UNIT_CLASSES_KEY,
    HedSectionKey.UnitModifiers: UNIT_MODIFIERS_KEY,
    HedSectionKey.ValueClasses: VALUE_CLASSES_KEY,
    HedSectionKey.Attributes: SCHEMA_ATTRIBUTES_KEY,
    HedSectionKey.Properties: PROPERTIES_KEY,
}
