"""Enumeration constants and string literals used throughout HED schema loading and validation."""

from enum import Enum


class HedSectionKey(Enum):
    """Keys designating specific sections in a HedSchema object."""

    # overarching category listing all tags
    Tags = "tags"
    # Overarching category listing all unit classes
    UnitClasses = "unitClasses"
    # Overarching category listing all units(not divided by type)
    Units = "units"
    # Overarching category listing all unit modifiers.
    UnitModifiers = "unitModifiers"
    # Overarching category listing all value classes
    ValueClasses = "valueClasses"
    # These are the allowed attributes list, gathered from the schema on load.
    Attributes = "attributes"
    # These are the allowed attribute property list, gathered from the schema on load.
    Properties = "properties"


class HedKey:
    """Known property and attribute names.

    Notes:
        - These names should match the attribute values in the XML/wiki.

    """

    # Tag attributes
    ExtensionAllowed = "extensionAllowed"
    Recommended = "recommended"
    Required = "required"
    RequireChild = "requireChild"
    TagGroup = "tagGroup"
    TakesValue = "takesValue"
    TopLevelTagGroup = "topLevelTagGroup"
    Unique = "unique"
    UnitClass = "unitClass"
    ValueClass = "valueClass"
    IsPartOf = "isPartOf"
    RelatedTag = "relatedTag"
    SuggestedTag = "suggestedTag"
    Rooted = "rooted"
    DeprecatedFrom = "deprecatedFrom"
    ConversionFactor = "conversionFactor"
    Reserved = "reserved"

    SIUnit = "SIUnit"
    UnitSymbol = "unitSymbol"
    # Default Units for Type
    DefaultUnits = "defaultUnits"
    UnitPrefix = "unitPrefix"

    SIUnitModifier = "SIUnitModifier"
    SIUnitSymbolModifier = "SIUnitSymbolModifier"

    # value class attributes
    AllowedCharacter = "allowedCharacter"

    # Node attributes
    InLibrary = "inLibrary"
    HedID = "hedId"

    UnitClassDomain = "unitClassDomain"
    UnitDomain = "unitDomain"
    UnitModifierDomain = "unitModifierDomain"
    ValueClassDomain = "valueClassDomain"
    ElementDomain = "elementDomain"
    TagDomain = "tagDomain"
    AnnotationProperty = "annotationProperty"

    BoolRange = "boolRange"
    TagRange = "tagRange"
    NumericRange = "numericRange"
    StringRange = "stringRange"
    UnitClassRange = "unitClassRange"
    UnitRange = "unitRange"
    ValueClassRange = "valueClassRange"


class HedKeyOld:
    """Fully deprecated schema attribute key constants retained for backwards compatibility."""

    # Fully Deprecated properties
    BoolProperty = "boolProperty"
    UnitClassProperty = "unitClassProperty"
    UnitProperty = "unitProperty"
    UnitModifierProperty = "unitModifierProperty"
    ValueClassProperty = "valueClassProperty"
    ElementProperty = "elementProperty"
    NodeProperty = "nodeProperty"
    IsInheritedProperty = "isInheritedProperty"


VERSION_ATTRIBUTE = "version"
LIBRARY_ATTRIBUTE = "library"
WITH_STANDARD_ATTRIBUTE = "withStandard"
UNMERGED_ATTRIBUTE = "unmerged"
NS_SPEC = "xmlns"
NS_ATTRIB = "xmlns:xsi"
NO_LOC_ATTRIB = "xsi:noNamespaceSchemaLocation"
LOC_ATTRIB = "xsi:schemaLocation"

# A list of all attributes that can appear in the header line
valid_header_attributes = {
    VERSION_ATTRIBUTE,
    LIBRARY_ATTRIBUTE,
    WITH_STANDARD_ATTRIBUTE,
    NS_ATTRIB,
    NS_SPEC,
    NO_LOC_ATTRIB,
    LOC_ATTRIB,
    UNMERGED_ATTRIBUTE,
}

# The pseudo unit class that lets a placeholder accept a unit from any unit class of the schema
# (specification 4.0.0, HED 8.5.0). It lists no units and has no defaultUnits.
ANY_UNITS_CLASS = "anyUnits"
