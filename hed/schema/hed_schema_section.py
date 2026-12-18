"""Ordered collections of schema entries representing a single section of the HED vocabulary."""

from hed.schema.hed_schema_constants import HedKey, HedKeyOld, HedSectionKey, code_spelling
from hed.schema.hed_schema_entry import HedSchemaEntry, HedTagEntry, UnitClassEntry, UnitEntry

entries_by_section = {
    HedSectionKey.Properties: HedSchemaEntry,
    HedSectionKey.Attributes: HedSchemaEntry,
    HedSectionKey.UnitModifiers: HedSchemaEntry,
    HedSectionKey.Units: UnitEntry,
    HedSectionKey.UnitClasses: UnitClassEntry,
    HedSectionKey.ValueClasses: HedSchemaEntry,
    HedSectionKey.Tags: HedTagEntry,
}


class HedSchemaSection:
    """Typed container for all entries in one section of a loaded HED schema.

    A :class:`~hed.schema.HedSchema` is divided into sections (tags, unit
    classes, units, value classes, attributes, properties, unit modifiers).
    Each section is a ``HedSchemaSection`` that maps lower-cased entry names
    to their :class:`~hed.schema.hed_schema_entry.HedSchemaEntry` objects and
    tracks which attributes are valid for that section.

    The concrete entry type for each section is determined by
    :data:`entries_by_section`:

    +----------------------------+-------------------+
    | Section key                | Entry type        |
    +============================+===================+
    | ``HedSectionKey.Tags``     | HedTagEntry       |
    | ``HedSectionKey.UnitClasses`` | UnitClassEntry |
    | ``HedSectionKey.Units``    | UnitEntry         |
    | everything else            | HedSchemaEntry    |
    +----------------------------+-------------------+

    **Use this class directly when you need to:**

    - Iterate over all entries in a specific schema section.
    - Build schema comparison or diff tools.
    - Access ``valid_attributes`` to determine which attributes are legal for
      a given section.

    Attributes:
        all_names (dict[str, HedSchemaEntry]): Map from name, as first written, to entry. In a case-insensitive
            section, lookups and duplicate checks ignore case (specification 3.1.5).
        all_entries (list[HedSchemaEntry]): Entries in insertion order.
        valid_attributes (dict[str, HedSchemaEntry]): Attribute entries that are
            declared valid for this section.
    """

    def __init__(self, section_key, case_sensitive=True):
        """Construct schema section.

        Parameters:
            section_key (HedSectionKey):  Name of the schema section.
            case_sensitive (bool): If True, names are case-sensitive.

        """
        # {name as written: HedSchemaEntry}
        self.all_names = {}
        # {lookup key: HedSchemaEntry}; the key is the casefolded name in a case-insensitive section.
        self._name_index = {}
        self._section_key = section_key
        self.case_sensitive = case_sensitive
        # {name as stored: name as the file wrote it}, for the names given the code's spelling on loading.
        self.file_spellings = {}

        # Points to the entries in attributes
        self.valid_attributes = {}
        self._attribute_cache = {}

        self._section_entry = entries_by_section.get(section_key)
        self._duplicate_names = {}

        self.all_entries = []

    @property
    def section_key(self):
        """Returns the HedSectionKey identifying this section.

        Returns:
            HedSectionKey: The key for this schema section.

        """
        return self._section_key

    @property
    def duplicate_names(self):
        """Returns a dict of entries that share the same name within this section.

        Returns:
            dict: Mapping of lowercased name to a list of conflicting HedSchemaEntry objects.

        """
        return self._duplicate_names

    def _create_tag_entry(self, name):
        # A name the code knows is stored in the code's spelling, so that every later lookup of it, exact or
        # not, finds it: case-insensitive names written in another case are the same name (specification 3.1.5).
        if not self.case_sensitive:
            stored = code_spelling(name, self._section_key)
            if stored != name:
                self.file_spellings[stored] = name
            name = stored
        new_entry = self._section_entry(name, self)
        return new_entry

    def _lookup_key(self, name):
        return name if self.case_sensitive else name.casefold()

    def _check_if_duplicate(self, name_key, new_entry):
        existing = self._name_index.get(self._lookup_key(name_key))
        if existing is not None:
            if existing.name not in self._duplicate_names:
                self._duplicate_names[existing.name] = [existing]
            self._duplicate_names[existing.name].append(new_entry)
        else:
            self.all_names[name_key] = new_entry
            self._name_index[self._lookup_key(name_key)] = new_entry

        return new_entry

    def _add_to_dict(self, name, new_entry):
        """Add a name to the dictionary for this section."""
        return_entry = self._check_if_duplicate(name, new_entry)

        self.all_entries.append(new_entry)
        return return_entry

    def get_entries_with_attribute(
        self, attribute_name, return_name_only=False, schema_namespace=""
    ) -> list[HedSchemaEntry | str]:
        """Return entries or names with given attribute.

        Parameters:
            attribute_name (str): The name of the attribute(generally a HedKey entry).
            return_name_only (bool): If True, return the name as a string rather than the tag entry.
            schema_namespace (str): Prepends given namespace to each name if returning names.

        Returns:
            list[Union[HedSchemaEntry, str]]: List of HedSchemaEntry or strings representing the names.

        """
        if attribute_name not in self._attribute_cache:
            new_val = [tag_entry for tag_entry in self.values() if tag_entry.has_attribute(attribute_name)]
            self._attribute_cache[attribute_name] = new_val

        cache_val = self._attribute_cache[attribute_name]
        if return_name_only:
            return [f"{schema_namespace}{tag_entry.name}" for tag_entry in cache_val]
        return cache_val

    # ===============================================
    # Simple wrapper functions to make this class primarily function as a dict
    # ===============================================
    def __iter__(self):
        return iter(self.all_names)

    def __len__(self):
        return len(self.all_names)

    def items(self):
        """Return the items."""
        return self.all_names.items()

    def values(self):
        """All names of the sections."""
        return self.all_names.values()

    def keys(self):
        """The names of the keys."""
        return self.all_names.keys()

    def __getitem__(self, key):
        return self._name_index[self._lookup_key(key)]

    def __contains__(self, key):
        return self._lookup_key(key) in self._name_index

    def get(self, key):
        """Return the name associated with key.

        Parameters:
            key (str): The name of the key.

        """
        try:
            return self.__getitem__(key)
        except KeyError:
            return None

    def __eq__(self, other):
        if self.all_names != other.all_names:
            return False
        if self._section_key != other._section_key:
            return False
        if self.case_sensitive != other.case_sensitive:
            return False
        if self.duplicate_names != other.duplicate_names:
            return False
        return True

    def __bool__(self):
        return bool(self.all_names)

    def _respell(self, spellings):
        """Rename entries of a case-insensitive section to the spellings given for their names.

        Parameters:
            spellings (dict): Casefolded name -> spelling; an entry whose name is not in it keeps its name.
        """
        if self.case_sensitive or not spellings:
            return
        renamed = {}
        for entry in self.all_entries:
            spelling = spellings.get(entry.name.casefold())
            if spelling is not None and spelling != entry.name:
                renamed[entry.name] = spelling
                entry.name = spelling
        if not renamed:
            return
        self.all_names = {renamed.get(name, name): entry for name, entry in self.all_names.items()}
        self._duplicate_names = {renamed.get(name, name): dups for name, dups in self._duplicate_names.items()}
        self._attribute_cache = {}

    def _finalize_section(self, hed_schema):
        for entry in self.all_entries:
            entry.finalize_entry(hed_schema)


