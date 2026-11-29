import unittest
from functools import partial

from hed.errors import ErrorContext, ErrorHandler
from hed.errors.error_types import DefinitionErrors, ValidationErrors
from hed.models.definition_dict import DefinitionDict
from hed.models.hed_string import HedString
from hed.schema.hed_schema_io import load_schema_version
from hed.validator import HedValidator
from hed.validator.util.char_util import COLUMN_BRACES_RULE
from hed.validator.util.character_sets import CharacterSets
from tests.validator.test_tag_validator_base import TestValidatorBase

_SETS = CharacterSets.load()
FORBIDDEN_RULE = _SETS.describe_forbidden()
DATETIME_RULE = _SETS.word_rule_description("dateTimeClass")
NUMERIC_RULE = _SETS.word_rule_description("numericClass")


# todo: update these tests(TagValidator no longer exists)
class TestHed(TestValidatorBase):
    schema_version = "8.2.0"


class IndividualHedTagsShort(TestHed):
    hed_schema = load_schema_version("score_1.1.0")

    @staticmethod
    def string_obj_func(validator):
        return partial(validator._validate_individual_tags_in_hed_string)

    def test_exist_in_schema(self):
        test_strings = {
            "takesValue": "Duration/3 ms",
            "full": "Animal-agent",
            "extensionsAllowed": "Item/Beaver",
            "leafExtension": "Experiment-procedure/Something",
            "nonExtensionsAllowed": "Event/Nonsense",
            "invalidExtension": "Agent/Red",
            "invalidExtension2": "Agent/Red/Extension2",
            "usedToBeIllegalComma": "Label/This is a label,This/Is/A/Tag",
            "legalDef": "Def/Item",
            "legalDefExpand": "Def-expand/Item",
            "illegalDefinition": "Definition/Item",
        }
        expected_results = {
            "takesValue": True,
            "full": True,
            "extensionsAllowed": True,
            "leafExtension": False,
            "nonExtensionsAllowed": False,
            "invalidExtension": False,
            "invalidExtension2": False,
            "usedToBeIllegalComma": False,
            "legalDef": True,
            "legalDefExpand": True,
            "illegalDefinition": False,
        }
        expected_issues = {
            "takesValue": [],
            "full": [],
            "extensionsAllowed": [],
            "leafExtension": self.format_error(ValidationErrors.TAG_EXTENSION_INVALID, tag=0),
            "nonExtensionsAllowed": self.format_error(ValidationErrors.TAG_EXTENSION_INVALID, tag=0),
            "invalidExtension": self.format_error(
                ValidationErrors.INVALID_PARENT_NODE,
                tag=0,
                index_in_tag=6,
                index_in_tag_end=9,
                expected_parent_tag="Property/Sensory-property/Sensory-attribute/Visual-attribute"
                + "/Color/CSS-color/Red-color/Red",
            ),
            "invalidExtension2": self.format_error(
                ValidationErrors.INVALID_PARENT_NODE,
                tag=0,
                index_in_tag=6,
                index_in_tag_end=9,
                expected_parent_tag="Property/Sensory-property/Sensory-attribute/Visual-attribute"
                + "/Color/CSS-color/Red-color/Red",
            ),
            "usedToBeIllegalComma": self.format_error(
                ValidationErrors.NO_VALID_TAG_FOUND, tag=1, index_in_tag=0, index_in_tag_end=4
            ),
            "legalDef": [],
            "legalDefExpand": [],
            "illegalDefinition": self.format_error(DefinitionErrors.BAD_DEFINITION_LOCATION, tag=0),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, False)

    def test_proper_capitalization(self):
        test_strings = {
            "proper": "Event/Sensory-event",
            "camelCase": "EvEnt/Sensory-event",
            "takesValue": "Sampling-rate/20 Hz",
            "numeric": "Statistical-uncertainty/20",
            "lowercase": "Event/sensory-event",
        }
        expected_results = {"proper": True, "camelCase": True, "takesValue": True, "numeric": True, "lowercase": True}
        expected_issues = {
            "proper": [],
            "camelCase": [],
            "takesValue": [],
            "numeric": [],
            "lowercase": [],
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, True)

    def test_child_required(self):
        test_strings = {"hasChild": "Experimental-stimulus", "missingChild": "Label"}
        expected_results = {"hasChild": True, "missingChild": False}
        expected_issues = {
            "hasChild": [],
            "missingChild": self.format_error(ValidationErrors.TAG_REQUIRES_CHILD, tag=0),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, True)

    def test_required_units(self):
        test_strings = {
            "hasRequiredUnit": "Duration/3 ms",
            "missingUnit": "Duration/3",
            "notRequiredNoNumber": "Age",
            "notRequiredNumber": "Age/0.5",
            "notRequiredScientific": "Age/5.2e-1",
            # Clock-face takes no value before 8.3.0 (this score library is partnered with 8.2.0), so 08:30 is an
            # extension term with no letter (specification 3.2.5 rule 6) and a colon, which is not a name character
            # (rule 2).
            "timeValue": "Clock-face/08:30",
            "invalidTimeValue": "Clock-face/8:30",
        }
        expected_results = {
            "hasRequiredUnit": True,
            "missingUnit": True,
            "notRequiredNoNumber": True,
            "notRequiredNumber": True,
            "notRequiredScientific": True,
            "timeValue": False,
            "invalidTimeValue": False,
        }
        # legal_clock_time_units = ['hour:min', 'hour:min:sec']
        expected_issues = {
            "hasRequiredUnit": [],
            "missingUnit": [],
            "notRequiredNoNumber": [],
            "notRequiredNumber": [],
            "notRequiredScientific": [],
            "timeValue": self.format_error(
                ValidationErrors.EXTENSION_TERM_NO_LETTER, tag=0, index_in_tag=11, index_in_tag_end=16
            )
            + self.format_error(
                ValidationErrors.INVALID_TAG_CHARACTER,
                tag=0,
                index_in_tag=13,
                index_in_tag_end=14,
                actual_error=ValidationErrors.TAG_EXTENSION_INVALID,
                char_index=13,
                char_set="name, forward-slash",
                code_point="U+003A",
                allows="a tag extension allows name, forward-slash",
            ),
            "invalidTimeValue": self.format_error(
                ValidationErrors.EXTENSION_TERM_NO_LETTER, tag=0, index_in_tag=11, index_in_tag_end=15
            )
            + self.format_error(
                ValidationErrors.INVALID_TAG_CHARACTER,
                tag=0,
                index_in_tag=12,
                index_in_tag_end=13,
                actual_error=ValidationErrors.TAG_EXTENSION_INVALID,
                char_index=12,
                char_set="name, forward-slash",
                code_point="U+003A",
                allows="a tag extension allows name, forward-slash",
            ),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, True)

    def test_correct_units(self):
        test_strings = {
            "correctUnit": "Duration/3 s",
            "incorrectUnit": "Duration/3 cm",
            "incorrectSiUsage": "Duration/3 decaday",
            "incorrectPluralUnit": "Frequency/3 hertzs",  # codespell:ignore hertzs
            "incorrectSymbolCapitalizedUnit": "Frequency/3 hz",
            "incorrectSymbolCapitalizedUnitModifier": "Frequency/3 KHz",
            "notRequiredNumber": "Statistical-accuracy/0.5",
            "notRequiredScientific": "Statistical-accuracy/5e-1",
            "specialAllowedCharBadUnit": "Creation-date/ba",
            "specialAllowedCharUnit": "Creation-date/1900-01-01T01:01:01",
            "voltsTest1": "Finding-amplitude/30 v",
            "voltsTest2": "Finding-amplitude/30 Volt",
            "voltsTest3": "Finding-amplitude/30 volts",
            "voltsTest4": "Finding-amplitude/30 VOLTS",
            "voltsTest5": "Finding-amplitude/30 kv",
            "voltsTest6": "Finding-amplitude/30 kiloVolt",
            "voltsTest7": "Finding-amplitude/30 KiloVolt",
            "volumeTest1": "Sound-volume/5 dB",
            "volumeTest2": "Sound-volume/5 kdB",  # Invalid, not SI unit
            "volumeTest3": "Sound-volume/5 candela",
            "volumeTest4": "Sound-volume/5 kilocandela",
            "volumeTest5": "Sound-volume/5 cd",
            "volumeTest6": "Sound-volume/5 kcd",
            "volumeTest7": "Sound-volume/5 DB",  # Invalid, case doesn't match
        }
        expected_results = {
            "correctUnit": True,
            "correctUnitScientific": True,
            "correctPluralUnit": True,
            "correctNoPluralUnit": True,
            "correctNonSymbolCapitalizedUnit": True,
            "correctSymbolCapitalizedUnit": True,
            "incorrectUnit": False,
            "incorrectSiUsage": False,
            "incorrectPluralUnit": False,
            "incorrectSymbolCapitalizedUnit": False,
            "incorrectSymbolCapitalizedUnitModifier": False,
            "notRequiredNumber": True,
            "notRequiredScientific": True,
            "specialAllowedCharBadUnit": False,
            "specialAllowedCharUnit": True,
            # Unit strings are case-sensitive: the test schema lists the symbol "v" and the name "Volt",
            # so "volts", "VOLTS" and "KiloVolt" are invalid while "Volt" and "kiloVolt" are valid.
            "voltsTest1": True,
            "voltsTest2": True,
            "voltsTest3": False,
            "voltsTest4": False,
            "voltsTest5": True,
            "voltsTest6": True,
            "voltsTest7": False,
            "volumeTest1": True,
            "volumeTest2": False,
            "volumeTest3": True,
            "volumeTest4": True,
            "volumeTest5": True,
            "volumeTest6": True,
            "volumeTest7": False,
        }
        legal_time_units = ["s", "second", "day", "minute", "hour"]
        legal_freq_units = ["Hz", "hertz"]
        legal_intensity_units = ["candela", "cd", "dB"]
        legal_volt_units = ["v", "Volt"]

        expected_issues = {
            "correctUnit": [],
            "correctUnitScientific": [],
            "correctPluralUnit": [],
            "correctNoPluralUnit": [],
            "correctNonSymbolCapitalizedUnit": [],
            "correctSymbolCapitalizedUnit": [],
            "incorrectUnit": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_time_units),
            "incorrectSiUsage": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_time_units),
            "incorrectPluralUnit": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_freq_units),
            "incorrectSymbolCapitalizedUnit": self.format_error(
                ValidationErrors.UNITS_INVALID, tag=0, units=legal_freq_units
            ),
            "incorrectSymbolCapitalizedUnitModifier": self.format_error(
                ValidationErrors.UNITS_INVALID, tag=0, units=legal_freq_units
            ),
            "notRequiredNumber": [],
            "notRequiredScientific": [],
            "specialAllowedCharBadUnit": self.format_error(
                ValidationErrors.INVALID_VALUE_CLASS_VALUE,
                tag=0,
                index_in_tag=0,
                index_in_tag_end=16,
                value_class="dateTimeClass",
                rule=DATETIME_RULE,
                actual_error=ValidationErrors.VALUE_INVALID,
            ),
            "specialAllowedCharUnit": [],
            "voltsTest1": [],
            "voltsTest2": [],
            "voltsTest3": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_volt_units),
            "voltsTest4": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_volt_units),
            "voltsTest5": [],
            "voltsTest6": [],
            "voltsTest7": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_volt_units),
            "volumeTest1": [],
            "volumeTest2": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_intensity_units),
            "volumeTest3": [],
            "volumeTest4": [],
            "volumeTest5": [],
            "volumeTest6": [],
            "volumeTest7": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_intensity_units),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, True)

    def test_compound_units(self):
        # Compound SI units take one SI symbol modifier per component (hed-tests units-invalid-compound-units).
        test_strings = {
            "unmodified": "Speed/3 m-per-s",
            "modifierOnEachComponent": "Speed/3 cm-per-us",
            "modifierOnNumerator": "Speed/3 km-per-s",
            "modifierOnDenominator": "Speed/3 m-per-ms",
            "modifierWithExponent": "Acceleration/2 mm-per-s^2",
            "modifierOnDenominatorWithExponent": "Acceleration/2 m-per-ms^2",
            "singleComponentWithExponent": "Volume/2 mm^3",
            "twoModifiersOnOneComponent": "Speed/3 kmm-per-s",
            "wrongCaseComponent": "Speed/3 m-per-S",
            "misspelledComponent": "Speed/3 m-per-sec",
            "wrongUnitClass": "Speed/3 m-per-s^2",
            "exponentDetached": "Volume/2 mm3",
        }
        expected_results = {
            "unmodified": True,
            "modifierOnEachComponent": True,
            "modifierOnNumerator": True,
            "modifierOnDenominator": True,
            "modifierWithExponent": True,
            "modifierOnDenominatorWithExponent": True,
            "singleComponentWithExponent": True,
            "twoModifiersOnOneComponent": False,
            "wrongCaseComponent": False,
            "misspelledComponent": False,
            "wrongUnitClass": False,
            "exponentDetached": False,
        }
        legal_speed_units = ["m-per-s", "mph", "kph"]
        legal_volume_units = ["m^3"]
        expected_issues = {
            "unmodified": [],
            "modifierOnEachComponent": [],
            "modifierOnNumerator": [],
            "modifierOnDenominator": [],
            "modifierWithExponent": [],
            "modifierOnDenominatorWithExponent": [],
            "singleComponentWithExponent": [],
            "twoModifiersOnOneComponent": self.format_error(
                ValidationErrors.UNITS_INVALID, tag=0, units=legal_speed_units
            ),
            "wrongCaseComponent": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_speed_units),
            "misspelledComponent": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_speed_units),
            "wrongUnitClass": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_speed_units),
            "exponentDetached": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_volume_units),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, True)

    def test_extensions(self):
        test_strings = {
            "invalidExtension": "Experiment-control/Animal-agent",
        }
        expected_results = {
            "invalidExtension": False,
        }
        expected_issues = {
            "invalidExtension": self.format_error(
                ValidationErrors.INVALID_PARENT_NODE,
                tag=0,
                index_in_tag=19,
                index_in_tag_end=31,
                expected_parent_tag="Agent/Animal-agent",
            ),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, False)

    def test_extension_term_without_letter(self):
        # Specification 3.2.5 rule 6: an extension term must contain at least one letter.
        test_strings = {
            "digitsOnly": "Item/Blech/3",
            "digitsAndHyphen": "Item/1-2",
            "twoTermsWithoutLetter": "Item/3/Blech/4",
            "startsWithDigit": "Item/Blech/1red",
            "multiLevel": "Item/Blech/Blech1/Blech2",
        }
        expected_results = {
            "digitsOnly": False,
            "digitsAndHyphen": False,
            "twoTermsWithoutLetter": False,
            "startsWithDigit": True,
            "multiLevel": True,
        }
        expected_issues = {
            "digitsOnly": self.format_error(
                ValidationErrors.EXTENSION_TERM_NO_LETTER, tag=0, index_in_tag=11, index_in_tag_end=12
            ),
            "digitsAndHyphen": self.format_error(
                ValidationErrors.EXTENSION_TERM_NO_LETTER, tag=0, index_in_tag=5, index_in_tag_end=8
            ),
            "twoTermsWithoutLetter": self.format_error(
                ValidationErrors.EXTENSION_TERM_NO_LETTER, tag=0, index_in_tag=5, index_in_tag_end=6
            )
            + self.format_error(ValidationErrors.EXTENSION_TERM_NO_LETTER, tag=0, index_in_tag=13, index_in_tag_end=14),
            "startsWithDigit": [],
            "multiLevel": [],
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, False)

    def test_extension_characters_outside_name(self):
        # Specification 3.2.5 rule 2: an extension term contains only name characters; any other character is
        # TAG_EXTENSION_INVALID (Appendix B, reason b), reported at the character (hed-python issue #1471).
        test_strings = {
            "period": "Item/my.ext",
            "plus": "Item/a+b",
            "caret": "Item/a^b",
            "blank": "Item/a b",
            "colon": "Item/a:b",
            "dollar": "Item/a$b",
            "secondTerm": "Item/Blech/a.b",
            "twoBad": "Item/a.b+c",
            "nameCharacters": "Item/My-thing_2/Blech",
        }
        bad = {
            "period": [(7, ".", "U+002E")],
            "plus": [(6, "+", "U+002B")],
            "caret": [(6, "^", "U+005E")],
            "blank": [(6, " ", "U+0020")],
            "colon": [(6, ":", "U+003A")],
            "dollar": [(6, "$", "U+0024")],
            "secondTerm": [(12, ".", "U+002E")],
            "twoBad": [(6, ".", "U+002E"), (8, "+", "U+002B")],
            "nameCharacters": [],
        }
        expected_results = {key: not positions for key, positions in bad.items()}
        expected_issues = {}
        for key, positions in bad.items():
            expected_issues[key] = []
            for index, character, point in positions:
                self.assertEqual(test_strings[key][index], character)
                expected_issues[key] += self.format_error(
                    ValidationErrors.INVALID_TAG_CHARACTER,
                    tag=0,
                    index_in_tag=index,
                    index_in_tag_end=index + 1,
                    actual_error=ValidationErrors.TAG_EXTENSION_INVALID,
                    char_index=index,
                    char_set="name, forward-slash",
                    code_point=point,
                    allows="a tag extension allows name, forward-slash",
                )
        self.validator_semantic(test_strings, expected_results, expected_issues, False)

    def test_extension_warning(self):
        test_strings = {"noWarning": "Condition-variable/ValidExt", "warning": "Task-property/WarningExt"}
        expected_results = {
            "noWarning": True,
            "warning": False,
        }
        expected_issues = {
            "noWarning": [],
            "warning": self.format_error(ValidationErrors.TAG_EXTENDED, tag=0, index_in_tag=13, index_in_tag_end=None),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, True)

    def test_invalid_placeholder_in_normal_string(self):
        test_strings = {
            "invalidPlaceholder": "Item/#",
            "invalidMiscPoundSign": "Du#ation/20 ms",
            "invalidAfterBaseTag": "Action/Invalid#/InvalidExtension",
        }
        expected_results = {
            "invalidPlaceholder": False,
            "invalidMiscPoundSign": False,
            "invalidAfterBaseTag": False,
        }
        expected_issues = {
            "invalidPlaceholder": self.format_error(
                ValidationErrors.INVALID_TAG_CHARACTER,
                tag=0,
                index_in_tag=5,
                index_in_tag_end=6,
                actual_error=ValidationErrors.PLACEHOLDER_INVALID,
            ),
            "invalidMiscPoundSign": self.format_error(
                ValidationErrors.NO_VALID_TAG_FOUND, tag=0, index_in_tag=0, index_in_tag_end=8
            ),
            "invalidAfterBaseTag": self.format_error(
                ValidationErrors.INVALID_TAG_CHARACTER,
                tag=0,
                index_in_tag=14,
                index_in_tag_end=15,
                actual_error=ValidationErrors.PLACEHOLDER_INVALID,
            ),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, False)

    def test_valid_placeholder_with_units(self):
        self.maxDiff = None  # Show full diff for debugging
        test_strings = {
            "placeholderWithValidUnits": "Acceleration/# m-per-s^2",
            "placeholderWithInvalidUnits": "Acceleration/# badUnits",
            "placeholderAlone": "Acceleration/#",
        }

        # Test with allow_placeholders=True
        expected_results_allowed = {
            "placeholderWithValidUnits": True,
            "placeholderWithInvalidUnits": False,
            "placeholderAlone": True,
        }
        legal_acceleration_units = ["m-per-s^2"]
        expected_issues_allowed = {
            "placeholderWithValidUnits": [],
            "placeholderWithInvalidUnits": self.format_error(
                ValidationErrors.UNITS_INVALID, tag=0, units=legal_acceleration_units
            ),
            "placeholderAlone": [],
        }

        validator = self.semantic_hed_input_reader
        for test_key in test_strings:
            hed_string_obj = HedString(test_strings[test_key], self.hed_schema)
            test_issues = hed_string_obj._calculate_to_canonical_forms(validator._hed_schema)
            if not test_issues:
                test_issues = validator._validate_individual_tags_in_hed_string(hed_string_obj, allow_placeholders=True)

            error_handler = ErrorHandler(check_for_warnings=False)
            error_handler.push_error_context(ErrorContext.HED_STRING, hed_string_obj)
            expected_params = expected_issues_allowed[test_key]
            expected_issue = self.format_errors_fully(error_handler, hed_string=hed_string_obj, params=expected_params)
            error_handler.add_context_and_filter(test_issues)
            test_result = not test_issues
            expected_result = expected_results_allowed[test_key]
            self.assertEqual(test_result, expected_result, test_strings[test_key])
            self.assertCountEqual(test_issues, expected_issue, test_strings[test_key])

        # Test with allow_placeholders=False - all should fail
        expected_results_disallowed = {
            "placeholderWithValidUnits": False,
            "placeholderWithInvalidUnits": False,
            "placeholderAlone": False,
        }
        legal_acceleration_units = ["m-per-s^2"]
        expected_issues_disallowed = {
            "placeholderWithValidUnits": self.format_error(
                ValidationErrors.INVALID_TAG_CHARACTER,
                tag=0,
                index_in_tag=13,
                index_in_tag_end=14,
                actual_error=ValidationErrors.PLACEHOLDER_INVALID,
            )
            + self.format_error(
                ValidationErrors.INVALID_VALUE_CLASS_VALUE,
                tag=0,
                index_in_tag=0,
                index_in_tag_end=24,
                value_class="numericClass",
                rule=NUMERIC_RULE,
            ),
            "placeholderWithInvalidUnits": self.format_error(
                ValidationErrors.INVALID_TAG_CHARACTER,
                tag=0,
                index_in_tag=13,
                index_in_tag_end=14,
                actual_error=ValidationErrors.PLACEHOLDER_INVALID,
            )
            + self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=legal_acceleration_units),
            "placeholderAlone": self.format_error(
                ValidationErrors.INVALID_TAG_CHARACTER,
                tag=0,
                index_in_tag=13,
                index_in_tag_end=14,
                actual_error=ValidationErrors.PLACEHOLDER_INVALID,
            )
            + self.format_error(
                ValidationErrors.INVALID_VALUE_CLASS_VALUE,
                tag=0,
                index_in_tag=0,
                index_in_tag_end=14,
                value_class="numericClass",
                rule=NUMERIC_RULE,
            ),
        }

        for test_key in test_strings:
            hed_string_obj = HedString(test_strings[test_key], self.hed_schema)
            test_issues = hed_string_obj._calculate_to_canonical_forms(validator._hed_schema)
            if not test_issues:
                test_issues = validator._validate_individual_tags_in_hed_string(
                    hed_string_obj, allow_placeholders=False
                )

            error_handler = ErrorHandler(check_for_warnings=False)
            error_handler.push_error_context(ErrorContext.HED_STRING, hed_string_obj)
            expected_params = expected_issues_disallowed[test_key]
            expected_issue = self.format_errors_fully(error_handler, hed_string=hed_string_obj, params=expected_params)
            error_handler.add_context_and_filter(test_issues)
            test_result = not test_issues
            expected_result = expected_results_disallowed[test_key]
            self.assertEqual(test_result, expected_result, f"{test_strings[test_key]} (placeholders disallowed)")
            self.assertCountEqual(test_issues, expected_issue, f"{test_strings[test_key]} (placeholders disallowed)")

    def test_span_reporting(self):
        test_strings = {
            "orgTagDifferent": "Duration/23 hz",
            "orgTagDifferent2": "Duration/23 hz, Duration/23 hz",
        }
        expected_results = {
            "orgTagDifferent": False,
            "orgTagDifferent2": False,
        }
        tag_unit_class_units = ["day", "hour", "minute", "s", "second"]
        expected_issues = {
            "orgTagDifferent": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=tag_unit_class_units),
            "orgTagDifferent2": self.format_error(ValidationErrors.UNITS_INVALID, tag=0, units=tag_unit_class_units)
            + self.format_error(ValidationErrors.UNITS_INVALID, tag=1, units=tag_unit_class_units),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, False)


