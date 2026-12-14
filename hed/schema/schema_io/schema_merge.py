"""Combine the schemas of a merge group into one vocabulary (HED spec 3.1.2.4).

Loading a version specification has three separable steps, and this module owns the last two:

1. Resolve each version string to a file (``hed.schema.hed_schema_io`` and the cache).
2. **Prepass** (:func:`resolve_group`): construct a loader for every file. Constructing a
   :class:`~hed.schema.schema_io.base2schema.SchemaLoader` reads only the header attributes, so
   the group rules - one listing per schema name, a single standard partner, an
   unpartnered library alone, a listed standard matching the partner - are decided and the load
   order chosen before any file body is parsed. A group that breaks a rule fails here.
3. **Merge** (:func:`merge_group`): pick the base - the first merged library file if no unmerged
   library is listed before it (it already contains the whole standard, so the standard is not loaded
   separately), else one copy of the cached standard partner - then parse each remaining member as what its file is
   (library-only for unmerged files, full for merged files) and insert its elements with the
   element compatibility rules applied to whatever is already present.

``load_schema`` on a single unmerged file is the degenerate case: one member, standard copied once.

Package-internal: nothing here is part of the public ``hed.schema`` API.
"""

from __future__ import annotations

import copy
import functools
from collections.abc import Callable
from dataclasses import dataclass, field

from hed.errors.exceptions import HedExceptions, HedFileError
from hed.schema.hed_schema import HedSchema
from hed.schema.hed_schema_constants import (
    LIBRARY_ATTRIBUTE,
    UNMERGED_ATTRIBUTE,
    VERSION_ATTRIBUTE,
    WITH_STANDARD_ATTRIBUTE,
    HedKey,
    HedSectionKey,
    valid_header_attributes,
)
from hed.schema.hed_schema_entry import HedSchemaEntry
from hed.schema.schema_io import df_constants, df_util
from hed.schema.schema_io.base2schema import SchemaLoader

# Sections merged by name, in loader order (domains before their users). Unit classes
# and their units are handled together; tags last.
_SIMPLE_SECTIONS = (
    HedSectionKey.Properties,
    HedSectionKey.Attributes,
    HedSectionKey.UnitModifiers,
)

# Attributes a shared element may differ in (spec 3.1.2.4 element compatibility), casefolded: schema attribute
# names are case-insensitive (spec 3.1.5).
_NOT_COMPARED = (HedKey.InLibrary.casefold(), HedKey.HedID.casefold())

# Attributes whose values are names of case-insensitive elements (unit classes and value classes, spec 3.1.5).
_CASE_INSENSITIVE_VALUES = (HedKey.UnitClass.casefold(), HedKey.ValueClass.casefold())


@dataclass
class GroupSpec:
    """The load plan for one merge group, decided from headers before any body is parsed.

    Attributes:
        partner (str): The standard schema version the group's libraries are partnered with
            ("" only when the group is a single unpartnered library or a single standard).
        members (list[SchemaLoader]): Header-only loaders for the library schemas, in listed
            order with listed standards removed. Each is parsed by ``merge_group``.
        base (SchemaLoader or None): The member whose file already contains the whole standard
            (the first merged library file, when no unmerged library is listed before it), or the lone
            standard/unpartnered schema when there are no partnered libraries. None means "copy the
            cached standard partner".
        name (str): User supplied identifier for the group, used in error messages.
    """

    partner: str
    members: list[SchemaLoader]
    base: SchemaLoader | None = None
    name: str = field(default="")


