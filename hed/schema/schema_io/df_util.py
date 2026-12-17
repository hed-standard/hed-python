"""Utilities for loading, merging, and normalizing HED schema DataFrames."""

import csv
import os

import pandas as pd

from hed.errors import HedExceptions, HedFileError
from hed.schema.hed_cache import get_library_data
from hed.schema.hed_schema_constants import HedKey
from hed.schema.schema_io import df_constants as constants
from hed.schema.schema_io.text_util import _parse_header_attributes_line, parse_attribute_string

UNKNOWN_LIBRARY_VALUE = 0


def merge_dataframes(df1, df2, key):
    """Create a new dataframe where df2 is merged into df1 and duplicates are eliminated.

    Parameters:
        df1(df.DataFrame): dataframe to use as destination merge.
        df2(df.DataFrame): dataframe to use as a merge element.
        key(str): name of the column that is treated as the key when dataframes are merged

    Returns:
        df.DataFrame: The merged dataframe.

    """
    if df2 is None or df2.empty:
        return df1

    # Handle in_library column mismatch (one has it, the other doesn't)
    # This can happen when merging extras from different schema formats
    df1_cols = set(df1.columns)
    df2_cols = set(df2.columns)

    if df1_cols != df2_cols:
        in_lib = constants.in_library
        # If only difference is in_library column, add it to the one missing it
        if in_lib in df1_cols and in_lib not in df2_cols and df1_cols - {in_lib} == df2_cols:
            df2 = df2.copy()
            df2[in_lib] = None
        elif in_lib in df2_cols and in_lib not in df1_cols and df2_cols - {in_lib} == df1_cols:
            df1 = df1.copy()
            df1[in_lib] = None
        elif df1_cols != df2_cols:
            # Still different columns after handling in_library - this is an error
            raise HedFileError(
                HedExceptions.BAD_COLUMN_NAMES,
                f"Both dataframes corresponding to {key} to be merged must have the same columns. "
                f"df1 columns: {list(df1.columns)} df2 columns: {list(df2.columns)}",
                "",
            )

    combined = pd.concat([df1, df2], ignore_index=True)
    combined = combined.sort_values(by=list(combined.columns))
    combined = combined.drop_duplicates()
    return combined


def merge_extras_dataframes(library_df, standard_df):
    """Merge library and standard extras DataFrames by combining and deduplicating.

    When the same entry appears in both library and standard schemas, the library version
    (with in_library attribute) is retained. This ensures we can track which library
    specific entries came from.

    Parameters:
        library_df (pd.DataFrame): DataFrame from library schema extras section
        standard_df (pd.DataFrame): DataFrame from standard schema extras section

    Returns:
        pd.DataFrame: Combined DataFrame with duplicates removed and sorted, with in_library
                      preserved for duplicate entries
    """
    if standard_df is None or standard_df.empty:
        if library_df is None or library_df.empty:
            return pd.DataFrame()
        return library_df.drop_duplicates().sort_values(by=list(library_df.columns)).reset_index(drop=True)
    if library_df is None or library_df.empty:
        return standard_df.drop_duplicates().sort_values(by=list(standard_df.columns)).reset_index(drop=True)

    # Columns to compare for deduplication (exclude in_library)
    compare_cols = [col for col in library_df.columns if col != constants.in_library]
    if not compare_cols:
        # If only in_library column, just return library_df
        return library_df.drop_duplicates().sort_values(by=list(library_df.columns)).reset_index(drop=True)

    # For each row in standard_df, check if it appears in library_df (by content, not by in_library)
    # If it does, use the library version (which has in_library). If not, keep the standard version.
    # Start with library_df
    merged = library_df.copy()

    # Deduplicate on compare_cols to avoid many-to-many join issues.
    # When there are duplicate keys, merge() can produce more rows than either input,
    # causing row indices to misalign. By deduplicating first on the key columns,
    # we get unique combinations, find which are only in standard_df, then join back
    # to standard_df to get the full rows.
    standard_dedup = standard_df[compare_cols].drop_duplicates().reset_index(drop=True)
    library_dedup = library_df[compare_cols].drop_duplicates().reset_index(drop=True)

    # Use merge with indicator to find unique combinations only in standard_df
    merge_result = standard_dedup.merge(library_dedup, on=compare_cols, how="left", indicator=True)
    non_matching_dedup = merge_result[merge_result["_merge"] == "left_only"][compare_cols]

    if len(non_matching_dedup) > 0:
        # Join back to standard_df to get the full rows matching those unique combinations
        to_add = standard_df.merge(non_matching_dedup, on=compare_cols, how="inner")
        merged = pd.concat([merged, to_add], ignore_index=True)

    merged = merged.drop_duplicates().sort_values(by=compare_cols).reset_index(drop=True)
    return merged