class TestTagLevels(TestHed):
    @staticmethod
    def string_obj_func(validator):
        return validator._group_validator.run_tag_level_validators

    def test_no_duplicates(self):
        test_strings = {
            "topLevelDuplicate": "Event/Sensory-event,Event/Sensory-event",
            "groupDuplicate": "Item/Object/Man-made-object/VehicleTrain,(Event/Sensory-event,"
            "Purple-color/Purple,Event/Sensory-event)",
            "noDuplicate": "Event/Sensory-event,Item/Object/Man-made-object/VehicleTrain,Purple-color/Purple",
            "legalDuplicate": "Item/Object/Man-made-object/VehicleTrain,(Item/Object/Man-made-object/VehicleTrain,"
            "Event/Sensory-event)",
            "duplicateGroup": "Sensory-event, (Sensory-event, Man-made-object/VehicleTrain),"
            "(Man-made-object/VehicleTrain, Sensory-event)",
            "duplicateSubGroup": "Sensory-event, (Event, (Sensory-event, Man-made-object/VehicleTrain)),"
            "(Event, (Man-made-object/VehicleTrain, Sensory-event))",
            "duplicateSubGroupF": "Sensory-event, ((Sensory-event, Man-made-object/VehicleTrain), Event),"
            "((Man-made-object/VehicleTrain, Sensory-event), Event)",
        }
        expected_results = {
            "topLevelDuplicate": False,
            "groupDuplicate": False,
            "legalDuplicate": True,
            "noDuplicate": True,
            "duplicateGroup": False,
            "duplicateSubGroup": False,
            "duplicateSubGroupF": False,
        }

        expected_issues = {
            "topLevelDuplicate": [
                {"code": "TAG_EXPRESSION_REPEATED", "message": 'Repeated tag - "Event/Sensory-event"', "severity": 1}
            ],
            "groupDuplicate": [
                {"code": "TAG_EXPRESSION_REPEATED", "message": 'Repeated tag - "Event/Sensory-event"', "severity": 1}
            ],
            "legalDuplicate": [],
            "noDuplicate": [],
            "duplicateGroup": [
                {
                    "code": "TAG_EXPRESSION_REPEATED",
                    "message": 'Repeated group - "(Man-made-object/VehicleTrain,Sensory-event)"',
                    "severity": 1,
                }
            ],
            "duplicateSubGroup": [
                {
                    "code": "TAG_EXPRESSION_REPEATED",
                    "message": 'Repeated group - "(Event,(Man-made-object/VehicleTrain,Sensory-event))"',
                    "severity": 1,
                }
            ],
            "duplicateSubGroupF": [
                {
                    "code": "TAG_EXPRESSION_REPEATED",
                    "message": 'Repeated group - "((Man-made-object/VehicleTrain,Sensory-event),Event)"',
                    "severity": 1,
                }
            ],
        }
        self.validator_semantic_new(test_strings, expected_results, expected_issues, False)

    def test_no_duplicates_semantic(self):
        test_strings = {
            "mixedLevelDuplicates": "Man-made-object/Vehicle/Boat, Vehicle/Boat",
            "mixedLevelDuplicates2": "Man-made-object/Vehicle/Boat, Boat",
        }
        expected_results = {
            "mixedLevelDuplicates": False,
            "mixedLevelDuplicates2": False,
        }
        expected_issues = {
            "mixedLevelDuplicates": self.format_error(ValidationErrors.HED_TAG_REPEATED, tag=1),
            "mixedLevelDuplicates2": self.format_error(ValidationErrors.HED_TAG_REPEATED, tag=1),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, False)

    def test_temp_validation(self):
        test_strings = {
            "valid1": "Event, (Event)",
        }
        expected_results = {
            "valid1": True,
        }
        expected_issues = {"valid1": []}
        self.validator_semantic_new(test_strings, expected_results, expected_issues, False)

    def test_topLevelTagGroup_validation_new(self):
        test_strings = {
            "valid1": "(Definition/ValidDef)",
            "valid2": "(Definition/ValidDef), (Definition/ValidDef2)",
            "invalid2": "(Event, (Definition/InvalidDef2))",
            "invalidTwoInOne": "(Definition/InvalidDef2, Definition/InvalidDef3)",
            "invalid2TwoInOne": "(Definition/InvalidDef2, Onset)",
            "valid2TwoInOne": "(Duration/5.0 s, Delay, (Event))",
            "invalid3InOne": "(Duration/5.0 s, Delay, Onset, (Event))",
            "invalidDuration": "(Duration/5.0 s, Onset, (Event))",
            "invalidDelay": "(Delay, Onset, (Event))",
            "invalidDurationPair": "(Duration/5.0 s, Duration/3.0 s, (Event))",
            "invalidDelayPair": "(Delay/3.0 s, Delay/2.0 s, (Event))",
        }
        expected_results = {
            "valid1": True,
            "valid2": True,
            "invalid2": False,
            "invalidTwoInOne": False,
            "invalid2TwoInOne": False,
            "valid2TwoInOne": True,
            "invalid3InOne": False,
            "invalidDuration": False,
            "invalidDelay": False,
            "invalidDurationPair": False,
            "invalidDelayPair": False,
        }
        expected_issues = {
            "valid1": [],
            "valid2": [],
            "invalid2": [
                {
                    "code": "DEFINITION_INVALID",
                    "message": 'Tag "Definition/InvalidDef2" must be in a top level group but was found in another location.',
                    "severity": 1,
                }
            ],
            "invalidTwoInOne": [
                {
                    "code": "TAG_GROUP_ERROR",
                    "message": 'Repeated reserved tag "Definition/InvalidDef3" or multiple reserved tags in group "(Definition/InvalidDef2,Definition/InvalidDef3)"',
                    "severity": 1,
                }
            ],
            "invalid2TwoInOne": [
                {
                    "code": "TAG_GROUP_ERROR",
                    "message": 'Tag "Onset" is not allowed with the other tag(s) or Def-expand sub-group in group "(Definition/InvalidDef2,Onset)"',
                    "severity": 1,
                }
            ],
            "valid2TwoInOne": [],
            "invalid3InOne": [
                {
                    "code": "TAG_GROUP_ERROR",
                    "message": 'Tag "Onset" is not allowed with the other tag(s) or Def-expand sub-group in group "(Duration/5.0 s,Delay,Onset,(Event))"',
                    "severity": 1,
                }
            ],
            "invalidDuration": [
                {
                    "code": "TAG_GROUP_ERROR",
                    "message": 'Tag "Onset" is not allowed with the other tag(s) or Def-expand sub-group in group "(Duration/5.0 s,Onset,(Event))"',
                    "severity": 1,
                }
            ],
            "invalidDelay": [
                {
                    "code": "TEMPORAL_TAG_ERROR",
                    "message": "'Onset' tag has no def tag or def-expand group or too many when 1 is required in string.",
                    "severity": 1,
                }
            ],
            "invalidDurationPair": [
                {
                    "code": "TAG_GROUP_ERROR",
                    "message": 'Repeated reserved tag "Duration/3.0 s" or multiple reserved tags in group "(Duration/5.0 s,Duration/3.0 s,(Event))"',
                    "severity": 1,
                }
            ],
            "invalidDelayPair": [
                {
                    "code": "TAG_GROUP_ERROR",
                    "message": 'Repeated reserved tag "Delay/2.0 s" or multiple reserved tags in group "(Delay/3.0 s,Delay/2.0 s,(Event))"',
                    "severity": 1,
                }
            ],
        }
        self.validator_semantic_new(test_strings, expected_results, expected_issues, False)

    def test_taggroup_validation(self):
        test_strings = {
            "invalid1": "Def-Expand/InvalidDef",
            "invalid2": "Def-Expand/InvalidDef, Event, (Event)",
            "invalid3": "Event, (Event), Def-Expand/InvalidDef",
            "valid1": "(Def-Expand/ValidDef)",
            "valid2": "(Def-Expand/ValidDef), (Def-Expand/ValidDef2)",
            "valid3": "(Event, (Def-Expand/InvalidDef2))",
            # This case should possibly be flagged as invalid
            "semivalid1": "(Def-Expand/InvalidDef2, Def-Expand/InvalidDef3)",
            "semivalid2": "(Def-Expand/InvalidDef2, Onset)",
        }
        expected_results = {
            "invalid1": False,
            "invalid2": False,
            "invalid3": False,
            "valid1": True,
            "valid2": True,
            "valid3": True,
            "semivalid1": True,
            "semivalid2": True,
        }
        expected_issues = {
            "invalid1": [
                {
                    "code": "TAG_GROUP_ERROR",
                    "message": 'Tag "Def-Expand/InvalidDef" that must be in a group was found in another location.',
                    "severity": 1,
                }
            ],
            "invalid2": [
                {
                    "code": "TAG_GROUP_ERROR",
                    "message": 'Tag "Def-Expand/InvalidDef" that must be in a group was found in another location.',
                    "severity": 1,
                }
            ],
            "invalid3": [
                {
                    "code": "TAG_GROUP_ERROR",
                    "message": 'Tag "Def-Expand/InvalidDef" that must be in a group was found in another location.',
                    "severity": 1,
                }
            ],
            "valid1": [],
            "valid2": [],
            "valid3": [],
            "semivalid1": [],
            "semivalid2": [
                {
                    "code": "TEMPORAL_TAG_ERROR",
                    "message": "'Onset' tag has no def tag or def-expand group or too many when 1 is required in string.",
                    "severity": 1,
                }
            ],
        }
        self.validator_semantic_new(test_strings, expected_results, expected_issues, False)

    def test_empty_groups(self):
        test_strings = {"emptyGroup": "Event, ()"}
        expected_results = {"emptyGroup": False}
        expected_issues = {"emptyGroup": self.format_error(ValidationErrors.HED_GROUP_EMPTY, tag=1000 + 1)}
        self.validator_semantic(test_strings, expected_results, expected_issues, False)