def resolve_group(loaders: list[SchemaLoader], name: str = "") -> GroupSpec:
    """Decide from headers alone whether a merge group is legal and how to load it.

    Parameters:
        loaders (list[SchemaLoader]): One header-only loader per version string, in listed order.
        name (str): Identifier for messages.

    Returns:
        GroupSpec: The load plan.

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED with one issue per violated rule (all rules are checked).
    """
    members = list(loaders)
    issues = []
    issues += _check_one_version_per_schema(members)
    libraries = [loader for loader in members if loader.schema.library]
    standards = [loader for loader in members if not loader.schema.library]
    if len(members) > 1:
        for loader in libraries:
            if not loader.schema.with_standard:
                issues.append(
                    _rule_issue(f"Unpartnered library schema '{loader.schema.version}' must be alone in its namespace")
                )
    partners = sorted({loader.schema.with_standard for loader in libraries if loader.schema.with_standard})
    if len(partners) > 1:
        issues.append(_rule_issue(f"Library schemas in one merge group have different partners: {partners}"))
    partner = partners[0] if len(partners) == 1 else ""
    for loader in standards:
        if partner and loader.schema.version_number != partner:
            issues.append(
                _rule_issue(
                    f"Standard schema '{loader.schema.version_number}' differs from the group partner '{partner}'"
                )
            )
    if issues:
        versions = [loader.schema.version for loader in loaders]
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            f"Cannot combine schemas {versions}: " + "; ".join(issue["message"] for issue in issues),
            filename=name,
            issues=issues,
        )

    if not libraries:
        # Only (identical) standards, or nothing partnered: the single remaining schema is the result.
        return GroupSpec(partner=partner, members=[], base=members[0], name=name)
    base = next((loader for loader in libraries if loader.schema.merged), None)
    # A merged file holds the whole standard, so it can serve as the base without loading the partner. It does so
    # only when no unmerged library is listed before it: the members are merged in listing order, so a name written
    # with different capitalization keeps the spelling of the first schema listed (specification 3.1.2.4). An
    # unmerged library needs its partner loaded anyway.
    if base is not None and any(not loader.schema.merged for loader in libraries[: libraries.index(base)]):
        base = None
    if not partner:
        base = libraries[0]  # a single unpartnered library
    return GroupSpec(partner=partner, members=libraries, base=base, name=name)


def merge_group(spec: GroupSpec, load_partner: Callable[[str], HedSchema]) -> HedSchema:
    """Execute a load plan: parse the members and combine them into one finished schema.

    Parameters:
        spec (GroupSpec): The plan from :func:`resolve_group` (or a single-member plan).
        load_partner (Callable[[str], HedSchema]): Returns the shared, cached standard schema for a
            version string; used only when ``spec.base`` is None. The result is deep-copied, never
            modified.

    Returns:
        HedSchema: A finished, finalized schema.

    Raises:
        HedFileError: SCHEMA_LOAD_FAILED with one issue per incompatible element.
        HedFileError: SCHEMA_LIBRARY_INVALID when a rooted tag names an anchor that is not a
            standard schema tag.
    """
    if spec.base is not None:
        result = spec.base._load()
    else:
        result = copy.deepcopy(load_partner(spec.partner))
    if not spec.members:
        return result
    # Keep the partner this load used for the duplicate-row rule and the unmerged save (issue #1504): a copied
    # partner gives its rows now, before any library's are added; a merged base is not paired with a loaded
    # partner, so the function that finds one is kept and called only if the rows are needed.
    if spec.partner:
        if spec.base is None:
            result._partner_extras_keys = {
                key: frozenset(rows) for key, rows in df_util.extras_row_keys(result.extras).items()
            }
        else:
            result._partner_source = functools.partial(load_partner, spec.partner)

    loaded = [result if member is spec.base else member._load() for member in spec.members]
    issues = []
    for member, library in zip(spec.members, loaded, strict=True):
        if member is not spec.base:
            issues += merge_into(result, library)
    issues += _extra_row_conflicts(loaded)
    if issues:
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            f"{len(issues)} incompatible element(s) found while merging schemas {[s.version for s in loaded]}",
            filename=spec.name or loaded[0].name,
            issues=issues,
        )

    first = loaded[0]
    result.header_attributes = _merged_header(spec, loaded)
    unmerged = [schema for schema in loaded if schema is not result and schema.library and not schema.merged]
    result._unmerged_libraries = frozenset(schema.library for schema in unmerged)
    result._unmerged_extras_keys = {schema.library: df_util.extras_row_keys(schema.extras) for schema in unmerged}
    result.filename = first.filename
    result.name = first._name
    result.source_format = first.source_format
    result.prologue = first.prologue
    result.epilogue = first.epilogue
    result.missing_sections = list(dict.fromkeys(section for schema in loaded for section in schema.missing_sections))
    # Each member's single-schema errors, for check_compliance; a copied partner's own are not the group's.
    result.load_issues = [issue for schema in loaded for issue in schema.load_issues]
    # A partnered library may use everything its partner defines, the extras rows included (spec
    # Appendix A: a library's rows "are merged with those of the standard schema"). Every member of the
    # group contributes its rows; the base (partner copy or merged file) already holds its own.
    for library in loaded:
        if library is not result:
            result.extras = _merge_extras(library.extras, result.extras)
    result.finalize_dictionaries()
    return result