def extras_key(values) -> tuple:
    """Return the comparison key of a Sources, Prefixes or External annotations row from its key values.

    Keys are case-insensitive, both in the rows themselves and in references to them elsewhere in a schema, so
    two keys that differ only in case are the same key. Every comparison of keys goes through this function;
    the written spelling is kept for messages and for the rows that are kept.

    Parameters:
        values (Iterable): The values of the key columns of one row (``source``; ``prefix``; ``prefix`` and
            ``id``), or the parts of a reference to such a key.

    Returns:
        tuple: The values as text, casefolded; a missing value is the empty string.
    """
    return tuple(
        "" if value is None or (not isinstance(value, str) and pd.isna(value)) else str(value).casefold()
        for value in values
    )


def extras_row_keys(extras):
    """Return the key of every Sources, Prefixes and External annotations row as written, in row order.

    A row is identified by its key: ``source`` in Sources, ``prefix`` in Prefixes, and ``prefix`` with ``id``
    in External annotations. Compare keys with :func:`extras_key`, never as written.

    Parameters:
        extras (dict): Section key -> DataFrame, as ``HedSchema.extras`` holds them.

    Returns:
        dict: Section key -> list of key tuples, for each of the three sections that has rows.
    """
    keys = {}
    for section_key, key_columns in constants.UNIQUE_EXTRAS_KEYS.items():
        df = extras.get(section_key)
        if df is None or df.empty or not set(key_columns) <= set(df.columns):
            continue
        keys[section_key] = [
            tuple("" if pd.isna(value) else str(value) for value in row)
            for row in df[key_columns].itertuples(index=False)
        ]
    return keys


def extras_key_sets(extras):
    """Return the comparison keys (:func:`extras_key`) of the Sources, Prefixes and External annotations rows.

    Parameters:
        extras (dict): Section key -> DataFrame, as ``HedSchema.extras`` holds them.

    Returns:
        dict: Section key -> frozenset of comparison keys, for each of the three sections that has rows.
    """
    return {key: frozenset(extras_key(row) for row in rows) for key, rows in extras_row_keys(extras).items()}


def merge_dataframe_dicts(df_dict1, df_dict2, key_column=constants.KEY_COLUMN_NAME):
    """Create a new dictionary of DataFrames where dict2 is merged into dict1.

    Does not validate contents or suffixes.

    Parameters:
        df_dict1(dict of str: df.DataFrame): dataframes to use as destination merge.
        df_dict2(dict of str: df.DataFrame): dataframes to use as a merge element.
        key_column(str): name of the column that is treated as the key when dataframes are merged
    """

    result_dict = {}
    all_keys = set(df_dict1.keys()).union(set(df_dict2.keys()))

    for key in all_keys:
        if key in df_dict1 and key in df_dict2:
            result_dict[key] = _merge_dataframes(df_dict1[key], df_dict2[key], key_column)
        elif key in df_dict1:
            result_dict[key] = df_dict1[key]
        else:
            result_dict[key] = df_dict2[key]

    return result_dict


def _merge_dataframes(df1, df2, key_column):
    """Merge two DataFrames by adding columns from df2 to df1 based on key column matching.

    Keeps all rows from df1 and adds columns from df2 where keys match.
    This is used for enriching schema attribute DataFrames with additional column data.
    """
    if df1.empty or df2.empty or key_column not in df1.columns or key_column not in df2.columns:
        raise HedFileError(
            HedExceptions.BAD_COLUMN_NAMES,
            f"Both dataframes to be merged must be non-empty and have a '{key_column}' column",
            "",
        )

    df1 = df1.copy()

    # Add columns from df2 that are not in df1
    for col in df2.columns:
        if col not in df1.columns and col != key_column:
            df1 = df1.merge(df2[[key_column, col]], on=key_column, how="left")

    # Fill missing values with '' for non-numeric columns, 0 for numeric columns
    for col in df1.columns:
        if pd.api.types.is_numeric_dtype(df1[col]):
            df1[col] = df1[col].fillna(0)
        else:
            df1[col] = df1[col].fillna("")

    return df1