class FullHedString(TestHed):
    compute_forms = False

    @staticmethod
    def string_obj_func(validator):
        return validator._run_hed_string_validators

    def test_invalid_placeholders(self):
        # We might want these to be banned later as invalid characters.
        test_strings = {
            "invalidPlaceholder": "Duration/# ms",
            "invalidMiscPoundSign": "Du#ation/20 ms",
        }
        expected_results = {
            "invalidPlaceholder": True,
            "invalidMiscPoundSign": True,
        }
        expected_issues = {
            "invalidPlaceholder": [],
            "invalidMiscPoundSign": [],
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, False)

    def test_mismatched_parentheses(self):
        test_strings = {
            "extraOpening": "Action/Reach/To touch,((Attribute/Object side/Left,Participant/Effect/Body part/Arm),"
            "Attribute/Location/Screen/Top/70 px,Attribute/Location/Screen/Left/23 px",
            "extraClosing": "Action/Reach/To touch,(Attribute/Object side/Left,Participant/Effect/Body part/Arm),),"
            "Attribute/Location/Screen/Top/70 px,Attribute/Location/Screen/Left/23 px",
            "valid": "Action/Reach/To touch,(Attribute/Object side/Left,Participant/Effect/Body part/Arm),"
            "Attribute/Location/Screen/Top/70 px,Attribute/Location/Screen/Left/23 px",
        }
        expected_results = {"extraOpening": False, "extraClosing": False, "valid": True}
        expected_issues = {
            "extraOpening": self.format_error(
                ValidationErrors.PARENTHESES_MISMATCH, opening_parentheses_count=2, closing_parentheses_count=1
            ),
            "extraClosing": self.format_error(
                ValidationErrors.PARENTHESES_MISMATCH, opening_parentheses_count=1, closing_parentheses_count=2
            )
            + self.format_error(ValidationErrors.TAG_EMPTY, source_string=test_strings["extraClosing"], char_index=84),
            "valid": [],
        }

        self.validator_semantic(test_strings, expected_results, expected_issues, False)

    def test_malformed_delimiters(self):
        test_strings = {
            "missingOpeningComma": "Action/Reach/To touch(Attribute/Object side/Left,Participant/Effect/Body part/Arm),"
            "Attribute/Location/Screen/Top/70 px,Attribute/Location/Screen/Left/23 px",
            "missingClosingComma": "Action/Reach/To touch,"
            "(Attribute/Object side/Left,Participant/Effect/Body part/Arm)Attribute/Location/Screen/Top/70 px,"
            "Attribute/Location/Screen/Left/23 px",
            "extraOpeningComma": ",Action/Reach/To touch,"
            "(Attribute/Object side/Left,Participant/Effect/Body part/Arm),"
            "Attribute/Location/Screen/Top/70 px,Attribute/Location/Screen/Left/23 px",
            "extraClosingComma": "Action/Reach/To touch,"
            "(Attribute/Object side/Left,Participant/Effect/Body part/Arm),Attribute/Location/Screen/Top/70 px,"
            "Attribute/Location/Screen/Left/23 px,",
            "multipleExtraOpeningDelimiters": ",,,Action/Reach/To touch,"
            "(Attribute/Object side/Left,Participant/Effect/Body part/Arm),Attribute/Location/Screen/Top/70 px,"
            "Attribute/Location/Screen/Left/23 px",
            "multipleExtraClosingDelimiters": "Action/Reach/To touch,"
            "(Attribute/Object side/Left,Participant/Effect/Body part/Arm),"
            "Attribute/Location/Screen/Top/70 px,Attribute/Location/Screen/Left/23 px,,,,",
            "multipleExtraMiddleDelimiters": "Action/Reach/To touch,"
            ",(Attribute/Object side/Left,Participant/Effect/Body part/Arm),Attribute/Location/Screen/Top/70 px,"
            ",,Attribute/Location/Screen/Left/23 px",
            "valid": "Action/Reach/To touch,"
            "(Attribute/Object side/Left,Participant/Effect/Body part/Arm),Attribute/Location/Screen/Top/70 px,"
            "Attribute/Location/Screen/Left/23 px",
            "validNestedParentheses": "Action/Reach/To touch,"
            "((Attribute/Object side/Left,Participant/Effect/Body part/Arm),Attribute/Location/Screen/Top/70 px,"
            "Attribute/Location/Screen/Left/23 px),Event/Duration/3 ms",
            "validNestedParentheses2": "Action/Reach/To touch,"
            "(((Attribute/Object side/Left,Participant/Effect/Body part/Arm),Attribute/Location/Screen/Top/70 px,"
            "Attribute/Location/Screen/Left/23 px)),Event/Duration/3 ms",
            "validNestedParentheses3": "Thing, (Thing, (Thing))",
            "validNestedParentheses4": "Thing, ((Thing, (Thing)), Thing)",
            "invalidNestedParentheses": "Thing, ((Thing, (Thing)) Thing)",
        }

        expected_results = {
            "missingOpeningComma": False,
            "missingClosingComma": False,
            "extraOpeningComma": False,
            "extraClosingComma": False,
            "extraOpeningParen": False,
            "extraClosingParen": False,
            "multipleExtraOpeningDelimiters": False,
            "multipleExtraClosingDelimiters": False,
            "multipleExtraMiddleDelimiters": False,
            "valid": True,
            "validNestedParentheses": True,
            "validNestedParentheses2": True,
            "validNestedParentheses3": True,
            "validNestedParentheses4": True,
            "invalidNestedParentheses": False,
        }
        expected_issues = {
            "missingOpeningComma": self.format_error(ValidationErrors.COMMA_MISSING, tag="Action/Reach/To touch("),
            "missingClosingComma": self.format_error(
                ValidationErrors.COMMA_MISSING, tag="Participant/Effect/Body part/Arm)"
            ),
            "extraOpeningComma": self.format_error(
                ValidationErrors.TAG_EMPTY, source_string=test_strings["extraOpeningComma"], char_index=0
            ),
            "extraClosingComma": self.format_error(
                ValidationErrors.TAG_EMPTY,
                source_string=test_strings["extraClosingComma"],
                char_index=len(test_strings["extraClosingComma"]) - 1,
            ),
            "extraOpeningParen": self.format_error(
                ValidationErrors.PARENTHESES_MISMATCH, opening_parentheses_count=2, closing_parentheses_count=1
            ),
            "extraClosingParen": self.format_error(
                ValidationErrors.PARENTHESES_MISMATCH, opening_parentheses_count=1, closing_parentheses_count=2
            ),
            "multipleExtraOpeningDelimiters": self.format_error(
                ValidationErrors.TAG_EMPTY, source_string=test_strings["multipleExtraOpeningDelimiters"], char_index=0
            )
            + self.format_error(
                ValidationErrors.TAG_EMPTY, source_string=test_strings["multipleExtraOpeningDelimiters"], char_index=1
            )
            + self.format_error(
                ValidationErrors.TAG_EMPTY, source_string=test_strings["multipleExtraOpeningDelimiters"], char_index=2
            ),
            "multipleExtraClosingDelimiters": self.format_error(
                ValidationErrors.TAG_EMPTY,
                source_string=test_strings["multipleExtraClosingDelimiters"],
                char_index=len(test_strings["multipleExtraClosingDelimiters"]) - 1,
            )
            + self.format_error(
                ValidationErrors.TAG_EMPTY,
                source_string=test_strings["multipleExtraClosingDelimiters"],
                char_index=len(test_strings["multipleExtraClosingDelimiters"]) - 2,
            )
            + self.format_error(
                ValidationErrors.TAG_EMPTY,
                source_string=test_strings["multipleExtraClosingDelimiters"],
                char_index=len(test_strings["multipleExtraClosingDelimiters"]) - 3,
            )
            + self.format_error(
                ValidationErrors.TAG_EMPTY,
                source_string=test_strings["multipleExtraClosingDelimiters"],
                char_index=len(test_strings["multipleExtraClosingDelimiters"]) - 4,
            ),
            "multipleExtraMiddleDelimiters": self.format_error(
                ValidationErrors.TAG_EMPTY, source_string=test_strings["multipleExtraMiddleDelimiters"], char_index=22
            )
            + self.format_error(
                ValidationErrors.TAG_EMPTY, source_string=test_strings["multipleExtraMiddleDelimiters"], char_index=121
            )
            + self.format_error(
                ValidationErrors.TAG_EMPTY, source_string=test_strings["multipleExtraMiddleDelimiters"], char_index=122
            ),
            "valid": [],
            "validNestedParentheses": [],
            "validNestedParentheses2": [],
            "validNestedParentheses3": [],
            "validNestedParentheses4": [],
            "invalidNestedParentheses": self.format_error(ValidationErrors.COMMA_MISSING, tag="Thing)) "),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, False)

    def test_invalid_characters(self):
        test_strings = {
            "openingBrace": "Attribute/Object side/Left,Participant/Effect{/Body part/Arm",
            "closingBrace": "Attribute/Object side/Left,Participant/Effect}/Body part/Arm",
            "openingBracket": "Attribute/Object side/Left,Participant/Effect[/Body part/Arm",
            "closingBracket": "Attribute/Object side/Left,Participant/Effect]/Body part/Arm",
        }
        expected_results = {
            "openingBrace": False,
            "closingBrace": False,
            "openingBracket": False,
            "closingBracket": False,
        }
        expected_issues = {
            "openingBrace": self.format_error(
                ValidationErrors.CHARACTER_INVALID,
                char_index=45,
                source_string=test_strings["openingBrace"],
                char_set="structural",
                code_point="U+007B",
                allows=COLUMN_BRACES_RULE,
            ),
            "closingBrace": self.format_error(
                ValidationErrors.CHARACTER_INVALID,
                char_index=45,
                source_string=test_strings["closingBrace"],
                char_set="structural",
                code_point="U+007D",
                allows=COLUMN_BRACES_RULE,
            ),
            "openingBracket": self.format_error(
                ValidationErrors.CHARACTER_INVALID,
                char_index=45,
                source_string=test_strings["openingBracket"],
                char_set="forbidden",
                code_point="U+005B",
                allows=FORBIDDEN_RULE,
            ),
            "closingBracket": self.format_error(
                ValidationErrors.CHARACTER_INVALID,
                char_index=45,
                source_string=test_strings["closingBracket"],
                char_set="forbidden",
                code_point="U+005D",
                allows=FORBIDDEN_RULE,
            ),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, False)

    def test_string_extra_slash_space(self):
        test_strings = {
            "twoLevelDoubleSlash": "Event//Extension",
            "threeLevelDoubleSlash": "Vehicle//Boat//Tanker",
            "tripleSlashes": "Vehicle///Boat///Tanker",
            "mixedSingleAndDoubleSlashes": "Vehicle//Boat/Tanker",
            "singleSlashWithSpace": "Event/ Extension",
            "doubleSlashSurroundingSpace": "Event/ /Extension",
            "doubleSlashThenSpace": "Event// Extension",
            "sosPattern": "Event///   ///Extension",
            "alternatingSlashSpace": "Vehicle/ / Boat/ / Tanker",
            "leadingDoubleSlash": "//Event/Extension",
            "trailingDoubleSlash": "Event/Extension//",
            "leadingDoubleSlashWithSpace": "/ /Event/Extension",
            "trailingDoubleSlashWithSpace": "Event/Extension/ /",
        }
        expected_results = {
            "twoLevelDoubleSlash": False,
            "threeLevelDoubleSlash": False,
            "tripleSlashes": False,
            "mixedSingleAndDoubleSlashes": False,
            "singleSlashWithSpace": False,
            "doubleSlashSurroundingSpace": False,
            "doubleSlashThenSpace": False,
            "sosPattern": False,
            "alternatingSlashSpace": False,
            "leadingDoubleSlash": False,
            "trailingDoubleSlash": False,
            "leadingDoubleSlashWithSpace": False,
            "trailingDoubleSlashWithSpace": False,
        }
        expected_errors = {
            "twoLevelDoubleSlash": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=5, index_in_tag_end=7, tag=0
            ),
            "threeLevelDoubleSlash": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=7, index_in_tag_end=9, tag=0
            )
            + self.format_error(ValidationErrors.NODE_NAME_EMPTY, index_in_tag=13, index_in_tag_end=15, tag=0),
            "tripleSlashes": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=7, index_in_tag_end=10, tag=0
            )
            + self.format_error(ValidationErrors.NODE_NAME_EMPTY, index_in_tag=14, index_in_tag_end=17, tag=0),
            "mixedSingleAndDoubleSlashes": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=7, index_in_tag_end=9, tag=0
            ),
            "singleSlashWithSpace": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=5, index_in_tag_end=7, tag=0
            ),
            "doubleSlashSurroundingSpace": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=5, index_in_tag_end=8, tag=0
            ),
            "doubleSlashThenSpace": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=5, index_in_tag_end=8, tag=0
            ),
            "sosPattern": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=5, index_in_tag_end=14, tag=0
            ),
            "alternatingSlashSpace": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=7, index_in_tag_end=11, tag=0
            )
            + self.format_error(ValidationErrors.NODE_NAME_EMPTY, index_in_tag=15, index_in_tag_end=19, tag=0),
            "leadingDoubleSlash": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=0, index_in_tag_end=2, tag=0
            ),
            "trailingDoubleSlash": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=15, index_in_tag_end=17, tag=0
            ),
            "leadingDoubleSlashWithSpace": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=0, index_in_tag_end=3, tag=0
            ),
            "trailingDoubleSlashWithSpace": self.format_error(
                ValidationErrors.NODE_NAME_EMPTY, index_in_tag=15, index_in_tag_end=18, tag=0
            ),
        }
        self.validator_semantic(test_strings, expected_results, expected_errors, False)

    # What the CHARACTER_INVALID message for a tilde says a HED string may never contain.
    TILDE_ALLOWS = 'no HED string may contain [ ] ~ " or a control character (codes 0-31, 127-159)'

    def test_no_more_than_two_tildes(self):
        test_strings = {
            "noTildeGroup": "Event/Category/Initial context,(Item/Object/Vehicle/Train,Event/Category/Initial context)",
            "oneTildeGroup": "Event/Category/Initial context,(Item/Object/Vehicle/Car ~ Attribute/Object control/Perturb)",
            "twoTildeGroup": "Event/Category/Initial context,"
            "(Participant/ID 1 ~ Participant/Effect/Visual ~ Item/Object/Vehicle/Car, Item/ID/RedCar,"
            " Attribute/Visual/Color/Red)",
            "invalidTildeGroup": "Event/Category/Initial context,"
            "(Participant/ID 1 ~ Participant/Effect/Visual ~ Item/Object/Vehicle/Car,"
            " Item/ID/RedCar, Attribute/Visual/Color/Red ~ Attribute/Object control/Perturb)",
        }
        expected_results = {
            "noTildeGroup": True,
            "oneTildeGroup": False,
            "twoTildeGroup": False,
            "invalidTildeGroup": False,
        }
        expected_issues = {
            "noTildeGroup": [],
            "oneTildeGroup": self.format_error(
                ValidationErrors.CHARACTER_INVALID,
                source_string=test_strings["oneTildeGroup"],
                char_index=56,
                char_set="forbidden",
                code_point="U+007E",
                allows=self.TILDE_ALLOWS,
            ),
            "twoTildeGroup": self.format_error(
                ValidationErrors.CHARACTER_INVALID,
                source_string=test_strings["twoTildeGroup"],
                char_index=49,
                char_set="forbidden",
                code_point="U+007E",
                allows=self.TILDE_ALLOWS,
            )
            + self.format_error(
                ValidationErrors.CHARACTER_INVALID,
                source_string=test_strings["twoTildeGroup"],
                char_index=77,
                char_set="forbidden",
                code_point="U+007E",
                allows=self.TILDE_ALLOWS,
            ),
            "invalidTildeGroup": self.format_error(
                ValidationErrors.CHARACTER_INVALID,
                source_string=test_strings["invalidTildeGroup"],
                char_index=49,
                char_set="forbidden",
                code_point="U+007E",
                allows=self.TILDE_ALLOWS,
            )
            + self.format_error(
                ValidationErrors.CHARACTER_INVALID,
                source_string=test_strings["invalidTildeGroup"],
                char_index=77,
                char_set="forbidden",
                code_point="U+007E",
                allows=self.TILDE_ALLOWS,
            )
            + self.format_error(
                ValidationErrors.CHARACTER_INVALID,
                source_string=test_strings["invalidTildeGroup"],
                char_index=147,
                char_set="forbidden",
                code_point="U+007E",
                allows=self.TILDE_ALLOWS,
            ),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, False)