# The names of the extra sections in the specification (3.1.4.10), by their key in ``HedSchema.extras``.
_EXTRA_SECTION_NAMES = {
    df_constants.SOURCES_KEY: "Sources",
    df_constants.PREFIXES_KEY: "Prefixes",
    df_constants.EXTERNAL_ANNOTATION_KEY: "External annotations",
}


def _own_extra_rows(schema: HedSchema) -> dict:
    """Return the rows of the extra sections that a library schema contributes, by section and key.

    An unmerged file holds only its library's rows; in a merged file they are the rows marked with ``inLibrary``
    (specification 3.1.2.2), and the other rows are its partner's.

    Parameters:
        schema (HedSchema): One loaded member of a merge group.

    Returns:
        dict: Section key -> {row key tuple: {column: value}}, without the ``in_library`` column.
    """
    rows = {}
    for section_key, key_columns in df_constants.UNIQUE_EXTRAS_KEYS.items():
        df = schema.extras.get(section_key)
        if df is None or df.empty or not set(key_columns) <= set(df.columns):
            continue
        if schema.merged:
            if df_constants.in_library not in df.columns:
                continue
            df = df[df[df_constants.in_library].fillna("").astype(str) != ""]
        content_columns = [column for column in df.columns if column != df_constants.in_library]
        section_rows = {}
        for record in df[content_columns].fillna("").astype(str).to_dict("records"):
            section_rows.setdefault(tuple(record[column] for column in key_columns), record)
        if section_rows:
            rows[section_key] = section_rows
    return rows


def _extra_row_conflicts(loaded: list[HedSchema]) -> list[dict]:
    """Report rows of the extra sections that two library schemas of a merge group give different contents.

    A row is identified by its key (``source``; ``prefix``; ``prefix`` and ``id``). Rows that libraries share with
    the same key and the same contents are kept once, and the ``inLibrary`` mark is not compared; the same key
    with other contents fails the load (specification 3.1.2.4, Appendix B SCHEMA_LOAD_FAILED e). A partner's rows
    are not compared: a library that repeats one is a compliance error (SCHEMA_LIBRARY_INVALID h).

    Parameters:
        loaded (list[HedSchema]): The loaded members of the group, in order.

    Returns:
        list[dict]: One SCHEMA_LOAD_FAILED issue for each conflicting key.
    """
    issues = []
    seen = {}  # section key -> {row key: (library name, contents)}
    for schema in loaded:
        if not schema.library:
            continue
        for section_key, section_rows in _own_extra_rows(schema).items():
            earlier = seen.setdefault(section_key, {})
            for row_key, contents in section_rows.items():
                if row_key not in earlier:
                    earlier[row_key] = (schema.library, contents)
                    continue
                other_library, other_contents = earlier[row_key]
                differences = sorted(
                    column
                    for column in set(contents) | set(other_contents)
                    if contents.get(column, "") != other_contents.get(column, "")
                )
                if differences:
                    issues.append(
                        _rule_issue(
                            f"The {_EXTRA_SECTION_NAMES[section_key]} row {list(row_key)} of library '{schema.library}' has the same key as "
                            f"the row of library '{other_library}' but different {', '.join(differences)}; rows of an "
                            f"extra section with the same key must be identical within a merge group (specification "
                            f"3.1.2.4, Appendix B SCHEMA_LOAD_FAILED e)."
                        )
                    )
    return issues