def save_dataframes(base_filename, dataframe_dict):
    """Writes out the dataframes using the provided suffixes.

    Does not validate contents or suffixes.

    If base_filename has a .tsv suffix, save directly to the indicated location.
    If base_filename is a directory(does NOT have a .tsv suffix), save the contents into a directory named that.
    The subfiles are named the same: e.g. HED8.3.0/HED8.3.0_Tag.tsv

    Parameters:
        base_filename(str): The base filename to use. Output is {base_filename}_{suffix}.tsv
                            See DF_SUFFIXES for all expected names.
        dataframe_dict(dict of str: df.DataFrame): The list of files to save out. No validation is done.
    """
    if base_filename.lower().endswith(".tsv"):
        base, base_ext = os.path.splitext(base_filename)
        base_dir, base_name = os.path.split(base)
    else:
        # Assumed as a directory name
        base_dir = base_filename
        base_filename = os.path.split(base_dir)[1]
        base = os.path.join(base_dir, base_filename)
    os.makedirs(base_dir, exist_ok=True)
    for suffix, dataframe in dataframe_dict.items():
        filename = f"{base}_{suffix}.tsv"
        with open(filename, mode="w", encoding="utf-8", newline="") as opened_file:
            dataframe.to_csv(
                opened_file, sep="\t", index=False, header=True, quoting=csv.QUOTE_NONE, lineterminator="\n"
            )


def convert_filenames_to_dict(filenames):
    """Infers filename meaning based on suffix, e.g. _Tag for the tags sheet

    Parameters:
        filenames(str or None or list or dict): The list to convert to a dict
            If a string with a .tsv suffix: Save to that location, adding the suffix to each .tsv file
            If a string with no .tsv suffix: Save to that folder, with the contents being the separate .tsv files.

    Returns:
        dict[str: str]: The required suffix to filename mapping.

    """
    result_filenames = {}
    dataframe_names = constants.DF_SUFFIXES
    if isinstance(filenames, str):
        if filenames.endswith(".tsv"):
            base, base_ext = os.path.splitext(filenames)
        else:
            # Load as foldername/foldername_suffix.tsv
            base_dir = filenames
            base_filename = os.path.split(base_dir)[1]
            base = os.path.join(base_dir, base_filename)
        for suffix in dataframe_names:
            filename = f"{base}_{suffix}.tsv"
            result_filenames[suffix] = filename
        filenames = result_filenames
    elif isinstance(filenames, list):
        for filename in filenames:
            remainder, suffix = filename.replace("_", "-").rsplit("-")
            for needed_suffix in dataframe_names:
                if needed_suffix in suffix:
                    result_filenames[needed_suffix] = filename
        filenames = result_filenames

    return filenames


def create_empty_dataframes():
    """Returns the default empty dataframes"""
    base_dfs = {
        constants.STRUCT_KEY: pd.DataFrame(columns=constants.struct_columns, dtype=str),
        constants.TAG_KEY: pd.DataFrame(columns=constants.tag_columns, dtype=str),
        constants.UNIT_KEY: pd.DataFrame(columns=constants.unit_columns, dtype=str),
        constants.UNIT_CLASS_KEY: pd.DataFrame(columns=constants.other_columns, dtype=str),
        constants.UNIT_MODIFIER_KEY: pd.DataFrame(columns=constants.other_columns, dtype=str),
        constants.VALUE_CLASS_KEY: pd.DataFrame(columns=constants.other_columns, dtype=str),
        constants.ANNOTATION_KEY: pd.DataFrame(columns=constants.attribute_columns, dtype=str),
        constants.DATA_KEY: pd.DataFrame(columns=constants.attribute_columns, dtype=str),
        constants.OBJECT_KEY: pd.DataFrame(columns=constants.attribute_columns, dtype=str),
        constants.ATTRIBUTE_PROPERTY_KEY: pd.DataFrame(columns=constants.property_columns, dtype=str),
        constants.PREFIXES_KEY: pd.DataFrame(columns=constants.prefix_columns, dtype=str),
        constants.SOURCES_KEY: pd.DataFrame(columns=constants.source_columns, dtype=str),
        constants.EXTERNAL_ANNOTATION_KEY: pd.DataFrame(columns=constants.external_annotation_columns, dtype=str),
    }
    return base_dfs


