"""Summarize the contents of columnar files."""

import json

import pandas as pd

from hed.errors.exceptions import HedFileError
from hed.tools.analysis import annotation_util
from hed.tools.util import data_util


class TabularSummary:
    """Summarize the contents of columnar files."""

    def __init__(self, value_cols=None, skip_cols=None, name="", categorical_limit=None):
        """Constructor for a BIDS tabular file summary.

        Parameters:
            value_cols (list, None):  List of columns to be treated as value columns.
            skip_cols (list, None):   List of columns to be skipped.
            name (str):               Name associated with the dictionary.
            categorical_limit (int, None):  Maximum number of unique values to store for a categorical column.

        """

        self.name = name
        self.categorical_info = {}
        self.value_info = {}
        self.categorical_counts = {}
        self.overflow_columns = set()
        self.categorical_limit = categorical_limit
        if value_cols and skip_cols and set(value_cols).intersection(skip_cols):
            raise HedFileError(
                "ValueSkipOverlap",
                f"Value columns {str(value_cols)} and skip columns {str(skip_cols)} cannot overlap",
                "",
            )
        if value_cols:
            for value in value_cols:
                self.value_info[value] = [0, 0]
        if skip_cols:
            self.skip_cols = list(dict.fromkeys(skip_cols))
        else:
            self.skip_cols = []
        self.total_files = 0
        self.total_events = 0
        self.files = {}

    def __str__(self):
        """Return a str version of this summary."""
        indent = "   "
        summary_list = [f"Summary for column dictionary {self.name}:"]
        if self.overflow_columns:
            sorted_overflow = sorted(self.overflow_columns)
            summary_list.append(f"{indent}Overflow columns ({len(sorted_overflow)}): {', '.join(sorted_overflow)}")
        sorted_keys = sorted(self.categorical_info.keys())
        summary_list.append(f"{indent}Categorical columns ({len(sorted_keys)}):")
        for key in sorted_keys:
            value_dict = self.categorical_info[key]
            sorted_v_keys = sorted(value_dict)
            counts = self.categorical_counts.get(key, [0, 0])
            summary_list.append(
                f"{indent * 2}{key} ({len(sorted_v_keys)} distinct values, {counts[0]} total values in {counts[1]} files):"
            )
            for v_key in sorted_v_keys:
                summary_list.append(f"{indent * 3}{v_key}: {value_dict[v_key]}")

        sorted_cols = sorted(map(str, list(self.value_info)))
        summary_list.append(f"{indent}Value columns ({len(sorted_cols)}):")
        for key in sorted_cols:
            summary_list.append(f"{indent * 2}{key}: {self.value_info[key]}")
        return "\n".join(summary_list)

    def extract_sidecar_template(self) -> dict:
        """Extract a BIDS sidecar-compatible dictionary.

        Returns:
            dict: A sidecar template that can be converted to JSON.

        """
        side_dict = {}
        for column_name, columns in self.categorical_info.items():
            column_values = list(columns.keys())
            column_values.sort()
            side_dict[column_name] = annotation_util.generate_sidecar_entry(column_name, column_values)

        for column_name in self.value_info.keys():
            side_dict[column_name] = annotation_util.generate_sidecar_entry(column_name, [])
        return side_dict

    def get_summary(self, as_json=False) -> dict | str:
        """Return the summary in dictionary format.

        Parameters:
            as_json (bool): If False, return as a Python dictionary, otherwise convert to a JSON dictionary.

        Returns:
            Union[dict, str]: A dictionary containing the summary information or a JSON string if as_json is True.
        """
        sorted_keys = sorted(self.categorical_info.keys())
        categorical_cols = {}
        for key in sorted_keys:
            cat_dict = self.categorical_info[key]
            sorted_v_keys = sorted(cat_dict)
            val_dict = {}
            for v_key in sorted_v_keys:
                val_dict[v_key] = cat_dict[v_key]
            categorical_cols[key] = val_dict
        sorted_cols = sorted(map(str, list(self.value_info)))
        value_cols = {}
        for key in sorted_cols:
            value_cols[key] = self.value_info[key]
        summary = {
            "Name": self.name,
            "Total events": self.total_events,
            "Total files": self.total_files,
            "Overflow columns": sorted(self.overflow_columns),
            "Categorical columns": categorical_cols,
            "Categorical counts": self.categorical_counts,
            "Value columns": value_cols,
            "Skip columns": self.skip_cols,
            "Files": self.files,
            "Categorical limit": str(self.categorical_limit),
        }
        if as_json:
            return json.dumps(summary, indent=4)
        else:
            return summary

    def get_number_unique(self, column_names=None) -> dict:
        """Return the number of unique values in columns.

        Parameters:
            column_names (list, None):   A list of column names to analyze or all columns if None.

        Returns:
            dict: Column names are the keys and the number of unique values in the column are the values.

        """
        if not column_names:
            column_names = list(self.categorical_info.keys())
        counts = {}
        for column_name in column_names:
            if column_name not in self.categorical_info:
                counts[column_name] = "n/a"
            else:
                counts[column_name] = len(self.categorical_info[column_name].keys())
        return counts

    def update(self, data, name=None):
        """Update the counts based on data (DataFrame, filename, or list of filenames).

        Parameters:
            data (DataFrame, str, or list):    DataFrame containing data to update.
            name (str): Name of the summary.

        """

        if isinstance(data, list):
            for filename in data:
                self._update_dataframe(filename, filename)
        elif isinstance(data, str):
            self._update_dataframe(data, data)
        else:
            self._update_dataframe(data, name)

    def update_summary(self, tab_sum):
        """Add TabularSummary values to this object.

        Parameters:
            tab_sum (TabularSummary):   A TabularSummary to be combined.

        Notes:
            - The value_cols and skip_cols are updated as long as they are not contradictory.
            - A new skip column cannot be used.

        """
        self.total_files = self.total_files + tab_sum.total_files
        self.total_events = self.total_events + tab_sum.total_events
        for file, _key in tab_sum.files.items():
            self.files[file] = ""
        self.overflow_columns.update(tab_sum.overflow_columns)
        self._update_dict_skip(tab_sum)
        self._update_dict_value(tab_sum)
        self._update_dict_categorical(tab_sum)

    def _update_categorical(self, tab_name, values, cat_counts):
        """Update the categorical information for this summary.

        Parameters:
            tab_name (str): Name of a key indicating a categorical column.
            values (dict): A dictionary whose keys are unique categorical values.
            cat_counts (list): A list with two elements: total count of values and number of entries.

        """
        if tab_name not in self.categorical_info:
            self.categorical_info[tab_name] = {}
        if tab_name not in self.categorical_counts:
            self.categorical_counts[tab_name] = [cat_counts[0], cat_counts[1]]
        else:
            self.categorical_counts[tab_name][0] += cat_counts[0]
            self.categorical_counts[tab_name][1] += cat_counts[1]
        total_values = self.categorical_info[tab_name]
        for name, value in values.items():
            # If value already exists, always update its count
            if name in total_values:
                value_list = total_values[name]
                if not isinstance(value, list):
                    value = [value, 1]
                total_values[name] = [value_list[0] + value[0], value_list[1] + value[1]]
            # Only add new values if we haven't reached the limit
            elif self.categorical_limit is None or len(total_values) < self.categorical_limit:
                if not isinstance(value, list):
                    value = [value, 1]
                total_values[name] = [value[0], value[1]]
            else:
                # Mark this column as having overflowed
                self.overflow_columns.add(tab_name)

    def _update_dataframe(self, data, name):
        """Update the information based on columnar data.

        Parameters:
            data (DataFrame, str):  Columnar data (either DataFrame or filename) whose columns are to be summarized.
            name (str): Name of the file corresponding to data.

        """
        if isinstance(data, str):
            # Read as text, as TabularInput does, so n/a and values such as 1 are counted as written.
            df = pd.read_csv(data, sep="\t", dtype=str, keep_default_na=False)
        else:
            df = data_util.get_new_dataframe(data)
        if name:
            self.files[name] = ""
        self.total_files = self.total_files + 1
        self.total_events = self.total_events + len(df.index)
        for col_name, col_values in df.items():
            # Always skip HED columns
            if col_name in ["HED", "HED_assembled"]:
                continue
            if self.skip_cols and col_name in self.skip_cols:
                continue
            if col_name in self.value_info.keys():
                self.value_info[col_name][0] = self.value_info[col_name][0] + len(col_values)
                self.value_info[col_name][1] = self.value_info[col_name][1] + 1
            else:
                # _update_categorical accumulates, so pass only this dataframe's counts.
                col_values = col_values.astype(str)
                values = col_values.value_counts(ascending=True)
                self._update_categorical(col_name, values, [len(col_values), 1])

    def _update_dict_categorical(self, col_dict):
        """Update this summary with the categorical information in the dictionary from another summary.

        Parameters:
            col_dict (TabularSummary):  Summary information from another tabular summary.

        """
        new_cat_cols = col_dict.categorical_info.keys()
        if not new_cat_cols:
            return
        val_cols = self.value_info.keys()
        for col in new_cat_cols:
            if col in val_cols:
                raise HedFileError(
                    "CatColShouldBeValueCol", f"Categorical column [{str(col)}] is already a value column", ""
                )
            elif col in self.skip_cols:
                continue
            else:
                self._update_categorical(
                    col, col_dict.categorical_info[col], col_dict.categorical_counts.get(col, [0, 0])
                )

    def _update_dict_skip(self, col_dict):
        """Update this summary with the skip column information from another summary.

        Parameters:
            col_dict (TabularSummary):  Summary information from another tabular summary.

        """

        if not col_dict.skip_cols:
            return
        cat_cols = self.categorical_info.keys()
        val_cols = self.value_info.keys()
        for col in col_dict.skip_cols:
            if col in cat_cols or col in val_cols:
                raise HedFileError(
                    "SkipColInvalid", f"Skip column [{str(col)}] is already a categorical or value column", ""
                )
            elif col not in self.skip_cols:
                self.skip_cols.append(col)

    def _update_dict_value(self, col_dict):
        """Update this summary with the value column information from another summary.

        Parameters:
             col_dict (TabularSummary):  Summary information from another tabular summary.

        """
        new_value_cols = col_dict.value_info.keys()
        if not new_value_cols:
            return
        cat_cols = self.categorical_info.keys()
        val_cols = self.value_info.keys()
        for col in new_value_cols:
            if col in cat_cols:
                raise HedFileError("ValueColIsCatCol", f"Value column [{str(col)}] is already a categorical column", "")
            elif col in self.skip_cols:
                continue
            elif col not in val_cols:
                self.value_info[col] = col_dict.value_info[col]
            else:
                self.value_info[col] = [
                    self.value_info[col][0] + col_dict.value_info[col][0],
                    self.value_info[col][1] + col_dict.value_info[col][1],
                ]

    @staticmethod
    def extract_summary(summary_info) -> "TabularSummary":
        """Create a TabularSummary object from a serialized summary.

        Parameters:
            summary_info (dict or str):  A JSON string or a dictionary containing contents of a TabularSummary.

        Returns:
            TabularSummary:  contains the information in summary_info as a TabularSummary object.
        """

        if isinstance(summary_info, str):
            summary_info = json.loads(summary_info)
        new_tab = TabularSummary(
            value_cols=summary_info.get("Value columns", {}).keys(),
            skip_cols=summary_info.get("Skip columns", []),
            name=summary_info.get("Name", ""),
            categorical_limit=TabularSummary._read_limit(summary_info.get("Categorical limit", None)),
        )
        new_tab.value_info = summary_info.get("Value columns", {})
        new_tab.total_files = summary_info.get("Total files", 0)
        new_tab.total_events = summary_info.get("Total events", 0)
        new_tab.skip_cols = summary_info.get("Skip columns", [])
        new_tab.categorical_info = summary_info.get("Categorical columns", {})
        new_tab.categorical_counts = summary_info.get("Categorical counts", {})
        new_tab.files = summary_info.get("Files", {})
        return new_tab

    @staticmethod
    def _read_limit(limit):
        """Return a categorical limit read from a summary: an int or None.

        Parameters:
            limit (int, str, or None): The stored limit; summaries hold it as text ("None" or digits).

        Returns:
            Union[int, None]: The limit.
        """
        if limit is None or limit == "None":
            return None
        return int(limit)

    @staticmethod
    def get_columns_info(dataframe, skip_cols=None) -> dict[str, dict]:
        """Extract unique value counts for columns.

        Parameters:
            dataframe (DataFrame): The DataFrame to be analyzed.
            skip_cols (list): List of names of columns to be skipped in the extraction.

        Returns:
            dict[str, dict]: A dictionary with keys that are column names (strings) and values that
                           are dictionaries of unique value counts.

        """
        col_info = {}

        for col_name, col_values in dataframe.items():
            if skip_cols and col_name in skip_cols:
                continue
            col_info[col_name] = col_values.value_counts(ascending=True).to_dict()
        return col_info

    @staticmethod
    def make_combined_dicts(file_dictionary, skip_cols=None) -> tuple["TabularSummary", dict[str, "TabularSummary"]]:
        """Return combined and individual summaries.

        Parameters:
            file_dictionary (FileDictionary or dict): File name keys and full paths.
            skip_cols (list): Name of the column.

        Returns:
            tuple[TabularSummary, dict[str, TabularSummary]]:
            - A combined summary of all files in the dictionary.
            - A dictionary where keys are file names and values are individual TabularSummary objects.

        """

        summary_all = TabularSummary(skip_cols=skip_cols)
        summary_dict = {}
        files = file_dictionary.file_dict if hasattr(file_dictionary, "file_dict") else file_dictionary
        for key, file_path in files.items():
            orig_dict = TabularSummary(skip_cols=skip_cols)
            orig_dict.update(file_path)
            summary_dict[key] = orig_dict
            summary_all.update_summary(orig_dict)
        return summary_all, summary_dict
