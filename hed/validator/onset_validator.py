"""Validates the onset/offset conditions."""

from hed.errors.error_reporter import ErrorHandler
from hed.errors.error_types import TemporalErrors, ValidationErrors
from hed.models.model_constants import DefTagNames
from hed.validator.reserved_checker import ReservedChecker
from hed.validator.util.dup_util import DuplicateChecker


class OnsetValidator:
    """Validates onset/offset pairs."""

    def __init__(self):
        self._onsets = {}

    def validate_temporal_relations(self, hed_string_obj, repeat_reported=False) -> list[dict]:
        """Validate onset/offset/inset tag relations

        Parameters:
            hed_string_obj (HedString): The HED string to check.
            repeat_reported (bool): True if a repeated expression (TAG_EXPRESSION_REPEATED) was already reported
                for this string. A temporal group that repeats an earlier group of its anchor is then not
                reported a second time here.

        Returns:
            list[dict]: A list of issues found in validating onsets (i.e., out of order onsets, repeated def names).

        Notes:
            - Two temporal groups with one anchor at one time are TEMPORAL_TAG_ERROR (specification Appendix B,
              reason i). When the two groups are the same group, as (Def/MyDef, Onset) written twice, they are
              also a repeated expression, and a defect is reported under one code.
        """
        onset_issues = []
        used_def_names = {}  # Anchor name -> the duplicate-check hashes of its temporal groups so far
        duplicate_checker = DuplicateChecker() if repeat_reported else None
        for temporal_tag, temporal_group in hed_string_obj.find_top_level_tags(anchor_tags=DefTagNames.TEMPORAL_KEYS):
            if not temporal_tag:
                return []

            def_tags = temporal_group.find_def_tags(include_groups=0)
            if not def_tags:
                continue

            def_tag = def_tags[0]
            def_name = def_tag.extension
            # The hash the duplicate check compares groups by; None if the group repeats a tag inside itself.
            group_hash = duplicate_checker.get_hash(temporal_group) if repeat_reported else None
            earlier_hashes = used_def_names.get(def_name.casefold())
            if earlier_hashes is not None:
                if group_hash is None or group_hash not in earlier_hashes:
                    onset_issues += ErrorHandler.format_error(
                        TemporalErrors.ONSET_SAME_DEFS_ONE_ROW, tag=temporal_tag, def_name=def_name
                    )
                earlier_hashes.add(group_hash)
                continue

            used_def_names[def_name.casefold()] = {group_hash}

            # At this point we have either an onset or offset tag and it's name
            onset_issues += self._handle_onset_or_offset(def_tag, temporal_tag)

        return onset_issues

    def _handle_onset_or_offset(self, def_tag, onset_offset_tag):
        is_onset = onset_offset_tag.short_base_tag == DefTagNames.ONSET_KEY
        full_def_name = def_tag.extension
        if is_onset:
            # onset can never fail as it implies an offset
            self._onsets[full_def_name.casefold()] = full_def_name
        else:
            is_offset = onset_offset_tag.short_base_tag == DefTagNames.OFFSET_KEY
            if full_def_name.casefold() not in self._onsets:
                if is_offset:
                    return ErrorHandler.format_error(TemporalErrors.OFFSET_BEFORE_ONSET, tag=def_tag)
                else:
                    return ErrorHandler.format_error(TemporalErrors.INSET_BEFORE_ONSET, tag=def_tag)
            elif is_offset:
                del self._onsets[full_def_name.casefold()]

        return []

    @staticmethod
    def check_for_banned_tags(hed_string, banned_tags=None) -> list[dict]:
        """Returns an issue for every tag found from the banned list (for files without onset column).

        Parameters:
            hed_string (HedString): The string to check.
            banned_tags (set of str or None): The short tag names to ban. None (the default) bans every row of
                reserved_tags.json with requiresTimeline.

        Returns:
            list[dict]: The validation issues associated with the characters. Each issue is dictionary.

        Notes:
            - The banned tags are the rows of reserved_tags.json with requiresTimeline (specification 3.2.8 rule 4).
            - Each is reported with its row's ERROR_CODE: TEMPORAL_TAG_ERROR for Onset, Offset, Inset and Delay,
              TAG_GROUP_ERROR for Event-context (specification 3.2.8.5; Appendix B TAG_GROUP_ERROR g).
        """
        checker = ReservedChecker.get_instance()
        if banned_tags is None:
            banned_tags = checker.timeline_tags
        issues = []
        for tag in hed_string.get_all_tags():
            if tag.short_base_tag not in banned_tags:
                continue
            if checker.get_error_code(tag.short_base_tag) == ValidationErrors.TAG_GROUP_ERROR:
                issues += ErrorHandler.format_error(ValidationErrors.RESERVED_TAG_NO_TIMELINE, tag)
            else:
                issues += ErrorHandler.format_error(TemporalErrors.TEMPORAL_TAG_NO_TIME, tag)
        return issues
