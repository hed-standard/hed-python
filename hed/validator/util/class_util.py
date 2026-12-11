"""Utilities to support HED validation."""

import warnings

from hed.errors.error_reporter import ErrorHandler
from hed.errors.error_types import ValidationErrors
from hed.schema.hed_schema_constants import HedKey
from hed.validator.util.char_util import UNCLASSED_VALUE_SETS, CharRexValidator
from hed.validator.util.character_sets import code_point


class UnitValueValidator:
    """Validates units."""

    def __init__(self, modern_allowed_char_rules=False, value_validators=None, hed_schema=None):
        """Validates the unit and value classes on a given tag.

        Parameters:
            modern_allowed_char_rules (bool): If True, use the 8.3.0 and later character rules.
            value_validators (dict or None): Deprecated, removed in hedtools 2.0.0. Accepted so
                that existing callers keep working; it has no effect. The per-class validator
                functions it used to override were never reached by validation.
            hed_schema (HedSchema, HedSchemaGroup or None): The schema being validated against; it decides
                whether a value class's own declaration or the specification's defaults define its
                characters (``CharRexValidator.allowed_names``).

        Notes:
            The per-character sets and the whole-value rules of each value class come from the
            specification's ``character_sets.json`` (``hed/validator/data/``) through ``CharRexValidator``;
            there is no per-class validator function.
        """

        if value_validators is not None:
            warnings.warn(
                "The value_validators= parameter of UnitValueValidator is deprecated and will be removed in "
                "hedtools 2.0.0; it has no effect. Value class rules come from hed/validator/data/character_sets.json.",
                DeprecationWarning,
                stacklevel=2,
            )
        self._validate_characters = modern_allowed_char_rules
        self._char_validator = CharRexValidator(modern_allowed_char_rules, hed_schema=hed_schema)

    def check_tag_unit_class_units_are_valid(
        self,
        original_tag,
        validate_text,
        report_as=None,
        error_code=None,
        allow_placeholders=True,
        index_offset=0,
        check_deprecated=True,
    ) -> list[dict]:
        """Report incorrect unit class or units, and a deprecated unit or unit modifier.

        Parameters:
            original_tag (HedTag): The original tag that is used to report the error.
            validate_text (str): The text to validate.
            report_as (HedTag): Report errors as coming from this tag, rather than original_tag.
            error_code (str or None): Report the errors found (not a deprecation warning) under this code.
            allow_placeholders (bool): Whether placeholders are allowed (affects value class validation for "#")
            index_offset (int): Where validate_text starts within the extension of report_as, for the
                character index of an issue (a Def tag's placeholder value follows its label).
            check_deprecated (bool): Report ELEMENT_DEPRECATED for a deprecated unit or unit modifier. False
                when the units were written elsewhere and are reported there (a definition's units, met
                again in a Def expansion).

        Returns:
            list: Validation issues. Each issue is a dictionary.
        """
        if not original_tag.is_unit_class_tag():
            return []

        validation_issues = []
        # Check the units first
        stripped_value, units = original_tag.get_stripped_unit_value(validate_text)
        if not stripped_value:
            # stripped_value is None only when invalid units are present
            validation_issues += self._report_bad_units(original_tag, report_as)
            return self.report_errors_as(validation_issues, error_code)

        # A warning, so it is kept out of the error code override below.
        deprecated_issues = self._check_units_deprecated(original_tag, units, report_as) if check_deprecated else []

        # If value is a placeholder (#) and placeholders are allowed, it's valid
        # Invalid units would have been caught above (stripped_value would be None)
        if stripped_value == "#" and allow_placeholders:
            return deprecated_issues

        # Check the value classes
        # If placeholders are NOT allowed, "#" will fail value class validation (e.g., not a valid number)
        validation_issues += self._check_value_class(
            original_tag, stripped_value, report_as, validate_text=validate_text, index_offset=index_offset
        )

        return self.report_errors_as(validation_issues, error_code) + deprecated_issues

    @staticmethod
    def report_errors_as(issues, error_code) -> list[dict]:
        """Report each issue under error_code instead of its own code, as an actual_error override does.

        Parameters:
            issues (list[dict]): Issues found in a value, for example a Def tag's placeholder value.
            error_code (str or None): The code to report, or None to leave the issues unchanged.

        Returns:
            list[dict]: The same issues, one for each problem found.

        Notes:
            - A bad value or bad units in a Def or Def-expand placeholder value is DEF_INVALID (c) or
              DEF_EXPAND_INVALID (c) of the specification (Appendix B), and is reported once, under that code.
        """
        if error_code:
            for issue in issues:
                issue["code"] = error_code
        return issues

    @staticmethod
    def _check_units_deprecated(original_tag, units, report_as):
        """Report ELEMENT_DEPRECATED once when the unit or one of its modifiers has been deprecated.

        Specification Appendix B, ELEMENT_DEPRECATED b: a unit or unit modifier has been deprecated.

        Parameters:
            original_tag (HedTag): The tag whose units were accepted.
            units (str or None): The units string, as written.
            report_as (HedTag or None): Report as this tag.

        Returns:
            list: A single warning, or an empty list.
        """
        if not units:
            return []
        _, _, unit_entry = original_tag._get_tag_units_portion(f"0 {units}", original_tag.unit_classes)
        if unit_entry is None:
            return []
        elements = [unit_entry, *unit_entry.derivative_modifiers.get(units, ())]
        deprecated = [element.name for element in elements if element.has_attribute(HedKey.DeprecatedFrom)]
        if not deprecated:
            return []
        return ErrorHandler.format_error(
            ValidationErrors.ELEMENT_DEPRECATED, tag=report_as if report_as else original_tag, element=deprecated[0]
        )

    def check_tag_value_class_valid(self, original_tag, validate_text, report_as=None, index_offset=0) -> list[dict]:
        """Report an invalid value portion.

        Parameters:
            original_tag (HedTag): The original tag that is used to report the error.
            validate_text (str): The text to validate.
            report_as (HedTag): Report errors as coming from this tag, rather than original_tag.
            index_offset (int): Where validate_text starts within the extension of report_as, for the
                character index of an issue.

        Returns:
            list: Validation issues.
        """
        return self._check_value_class(original_tag, validate_text, report_as, index_offset=index_offset)

    def _allowed_names(self, class_name, class_entry=None, owner=None):
        """Return the character-set names in force for *class_name* (see ``CharRexValidator.allowed_names``).

        Parameters:
            class_name (str): The value class name.
            class_entry (HedSchemaEntry or None): The class's entry, whose ``allowedCharacter`` is the declaration.
            owner (HedSchema or None): The schema that owns the tag; its standard version sets the policy.
        """
        declared = None
        if class_entry is not None:
            declared = [name for name in class_entry.attributes.get("allowedCharacter", "").split(",") if name]
        return self._char_validator.allowed_names(class_name, declared, hed_schema=owner)

    def _get_problem_indices(self, stripped_value, allowed_names, start_index=0):
        sets = self._char_validator.character_sets
        return [(char, index + start_index) for index, char in sets.problem_characters(stripped_value, allowed_names)]

    def _describe_allowed(self, class_name, allowed_names) -> str:
        """Say what *class_name* allows, for a CHARACTER_INVALID message."""
        sets = self._char_validator.character_sets
        subject = class_name if class_name else "a value with no value class"
        return f"{subject} allows {sets.describe(list(allowed_names))}"

    def _check_value_class(self, original_tag, stripped_value, report_as, validate_text=None, index_offset=0):
        """Return any issues found if this is a value tag,

        Parameters:
            original_tag (HedTag): The original tag that is used to report the error.
            stripped_value (str): value without units
            report_as (HedTag): Report as this tag.
            validate_text (str or None): The text stripped_value came from; the extension of original_tag
                when None.
            index_offset (int): Where validate_text starts within the extension of report_as.

        Returns:
            list:  List of dictionaries of validation issues.

        Notes:
            A character index is relative to the tag the issue is reported as. For a Def or Def-expand tag the
            validated tag is the definition's placeholder tag with the value substituted, so the index is
            rebuilt from the Def tag's base and the offset of the value within its extension.
        """

        if not original_tag.is_takes_value_tag():
            return []

        value_classes = original_tag.value_classes
        owner = self._char_validator.schema_for_tag(original_tag)
        if validate_text is None:
            validate_text = original_tag.extension
        report_as = report_as if report_as else original_tag
        start_index = len(report_as.org_base_tag) + 1 + index_offset + validate_text.find(stripped_value)

        if not value_classes:
            # A placeholder with no valueClass takes value-text: the characters a value may contain without
            # changing the structure of the HED string it is substituted into (specification 3.1.4.6 and 2.2).
            names = list(UNCLASSED_VALUE_SETS)
            errors = self._get_problem_indices(stripped_value, names, start_index=start_index)
            return self.report_value_char_errors(
                "", errors, report_as, char_set=", ".join(names), allows=self._describe_allowed("", names)
            )

        classes = list(value_classes.keys())
        class_valid = {}
        rule_failures = {}
        for class_name in classes:
            class_valid[class_name] = self._char_validator.is_valid_value(stripped_value, class_name)
            if not class_valid[class_name]:
                rule_failures[class_name] = self._char_validator.value_failure(stripped_value, class_name)

        char_errors = {}
        allowed = {}
        for class_name in classes:
            allowed[class_name] = self._allowed_names(class_name, value_classes[class_name], owner)
            char_errors[class_name] = self._get_problem_indices(stripped_value, allowed[class_name], start_index)
            if class_valid[class_name] and not char_errors[class_name]:  # We have found a valid class
                return []

        return self.report_value_errors(
            char_errors, class_valid, report_as, allowed_names=allowed, rule_failures=rule_failures
        )

    def report_value_errors(self, error_dict, class_valid, report_as, allowed_names=None, rule_failures=None):
        """Build validation issues from per-class character error and validity dicts.

        Parameters:
            error_dict (dict): Mapping of class name to list of (char, index) problem tuples.
            class_valid (dict): Mapping of class name to a validity result (``True``, ``re.Match``, or ``False``)
                indicating whether the full value passed word-level format validation for that class.
            report_as (HedTag): The tag object used as context in error reporting.
            allowed_names (dict or None): Mapping of class name to the character-set names in force for it,
                for the messages and the ``char_set`` issue key.
            rule_failures (dict or None): Mapping of class name to the whole-value rule the value broke
                (``CharRexValidator.value_failure``); the class's rule description when absent.

        Returns:
            list[dict]: Validation issue dictionaries.

        """
        validation_issues = []
        allowed_names = allowed_names or {}
        rule_failures = rule_failures or {}
        sets = self._char_validator.character_sets
        for class_name, errors in error_dict.items():
            if not errors and class_valid[class_name]:
                continue
            elif not class_valid[class_name]:
                validation_issues += ErrorHandler.format_error(
                    ValidationErrors.INVALID_VALUE_CLASS_VALUE,
                    index_in_tag=0,
                    index_in_tag_end=len(report_as.org_tag),
                    value_class=class_name,
                    tag=report_as,
                    rule=rule_failures.get(class_name) or sets.word_rule_description(class_name),
                )
            elif errors:
                names = allowed_names.get(class_name, [])
                validation_issues.extend(
                    self.report_value_char_errors(
                        class_name,
                        errors,
                        report_as,
                        char_set=", ".join(names),
                        allows=self._describe_allowed(class_name, names),
                    )
                )
        return validation_issues

    @staticmethod
    def report_value_char_errors(class_name, errors, report_as, char_set=None, allows=None):
        """Build the validation issue for the first invalid character within a value class string.

        Parameters:
            class_name (str): The value class name that detected the errors ("" for a value with no class).
            errors (list[tuple[str, int]]): Character/index pairs of invalid characters.
            report_as (HedTag): The tag object used as context in error reporting.
            char_set (str or None): The ``char_set`` issue key: the character-set names the value failed.
            allows (str or None): What the class allows, for the message.

        Returns:
            list[dict]: One validation issue for the first invalid character, and one for the first "#" if
                there is one.

        Notes:
            - A value with invalid characters is one defect of its tag, however many of them it has, so only
              the first is reported. The message quotes the tag and says what the value class allows.
            - A "#" is a misplaced placeholder, which is a different defect from the other characters (in
              ``Label/a#?`` the # and the ? are two problems), so the first of each is reported.

        """
        validation_issues = []
        first_placeholder = next((error for error in errors if error[0] == "#"), None)
        first_other = next((error for error in errors if error[0] != "#"), None)
        for character, index in sorted(filter(None, (first_placeholder, first_other)), key=lambda error: error[1]):
            if character in "{}":
                validation_issues += ErrorHandler.format_error(
                    ValidationErrors.CURLY_BRACE_UNSUPPORTED_HERE, tag=report_as, problem_tag=character
                )
            else:
                validation_issues += ErrorHandler.format_error(
                    ValidationErrors.INVALID_VALUE_CLASS_CHARACTER,
                    tag=report_as,
                    value_class=class_name,
                    problem_tag=character,
                    char_index=index,
                    char_set=char_set,
                    code_point=code_point(character),
                    allows=allows,
                )
        return validation_issues

    @staticmethod
    def _report_bad_units(original_tag, report_as):
        """Returns an issue noting this is bad units

        Parameters:
            original_tag (HedTag): The original tag that is used to report the error.
            report_as (HedTag): Report as this tag.

        Returns:
            list:  List of dictionaries of validation issues.

        """
        report_as = report_as if report_as else original_tag
        tag_unit_class_units = original_tag.get_tag_unit_class_units()
        return ErrorHandler.format_error(ValidationErrors.UNITS_INVALID, tag=report_as, units=tag_unit_class_units)