def _check_last_row(filename):
    """Raise SCHEMA_LOAD_FAILED if the last row of a TSV file has fewer columns than its header (issue #1513).

    A file cut short inside a row ends with such a row; a file cut at a row boundary cannot be detected. Only the
    last row is checked: released files have earlier rows with trailing empty columns left off (the HedHeader row of
    HED8.3.0_Structure.tsv).

    Parameters:
        filename (str): The path of the TSV file.

    Raises:
        HedFileError: If the last non-blank row has fewer tab-separated columns than the header row.
    """
    with open(filename, encoding="utf-8") as fp:
        rows = [line.rstrip("\r\n") for line in fp if line.strip()]
    if len(rows) < 2:
        return
    expected, found = rows[0].count("\t") + 1, rows[-1].count("\t") + 1
    if found < expected:
        raise HedFileError(
            HedExceptions.SCHEMA_LOAD_FAILED,
            f"The last row of '{filename}' has {found} of {expected} columns; the file appears to be cut short.",
            filename,
        )


def load_dataframes(filenames):
    """Load the dataframes from the source folder or series of files.

    Parameters:
        filenames(str or None or list or dict): The input filenames
            If a string with a .tsv suffix: Save to that location, adding the suffix to each .tsv file
            If a string with no .tsv suffix: Save to that folder, with the contents being the separate .tsv files.

    Returns:
        dict[str: dataframes]: The suffix:dataframe dict
    """
    dict_filenames = convert_filenames_to_dict(filenames)
    dataframes = create_empty_dataframes()
    for key, filename in dict_filenames.items():
        try:
            if key in dataframes:
                _check_last_row(filename)
                loaded_dataframe = pd.read_csv(filename, sep="\t", dtype=str, na_filter=False)
                loaded_dataframe = loaded_dataframe.rename(columns=constants.EXTRAS_CONVERSIONS)

                # For legacy schema compatibility, add missing required columns with empty values
                # instead of raising an error. Compliance checking will validate new schemas.
                columns_not_in_loaded = dataframes[key].columns[~dataframes[key].columns.isin(loaded_dataframe.columns)]
                if columns_not_in_loaded.any():
                    for col in columns_not_in_loaded:
                        loaded_dataframe[col] = ""
                dataframes[key] = loaded_dataframe
            elif os.path.exists(filename):
                # Handle the extra files if they are present.
                _check_last_row(filename)
                dataframes[key] = pd.read_csv(filename, sep="\t", dtype=str, na_filter=False)
        except FileNotFoundError:
            pass  # The caller gets an empty DataFrame; SchemaLoaderDF raises for a missing file of the layout
        except OSError as e:
            raise HedFileError(
                HedExceptions.INVALID_FILE_FORMAT, f"Could not load schema file '{filename}': {e}", filename
            ) from e
    return dataframes


def get_library_name_and_id(schema):
    """Get the library("Standard" for the standard schema) and first id for a schema range

    Parameters:
        schema(HedSchema): The schema to check

    Returns:
        tuple [str, int]:
        - The capitalized library name.
        - The first id for a given library.
    """

    name = schema.library

    library_data = get_library_data(name)
    starting_id, _ = library_data.get("id_range", (UNKNOWN_LIBRARY_VALUE, UNKNOWN_LIBRARY_VALUE))
    if not name:
        name = "standard"
    return name.capitalize(), starting_id


def calculate_attribute_type(attribute_entry):
    """Returns the type of this attribute(annotation, object, data)

    Returns:
        str: "annotation", "object", or "data".
    """
    attributes = attribute_entry.attributes
    object_ranges = {HedKey.TagRange, HedKey.UnitRange, HedKey.UnitClassRange, HedKey.ValueClassRange}
    if HedKey.AnnotationProperty in attributes:
        return "annotation"
    elif any(attribute in object_ranges for attribute in attributes):
        return "object"
    return "data"


def get_attributes_from_row(row):
    """Get the tag attributes from a line.

    Parameters:
        row (pd.Series): A tag line.

    Returns:
        dict: Dictionary of attributes.
    """
    if constants.properties in row.index:
        attr_string = row[constants.properties]
    elif constants.attributes in row.index:
        attr_string = row[constants.attributes]
    else:
        attr_string = ""

    if not isinstance(attr_string, str):
        attr_string = ""

    if constants.subclass_of in row.index and row[constants.subclass_of] == "HedHeader":
        header_attributes, _ = _parse_header_attributes_line(attr_string)
        return header_attributes
    return parse_attribute_string(attr_string)
