"""Utilities supporting validation of HED tags as strings."""

import re

from hed.errors.error_reporter import ErrorHandler
from hed.errors.error_types import ValidationErrors
from hed.schema.hed_schema_constants import HedKey
from hed.validator.reserved_checker import ReservedChecker

# A number as a value is written: an optional sign, ASCII digits with an optional decimal point, an optional
# exponent (the numericClass grammar). The decimal point and the digits after it are optional together, so a long
# run of digits is matched in one way.
_PLAIN_NUMBER = re.compile(r"[-+]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][-+]?[0-9]+)?")


class TagValidator:
    """Validation for individual HED tags."""

    def run_individual_tag_validators(self, original_tag, allow_placeholders=False, is_definition=False) -> list[dict]:
        """Runs the validators on the individual tags.

            This ignores most illegal characters except in extensions.

        Parameters:
            original_tag (HedTag): A original tag.
            allow_placeholders (bool): Allow value class or extensions to be placeholders rather than a specific value.
            is_definition (bool): This tag is part of a Definition, not a normal line.

        Returns:
            list: The validation issues associated with the tags. Each issue is dictionary.

        """
        validation_issues = []
        validation_issues += self.check_tag_exists_in_schema(original_tag, allow_placeholders)
        if not allow_placeholders:
            validation_issues += self.check_for_placeholder(original_tag, is_definition)
        validation_issues += self.check_tag_requires_child(original_tag)
        validation_issues += self.check_reserved_value_limits(original_tag)
        validation_issues += self.check_tag_is_deprecated(original_tag)
        return validation_issues

    # ==========================================================================
    # Mostly internal functions to check individual types of errors
    # =========================================================================+
    @staticmethod
    def check_tag_exists_in_schema(original_tag, allow_placeholders=True) -> list[dict]:
        """Report invalid tag or doesn't take a value.

        Parameters:
            original_tag (HedTag): The original tag that is used to report the error.
            allow_placeholders (bool): False if check_for_placeholder already reports every '#' of the tag.

        Returns:
            list: Validation issues. Each issue is a dictionary.

        Notes:
            - A reserved tag whose row in reserved_tags.json has noExtension may not be extended, although it
              inherits extensionAllowed: TAG_EXTENSION_INVALID, also for ``Onset/#``.
            - ``#`` used as an extension of any other tag is PLACEHOLDER_INVALID, whether or not the parent
              allows extension.
            - An extension term must contain at least one letter, for every schema
              version: ``Item/Blech/3`` and ``Item/1-2`` are TAG_EXTENSION_INVALID. A letter is any character for
              which ``str.isalpha`` is true. The specification limits letters to A-Z and a-z before 8.3.0, and that
              needs no separate test: before 8.3.0 a non-ASCII character in an extension is already
              TAG_EXTENSION_INVALID (``CharValidator.check_for_invalid_extension_chars``).
        """
        validation_issues = []
        if original_tag.is_basic_tag() or original_tag.is_takes_value_tag():
            return validation_issues

        if original_tag.short_base_tag in ReservedChecker.get_instance().no_extension_tags:
            validation_issues += ErrorHandler.format_error(ValidationErrors.TAG_EXTENSION_INVALID, tag=original_tag)
        elif "#" in original_tag.extension:
            if not allow_placeholders:
                return validation_issues
            validation_issues += ErrorHandler.format_error(
                ValidationErrors.TAG_EXTENSION_INVALID,
                tag=original_tag,
                actual_error=ValidationErrors.PLACEHOLDER_INVALID,
            )
        elif not original_tag.has_attribute(HedKey.ExtensionAllowed):
            validation_issues += ErrorHandler.format_error(ValidationErrors.TAG_EXTENSION_INVALID, tag=original_tag)
        elif no_letter := TagValidator._extension_terms_without_letter(original_tag):
            for start, end in no_letter:
                validation_issues += ErrorHandler.format_error(
                    ValidationErrors.EXTENSION_TERM_NO_LETTER,
                    tag=original_tag,
                    index_in_tag=start,
                    index_in_tag_end=end,
                )
        else:
            validation_issues += ErrorHandler.format_error(
                ValidationErrors.TAG_EXTENDED,
                tag=original_tag,
                index_in_tag=len(original_tag.org_base_tag),
                index_in_tag_end=None,
            )
        return validation_issues

    @staticmethod
    def _extension_terms_without_letter(original_tag) -> list[tuple[int, int]]:
        """Return the (start, end) positions in the tag of the extension terms that contain no letter.

        Parameters:
            original_tag (HedTag): A tag whose extension is to be checked.

        Returns:
            list[tuple[int, int]]: One pair per term with no letter; empty terms are left to other checks.
        """
        spans = []
        start = len(original_tag.org_base_tag) + 1
        for term in original_tag.extension.split("/"):
            if term and not any(character.isalpha() for character in term):
                spans.append((start, start + len(term)))
            start += len(term) + 1
        return spans

    @staticmethod
    def check_tag_requires_child(original_tag) -> list[dict]:
        """Report a tag with the requireChild attribute that is used by itself.

        Parameters:
            original_tag (HedTag): The original tag that is used to report the error.

        Returns:
            list: Validation issues. Each issue is a dictionary.

        Notes:
            - A value, a descendant or a tag extension satisfies requireChild, so only a tag
              with no value and no extension is reported: ``Language-item-property/My-thing`` is not.
            - A reserved tag whose row in reserved_tags.json has requireValue also needs a value: Delay and
              Duration carry requireChild only from schema 8.3.0 (TAG_REQUIRES_CHILD).
        """
        validation_issues = []
        if original_tag.is_basic_tag() and (
            original_tag.has_attribute(HedKey.RequireChild)
            or original_tag.short_base_tag in ReservedChecker.get_instance().require_value_tags
        ):
            validation_issues += ErrorHandler.format_error(ValidationErrors.TAG_REQUIRES_CHILD, tag=original_tag)
        return validation_issues

    @staticmethod
    def check_reserved_value_limits(original_tag) -> list[dict]:
        """Report a reserved tag whose value is outside the limits of its row in reserved_tags.json.

        Parameters:
            original_tag (HedTag): The original tag that is used to report the error.

        Returns:
            list: Validation issues. Each issue is a dictionary.

        Notes:
            - ``minValue`` and ``maxValue`` apply to the number as written, before any unit conversion, and the
              error is the row's ERROR_CODE: ``Delay/-2 s`` and ``Duration/-3`` are
              TEMPORAL_TAG_ERROR. Zero is allowed.
            - A placeholder and a value that is not a finite number are not checked here: the value class
              check reports what is wrong with them.
        """
        reserved_checker = ReservedChecker.get_instance()
        limits = reserved_checker.value_limits.get(original_tag.short_base_tag)
        if not limits or not original_tag.extension:
            return []
        value = original_tag.extension.partition(" ")[0]
        if not _PLAIN_NUMBER.fullmatch(value):
            return []
        number = float(value)
        # A nonzero value outside the range of a float becomes 0.0 or -0.0 (-1e-400) or an infinity (1e400). An
        # infinity still compares correctly with a finite limit, and so does a zero with a nonzero limit; with a
        # limit of 0 the sign as written decides. Decimal is not used: it rejects very large exponents.
        underflowed = number == 0 and any(digit in "123456789" for digit in re.split("[eE]", value)[0])
        negative = value.startswith("-")
        minimum, maximum = limits
        for limit, is_minimum in ((minimum, True), (maximum, False)):
            if limit is None:
                continue
            if underflowed and limit == 0:
                outside = negative if is_minimum else not negative
            else:
                outside = number < limit if is_minimum else number > limit
            if outside:
                return ErrorHandler.format_error(
                    ValidationErrors.RESERVED_TAG_VALUE_LIMIT,
                    tag=original_tag,
                    value=value,
                    limit=limit,
                    is_minimum=is_minimum,
                    actual_error=reserved_checker.get_error_code(original_tag.short_base_tag),
                )
        return []

    def check_tag_is_deprecated(self, original_tag) -> list[dict]:
        """Return a validation issue if the tag carries the DeprecatedFrom attribute.

        Parameters:
            original_tag (HedTag): The tag to check.

        Returns:
            list[dict]: A singleton list with a deprecation issue, or an empty list.

        """
        validation_issues = []
        if original_tag.has_attribute(HedKey.DeprecatedFrom):
            validation_issues += ErrorHandler.format_error(ValidationErrors.ELEMENT_DEPRECATED, tag=original_tag)

        return validation_issues

    # ==========================================================================
    # Private utility functions
    # =========================================================================+

    @staticmethod
    def check_for_placeholder(original_tag, is_definition=False) -> list[dict]:
        """Report invalid placeholder characters.

        Parameters:
            original_tag (HedTag):  The HedTag to be checked
            is_definition (bool): If True, placeholders are allowed.

        Returns:
            list: Validation issues. Each issue is a dictionary.

        Notes:
            - Invalid placeholder may appear in the extension/value portion of a tag.
            - A reserved tag that takes no value and may not be extended (``Onset/#``) is not reported here: its
              extension is already TAG_EXTENSION_INVALID, whatever it holds. ``Duration/#`` is reported here.

        """
        validation_issues = []
        no_extension_tags = ReservedChecker.get_instance().no_extension_tags
        if original_tag.short_base_tag in no_extension_tags and not original_tag.is_takes_value_tag():
            return validation_issues
        if not is_definition:
            starting_index = len(original_tag.org_base_tag) + 1
            for i, character in enumerate(original_tag.extension):
                if character == "#":
                    validation_issues += ErrorHandler.format_error(
                        ValidationErrors.INVALID_TAG_CHARACTER,
                        tag=original_tag,
                        index_in_tag=starting_index + i,
                        index_in_tag_end=starting_index + i + 1,
                        actual_error=ValidationErrors.PLACEHOLDER_INVALID,
                    )

        return validation_issues