def _merge_extras(library_extras: dict, partner_extras: dict) -> dict:
    """Combine one library's extras rows (Sources, Prefixes, External annotations) with those gathered so far.

    The library's rows keep the ``in_library`` stamp the loader gave them; rows without a stamp (the
    partner's, or a merged base's own base rows) get an empty one, the marking a merged file gives
    base rows, so an unmerged save (``schema2base._get_merged_extras``) still writes only the
    library's rows. Called once per group member, accumulating into the result.

    Parameters:
        library_extras (dict): One library's extras, key -> DataFrame, as its loader produced them.
        partner_extras (dict): The rows gathered so far: the partner's (or merged base's) plus any
            earlier members'.

    Returns:
        dict: key -> DataFrame holding both, deduplicated by content and sorted.
    """
    merged = {}
    for key in dict.fromkeys(list(library_extras) + list(partner_extras)):
        library_df = library_extras.get(key)
        partner_df = partner_extras.get(key)
        if partner_df is None or partner_df.empty:
            kept = library_df if library_df is not None else partner_df
            merged[key] = None if kept is None else kept.copy()
            continue
        partner_df = partner_df.copy()
        if df_constants.in_library not in partner_df.columns:
            partner_df[df_constants.in_library] = ""
        else:
            partner_df[df_constants.in_library] = partner_df[df_constants.in_library].fillna("").astype(str)
        merged[key] = df_util.merge_extras_dataframes(library_df, partner_df)
    return merged


def merge_into(result: HedSchema, library: HedSchema) -> list[dict]:
    """Insert one library's elements into ``result``, checking compatibility with what is present.

    Only entries carrying ``inLibrary`` in their own attributes are considered: the rest of a
    merged-form library is the shared standard. Elements absent from ``result`` are inserted as
    fresh entries built by ``result``'s own sections; elements already present must match
    (same attributes apart from ``inLibrary`` and ``hedId``, same description, same ancestor path,
    same ``#`` child presence, and for a unit the same unit class) and then accumulate the library
    name in their ``inLibrary`` value. An element with the name of a standard schema element is a
    load failure (spec 3.1.2.4, 7.4.1), except a unit class named only to add units. An element
    that its own library declares twice is a single-file compliance error: it is inserted through
    the section so that it is recorded in ``duplicate_names`` and reported by schema compliance.

    Parameters:
        result (HedSchema): The schema being built (a private object, already finalized once).
        library (HedSchema): The library to insert, full or library-only form.

    Returns:
        list[dict]: One issue dict per incompatible element; empty if the library merged cleanly.
    """
    issues = []
    for key in _SIMPLE_SECTIONS:
        for entry in library[key].all_entries:
            if HedKey.InLibrary in entry.attributes:
                issues += _merge_named_entry(result, library, entry, key, entry.name)
    issues += _merge_unit_classes(result, library)
    for entry in library.value_classes.all_entries:
        if HedKey.InLibrary in entry.attributes:
            issues += _merge_named_entry(result, library, entry, HedSectionKey.ValueClasses, entry.name)
    issues += _merge_tags(result, library)
    return issues


