"""Utilities supporting the validation of HED strings."""

from hed.errors.error_reporter import ErrorHandler
from hed.errors.error_types import ValidationErrors


class StringValidator:
    """Runs checks on the raw string that depend on multiple characters, e.g. mismatched parentheses"""

    OPENING_GROUP_CHARACTER = "("
    CLOSING_GROUP_CHARACTER = ")"
    COMMA = ","

    def run_string_validator(self, hed_string_obj):
        """Run all string-level structural checks on a HED string object.

        Parameters:
            hed_string_obj (HedString): The parsed HED string to validate.

        Returns:
            list[dict]: Validation issue dictionaries.

        """
        validation_issues = []
        validation_issues += self.check_count_tag_group_parentheses(hed_string_obj.get_original_hed_string())
        validation_issues += self.check_delimiter_issues_in_hed_string(hed_string_obj.get_original_hed_string())
        return validation_issues

    @staticmethod
    def check_count_tag_group_parentheses(hed_string) -> list[dict]:
        """Report unmatched parentheses.

        The counts of opening and closing parentheses must be equal, and no closing parenthesis may come
        before its opening one (`(Red)), ((Blue)` has equal counts but is misnested). One issue is
        reported per string.

        Parameters:
            hed_string (str): A HED string.

        Returns:
            list: A list of validation list. Each issue is a dictionary.
        """
        number_open_parentheses = hed_string.count("(")
        number_closed_parentheses = hed_string.count(")")
        if number_open_parentheses != number_closed_parentheses:
            return ErrorHandler.format_error(
                ValidationErrors.PARENTHESES_MISMATCH,
                opening_parentheses_count=number_open_parentheses,
                closing_parentheses_count=number_closed_parentheses,
            )
        depth = 0
        for index, character in enumerate(hed_string):
            if character == "(":
                depth += 1
            elif character == ")":
                depth -= 1
                if depth < 0:
                    return ErrorHandler.format_error(
                        ValidationErrors.PARENTHESES_MISMATCH,
                        opening_parentheses_count=number_open_parentheses,
                        closing_parentheses_count=number_closed_parentheses,
                        unmatched_index=index,
                    )
        return []

    def check_delimiter_issues_in_hed_string(self, hed_string) -> list[dict]:
        """Report missing commas or commas in value tags.

        Parameters:
            hed_string (str): A HED string.

        Returns:
            list: A validation issues list. Each issue is a dictionary.

        Notes:
            - A comma that seems missing only because a parenthesis has no partner (`)Red(`, `Description/a(b`) is not
              reported: the parenthesis is already PARENTHESES_MISMATCH. `Red (Blue), (Green` has both errors.
        """
        unmatched = self._unmatched_parentheses(hed_string)
        last_non_empty_valid_character = ""
        last_non_empty_valid_index = 0
        current_tag = ""
        issues = []

        for i, current_character in enumerate(hed_string):
            current_tag += current_character
            if not current_character.strip():
                continue
            if self._character_is_delimiter(current_character):
                if current_tag.strip() == current_character:
                    issues += ErrorHandler.format_error(
                        ValidationErrors.TAG_EMPTY, source_string=hed_string, char_index=i
                    )
                    current_tag = ""
                    continue
                current_tag = ""
            elif current_character == self.OPENING_GROUP_CHARACTER:
                after_unmatched = last_non_empty_valid_character == ")" and last_non_empty_valid_index in unmatched
                if current_tag.strip() == self.OPENING_GROUP_CHARACTER or i in unmatched or after_unmatched:
                    current_tag = ""
                else:
                    issues += ErrorHandler.format_error(ValidationErrors.COMMA_MISSING, tag=current_tag)
            elif last_non_empty_valid_character == "," and current_character == self.CLOSING_GROUP_CHARACTER:
                issues += ErrorHandler.format_error(ValidationErrors.TAG_EMPTY, source_string=hed_string, char_index=i)
            elif (
                self._comma_is_missing_after_closing_parentheses(last_non_empty_valid_character, current_character)
                and last_non_empty_valid_index not in unmatched
            ):
                issues += ErrorHandler.format_error(ValidationErrors.COMMA_MISSING, tag=current_tag[:-1])
                break
            last_non_empty_valid_character = current_character
            last_non_empty_valid_index = i
        if self._character_is_delimiter(last_non_empty_valid_character):
            issues += ErrorHandler.format_error(
                ValidationErrors.TAG_EMPTY, char_index=last_non_empty_valid_index, source_string=hed_string
            )
        return issues

    @staticmethod
    def _unmatched_parentheses(hed_string) -> set[int]:
        """Return the positions of the parentheses of a HED string that have no partner."""
        opened = []
        unmatched = set()
        for index, character in enumerate(hed_string):
            if character == "(":
                opened.append(index)
            elif character == ")":
                if opened:
                    opened.pop()
                else:
                    unmatched.add(index)
        return unmatched.union(opened)

    @staticmethod
    def _comma_is_missing_after_closing_parentheses(last_non_empty_character, current_character):
        """Checks if missing comma after a closing parentheses.

        Parameters:
            last_non_empty_character (str): The last non-empty string in the HED string.
            current_character (str): The current character in the HED string.

        Returns:
            bool: True if a comma is missing after a closing parentheses. False, if otherwise.

        Notes:
            - This is a helper function for the find_missing_commas_in_hed_string function.

        """
        return last_non_empty_character == StringValidator.CLOSING_GROUP_CHARACTER and not (
            StringValidator._character_is_delimiter(current_character)
            or current_character == StringValidator.CLOSING_GROUP_CHARACTER
        )

    @staticmethod
    def _character_is_delimiter(character):
        """Checks if the character is a delimiter.

        Parameters:
            character (str): A string character.

        Returns:
            bool: Returns True if the character is a delimiter. False, if otherwise.

        Notes:
            -  A delimiter is a comma.

        """
        return character == StringValidator.COMMA
