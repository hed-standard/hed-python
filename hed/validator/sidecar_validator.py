"""Validates sidecars."""

from __future__ import annotations

import copy

from hed.errors import ColumnErrors, DefinitionErrors, ErrorContext, ErrorHandler, SidecarErrors, ValidationErrors
from hed.errors.error_reporter import check_for_any_errors, sort_issues
from hed.models import df_util
from hed.models.column_mapper import ColumnType
from hed.models.column_metadata import ColumnMetadata
from hed.models.column_source import is_padded
from hed.models.hed_string import HedString
from hed.models.model_constants import COLUMN_REF_PATTERN, DefTagNames
from hed.validator.reserved_checker import ReservedChecker
from hed.validator.util.dup_util import DuplicateChecker


# todo: Add/improve validation for definitions being in known columns(right now it just assumes they aren't)
class SidecarValidator:
    """Validates HED annotations in a BIDS JSON sidecar against a HED schema."""

    reserved_column_names = ["HED"]
    reserved_category_values = ["n/a"]

    def __init__(self, hed_schema):
        """
        Constructor for the SidecarValidator class.

        Parameters:
            hed_schema (HedSchema): HED schema object to use for validation.
        """
        self._schema = hed_schema
        self._duplicate_checker = DuplicateChecker()

    def validate(self, sidecar, extra_def_dicts=None, name=None, error_handler=None) -> list[dict]:
        """Validate the input data using the schema

        Parameters:
            sidecar (Sidecar): Input data to be validated.
            extra_def_dicts (list or DefinitionDict): extra def dicts in addition to sidecar
            name (str): The name to report this sidecar as. If empty, no FILE_NAME context is
                added, so a caller that manages its own location context (for example a table
                inside a larger file) sees only the context it pushed.
            error_handler (ErrorHandler): Error context to use. Creates a new one if None.

        Returns:
            list[dict]: A list of issues associated with each level in the HED string.
        """
        if error_handler is None:
            error_handler = ErrorHandler()

        # The FILE_NAME context is popped in a finally block so that every return path, including the
        # early return on structure or reference errors, leaves the caller's error handler as it found it.
        if name:
            error_handler.push_error_context(ErrorContext.FILE_NAME, name)
        try:
            return self._validate_sidecar(sidecar, extra_def_dicts, error_handler)
        finally:
            if name:
                error_handler.pop_error_context()

    def _validate_sidecar(self, sidecar, extra_def_dicts, error_handler) -> list[dict]:
        """Body of validate, run with the FILE_NAME context (if any) already pushed."""
        from hed.validator import HedValidator

        issues = []
        issues += self.validate_structure(sidecar, error_handler=error_handler)
        issues += self._validate_refs(sidecar, error_handler)

        # only allowed early out, something is very wrong with structure or refs
        if check_for_any_errors(issues):
            return issues
        sidecar_def_dict = sidecar.get_def_dict(hed_schema=self._schema, extra_def_dicts=extra_def_dicts)
        hed_validator = HedValidator(self._schema, def_dicts=sidecar_def_dict, definitions_allowed=True)

        extraction_issues = sidecar._extract_definition_issues
        issues += sidecar_def_dict.issues

        # todo: Break this function up
        all_ref_columns = sidecar.get_column_refs()
        # The annotations of every column, built once: each string with references substitutes from them. An annotation
        # with a definition may not be in a referenced column at all, so it is reported there and not substituted.
        refs_strings = {
            data.column_name: [
                hed_string
                for hed_string in data.get_hed_strings()
                if data.column_name not in all_ref_columns or not self._holds_definition(hed_string)
            ]
            for data in sidecar
        }
        definition_checks = {}
        reported_definitions = set()
        for column_data in sidecar:
            column_name = column_data.column_name
            column_data = column_data._get_unvalidated_data()
            hed_strings = column_data.get_hed_strings()
            is_ref_column = column_name in all_ref_columns
            error_handler.push_error_context(ErrorContext.SIDECAR_COLUMN_NAME, column_name)
            for key_name, hed_string in hed_strings.items():
                new_issues = []
                if len(hed_strings) > 1:
                    error_handler.push_error_context(ErrorContext.SIDECAR_KEY_NAME, key_name)
                hed_string_obj = HedString(hed_string, hed_schema=self._schema, def_dict=sidecar_def_dict)
                hed_string_obj.remove_refs()

                error_handler.push_error_context(ErrorContext.HED_STRING, hed_string_obj)
                new_issues += hed_validator.run_basic_checks(hed_string_obj, allow_placeholders=True)
                def_check_list = definition_checks.setdefault(column_name, [])
                def_check_list.append(
                    hed_string_obj.find_tags({DefTagNames.DEFINITION_KEY}, recursive=True, include_groups=0)
                )
                misplaced = self._misplaced_definitions(hed_string_obj, def_check_list[-1])
                for def_tag in misplaced:
                    new_issues += ErrorHandler.format_error(
                        DefinitionErrors.BAD_DEFINITION_LOCATION, def_tag, reason="string"
                    )
                reported_definitions.update(id(def_tag) for def_tag in misplaced)

                # Might refine this later - for now just skip checking placeholder counts in definition columns.
                if not def_check_list[-1]:
                    new_issues += self._validate_pound_sign_count(hed_string_obj, column_type=column_data.column_type)

                error_handler.add_context_and_filter(new_issues)
                issues += new_issues
                error_handler.pop_error_context()  # Hed String

                # Only do full string checks on full columns, not partial ref columns.
                if not is_ref_column:
                    issues += self._validate_ref_combinations(
                        hed_string, refs_strings, sidecar_def_dict, hed_validator, error_handler
                    )
                if len(hed_strings) > 1:
                    error_handler.pop_error_context()  # Category key

            error_handler.pop_error_context()  # Column Name
        issues += self._check_definitions_bad_spot(
            definition_checks, error_handler, reported_definitions, ref_columns=all_ref_columns
        )
        # Extracting the definitions validates each string that holds one, and the checks above validate it again,
        # so an extraction issue is added only when those checks did not report it (issue #1528).
        reported = {self._issue_key(issue) for issue in issues}
        issues += [issue for issue in extraction_issues if self._issue_key(issue) not in reported]
        issues = sort_issues(issues)

        return issues

    @staticmethod
    def _issue_key(issue) -> tuple:
        """Return what identifies an issue for duplicate removal: every field except the tag object it came from."""
        return tuple(sorted((key, str(value)) for key, value in issue.items() if key != "source_tag"))

    def _validate_ref_combinations(
        self, hed_string, refs_strings, def_dict, hed_validator, error_handler
    ) -> list[dict]:
        """Check the required substitutions of the curly-brace references in one sidecar string.

        Parameters:
            hed_string (str): The sidecar string, with its curly-brace references.
            refs_strings (dict): Column name -> list of that column's annotations (a value column's template).
            def_dict (DefinitionDict): The definitions of the sidecar.
            hed_validator (HedValidator): The validator for the full-string checks.
            error_handler (ErrorHandler): The error handler, with the sidecar column and key context pushed.

        Returns:
            list[dict]: The issues found in the substituted strings.

        Notes:
            - The annotations of each referenced column are substituted one column at a time, whether or not
              a file uses them, with every other reference removed; the string is also checked with all of its
              references removed. A value column's template is substituted
              with its # unfilled. Combinations that fill several columns are not checked here: the number of
              substitutions is one more than the number of annotations, not their product, and an error that
              needs two columns filled is found when a row is assembled.
            - Any referenced column can be n/a or blank in a row, which removes the reference; for
              {HED}, whose content is known only per row, the removal is the only substitution. A
              substitution with a removal is checked for TAG_EXPRESSION_REPEATED only; other checks may rely
              on a column being filled and wait for the assembled row. So the full string checks run only
              for a string with one referenced column.
            - The removal is made by df_util.replace_ref with n/a, as in assembly.
            - A repeat found by several substitutions is reported once.
        """
        # replace_ref replaces every occurrence of a reference at once, so each name is one substitution.
        refs = list(dict.fromkeys(COLUMN_REF_PATTERN.findall(hed_string)))
        filled = [refs_strings.get(ref, []) if ref != "HED" else [] for ref in refs]
        # One column filled at a time; None stands for the removal of a reference. The substitutions without
        # a removal (one referenced column) go first, so a repeat they find is reported with their string.
        combinations = [
            tuple(value if position == filled_position else None for position in range(len(refs)))
            for filled_position, values in enumerate(filled)
            for value in values
        ]
        combinations.append((None,) * len(refs))

        issues = []
        reported_repeats = set()
        for combination in combinations:
            modified_string = hed_string
            for ref, value in zip(refs, combination, strict=True):
                modified_string = df_util.replace_ref(modified_string, f"{{{ref}}}", "n/a" if value is None else value)
            hed_string_obj = HedString(modified_string, hed_schema=self._schema, def_dict=def_dict)

            if None in combination:
                new_issues = self._duplicate_checker.check_for_duplicates(hed_string_obj)
            else:
                # A sidecar string is a fragment of a row: a tag it lacks may come from another
                # column, so the required-tag check waits for assembly. A unique tag repeated in
                # the fragment is repeated in the row, so that check runs here.
                new_issues = hed_validator.run_full_string_checks(hed_string_obj, required_tags=False)

            kept_issues = []
            for issue in new_issues:
                if issue["code"] == ValidationErrors.TAG_EXPRESSION_REPEATED:
                    repeat_key = issue["message"]
                    if repeat_key in reported_repeats:
                        continue
                    reported_repeats.add(repeat_key)
                kept_issues.append(issue)

            error_handler.push_error_context(ErrorContext.HED_STRING, hed_string_obj)
            error_handler.add_context_and_filter(kept_issues)
            issues += kept_issues
            error_handler.pop_error_context()  # Hed string
        return issues

    def validate_structure(self, sidecar, error_handler) -> list[dict]:
        """Validate the raw structure of this sidecar.

        Parameters:
            sidecar (Sidecar): the sidecar to validate
            error_handler (ErrorHandler): The error handler to use for error context.

        Returns:
            list[dict]: A list of issues found with the structure.

        Notes:
            A top-level key that begins or ends with whitespace is SIDECAR_INVALID, whether or not its entry
            has a ``"HED"`` key, and is reported before the entries' own structure.
        """
        all_validation_issues = []
        for column_name in sidecar.loaded_dict:
            if is_padded(column_name):
                error_handler.push_error_context(ErrorContext.SIDECAR_COLUMN_NAME, column_name)
                all_validation_issues += error_handler.format_error_with_context(
                    SidecarErrors.SIDECAR_KEY_PADDED, column_name
                )
                error_handler.pop_error_context()
        for column_name, dict_for_entry in sidecar.loaded_dict.items():
            error_handler.push_error_context(ErrorContext.SIDECAR_COLUMN_NAME, column_name)
            all_validation_issues += self._validate_column_structure(column_name, dict_for_entry, error_handler)
            error_handler.pop_error_context()
        return all_validation_issues

    def _validate_refs(self, sidecar, error_handler):
        possible_column_refs = sidecar.all_hed_columns

        if "HED" not in possible_column_refs:
            possible_column_refs.append("HED")

        issues = []
        found_column_references = {}
        for column_data in sidecar:
            column_name = column_data.column_name
            if column_data.column_type == ColumnType.Ignore:
                continue
            hed_strings = column_data.get_hed_strings()
            error_handler.push_error_context(ErrorContext.SIDECAR_COLUMN_NAME, column_name)
            matches = []
            for key_name, hed_string in hed_strings.items():
                new_issues = []
                if len(hed_strings) > 1:
                    error_handler.push_error_context(ErrorContext.SIDECAR_KEY_NAME, key_name)

                hed_string_obj = HedString(hed_string, hed_schema=self._schema)
                error_handler.push_error_context(ErrorContext.HED_STRING, hed_string_obj)
                invalid_locations = self._find_non_matching_braces(hed_string)
                for loc in invalid_locations:
                    bad_symbol = hed_string[loc]
                    new_issues += error_handler.format_error_with_context(
                        ColumnErrors.MALFORMED_COLUMN_REF, column_name, loc, bad_symbol
                    )

                # Empty braces inside other braces are part of the nesting already reported.
                for loc in self._find_empty_braces(hed_string):
                    new_issues += error_handler.format_error_with_context(
                        ColumnErrors.EMPTY_COLUMN_REF, column_name, loc
                    )

                sub_matches = COLUMN_REF_PATTERN.findall(hed_string)
                matches.append(sub_matches)
                for match in sub_matches:
                    if match not in possible_column_refs:
                        new_issues += error_handler.format_error_with_context(ColumnErrors.INVALID_COLUMN_REF, match)
                if sub_matches:
                    new_issues += self._check_reserved_splices(hed_string_obj, error_handler)

                error_handler.pop_error_context()
                if len(hed_strings) > 1:
                    error_handler.pop_error_context()
                error_handler.add_context_and_filter(new_issues)
                issues += new_issues
            error_handler.pop_error_context()
            references = [match for sublist in matches for match in sublist]
            if references:
                found_column_references[column_name] = references
            if column_name in references:
                issues += error_handler.format_error_with_context(ColumnErrors.SELF_COLUMN_REF, column_name)

        for column_name, refs in found_column_references.items():
            for ref in refs:
                if ref in found_column_references and ref != column_name:
                    issues += error_handler.format_error_with_context(ColumnErrors.NESTED_COLUMN_REF, column_name, ref)
        return issues

    @staticmethod
    def _check_reserved_splices(hed_string_obj, error_handler):
        """Report a column reference inside a group whose reserved tag does not allow one.

        Parameters:
            hed_string_obj (HedString): A sidecar string, column references not removed.
            error_handler (ErrorHandler): The error handler to use for context.

        Returns:
            list[dict]: One issue per such group, with the code of the tag's row in reserved_tags.json.

        Notes:
            - A row with allowSpliceInGroup false (Definition, Event-context) forbids a ``{column}`` anywhere in
              its group; other groups are checked after substitution.
        """
        reserved_checker = ReservedChecker.get_instance()
        issues = []
        for group in hed_string_obj.get_all_groups():
            if "{" not in str(group):
                continue
            for tag in reserved_checker.get_reserved(group):
                if tag.short_base_tag in reserved_checker.allow_splice_in_group:
                    continue
                issues += error_handler.format_error_with_context(
                    ValidationErrors.HED_RESERVED_TAG_SPLICE,
                    tag=tag,
                    group=group,
                    actual_error=reserved_checker.get_error_code(tag.short_base_tag),
                )
        return issues

    @staticmethod
    def _find_empty_braces(hed_string) -> list[int]:
        """Return the position of each `{}` in a sidecar string that is not inside other braces.

        Parameters:
            hed_string (str): A sidecar string.

        Returns:
            list[int]: The position of the opening brace of each.
        """
        locations = []
        depth = 0
        for i, char in enumerate(hed_string):
            if char == "{":
                if depth == 0 and hed_string.startswith("{}", i):
                    locations.append(i)
                depth += 1
            elif char == "}" and depth > 0:
                depth -= 1
        return locations

    @staticmethod
    def _find_non_matching_braces(hed_string):
        """Return the positions of the braces that do not form simple column references.

        Parameters:
            hed_string (str): A sidecar string.

        Returns:
            list[int]: One position per problem: the outer opening brace of nested braces (`{{b}}` has one), an
                opening brace that is not closed, and a closing brace that was not opened.
        """
        issues = []
        depth = 0
        outer_index = -1
        nested = False

        for i, char in enumerate(hed_string):
            if char == "{":
                if depth == 0:
                    outer_index = i
                    nested = False
                elif not nested:
                    issues.append(outer_index)
                    nested = True
                depth += 1
            elif char == "}":
                if depth > 0:
                    depth -= 1
                else:
                    issues.append(i)

        if depth > 0 and not nested:
            issues.append(outer_index)

        return issues

    @staticmethod
    def _check_for_key(key, data):
        # Probably can be cleaned up more -> Return True if any data or subdata is key
        if isinstance(data, dict):
            return SidecarValidator._check_dict(key, data)
        elif isinstance(data, list):
            return SidecarValidator._check_list(key, data)
        return False

    @staticmethod
    def _check_dict(key, data_dict):
        if key in data_dict:
            return True
        for sub_data in data_dict.values():
            if SidecarValidator._check_for_key(key, sub_data):
                return True
        return False

    @staticmethod
    def _check_list(key, data_list):
        for sub_data in data_list:
            if SidecarValidator._check_for_key(key, sub_data):
                return True
        return False

    def _validate_column_structure(self, column_name, dict_for_entry, error_handler):
        """Checks primarily for type errors such as expecting a string and getting a list in a json sidecar.

        Parameters:
            error_handler (ErrorHandler)  Sets the context for the error reporting. Cannot be None.

        Returns:
            list:  Issues in performing the operations. Each issue is a dictionary.

        """
        val_issues = []
        if column_name in self.reserved_column_names:
            val_issues += error_handler.format_error_with_context(SidecarErrors.SIDECAR_HED_USED)
            return val_issues

        column_type = ColumnMetadata._detect_column_type(dict_for_entry=dict_for_entry, basic_validation=False)
        if column_type is None:
            val_issues += error_handler.format_error_with_context(
                SidecarErrors.UNKNOWN_COLUMN_TYPE, column_name=column_name
            )
        elif column_type == ColumnType.Ignore:
            found_hed = self._check_for_key("HED", dict_for_entry)
            if found_hed:
                val_issues += error_handler.format_error_with_context(SidecarErrors.SIDECAR_HED_USED)
        else:
            # A HED key is allowed only directly under the entry: one in "Levels" or
            # deeper is SIDECAR_INVALID even when the entry has a valid HED key of its own.
            nested_keys = {key: value for key, value in dict_for_entry.items() if key != "HED"}
            if self._check_for_key("HED", nested_keys):
                val_issues += error_handler.format_error_with_context(SidecarErrors.SIDECAR_HED_USED)
            if column_type == ColumnType.Categorical:
                val_issues += self._validate_categorical_column(column_name, dict_for_entry, error_handler)

        return val_issues

    def _validate_categorical_column(self, column_name, dict_for_entry, error_handler):
        """Validates a categorical column in a json sidecar."""
        val_issues = []
        raw_hed_dict = dict_for_entry["HED"]
        for key_name, hed_string in raw_hed_dict.items():
            error_handler.push_error_context(ErrorContext.SIDECAR_KEY_NAME, key_name)
            # A column value matches a key only when identical, so a padded key could only
            # match a padded value, which is itself an error: it can never annotate a row.
            if is_padded(key_name):
                val_issues += error_handler.format_error_with_context(
                    SidecarErrors.SIDECAR_CATEGORY_KEY_PADDED, key_name, column_name
                )
            # An annotation that is empty or only blanks is SIDECAR_INVALID; a column
            # value with no annotation is given "n/a". A tab or other whitespace is already CHARACTER_INVALID.
            if isinstance(hed_string, str) and not hed_string.strip(" "):
                val_issues += error_handler.format_error_with_context(SidecarErrors.SIDECAR_ANNOTATION_EMPTY, key_name)
            elif not isinstance(hed_string, str):
                val_issues += error_handler.format_error_with_context(
                    SidecarErrors.WRONG_HED_DATA_TYPE, given_type=type(hed_string), expected_type="str"
                )
            elif key_name in self.reserved_category_values:
                val_issues += error_handler.format_error_with_context(SidecarErrors.SIDECAR_NA_USED, column_name)
            elif key_name in self.reserved_column_names:
                val_issues += error_handler.format_error_with_context(SidecarErrors.SIDECAR_HED_USED)
            error_handler.pop_error_context()
        return val_issues

    def _validate_pound_sign_count(self, hed_string, column_type):
        """Check if a given HED string in the column has the correct number of pound signs.

        Parameters:
            hed_string (str or HedString): HED string to be checked.

        Returns:
            list: Issues due to pound sign errors. Each issue is a dictionary.

        Notes:
            Normally the number of # should be either 0 or 1, but sometimes will be higher due to the
            presence of definition tags.

        """
        # Make a copy without definitions to check placeholder count.
        expected_count, error_type = ColumnMetadata.expected_pound_sign_count(column_type)
        hed_string_copy = copy.deepcopy(hed_string)
        hed_string_copy.remove_definitions()
        hed_string_copy.shrink_defs()

        if str(hed_string_copy).count("#") != expected_count:
            return ErrorHandler.format_error(error_type, pound_sign_count=str(hed_string_copy).count("#"))

        return []

    @staticmethod
    def _misplaced_definitions(hed_string_obj, definition_tags) -> list:
        """Return the Definition tags of one sidecar string that has tags other than definitions.

        Parameters:
            hed_string_obj (HedString): The string of one sidecar entry, with its column references removed.
            definition_tags (list[HedTag]): The Definition tags found anywhere in the string.

        Returns:
            list[HedTag]: Every Definition tag of the string if the string has a tag outside every definition
                group; else empty.

        Notes:
            - A string with a definition may hold only definition groups (DEFINITION_INVALID): `Red, (Definition/A)`
              and `(Red, (Definition/A))` break this rule.
            - A definition group is a tag group with a Definition tag among its own children. A definition that is
              not in a top-level group (`((Definition/A))`, `Definition/A`) breaks the top-level rule instead, which the
              group checks report; it is not reported again here.
        """
        if not definition_tags:
            return []
        definition_groups = {id(tag._parent) for tag in definition_tags if tag._parent is not hed_string_obj}
        for tag in hed_string_obj.get_all_tags():
            if tag.short_base_tag == DefTagNames.DEFINITION_KEY:
                continue
            group = tag._parent
            while group is not None and group is not hed_string_obj and id(group) not in definition_groups:
                group = group._parent
            if group is None or group is hed_string_obj:
                return list(definition_tags)
        return []

    def _holds_definition(self, hed_string) -> bool:
        """Return True if a sidecar string has a Definition tag at any level."""
        hed_string_obj = HedString(hed_string, hed_schema=self._schema)
        return bool(hed_string_obj.find_tags({DefTagNames.DEFINITION_KEY}, recursive=True, include_groups=0))

    def _check_definitions_bad_spot(self, definition_checks, error_handler, reported_definitions=None, ref_columns=()):
        """Report definitions beside other annotations in an entry, and definitions in a referenced entry.

        Parameters:
            definition_checks (dict): Column name -> list, per entry, of the Definition tags it holds.
            error_handler (ErrorHandler): Sets the context for the error reporting.
            reported_definitions (set or None): ids of Definition tags already reported for their own entry,
                which are not reported again.
            ref_columns (iterable): The names that the sidecar has in curly braces. Such a name is the name of a
                column, so its entry may not hold a definition (DEFINITION_INVALID).

        Returns:
            list[dict]: BAD_DEFINITION_LOCATION issues, one per definition.
        """
        issues = []
        reported_definitions = reported_definitions or set()
        for col_name, has_def in definition_checks.items():
            error_handler.push_error_context(ErrorContext.SIDECAR_COLUMN_NAME, col_name)
            def_check = {bool(d) for d in has_def}
            is_ref_column = col_name in ref_columns
            if is_ref_column or len(def_check) != 1:
                flat_def_list = [d for defs in has_def for d in defs if id(d) not in reported_definitions]
                for d in flat_def_list:
                    issues += error_handler.format_error_with_context(
                        DefinitionErrors.BAD_DEFINITION_LOCATION,
                        d,
                        reason="reference" if is_ref_column else "entry",
                        column_name=col_name,
                    )
            error_handler.pop_error_context()

        return issues