def element_differences(existing: HedSchemaEntry, entry: HedSchemaEntry) -> list[str]:
    """Describe how two declarations of the same-named element differ, ignoring ``inLibrary`` and ``hedId``.

    A shared element always has a different ``inLibrary`` and ``hedId`` value in each library
    (spec 3.1.2.4 element compatibility), so neither is compared.

    Parameters:
        existing (HedSchemaEntry): The entry already in the merged result.
        entry (HedSchemaEntry): The library's declaration.

    Returns:
        list[str]: Human-readable differences; empty when the declarations are compatible.
    """
    differences = []
    if (existing.description or "") != (entry.description or ""):
        differences.append("description differs")
    left = _compared_attributes(existing)
    right = _compared_attributes(entry)
    if not HedSchemaEntry._compare_attributes_no_order(left, right):
        differences.append(f"attributes differ ({left} vs {right})")
    return differences


def _compared_attributes(entry: HedSchemaEntry) -> dict:
    """Return the attributes of an entry as compared between two declarations, with casefolded names.

    Schema attribute names are case-insensitive, and so are the unit class and value class names that are the
    values of ``unitClass`` and ``valueClass`` (spec 3.1.5); ``inLibrary`` and ``hedId`` are left out.

    Parameters:
        entry (HedSchemaEntry): One declaration.

    Returns:
        dict: Casefolded attribute name -> value.
    """
    compared = {}
    for name, value in entry.attributes.items():
        key = name.casefold()
        if key in _NOT_COMPARED:
            continue
        if key in _CASE_INSENSITIVE_VALUES and isinstance(value, str):
            value = value.casefold()
        compared[key] = value
    return compared


# ---------------------------------------------------------------------------
# Prepass helpers
# ---------------------------------------------------------------------------


def _check_one_version_per_schema(members):
    """Report every schema name that is listed more than once in the group (spec 3.1.2.4).

    The name is the header's ``library`` attribute ("" for the standard schema), so a file listed
    twice, two versions of one library, and a copy of a library under another file name all fail.
    """
    by_library = {}
    for loader in members:
        by_library.setdefault(loader.schema.library, []).append(loader.schema.version_number)
    issues = []
    for library, versions in by_library.items():
        if len(versions) > 1:
            what = f"library '{library}'" if library else "the standard schema"
            if len(set(versions)) == 1:
                issues.append(_rule_issue(f"{what[0].upper()}{what[1:]} is listed more than once in one merge group"))
            else:
                issues.append(_rule_issue(f"Different versions of {what} in one merge group: {versions}"))
    return issues


def _rule_issue(message):
    return {"code": HedExceptions.SCHEMA_LOAD_FAILED, "message": message}


# ---------------------------------------------------------------------------
# Section-specific merging
# ---------------------------------------------------------------------------


def _merge_named_entry(result, library, entry, key, target_name, unit_class=None):
    """Merge one non-tag entry looked up by name; returns issues."""
    existing = result[key].get(target_name)
    if existing is not None and _is_standard_element(existing):
        if key != HedSectionKey.Properties:
            return [_partner_name_issue(library, entry, key)]
        # A property is not a schema element or schema attribute: a library that declares one is a compliance
        # error (spec Appendix B SCHEMA_LIBRARY_INVALID j and k), recorded as a duplicate as before.
    if existing is None or _is_standard_element(existing) or _is_own_duplicate(existing, library):
        # New element, or its own library declares it twice (recorded in duplicate_names by the section).
        new_entry = _insert_entry(result, entry, key, target_name)
        if unit_class is not None:
            unit_class.add_unit(new_entry)
        return []
    differences = element_differences(existing, entry)
    if unit_class is not None:
        # A unit's parent is its unit class: a shared unit must be under the same class in each library.
        existing_class = _unit_class_of(result, existing)
        if existing_class is not None and existing_class.name != unit_class.name:
            differences.append(f"unit class differs ('{existing_class.name}' vs '{unit_class.name}')")
    if differences:
        return [_conflict_issue(library, existing, entry, key, differences)]
    _accumulate_in_library(existing, library.library)
    return []


