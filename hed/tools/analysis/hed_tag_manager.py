"""Manager for HED tags from a columnar file."""

from hed.models import string_util
from hed.models.hed_string import HedString

EVENT_CONTEXT = "Event-context"


class HedTagManager:
    """Manager for the HED tags from a columnar file."""

    def __init__(self, event_manager, remove_types=None):
        """Create a tag manager for one tabular file.

        Parameters:
            event_manager (EventManager): an event manager for the tabular file.
            remove_types (list or None): List of type tags (such as condition-variable) to remove.
                If None, defaults to empty list.

        """
        if remove_types is None:
            remove_types = []

        self.event_manager = event_manager
        self.remove_types = remove_types
        self.hed_strings, self.base_strings, self.context_strings = self.event_manager.unfold_context(
            remove_types=remove_types
        )
        self.type_def_names = self.event_manager.get_type_defs(remove_types)

    def get_hed_objs(self, include_context=True, replace_defs=False):
        """Return a list of HED string objects of same length as the tabular file.

        Parameters:
            include_context (bool): If True (default), include the Event-context group in the HED string.
            replace_defs (bool): If True (default=False), replace the Def tags with Definition contents.

        Returns:
            list - List of HED strings of same length as tabular file.

        Notes:
            With include_context True, every Event-context group already in the annotation is removed first, and
            then an Event-context group holding one entry per ongoing event process is added if any process is
            ongoing (HED specification 3.2.8.5). With include_context False the annotation is left as it is.

        """
        hed_objs = [None for _ in range(len(self.hed_strings))]
        for index in range(len(hed_objs)):
            hed_list = [self.hed_strings[index]]
            if self.base_strings is not None:
                hed_list.append(self.base_strings[index])
            hed_objs[index] = self.event_manager.str_list_to_hed(hed_list)
            if include_context and self.context_strings is not None:
                hed_objs[index] = self._add_context(hed_objs[index], self.context_strings[index])
            if replace_defs and hed_objs[index]:
                for def_tag in hed_objs[index].find_def_tags(recursive=True, include_groups=0):
                    hed_objs[index].replace(def_tag, def_tag.expandable.get_first_group())
        return hed_objs

    def _add_context(self, hed_obj, context_str):
        """Return the HED string with its Event-context groups replaced by the generated one.

        Parameters:
            hed_obj (HedString or None): The annotation of the event marker without the generated context.
            context_str (str): The comma-separated entry groups of the ongoing event processes, or "" if none.

        Returns:
            HedString or None: The annotation with at most one Event-context group, the generated one.

        Notes:
            A tool that generates Event-context groups must first remove every Event-context group already
            present at the event marker (HED specification 3.2.8.5). The generated group has the form
            (Event-context, (entry, entry, ...)).

        """
        if hed_obj is not None:
            existing = [group for _, group in hed_obj.find_top_level_tags(anchor_tags={EVENT_CONTEXT})]
            if existing:
                hed_obj.remove(existing)
        if not context_str:
            return hed_obj if hed_obj else None
        context_group = f"({EVENT_CONTEXT}, ({context_str}))"
        return self.event_manager.str_list_to_hed([str(hed_obj) if hed_obj else "", context_group])

    def get_hed_obj(self, hed_str, remove_types=False, remove_group=False):
        """Return a HED string object with the types removed.

        Parameters:
            hed_str (str): Represents a HED string.
            remove_types (bool):  If False (the default), do not remove the types managed by this manager.
            remove_group (bool):  If False (the default), do not remove the group when removing a type tag,
                                       otherwise remove its enclosing group.

        """
        if not hed_str:
            return None
        hed_obj = HedString(hed_str, self.event_manager.hed_schema, def_dict=self.event_manager.def_dict)
        if remove_types:
            hed_obj, temp = string_util.split_base_tags(hed_obj, self.remove_types, remove_group=remove_group)
        return hed_obj