class RequiredTags(TestHed):
    schema_file = "../data/validator_tests/HED8.0.0_added_tests.mediawiki"

    @staticmethod
    def string_obj_func(validator):
        return partial(validator._group_validator.run_all_tags_validators)

    def test_includes_all_required_tags(self):
        test_strings = {
            "complete": "Animal-agent, Action",
            "missingAgent": "Action",
            "missingAction": "Animal-agent",
            "inSubGroup": "Animal-agent, (Action)",
            "missingAll": "Event",
        }
        expected_results = {
            "complete": True,
            "missingAgent": False,
            "missingAction": False,
            "inSubGroup": True,
            "missingAll": False,
        }
        expected_issues = {
            "complete": [],
            "missingAgent": self.format_error(
                ValidationErrors.REQUIRED_TAG_MISSING, tag_namespace="Agent/Animal-agent"
            ),
            "missingAction": self.format_error(ValidationErrors.REQUIRED_TAG_MISSING, tag_namespace="Action"),
            "inSubGroup": [],
            "missingAll": self.format_error(ValidationErrors.REQUIRED_TAG_MISSING, tag_namespace="Action")
            + self.format_error(ValidationErrors.REQUIRED_TAG_MISSING, tag_namespace="Agent/Animal-agent"),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, True)

    def test_multiple_copies_unique_tags(self):
        test_strings = {
            "legal": "Event-context,(Vehicle,Event), Animal-agent, Action",
            "multipleDesc": "Event-context,Event-context,Vehicle,(Vehicle,Event-context), Animal-agent, Action",
            # I think this is illegal in hed2 style schema now.
            "multipleDescIncShort": "Event-context,Organizational-property/Event-context, Animal-agent, Action",
        }
        expected_results = {"legal": True, "multipleDesc": False, "multipleDescIncShort": False}
        expected_issues = {
            "legal": [],
            "multipleDesc": self.format_error(
                ValidationErrors.TAG_NOT_UNIQUE, tag_namespace="Property/Organizational-property/Event-context"
            ),
            "multipleDescIncShort": self.format_error(
                ValidationErrors.TAG_NOT_UNIQUE, tag_namespace="Property/Organizational-property/Event-context"
            ),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, False)