def _merge_unit_classes(result, library):
    issues = []
    for unit_class in library.unit_classes.all_entries:
        target_class = result.unit_classes.get(unit_class.name)
        if HedKey.InLibrary in unit_class.attributes and (
            target_class is None or not _is_unit_class_placeholder(unit_class)
        ):
            # A new class, or a redeclaration of an existing one; a bare redeclaration of an existing
            # class is the placeholder that only adds units (HedSchemaUnitClassSection._check_if_duplicate).
            issues += _merge_named_entry(result, library, unit_class, HedSectionKey.UnitClasses, unit_class.name)
            target_class = result.unit_classes.get(unit_class.name)
        if target_class is None:
            continue
        for unit in unit_class._units:
            if HedKey.InLibrary in unit.attributes:
                issues += _merge_named_entry(result, library, unit, HedSectionKey.Units, unit.name, target_class)
    return issues


def _is_standard_element(existing):
    """True if ``existing`` is an element of the standard schema partner (it has no ``inLibrary``).

    A partnered library schema MUST NOT have an element with the name of one of its standard schema
    partner (spec 7.4.1); such a schema cannot be loaded (spec 3.1.2.4, Standard partner).
    """
    return not existing.attributes.get(HedKey.InLibrary)


def _is_own_duplicate(existing, library):
    """True if ``library`` itself already declared ``existing``: a duplicate within one schema.

    Sharing (spec 3.1.2.4 element compatibility) is between DIFFERENT libraries. An element declared
    twice by the same library is a single-file error, recorded in ``duplicate_names`` and reported by
    schema compliance, exactly as single-file loading records it; it does not stop the load.
    """
    return library.library in existing.attributes[HedKey.InLibrary].split(",")


def _unit_class_of(result, unit):
    """Return the unit class of ``result`` that holds ``unit``, or None."""
    for unit_class in result.unit_classes.all_entries:
        if any(member is unit for member in unit_class._units):
            return unit_class
    return None


def _is_unit_class_placeholder(unit_class):
    """A unit class declared only to add units to an existing class (see HedSchemaUnitClassSection)."""
    return len(unit_class.attributes) == 1 and HedKey.InLibrary in unit_class.attributes and not unit_class.description


def _merge_tags(result, library):
    issues = []
    # all_entries is in parse (depth-first, parents-first) order in both library forms; keep it so the
    # merged result orders siblings exactly as a merged file would.
    entries = [entry for entry in library.tags.all_entries if HedKey.InLibrary in entry.attributes]
    rooted_paths = {}
    for entry in entries:
        target_name = _target_tag_name(result, library, entry, rooted_paths)
        is_placeholder = target_name.endswith("/#")
        existing = result.tags.get(target_name) if is_placeholder else result.tags.get(entry.short_tag_name)
        if existing is not None and _is_standard_element(existing):
            issues.append(_partner_name_issue(library, entry, HedSectionKey.Tags))
            continue
        if existing is None or _is_own_duplicate(existing, library):
            # New element, or its own library declares it twice (recorded in duplicate_names by the section).
            _insert_entry(result, entry, HedSectionKey.Tags, target_name)
            continue
        differences = element_differences(existing, entry)
        target_long = target_name[:-2] if is_placeholder else target_name
        if existing.long_tag_name.casefold() != target_long.casefold():
            differences.append(f"ancestor path differs ('{existing.long_tag_name}' vs '{target_long}')")
        elif not is_placeholder:
            has_placeholder_here = result.tags.get(existing.long_tag_name + "/#") is not None
            has_placeholder_there = library.tags.get(entry.name + "/#") is not None
            if has_placeholder_here != has_placeholder_there:
                differences.append("'#' child present in only one declaration")
        if differences:
            issues.append(_conflict_issue(library, existing, entry, HedSectionKey.Tags, differences))
            continue
        _accumulate_in_library(existing, library.library)
    return issues


