"""Top level validation of HED strings."""

import re

from hed.errors import error_reporter
from hed.errors.error_types import DefinitionErrors, ErrorSeverity, ValidationErrors
from hed.models.model_constants import DefTagNames
from hed.validator.def_validator import DefValidator
from hed.validator.util import CharRexValidator, GroupValidator, StringValidator, TagValidator, UnitValueValidator
from hed.validator.util.character_sets import code_point


class HedValidator:
    """Top level validation of HED strings.

    This module contains the HedValidator class which is used to validate the tags in a HED string or a file.
    The file types include .tsv, .txt, and .xlsx. To get the validation issues after creating a
    HedValidator class call the get_validation_issues() function.
    """

    def __init__(self, hed_schema, def_dicts=None, definitions_allowed=False):
        """Constructor for the HedValidator class.

        Parameters:
            hed_schema (HedSchema or HedSchemaGroup): HedSchema object to use for validation.
            def_dicts (DefinitionDict or list or dict): the def dicts to use for validation
            definitions_allowed (bool): If False, flag definitions found as errors
        """
        if hed_schema is None:
            raise ValueError("HedSchema required for validation")

        self._hed_schema = hed_schema

        self._def_validator = DefValidator(def_dicts, hed_schema)
        self._definitions_allowed = definitions_allowed

        self._validate_characters = hed_schema.schema_83_props

        self._unit_validator = UnitValueValidator(
            modern_allowed_char_rules=self._validate_characters, hed_schema=hed_schema
        )
        self._char_validator = CharRexValidator(
            modern_allowed_char_rules=self._validate_characters, hed_schema=hed_schema
        )
        self._string_validator = StringValidator()
        self._tag_validator = TagValidator()
        self._group_validator = GroupValidator(hed_schema)

    def validate(self, hed_string, allow_placeholders, error_handler=None) -> list[dict]:
        """Validate the HED string object using the schema.

        Parameters:
            hed_string (HedString): the string to validate.
            allow_placeholders (bool): allow placeholders in the string.
            error_handler (ErrorHandler or None): the error handler to use, creates a default one if none passed.

        Returns:
            list[dict]: A list of issues for HED string.
        """
        if not error_handler:
            error_handler = error_reporter.ErrorHandler()
        issues = []
        issues += self.run_basic_checks(hed_string, allow_placeholders=allow_placeholders)
        error_handler.add_context_and_filter(issues)
        if error_reporter.check_for_any_errors(issues):
            return issues
        new_issues = self.run_full_string_checks(hed_string)
        error_handler.add_context_and_filter(new_issues)
        return issues + new_issues

    def run_basic_checks(self, hed_string, allow_placeholders) -> list[dict]:
        """Run basic validation checks on a HED string.

        Parameters:
            hed_string (HedString): The HED string to validate.
            allow_placeholders (bool): Whether placeholders are allowed in the HED string.

        Returns:
            list[dict]: A list of issues found during validation. Each issue is represented as a dictionary.

        Notes:
            - This method performs initial validation checks on the HED string, including character validation and tag validation.
            - It checks for invalid characters, calculates canonical forms, and validates individual tags.
            - If any issues are found during these checks, the method stops and returns the issues immediately.
            - The method also validates definition tags if applicable.

        """
        issues = []
        issues += self._run_hed_string_validators(hed_string, allow_placeholders)
        if error_reporter.check_for_any_errors(issues):
            return issues
        if hed_string == "n/a":
            return issues
        for tag in hed_string.get_all_tags():
            issues += self._run_validate_tag_characters(tag, allow_placeholders=allow_placeholders)
        issues += hed_string._calculate_to_canonical_forms(self._hed_schema)
        if error_reporter.check_for_any_errors(issues):
            return issues
        tag_issues = self._validate_individual_tags_in_hed_string(hed_string, allow_placeholders=allow_placeholders)
        issues += tag_issues
        issues += self._def_validator.validate_def_tags(hed_string, self._ids_of_tags_with_errors(tag_issues))
        return issues

    def run_full_string_checks(self, hed_string, *, required_tags=True, unique_tags=True) -> list[dict]:
        """Run all full-string validation checks on a HED string.

        Parameters:
            hed_string (HedString): The HED string to validate.
            required_tags (bool): Run the required-tag check. Pass False for a fragment of a row (a HED cell,
                a sidecar string): the tag it lacks may come from another column, so the check needs the
                assembled row.
            unique_tags (bool): Run the unique-tag check. A unique tag repeated inside a fragment is repeated
                in the row too, so this check is safe on a fragment; pass False to leave it to assembly.

        Returns:
            list[dict]: A list of issues found during validation. Each issue is represented as a dictionary.

        Notes:
            - This method iterates through a series of validation checks defined in the `checks` list.
            - Each check is a callable function that takes `hed_string` as input and returns a list of issues.
            - If any check returns issues, the method stops and returns those issues immediately.
            - If no issues are found, an empty list is returned.
            - The group-level checks (tag placement, reserved groups, duplicates, Onset and Offset) always
              run: a group in a fragment is a group of the row.

        """

        def row_tag_checks(string_obj):
            tags = string_obj.get_all_tags()
            issues = []
            if required_tags:
                issues += self._group_validator.check_for_required_tags(tags)
            if unique_tags:
                issues += self._group_validator.check_multiple_unique_tags_exist(tags)
            return issues

        checks = [
            row_tag_checks,
            self._group_validator.run_tag_level_validators,
            self._def_validator.validate_onset_offset,
        ]

        for check in checks:
            issues = check(hed_string)  # Call each function with `hed_string`
            if issues:
                return issues

        return []  # Return an empty list if no issues are found

    # Todo: mark semi private/actually private below this
    def _run_validate_tag_characters(self, original_tag, allow_placeholders) -> list[dict]:
        """Basic character validation of tags

        Parameters:
            original_tag (HedTag): A original tag.
            allow_placeholders (bool): Allow value class or extensions to be placeholders rather than a specific value.

        Returns:
            list[dict]: The validation issues associated with the characters. Each issue is dictionary.

        """
        return self._char_validator.check_tag_invalid_chars(original_tag, allow_placeholders)

    def _run_hed_string_validators(self, hed_string_obj, allow_placeholders=False) -> list[dict]:
        """Basic high level checks of the HED string for illegal characters

           Catches fully banned characters, out of order parentheses, commas, repeated slashes, etc.

        Parameters:
            hed_string_obj (HedString): A HED string.
            allow_placeholders (bool): Allow placeholder and curly brace characters

        Returns:
            list[dict]: The validation issues associated with a HED string. Each issue is a dictionary.
        """
        validation_issues = []
        validation_issues += self._char_validator.check_invalid_character_issues(
            hed_string_obj.get_original_hed_string(), allow_placeholders
        )
        validation_issues += self._string_validator.run_string_validator(hed_string_obj)
        for original_tag in hed_string_obj.get_all_tags():
            validation_issues += self.check_prefix_without_tag(original_tag) or self.check_tag_formatting(original_tag)
        return validation_issues

    pattern_prefix_only = re.compile(r"[A-Za-z]+:")

    def check_prefix_without_tag(self, original_tag) -> list[dict]:
        """Report a namespace prefix with no tag after it (Ex: ``ts:`` in ``Red, ts:`` or ``(ts:)``).

        Such a prefix is an empty tag: TAG_EMPTY.

        Parameters:
            original_tag (HedTag): The original tag that is used to report the error.

        Returns:
            list[dict]: Validation issues. Each issue is a dictionary.
        """
        if not self.pattern_prefix_only.fullmatch(original_tag.org_tag.strip()):
            return []
        return error_reporter.ErrorHandler.format_error(ValidationErrors.HED_PREFIX_WITHOUT_TAG, tag=original_tag)

    pattern_doubleslash = re.compile(r"([ 	/]{2,}|^/|/$)")
    _two_part_value_tags = {DefTagNames.DEF_KEY, DefTagNames.DEF_EXPAND_KEY, DefTagNames.DEFINITION_KEY}

    def check_tag_formatting(self, original_tag) -> list[dict]:
        """Report repeated or erroneous slashes and blanks next to a slash of the tag path.

        A blank before or after a slash of the tag path, of a tag extension, or of the slash that begins a value is
        TAG_INVALID, as are leading, trailing and consecutive slashes in the tag path. A slash inside a value is part
        of the value, and blanks inside a value are judged by the value class, not here. For ``Definition``,
        ``Def`` and ``Def-expand`` the slash before the second part of the value is treated like the slash that
        begins the value.

        Parameters:
            original_tag (HedTag): The original tag that is used to report the error.

        Returns:
            list[dict]: Validation issues. Each issue is a dictionary.
        """
        text = original_tag.org_tag
        spans = []
        if original_tag.is_takes_value_tag() and original_tag._extension_value:
            value_slash = len(text) - len(original_tag._extension_value)
            spans += [match.span() for match in self.pattern_doubleslash.finditer(text[:value_slash])]
            slashes = [value_slash]
            if original_tag.short_base_tag in self._two_part_value_tags:
                second = text.find("/", value_slash + 1)
                if second != -1:
                    slashes.append(second)
            for slash in slashes:
                spans += self._blank_slash_spans(text, slash)
        else:
            spans = [match.span() for match in self.pattern_doubleslash.finditer(text)]

        if not spans:
            return []
        # Several misplaced slashes or blanks in one tag are one defect of that tag: only the first is reported.
        start, end = min(spans)
        return error_reporter.ErrorHandler.format_error(
            ValidationErrors.NODE_NAME_EMPTY,
            tag=original_tag,
            index_in_tag=start,
            index_in_tag_end=end,
        )

    @staticmethod
    def _blank_slash_spans(text, slash) -> list[tuple[int, int]]:
        """Return the spans of blanks directly before or after the slash at ``slash``, or of the slash if nothing follows.

        Parameters:
            text (str): The tag as written.
            slash (int): The index of a slash that separates a tag from its value (or the two parts of a value).

        Returns:
            list[tuple[int, int]]: (start, end) of each problem.
        """
        start = slash
        while start > 0 and text[start - 1] in " 	":
            start -= 1
        end = slash + 1
        while end < len(text) and text[end] in " 	":
            end += 1
        if start < slash or end > slash + 1 or end == len(text):
            return [(start, end)]
        return []

    def validate_units(
        self,
        original_tag,
        validate_text=None,
        report_as=None,
        error_code=None,
        index_offset=0,
        allow_placeholders=True,
        check_deprecated=True,
    ) -> list[dict]:
        """Validate units and value classes

        Parameters:
            original_tag (HedTag): The source tag
            validate_text (str): the text we want to validate, if not the full extension.
            report_as (HedTag): Report the error tag as coming from a different one.
                               Mostly for definitions that expand.
            error_code (str): The code to override the error as. Again mostly for def/def-expand tags.
            index_offset (int): Offset into the extension validate_text starts at
            allow_placeholders (bool): Whether placeholders are allowed (affects value class validation for "#")
            check_deprecated (bool): Report a deprecated unit or unit modifier (False for units written in a
                definition, which are reported there).

        Returns:
            list[dict]: Issues found from units
        """
        if validate_text is None:
            validate_text = original_tag.extension
        issues = []
        if validate_text == "#" and allow_placeholders:
            return []
        if original_tag.is_unit_class_tag():
            issues += self._unit_validator.check_tag_unit_class_units_are_valid(
                original_tag,
                validate_text,
                report_as=report_as,
                error_code=error_code,
                allow_placeholders=allow_placeholders,
                index_offset=index_offset,
                check_deprecated=check_deprecated,
            )
        elif original_tag.is_value_class_tag() or original_tag.is_takes_value_tag():
            # A placeholder without a valueClass takes textClass values, whose character set is value-text.
            issues += self._unit_validator.report_errors_as(
                self._unit_validator.check_tag_value_class_valid(
                    original_tag, validate_text, report_as=report_as, index_offset=index_offset
                ),
                error_code,
            )
        elif original_tag.extension:
            issues += self._unit_validator.report_errors_as(
                self._char_validator.check_for_invalid_extension_chars(
                    original_tag, validate_text, index_offset=index_offset
                ),
                error_code,
            )

        return issues

    @staticmethod
    def _ids_of_tags_with_errors(issues) -> set[int]:
        """Return the id() of each tag that the given issues report an error (not a warning) for."""
        return {
            id(issue["source_tag"])
            for issue in issues
            if "source_tag" in issue and issue["severity"] == ErrorSeverity.ERROR
        }

    def _validate_individual_tags_in_hed_string(self, hed_string_obj, allow_placeholders=False) -> list[dict]:
        """Validate individual tags in a HED string.

        Parameters:
           hed_string_obj (HedString): A HedString  object.
           allow_placeholders (bool): Allow placeholders in the tags.

        Returns:
           list[dict]: The issues associated with the individual tags. Each issue is a dictionary.

        Notes:
            - A bad value of a Def-expand tag is written again in the group beside it. It is reported once, at the
              Def-expand tag (DEF_EXPAND_INVALID). Other units after it in the group are another error.

        """
        from hed.models.model_constants import TopTagReturnType

        validation_issues = []
        definition_groups = hed_string_obj.find_top_level_tags(
            anchor_tags={DefTagNames.DEFINITION_KEY}, include_groups=TopTagReturnType.GROUPS
        )
        all_definition_groups = [group for sub_group in definition_groups for group in sub_group.get_all_groups()]
        # The id() of a group -> the bad values of the Def-expand tags in it and in the groups that hold it, each as
        # written in the Def-expand tag and as the definition writes it.
        bad_def_expand_values = {}
        for group in hed_string_obj.get_all_groups():
            is_definition = group in all_definition_groups
            bad_values = bad_def_expand_values.get(id(group._parent), [])
            bad_def_expand_values[id(group)] = list(bad_values)
            for hed_tag in group.tags():
                if not self._definitions_allowed and hed_tag.short_base_tag == DefTagNames.DEFINITION_KEY:
                    validation_issues += error_reporter.ErrorHandler.format_error(
                        DefinitionErrors.BAD_DEFINITION_LOCATION, hed_tag
                    )
                validation_issues += self._tag_validator.run_individual_tag_validators(
                    hed_tag, allow_placeholders=allow_placeholders, is_definition=is_definition
                )
                # When placeholders are not allowed, the tag validator has reported each # outside a definition
                # as PLACEHOLDER_INVALID; the value checks below would report the same # again. Only units
                # written after it are still checked.
                value_start = len(validation_issues)
                placeholder_reported = not allow_placeholders and not is_definition and "#" in hed_tag.extension
                if placeholder_reported:
                    validation_issues += self._validate_units_after_reported_placeholder(hed_tag)
                elif (
                    hed_tag.short_base_tag == DefTagNames.DEF_KEY
                    or hed_tag.short_base_tag == DefTagNames.DEF_EXPAND_KEY
                ):
                    # A Def or Def-expand inside a definition is DEFINITION_INVALID whatever its value, and is
                    # reported when the definition's contents are checked.
                    if not is_definition:
                        def_issues = self._def_validator.validate_def_value_units(
                            hed_tag, self, allow_placeholders=allow_placeholders
                        )
                        validation_issues += def_issues
                        if hed_tag.short_base_tag == DefTagNames.DEF_EXPAND_KEY and self._ids_of_tags_with_errors(
                            def_issues
                        ):
                            bad_def_expand_values[id(group)].append(
                                (hed_tag.extension.partition("/")[2], self._def_validator.value_in_definition(hed_tag))
                            )
                elif hed_tag.short_base_tag == DefTagNames.DEFINITION_KEY:
                    validation_issues += self._validate_definition_value(hed_tag, allow_placeholders)
                elif allow_placeholders and self._placeholder_not_whole_value(hed_tag):
                    validation_issues += self._report_placeholder_not_whole_value(hed_tag)
                elif allow_placeholders and hed_tag.is_unit_class_tag() and hed_tag.extension.startswith("# "):
                    # If placeholder is followed by units (e.g., "# m-per-s^2"), validate the units
                    validation_issues += self.validate_units(hed_tag, allow_placeholders=allow_placeholders)
                elif not (allow_placeholders and "#" in hed_tag.extension):
                    validation_issues += self.validate_units(hed_tag, allow_placeholders=allow_placeholders)
                for bad_value, value_in_definition in bad_values:
                    validation_issues[value_start:] = self._without_repeated_value_errors(
                        validation_issues[value_start:], hed_tag, bad_value, value_in_definition
                    )

        return validation_issues

    @staticmethod
    def _without_repeated_value_errors(issues, hed_tag, bad_value, value_in_definition) -> list[dict]:
        """Remove the errors of a tag in a Def-expand group that repeat the error of the Def-expand tag's value.

        Parameters:
            issues (list[dict]): The value and unit issues of the tag.
            hed_tag (HedTag): A tag in the group beside the Def-expand tag.
            bad_value (str): The value of the Def-expand tag, which is already reported.
            value_in_definition (str or None): That value as the definition writes it, with any units.

        Returns:
            list[dict]: The issues that are not a repeat: all of them if the tag has another value, the warnings, and
                UNITS_INVALID for units after the value that are not those of the definition.
        """
        value = hed_tag.extension
        if not bad_value or value != bad_value and not value.startswith(bad_value + " "):
            return issues
        own_units = value not in (bad_value, value_in_definition)
        return [
            issue
            for issue in issues
            if issue["severity"] != ErrorSeverity.ERROR
            or (own_units and issue["code"] == ValidationErrors.UNITS_INVALID)
        ]

    def _validate_units_after_reported_placeholder(self, hed_tag) -> list[dict]:
        """Check the value of a tag whose # has already been reported as PLACEHOLDER_INVALID, without that #.

        Parameters:
            hed_tag (HedTag): A tag with # in its extension, in a string that does not allow placeholders.

        Returns:
            list[dict]: The value, extension and unit issues that do not come from a #: UNITS_INVALID for
                ``Acceleration/# fish``, CHARACTER_INVALID for the ``?`` in ``Label/a#?``, TAG_EXTENSION_INVALID
                for the ``?`` in ``Item/a#?``, ELEMENT_DEPRECATED for a deprecated unit after the #. Nothing for
                ``Label/#``, ``Label/x#``, ``Item/Blech/# g``, ``Def/Acc/#`` or ``Acceleration/#3 m-per-s^2``, whose
                only problem is the # already reported.
        """
        if hed_tag.short_base_tag in (DefTagNames.DEF_KEY, DefTagNames.DEF_EXPAND_KEY):
            return []
        stripped_value, _ = hed_tag.get_stripped_unit_value(hed_tag.extension)
        number_sign = code_point("#")
        blank = code_point(" ")
        return [
            issue
            for issue in self.validate_units(hed_tag, allow_placeholders=True)
            if issue.get("code_point") != number_sign
            and not (issue["code"] == ValidationErrors.VALUE_INVALID and "#" in stripped_value)
            and not (
                issue["code"] == ValidationErrors.TAG_EXTENSION_INVALID
                and issue.get("code_point") == blank
                and hed_tag.extension.partition(" ")[0].endswith("#")
            )
        ]

    @staticmethod
    def _placeholder_not_whole_value(hed_tag) -> bool:
        """Return True if a takes-value tag has a ``#`` that is not the whole of its value.

        Parameters:
            hed_tag (HedTag): A tag that is not Definition, Def or Def-expand.

        Returns:
            bool: True for ``Label/x#`` or ``Label/#x``; False for ``Label/#``, ``Frequency/# Hz`` and for a
                value without ``#``.

        Notes:
            - A value with more than one blank before its units is PLACEHOLDER_INVALID. Units after one blank are not
              part of the value.
        """
        extension = hed_tag.extension
        if "#" not in extension or extension == "#" or not hed_tag.is_takes_value_tag():
            return False
        return not (hed_tag.is_unit_class_tag() and extension.startswith("# "))

    @staticmethod
    def _report_placeholder_not_whole_value(hed_tag) -> list[dict]:
        """Report PLACEHOLDER_INVALID for a tag whose value has a ``#`` that is not the whole value.

        Parameters:
            hed_tag (HedTag): A tag for which ``_placeholder_not_whole_value`` is True.

        Returns:
            list[dict]: One PLACEHOLDER_INVALID issue, at the first ``#``. The value-class check is skipped, so
                the code is PLACEHOLDER_INVALID rather than CHARACTER_INVALID.
        """
        index = len(hed_tag.org_base_tag) + 1 + hed_tag.extension.index("#")
        return error_reporter.ErrorHandler.format_error(
            ValidationErrors.INVALID_TAG_CHARACTER,
            tag=hed_tag,
            index_in_tag=index,
            index_in_tag_end=index + 1,
            actual_error=ValidationErrors.PLACEHOLDER_INVALID,
        )

    def _validate_definition_value(self, definition_tag, allow_placeholders) -> list[dict]:
        """Validate the two-part value of a Definition tag: a name, then optionally ``/#``.

        Parameters:
            definition_tag (HedTag): A Definition tag.
            allow_placeholders (bool): Whether placeholders are allowed.

        Returns:
            list[dict]: DEFINITION_INVALID if anything other than a single ``#`` follows the name,
                otherwise the issues of the name as a value of its placeholder.

        Notes:
            - The second part is the ``placeholder`` form of ``valueForms`` in reserved_tags.json;
              it is reported before the name's characters are checked, so ``Definition/MyDef/3`` is
              DEFINITION_INVALID rather than CHARACTER_INVALID.
        """
        name, separator, second_part = definition_tag.extension.partition("/")
        if separator and second_part != "#":
            return error_reporter.ErrorHandler.format_error(
                DefinitionErrors.INVALID_DEFINITION_EXTENSION, definition_tag, def_name=name
            )
        if allow_placeholders and "#" in name:
            # A misplaced '#' in the name (Definition/MyDef#) is reported by DefinitionDict as DEFINITION_INVALID.
            return []
        return self.validate_units(definition_tag, name, allow_placeholders=allow_placeholders)
