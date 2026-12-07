"""A single event process with starting and ending times."""

from hed.errors.exceptions import HedFileError
from hed.models.hed_group import HedGroup
from hed.models.model_constants import DefTagNames


class TemporalEvent:
    """A single event process with starting and ending times.

    Note:  the contents are the Onset or Duration group with the Onset, Duration and Delay tags removed, so
    each process is a group of its own (Tool guide, Event-context generation, docs/tool_guide.md).
    """

    def __init__(self, contents, start_index, start_time):
        if not contents:
            raise ValueError("A temporal event must have contents")
        self.contents = None  # Must not have definition expanded if there is a definition.
        self.start_index = start_index
        self.start_time = float(start_time)
        self.end_index = None
        self.end_time = None
        self.anchor = None  # Lowercase def name with value
        self.internal_group = None
        self._split_group(contents)

    def set_end(self, end_index, end_time):
        """Set end time information for an event process.

        Parameters:
            end_index (int): Position of ending event marker corresponding to the end of this event process.
            end_time (float): Ending time of the event (usually in seconds).

        """
        self.end_index = end_index
        self.end_time = end_time

    def _split_group(self, contents):
        to_remove = []
        for item in contents.children:
            if isinstance(item, HedGroup):
                self.internal_group = item
            elif item.short_base_tag in (DefTagNames.ONSET_KEY, DefTagNames.DELAY_KEY):
                to_remove.append(item)
            elif item.short_base_tag == DefTagNames.DURATION_KEY:
                to_remove.append(item)
                duration = item.value_as_default_unit()
                if duration is None:
                    raise HedFileError(
                        "DurationNotConvertible",
                        f"Duration tag '{item}' at event index {self.start_index} cannot be converted to default units "
                        f"(non-numeric value, invalid unit, or a unit with no conversionFactor), "
                        f"so the end time cannot be computed.",
                        "",
                    )
                self.end_time = self.start_time + duration
            elif item.short_base_tag == DefTagNames.DEF_KEY:
                self.anchor = item.short_tag
        contents.remove(to_remove)
        # The entry of a process is the group itself, also when it has no inner group: (Def/Tone, Onset) gives
        # (Def/Tone), not a bare Def/Tone (Tool guide, Event-context generation, docs/tool_guide.md).
        self.contents = contents

    def get_context_entry(self):
        """Return the entry of this event process for an Event-context group.

        Returns:
            str: The contents group with the group (Label/Initiation-time, Time-value/x s) added, where x is the
            start time of the process in seconds (Tool guide, Event-context generation, docs/tool_guide.md).

        Notes:
            The start time is rounded to 9 decimals, so a start computed by adding a Delay is written as 3.3,
            not 3.3000000000000003.

        """
        initiation = f"(Label/Initiation-time,Time-value/{round(self.start_time, 9)} s)"
        return "(" + ",".join([str(child) for child in self.contents.children] + [initiation]) + ")"

    def __str__(self):
        """Return a string representation of this event process.

        Returns:
            str: A string representation of this event process.

        """
        return f"[{self.start_index}:{self.end_index}] anchor:{self.anchor} contents:{self.contents}"