class RequiredTagInDefinition(TestHed):
    schema_file = "../data/validator_tests/HED8.0.0_added_tests.mediawiki"

    @staticmethod
    def string_obj_func(validator):
        from hed.validator import DefValidator

        def_dict = DefValidator()
        return partial(def_dict.check_for_definitions)

    def test_includes_all_required_tags(self):
        test_strings = {
            "complete": "Animal-agent, Action, (Definition/labelWithRequired, (Action))",
        }
        expected_results = {
            "complete": False,
        }
        expected_issues = {
            "complete": self.format_error(DefinitionErrors.BAD_PROP_IN_DEFINITION, tag=3, def_name="labelWithRequired"),
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, True)


class TestHedSpecialUnits(TestHed):
    compute_forms = True
    schema_file = "../data/validator_tests/HED8.0.0_added_tests.mediawiki"

    @staticmethod
    def string_obj_func(validator):
        return partial(validator._validate_individual_tags_in_hed_string)


class TestHedAllowedCharacters(TestHed):
    compute_forms = True
    schema_file = "../data/schema_tests/schema_utf8.mediawiki"

    @staticmethod
    def string_obj_func(validator):
        return partial(validator._validate_individual_tags_in_hed_string)

    def test_special_units(self):
        test_strings = {
            "ascii": "Ascii/bad-date",
            "illegalTab": "Ascii/bad-dat\t",
            "allowTab": "Nonascii/Cafe\t",
        }
        expected_results = {"ascii": True, "illegalTab": False, "allowTab": True}

        expected_issues = {
            "ascii": [],
            "illegalTab": self.format_error(
                ValidationErrors.INVALID_VALUE_CLASS_CHARACTER,
                tag=0,
                problem_tag="\t",
                value_class="textClass",
                char_index=13,
                char_set="text",
                code_point="U+0009",
                allows="textClass allows " + _SETS.describe(["text"]),
            ),
            "allowTab": [],
        }
        self.validator_semantic(test_strings, expected_results, expected_issues, True)