class HedSchemaUnitSection(HedSchemaSection):
    """The schema section containing units.

    Unit names and unit symbols are case-sensitive (specification 3.1.4.4): ``volt`` and ``Volt`` are different
    units, so names are stored and looked up exactly as written, and only an exact repeat is a duplicate.
    """

    def __getitem__(self, key):
        """Return the unit entry whose name is exactly key, or None."""
        return self.all_names.get(key)


class HedSchemaUnitClassSection(HedSchemaSection):
    """The schema section containing unit classes."""

    def _check_if_duplicate(self, name_key, new_entry):
        """Allow adding units to existing unit classes, using a placeholder with no attributes or description.

        A redeclaration with a description is a duplicate, as one with attributes is (spec SCHEMA_LIBRARY_INVALID i).
        """
        if (
            name_key in self
            and len(new_entry.attributes) == 1
            and HedKey.InLibrary in new_entry.attributes
            and not new_entry.description
        ):
            return self[name_key]
        return super()._check_if_duplicate(name_key, new_entry)


class HedSchemaTagSection(HedSchemaSection):
    """The schema section containing all tags."""

    def __init__(self, *args, case_sensitive=False, **kwargs):
        super().__init__(*args, **kwargs, case_sensitive=case_sensitive)
        # This dict contains all forms of all tags. The .all_names variable has ONLY the long forms.
        self.long_form_tags = {}
        self.inheritable_attributes = {}
        self.root_tags = {}

    @staticmethod
    def _get_tag_forms(name):
        name_key = name
        tag_forms = []
        while name_key:
            tag_forms.append(name_key)
            slash_index = name_key.find("/")
            if slash_index == -1:
                break
            else:
                name_key = name_key[slash_index + 1 :]

        # We can't add value tags by themselves
        if tag_forms[-1] == "#":
            tag_forms = tag_forms[:-1]

        return name_key, tag_forms

    def _create_tag_entry(self, name):
        new_entry = super()._create_tag_entry(name)

        _, tag_forms = self._get_tag_forms(name)
        # remove the /# if present, but only from the entry, not from the lookups
        # This lets us easily use source_tag + remainder instead of having to strip off the /# later.
        short_name = tag_forms[-1]
        long_tag_name = name
        if long_tag_name.endswith("/#"):
            long_tag_name = long_tag_name[:-2]
            short_name = short_name[:-2]
        new_entry.long_tag_name = long_tag_name
        new_entry.short_tag_name = short_name

        return new_entry

    def _check_if_duplicate(self, name, new_entry):
        if not self.case_sensitive:
            name = name.casefold()
        name_key, tag_forms = self._get_tag_forms(name)
        if name_key in self:
            if name_key not in self._duplicate_names:
                self._duplicate_names[name_key] = [self.get(name_key)]
            self._duplicate_names[name_key].append(new_entry)
        else:
            self.all_names[name] = new_entry
            for tag_key in tag_forms:
                name_key = tag_key.casefold()
                self.long_form_tags[name_key] = new_entry

        return new_entry

    def get(self, key):
        """Return the tag entry for the given long-form key, or None if not found.

        Parameters:
            key (str): Long-form tag string to look up.

        Returns:
            HedTagEntry or None: The matching entry, or None if absent.

        """
        if not self.case_sensitive:
            key = key.casefold()
        return self.long_form_tags.get(key)

    def __getitem__(self, key):
        if not self.case_sensitive:
            key = key.casefold()
        return self.long_form_tags[key]

    def __contains__(self, key):
        if not self.case_sensitive:
            key = key.casefold()
        return key in self.long_form_tags

    @staticmethod
    def _group_by_top_level_tag(divide_list):
        result = {}
        for item in divide_list:
            key, _, value = item.long_tag_name.partition("/")
            if key not in result:
                result[key] = []
            result[key].append(item)

        return list(result.values())

    def _finalize_section(self, hed_schema):
        # Find the attributes with the inherited property
        attribute_section = hed_schema.attributes
        if hed_schema.schema_83_props:
            self.inheritable_attributes = [
                name
                for name, value in attribute_section.items()
                # Schema attribute names are case-insensitive (specification 3.1.5).
                if not value.has_attribute(HedKey.AnnotationProperty) and name.casefold() != HedKey.InLibrary.casefold()
            ]
        else:
            self.inheritable_attributes = [
                name for name, value in attribute_section.items() if value.has_attribute(HedKeyOld.IsInheritedProperty)
            ]

        # Hardcode in extension allowed as it is critical for validation in older schemas
        if not self.inheritable_attributes:
            self.inheritable_attributes = [HedKey.ExtensionAllowed]

        split_list = self._group_by_top_level_tag(self.all_entries)
        # Sort the extension allowed lists
        for values in split_list:
            node = values[0]
            if node.has_attribute(HedKey.ExtensionAllowed):
                # Make sure we sort / characters to the front.
                values.sort(key=lambda x: x.long_tag_name.replace("/", "\0"))

        # Sort ones without inLibrary to the end, and then sort library ones at the top.
        split_list.sort(
            key=lambda x: (
                x[0].has_attribute(HedKey.InLibrary, return_value=True) is None,
                x[0].has_attribute(HedKey.InLibrary, return_value=True),
            )
        )

        # split_list.sort(key=lambda x: x[0].has_attribute(HedKey.ExtensionAllowed))
        self.all_entries = [subitem for tag_list in split_list for subitem in tag_list]

        super()._finalize_section(hed_schema)
        self.root_tags = {tag.short_tag_name: tag for tag in self.all_entries if not tag._parent_tag}
