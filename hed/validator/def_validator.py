"""Validates of Def, Def-expand and Temporal groups."""

from __future__ import annotations

from hed.errors.error_reporter import ErrorHandler
from hed.errors.error_types import DefinitionErrors, TemporalErrors, ValidationErrors
from hed.models.definition_dict import DefinitionDict
from hed.models.hed_group import HedGroup
from hed.models.hed_tag import HedTag
from hed.models.model_constants import DefTagNames


class DefValidator(DefinitionDict):
    """Validates Def/ and Def-expand/, as well as Temporal groups: Onset, Inset, and Offset"""

    def __init__(self, def_dicts=None, hed_schema=None):
        """Initialize for definitions in HED strings.

        Parameters:
            def_dicts (list or DefinitionDict or str): DefinitionDicts containing the definitions to pass to baseclass
            hed_schema(HedSchema or None): Required if passing strings or lists of strings, unused otherwise.
        """
        super().__init__(def_dicts, hed_schema=hed_schema)

    def validate_def_tags(self, hed_string_obj, tags_with_errors=frozenset()) -> list[dict]:
        """Validate Def/Def-Expand tags.

        Parameters:
            hed_string_obj (HedString): The HED string to process.
            tags_with_errors (set[int]): The id() of each tag that already has an error of its own.

        Returns:
            list[dict]: Issues found related to validating defs. Each issue is a dictionary.

        Notes:
            - A Def or Def-expand tag inside a definition is not looked up. It may not be there whatever it
              names, and is reported once, as DEFINITION_INVALID.
            - A bad value or unit in a Def-expand group that already has an error is not reported a second time as a
              difference from the definition. Any other difference is.
        """
        # This is needed primarily to validate the contents of a def-expand matches the default.
        def_issues = []
        tags_in_definitions = self._tags_in_definitions(hed_string_obj)
        # We need to check for labels to expand in ALL groups
        for def_tag, def_expand_group, _def_group in hed_string_obj.find_def_tags(recursive=True):
            if id(def_tag) in tags_in_definitions:
                def_issues += ErrorHandler.format_error(
                    DefinitionErrors.DEF_TAG_IN_DEFINITION, tag=def_tag, def_name=tags_in_definitions[id(def_tag)]
                )
                continue
            def_issues += self._validate_def_contents(def_tag, def_expand_group, tags_with_errors)

        return def_issues

    @staticmethod
    def _tags_in_definitions(hed_string_obj) -> dict[int, str]:
        """Return the tags that are inside a top-level Definition group of the string.

        Parameters:
            hed_string_obj (HedString): The HED string to process.

        Returns:
            dict[int, str]: The id() of each tag at any level of a group that holds a top-level Definition tag,
                mapped to the name of that definition.
        """
        definitions = hed_string_obj.find_top_level_tags(anchor_tags={DefTagNames.DEFINITION_KEY})
        return {
            id(tag): definition_tag.extension for definition_tag, group in definitions for tag in group.get_all_tags()
        }

    @staticmethod
    def _report_missing_or_invalid_value(def_tag, def_entry, is_def_expand_tag) -> list[dict]:
        """Returns the correct error for this type of def tag

        Parameters:
            def_tag(HedTag): The source tag
            def_entry(DefinitionEntry): The entry for this definition
            is_def_expand_tag(bool): If the given def_tag is a def-expand tag or not.

        Returns:
            list[dict]: Issues found from validating placeholders.
        """
        def_issues = []
        if def_entry.takes_value:
            error_code = ValidationErrors.HED_DEF_VALUE_MISSING
            if is_def_expand_tag:
                error_code = ValidationErrors.HED_DEF_EXPAND_VALUE_MISSING
        else:
            error_code = ValidationErrors.HED_DEF_VALUE_EXTRA
            if is_def_expand_tag:
                error_code = ValidationErrors.HED_DEF_EXPAND_VALUE_EXTRA
        def_issues += ErrorHandler.format_error(error_code, tag=def_tag)
        return def_issues

    def _validate_def_contents(self, def_tag, def_expand_group, tags_with_errors=frozenset()) -> list[dict]:
        """Check for issues with expanding a tag from Def to a Def-expand tag group

        Parameters:
            def_tag (HedTag): Source HED tag that may be a Def or Def-expand tag.
            def_expand_group (HedGroup or HedTag): Source group for this def-expand tag.
                                                   Same as def_tag if this is not a def-expand tag.
            tags_with_errors (set[int]): The id() of each tag that already has an error of its own.

        Returns:
            list[dict]: Issues found from validating placeholders.

        Notes:
            - A Def or Def-expand tag with no value has no definition name to look up. It is reported once, as
              TAG_REQUIRES_CHILD, by the tag validator.
        """
        if not def_tag.extension:
            return []
        is_def_expand_tag = def_expand_group != def_tag
        tag_label, _, placeholder = def_tag.extension.partition("/")
        label_tag_lower = tag_label.casefold()

        # Check if def_entry in def_dicts.
        def_entry = self.defs.get(label_tag_lower)
        if def_entry is None or def_entry.takes_value == (not placeholder):
            error_code = ValidationErrors.HED_DEF_UNMATCHED
            if is_def_expand_tag:
                error_code = ValidationErrors.HED_DEF_EXPAND_UNMATCHED
            return ErrorHandler.format_error(error_code, tag=def_tag)

        # Check the special case of a definition without contents.
        def_contents = def_entry.get_definition(def_tag, placeholder_value=placeholder, return_copy_of_tag=True)
        # Tag names compare without regard to case and values exactly as written, in any order.
        if is_def_expand_tag and def_contents._comparison_key() != def_expand_group._comparison_key(
            self._reported_tags_as_defined(def_tag, def_expand_group, def_contents, tags_with_errors)
        ):
            return ErrorHandler.format_error(
                ValidationErrors.HED_DEF_EXPAND_INVALID,
                tag=def_tag,
                actual_def=def_contents,
                found_def=def_expand_group,
            )

        return []

    @staticmethod
    def _reported_tags_as_defined(def_tag, def_expand_group, def_contents, tags_with_errors) -> dict[int, HedTag]:
        """Pair each tag of a Def-expand group whose value is already reported with its tag in the definition.

        Parameters:
            def_tag (HedTag): The Def-expand tag.
            def_expand_group (HedGroup): The group that holds it.
            def_contents (HedGroup): The group as the definition gives it.
            tags_with_errors (set[int]): The id() of each tag that already has an error of its own.

        Returns:
            dict[int, HedTag]: The id() of a tag of def_expand_group -> the tag of def_contents with the same name. A
                tag is included if it has an error, or if it repeats the value of a Def-expand tag that has one.
        """
        if not tags_with_errors:
            return {}
        found_tags = [tag for tag in def_expand_group.get_all_tags() if tag is not def_tag]
        found_keys = {tag._comparison_key() for tag in found_tags}
        unpaired = [tag for tag in def_contents.get_all_tags() if tag._comparison_key() not in found_keys]
        bad_value = def_tag.extension.partition("/")[2] if id(def_tag) in tags_with_errors else ""
        replaced = {}
        for tag in found_tags:
            repeats_value = bad_value and (tag.extension == bad_value or tag.extension.startswith(bad_value + " "))
            if id(tag) not in tags_with_errors and not repeats_value:
                continue
            defined = next((other for other in unpaired if other.short_base_tag == tag.short_base_tag), None)
            if defined is not None:
                unpaired = [other for other in unpaired if other is not defined]
                replaced[id(tag)] = defined
        return replaced

    def value_in_definition(self, def_tag) -> str | None:
        """Return the value of a Def or Def-expand tag as its definition writes it, or None if there is none.

        Parameters:
            def_tag (HedTag): A Def or Def-expand tag.

        Returns:
            str or None: ``3 Hz`` for ``Def/Freq/3`` if the definition has ``Frequency/# Hz``.
        """
        tag_label, _, value = def_tag.extension.partition("/")
        def_entry = self.defs.get(tag_label.casefold())
        template_tag = def_entry.contents.find_placeholder_tag() if def_entry and def_entry.contents else None
        return template_tag.extension.replace("#", value, 1) if template_tag else None

    def validate_def_value_units(self, def_tag, hed_validator, allow_placeholders=False) -> list[dict]:
        """Equivalent to HedValidator.validate_units for the special case of a Def or Def-expand tag"""
        tag_label, _, placeholder = def_tag.extension.partition("/")
        is_def_expand_tag = def_tag.short_base_tag == DefTagNames.DEF_EXPAND_KEY

        def_entry = self.defs.get(tag_label.casefold())
        # These errors will be caught as can't match definition
        if def_entry is None:
            return []

        # Make sure that there aren't any errant placeholders.
        if not allow_placeholders and "#" in placeholder:
            return ErrorHandler.format_error(ValidationErrors.HED_PLACEHOLDER_OUT_OF_CONTEXT, tag=def_tag.tag)

        # Set the appropriate error code
        error_code = ValidationErrors.DEF_INVALID
        if is_def_expand_tag:
            error_code = ValidationErrors.DEF_EXPAND_INVALID

        # Validate the def name vs the name class
        def_issues = hed_validator._unit_validator._check_value_class(def_tag, tag_label, report_as=None)

        def_contents = def_entry.get_definition(def_tag, placeholder_value=placeholder, return_copy_of_tag=True)
        if def_contents and def_entry.takes_value and hed_validator:
            placeholder_tag = def_contents.get_first_group().find_placeholder_tag()
            # When the definition writes units after its placeholder (Frequency/# Hz), the substituted tag is
            # what must be valid: Def/Freq/3 kHz gives Frequency/3 kHz Hz, which is UNITS_INVALID. The value
            # starts the extension in both, so the index offset is the same.
            validate_text = placeholder
            template_tag = def_entry.contents.find_placeholder_tag() if def_entry.contents else None
            units_in_definition = template_tag is not None and template_tag.extension != "#"
            if units_in_definition:
                validate_text = placeholder_tag.extension
            # A deprecated unit is reported where it is written: with the definition when the definition writes
            # it, and by the expanded group's own tag for a Def-expand, not again at the Def-expand.
            def_issues += hed_validator.validate_units(
                placeholder_tag,
                validate_text,
                report_as=def_tag,
                error_code=error_code,
                index_offset=len(tag_label) + 1,
                check_deprecated=not (units_in_definition or is_def_expand_tag),
            )

        return def_issues

    def validate_onset_offset(self, hed_string_obj) -> list[dict]:
        """Validate onset/offset

        Parameters:
            hed_string_obj (HedString): The HED string to check.

        Returns:
            list[dict]: A list of issues found in validating onsets (i.e., out of order onsets, unknown def names).
        """
        onset_issues = []
        for found_onset, found_group in self._find_onset_tags(hed_string_obj):
            if not found_onset:
                return []

            def_tags = found_group.find_def_tags()
            if not def_tags:
                onset_issues += ErrorHandler.format_error(TemporalErrors.ONSET_NO_DEF_TAG_FOUND, found_onset)
                continue

            if len(def_tags) > 1:
                onset_issues += ErrorHandler.format_error(
                    TemporalErrors.ONSET_TOO_MANY_DEFS, tag=def_tags[0][0], tag_list=[tag[0] for tag in def_tags[1:]]
                )
                continue

            # Get all children but def group and onset/offset, then validate #/type of children.
            def_tag, def_group, _ = def_tags[0]
            if def_group is None:
                def_group = def_tag
            children = [child for child in found_group.children if def_group is not child and found_onset is not child]

            # Delay tag is checked for uniqueness elsewhere, so we can safely remove all of them
            children = [
                child
                for child in children
                if not isinstance(child, HedTag) or child.short_base_tag != DefTagNames.DELAY_KEY
            ]
            max_children = 1
            if found_onset.short_base_tag == DefTagNames.OFFSET_KEY:
                max_children = 0
            if len(children) > max_children:
                onset_issues += ErrorHandler.format_error(
                    TemporalErrors.ONSET_WRONG_NUMBER_GROUPS, def_tag, found_group.children
                )
                continue

            if children:
                # Make this a loop if max_children can be > 1
                child = children[0]
                if not isinstance(child, HedGroup):
                    onset_issues += ErrorHandler.format_error(TemporalErrors.ONSET_TAG_OUTSIDE_OF_GROUP, child, def_tag)

            # At this point we have either an onset or offset tag and it's name
            onset_issues += self._handle_onset_or_offset(def_tag)

        return onset_issues

    @staticmethod
    def _find_onset_tags(hed_string_obj):
        return hed_string_obj.find_top_level_tags(anchor_tags=DefTagNames.TEMPORAL_KEYS)

    def _handle_onset_or_offset(self, def_tag) -> list[dict]:
        if not def_tag.extension:
            # No definition name to look up: reported once, as TAG_REQUIRES_CHILD, by the tag validator.
            return []
        def_name, _, placeholder = def_tag.extension.partition("/")

        def_entry = self.defs.get(def_name.casefold())
        if def_entry is None:
            return ErrorHandler.format_error(TemporalErrors.ONSET_DEF_UNMATCHED, tag=def_tag)
        if bool(def_entry.takes_value) != bool(placeholder):
            return ErrorHandler.format_error(
                TemporalErrors.ONSET_PLACEHOLDER_WRONG, tag=def_tag, has_placeholder=bool(def_entry.takes_value)
            )

        return []