class TestReleased850Units(unittest.TestCase):
    """Unit rules against the released, bundled HED 8.5.0 (Quantity/# takes every unit class through anyUnits)."""

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = load_schema_version("8.5.0")
        cls.validator = HedValidator(cls.hed_schema)

    def codes(self, text):
        issues = self.validator.validate(HedString(text, self.hed_schema), allow_placeholders=False)
        return sorted({issue["code"] for issue in issues})

    def test_derived_si_unit_symbol_is_valid(self):
        self.assertEqual(self.codes("Quantity/3 uV"), [])

    def test_unit_symbols_are_case_sensitive(self):
        self.assertEqual(self.codes("Quantity/3 UV"), [ValidationErrors.UNITS_INVALID])

    def test_derived_default_unit_resolves(self):
        # currentUnits has defaultUnits=mA, a form derived from A by an SI modifier.
        self.assertEqual(self.codes("Quantity/3 mA"), [])

    def test_unit_without_symbol_takes_no_modifier_symbol(self):
        # calorie has no unit symbol, so kcal is not a unit (kilocalorie is).
        self.assertEqual(self.codes("Quantity/3 kcal"), [ValidationErrors.UNITS_INVALID])
        self.assertEqual(self.codes("Quantity/3 kilocalorie"), [])

    def test_deprecated_unit_prefix_is_not_accepted(self):
        self.assertEqual(self.codes("Quantity/$5"), [ValidationErrors.VALUE_INVALID])
        self.assertEqual(self.codes("Quantity/5 dollars"), [])