def _target_tag_name(result, library, entry, rooted_paths):
    """Return the long name the entry gets in the merged result.

    Merged-form libraries already carry full paths. Library-only schemas keep rooted tags at the
    root, so a root tag with ``rooted=X`` is placed under the standard tag ``X`` and its
    descendants follow - the placement the loaders perform when the partner is present.
    """
    if library.merged:
        return entry.name
    first, separator, rest = entry.name.partition("/")
    if not separator:
        anchor_name = entry.attributes.get(HedKey.Rooted)
        if not anchor_name:
            return entry.name
        anchor = result.tags.get(anchor_name)
        if anchor is None or HedKey.InLibrary in anchor.attributes:
            message = f"Rooted tag '{entry.short_tag_name}' not found in paired standard schema"
            raise HedFileError(
                HedExceptions.SCHEMA_LIBRARY_INVALID,
                message,
                library.name,
                issues=[{"code": HedExceptions.SCHEMA_LIBRARY_INVALID, "message": message, "filename": library.name}],
            )
        rooted_paths[first] = anchor.long_tag_name + "/" + first
        return rooted_paths[first]
    if first in rooted_paths:
        return rooted_paths[first] + "/" + rest
    return entry.name


# ---------------------------------------------------------------------------
# Entry construction and bookkeeping
# ---------------------------------------------------------------------------


def _insert_entry(result, entry, key, target_name):
    """Create a fresh entry in ``result``'s section from ``entry``'s declaration and add it."""
    new_entry = result._create_tag_entry(target_name, key)
    # Update in place: a new HedTagEntry aliases inherited_attributes to this dict until finalize,
    # and the tag section sorts on inLibrary through that alias before finalizing entries.
    new_entry.attributes.update(entry.attributes)
    new_entry.description = entry.description
    if entry._unknown_attributes:
        new_entry._unknown_attributes = dict(entry._unknown_attributes)
    result._add_tag_to_dict(target_name, new_entry, key)
    return new_entry


def _accumulate_in_library(existing, library_name):
    libraries = existing.attributes[HedKey.InLibrary].split(",")
    if library_name not in libraries:
        existing.attributes[HedKey.InLibrary] = ",".join(libraries + [library_name])
        inherited = getattr(existing, "inherited_attributes", None)
        if inherited is not None and inherited is not existing.attributes:
            inherited[HedKey.InLibrary] = existing.attributes[HedKey.InLibrary]


def _conflict_issue(library, existing, entry, key, differences):
    return {
        "code": HedExceptions.SCHEMA_LOAD_FAILED,
        "message": (
            f"Element '{entry.name}' in section '{key.value}' declared by "
            f"'{existing.attributes[HedKey.InLibrary]}' and '{library.library}' is incompatible: "
            + "; ".join(differences)
        ),
        "filename": library.name,
    }


def _partner_name_issue(library, entry, key):
    return {
        "code": HedExceptions.SCHEMA_LOAD_FAILED,
        "message": (
            f"Element '{entry.name}' in section '{key.value}' of library '{library.library}' has the name of an "
            f"element of its standard schema partner"
        ),
        "filename": library.name,
    }


def _merged_header(spec, loaded):
    header = dict(loaded[0].header_attributes)
    # An unrecognized attribute of any member is kept, so check_compliance reports it as SCHEMA_HEADER_INVALID
    # (specification 3.1.4.1, issue #1510); the first member's value wins when two members have one.
    for schema in loaded[1:]:
        for name, value in schema.header_attributes.items():
            if name not in valid_header_attributes:
                header.setdefault(name, value)
    header.pop(UNMERGED_ATTRIBUTE, None)
    header[VERSION_ATTRIBUTE] = ",".join(schema.version_number for schema in loaded)
    header[LIBRARY_ATTRIBUTE] = ",".join(schema.library for schema in loaded)
    if spec.partner:
        header[WITH_STANDARD_ATTRIBUTE] = spec.partner
    return header
