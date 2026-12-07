"""Utility checker that detects duplicate tags and groups within a HED annotation."""

from hed.errors.error_reporter import ErrorHandler
from hed.errors.error_types import ValidationErrors
from hed.models.hed_tag import HedTag
from hed.models.model_constants import DefTagNames


class DuplicateChecker:
    """Detects duplicate tags and groups within a HED annotation."""

    def __init__(self):
        """Checker for duplications in HED groups.

        Notes:
            This checker has an early out strategy -- it returns when it finds an error.

        """
        self.issues = []

    def check_for_duplicates(self, group) -> list[dict]:
        """Find duplicates in a HED group and return the errors found.

        Parameters:
             group (HedGroup): The HED group to be checked.

        Returns:
            list:   List of validation issues -- which might be empty if no duplicates detected.


        """
        self.issues = []
        self._get_recursive_hash(group)
        return self.issues

    def get_hash(self, group) -> int | None:
        """Return the unique hash for the group as long as no duplicates.

        Parameters:
             group (HedGroup): The HED group to be checked.

        Returns:
            Union[int, None]: Unique hash or None if duplicates were detected within the group.

        Note: As a side effect, this method will clear the issues list if no duplicates are found.
        """
        self.issues = []
        duplication_hash = self._get_recursive_hash(group)
        return duplication_hash

    def _get_recursive_hash(self, group) -> int | None:
        """Get recursive hash for a group.

        Parameters:
            group: The HED group to process.

        Returns:
            int | None: Hash value or None if issues detected.
        """
        if len(self.issues) > 0:
            return None
        group_hashes = set()
        for child in group.children:
            if isinstance(child, HedTag):
                if "#" in child.tag:
                    # The value of an unfilled # is not known, so the tag repeats no other tag and a group
                    # that holds it repeats no other group (specification 3.2.9.3 rule 10): a sidecar
                    # substitution (Label/#, Label/#) can be the row (Label/left, Label/right). The current
                    # text is checked, not is_placeholder(): a tag filled by expanding a definition keeps
                    # its # in org_tag and compares by its value like any other tag.
                    this_hash = hash(("unfilled placeholder", id(child)))
                else:
                    # A value keeps its case: Label/abc and Label/ABC are different (specification 3.2.3).
                    this_hash = hash(child._comparison_key())
            else:
                this_hash = self._get_recursive_hash(child)
            if len(self.issues) > 0 or this_hash is None:
                return None
            if this_hash in group_hashes:
                # Identical definitions of one name are allowed and are one definition (specification 3.2.8.1,
                # DEFINITION_INVALID i); definitions that differ are reported by DefinitionDict.
                if self._is_definition_group(child):
                    continue
                self.issues += self._get_duplication_error(child)
                return None
            group_hashes.add(this_hash)
        return hash(frozenset(group_hashes))

    @staticmethod
    def _is_definition_group(child) -> bool:
        """Return True if child is a group whose own tags include a Definition tag."""
        if isinstance(child, HedTag):
            return False
        return any(tag.short_base_tag.casefold() == DefTagNames.DEFINITION_KEY.casefold() for tag in child.tags())

    @staticmethod
    def _get_duplication_error(child) -> list[dict]:
        if isinstance(child, HedTag):
            return ErrorHandler.format_error(ValidationErrors.HED_TAG_REPEATED, child)
        else:
            found_group = child
            base_steps_up = 0
            while isinstance(found_group, list):
                found_group = found_group[0]
                base_steps_up += 1
            for _ in range(base_steps_up):
                found_group = found_group._parent
            return ErrorHandler.format_error(ValidationErrors.HED_TAG_REPEATED_GROUP, found_group)
