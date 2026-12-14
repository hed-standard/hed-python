"""Enumeration constants and string literals used throughout HED schema loading and validation."""

import functools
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
    Annotation = "annotation"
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


@functools.cache
def _code_spellings() -> dict:
    """Return, for each section whose names the code knows, a map from casefolded name to the code's spelling.

    Schema attribute, schema property, unit class and value class names are case-insensitive (specification
    3.1.5). The code asks for these names in one spelling, so a loader stores them in that spelling: the
    attribute and property names of ``HedKey`` and ``HedKeyOld``, the unit class ``anyUnits``, and the value
    classes that ``character_sets.json`` gives rules for.
    """
    # Imported here: hed.validator imports hed.schema.
    from hed.validator.util.character_sets import CharacterSets

    attribute_names = {
        value.casefold(): value
        for names in (HedKey, HedKeyOld)
        for key, value in vars(names).items()
        if not key.startswith("_") and isinstance(value, str)
    }
    character_sets = CharacterSets.load()
    value_class_names = [*character_sets.value_class_defaults, *character_sets.value_class_words]
    return {
        HedSectionKey.Attributes: attribute_names,
        HedSectionKey.Properties: attribute_names,
        HedSectionKey.UnitClasses: {ANY_UNITS_CLASS.casefold(): ANY_UNITS_CLASS},
        HedSectionKey.ValueClasses: {name.casefold(): name for name in value_class_names},
    }


def code_spelling(name, section_key):
    """Return a schema name in the spelling the code uses, or unchanged if the code does not know it.

    Parameters:
        name (str): A schema attribute, schema property, unit class or value class name, in any capitalization.
        section_key (HedSectionKey): The section that defines the name: ``Attributes`` for a schema attribute
            and ``Properties`` for a schema property (both spellings come from ``HedKey``).

    Returns:
        str: The code's spelling of ``name`` (``numericClass`` for ``NumericClass``), or ``name`` itself.
    """
    if not isinstance(name, str):
        return name
    return _code_spellings().get(section_key, {}).get(name.casefold(), name)


@functools.cache
def _attribute_code_spellings() -> frozenset:
    return frozenset(_code_spellings()[HedSectionKey.Attributes].values())


def is_code_spelling(name) -> bool:
    """Return True if ``name`` is a schema attribute or schema property name exactly as the code spells it.

    Such a name is always stored in that spelling (see :func:`code_spelling`), so an exact lookup of it is
    complete.

    Parameters:
        name (str): The name to test.

    Returns:
        bool: True for ``takesValue``, False for ``TakesValue`` and for names the code does not know.
    """
    return name in _attribute_code_spellings()