class TestSlashesAndBlanksInValues(unittest.TestCase):
    """HED specification 3.2.2 and TAG_INVALID b and c (issue #1532): only the tag path and the slash that begins a
    value are checked for blanks and extra slashes; inside a value the value class decides."""

    TAG_INVALID = [ValidationErrors.TAG_INVALID]

    @classmethod
    def setUpClass(cls):
        cls.hed_schema = load_schema_version("8.5.0")
        cls.defs = DefinitionDict(
            ["(Definition/Note/#, (Description/#))", "(Definition/Acc/#, (Acceleration/# m-per-s^2, Red))"],
            cls.hed_schema,
        )
        cls.validator = HedValidator(cls.hed_schema, cls.defs)

    def codes(self, text):
        issues = self.validator.validate(HedString(text, self.hed_schema, self.defs), allow_placeholders=False)
        return sorted({issue["code"] for issue in issues})

    def check(self, expected):
        for text, codes in expected.items():
            with self.subTest(text=text):
                self.assertEqual(self.codes(text), codes)

    def test_blank_next_to_slash_inside_value_is_valid(self):
        self.check(
            {
                "Description/left / right": [],
                "Description/left /right": [],
                "Description/left/ right": [],
                "Description/a / b / c": [],
                "Def/Note/left / right": [],
            }
        )

    def test_blank_next_to_slash_of_path_or_value_start(self):
        self.check(
            {
                "Description/ left / right": self.TAG_INVALID,
                "Description/ abc": self.TAG_INVALID,
                "Label/ abc": self.TAG_INVALID,
                "Event/ Sensory-event": self.TAG_INVALID,
                "Def/Note/ left": self.TAG_INVALID,
                "Def/ Note/x": self.TAG_INVALID,
                "Def/Note /x": self.TAG_INVALID,
                "(Definition/My / def, (Red))": self.TAG_INVALID,
                "Item/my  ext": self.TAG_INVALID,
                "Item/ext/ more": self.TAG_INVALID,
            }
        )

    def test_blanks_inside_value_judged_by_value_class(self):
        self.check(
            {
                "Description/This is  text": [],
                "(Duration/3  ms, (Red))": [ValidationErrors.UNITS_INVALID],
                "Label/my  label": [ValidationErrors.CHARACTER_INVALID],
                "Label/my label": [ValidationErrors.CHARACTER_INVALID],
            }
        )

    def test_slashes_inside_value_judged_by_value_class(self):
        self.check(
            {
                "Description/a//b": [],
                "Description/abc/": [],
                "Description//abc": [],
                "Description/a/": [],
                "Label/a//b": [ValidationErrors.CHARACTER_INVALID],
                "Def/Acc/4.5/": [ValidationErrors.DEF_INVALID, ValidationErrors.VALUE_INVALID],
            }
        )

    def test_slashes_of_tag_path(self):
        # The strings of hed-tests tag-has-leading-trailing-or-consecutive-slashes that stay TAG_INVALID.
        self.check(
            {
                "/Event": self.TAG_INVALID,
                "Red/": self.TAG_INVALID,
                "Event//Sensory-event": self.TAG_INVALID,
                "//Event": self.TAG_INVALID,
                "Body-part/Head-part//Brain": self.TAG_INVALID,
                "Description/": self.TAG_INVALID,
                "Def/Note/": self.TAG_INVALID,
                "Body-part/Head-part/Brain": [],
                "Label/Red, Informational-property/Label/Blue": [],
            }
        )
        self.assertIn(ValidationErrors.TAG_INVALID, self.codes("/ /Def/Acc/4.5 ms/"))


if __name__ == "__main__":
    unittest.main()
