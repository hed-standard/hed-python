"""A group of BIDS files with specified suffix name."""

import csv
import io
import json
import logging
import os
import re

import pandas as pd

from hed.errors.error_reporter import ErrorHandler, check_for_any_errors
from hed.errors.exceptions import HedFileError
from hed.models.model_constants import NAME_WHITESPACE
from hed.models.sidecar import Sidecar
from hed.tools.analysis.tabular_summary import TabularSummary
from hed.tools.bids.bids_sidecar_file import BidsSidecarFile
from hed.tools.bids.bids_tabular_file import BidsTabularFile
from hed.tools.util import io_util
from hed.validator.sidecar_validator import SidecarValidator


class BidsFileGroup:
    """Container for BIDS files with a specified suffix.

    Attributes:
        suffix (str):             The file suffix specifying the class of file represented in this group (e.g., events).
        sidecar_dict (dict):      A dictionary of sidecars associated with this suffix .
        datafile_dict (dict):     A dictionary with values either BidsTabularFile or BidsTimeseriesFile.
        sidecar_dir_dict (dict):  Dictionary whose keys are directory paths and values are list of sidecars in the
            corresponding directory.

    """

    def __init__(self, root_path, file_list, suffix="events"):
        """Constructor for a BidsFileGroup.

        Parameters:
            file_list (list):  List of paths to the relevant tsv and json files.
            suffix (str):     Suffix indicating the type this group represents (e.g. events, or channels, etc.).
        """
        logger = logging.getLogger("hed.bids_file_group")
        logger.debug(f"Creating BidsFileGroup for suffix '{suffix}' with {len(file_list)} files")

        self.suffix = suffix
        ext_dict = io_util.separate_by_ext(file_list)
        logger.debug(
            f"Files by extension: .json={len(ext_dict.get('.json', []))}, .tsv={len(ext_dict.get('.tsv', []))}"
        )

        self.bad_files = {}
        self.sidecar_dict = {}
        self.sidecar_dir_dict = {}
        self.datafile_dict = {}
        self.has_hed = False

        logger.debug(f"Processing {len(ext_dict.get('.json', []))} JSON sidecar files...")
        self._make_sidecar_dict(ext_dict.get(".json", []))

        logger.debug("Creating directory mapping...")
        self._make_dir_dict(root_path)

        logger.debug(f"Processing {len(ext_dict.get('.tsv', []))} TSV data files...")
        self._make_datafile_dict(root_path, ext_dict.get(".tsv", []))

        logger.info(
            f"BidsFileGroup '{suffix}' created: {len(self.sidecar_dict)} sidecars, {len(self.datafile_dict)} data files, has_hed={self.has_hed}"
        )
        if self.bad_files:
            logger.warning(f"Found {len(self.bad_files)} bad files in group '{suffix}'")

    def summarize(self, value_cols=None, skip_cols=None):
        """Return a BidsTabularSummary of group files.

        Parameters:
            value_cols (list):  Column names designated as value columns.
            skip_cols (list):   Column names designated as columns to skip.

        Returns:
            Union[TabularSummary, None]:  A summary of the number of values in different columns if tabular group.

        Notes:
            - The columns that are not value_cols or skip_col are summarized by counting
        the number of times each unique value appears in that column.

        """
        info = TabularSummary(value_cols=value_cols, skip_cols=skip_cols)
        info.update(list(self.datafile_dict.keys()))
        return info

    def get_task_names(self):
        """Return a sorted list of unique task names found in the file group's TSV and JSON filenames.

        Returns:
            list:  Sorted list of unique task name strings (the ``xxxx`` portion of ``task-xxxx`` entities).

        Notes:
            - Parses both ``sidecar_dict`` and ``datafile_dict`` file paths.
            - The BIDS ``task-`` entity is matched case-insensitively.

        """
        task_pattern = re.compile(r"(?:^|_)task-([^_.-]+)", re.IGNORECASE)
        task_names = set()
        for file_path in list(self.sidecar_dict) + list(self.datafile_dict):
            basename = os.path.basename(file_path)
            match = task_pattern.search(basename)
            if match:
                task_names.add(match.group(1))
        return sorted(task_names)

    def validate(self, hed_schema, extra_def_dicts=None, check_for_warnings=False):
        """Validate the sidecars and datafiles and return a list of issues.

        Parameters:
            hed_schema (HedSchema):  Schema to apply to the validation.
            extra_def_dicts (DefinitionDict):  Extra definitions that come from outside.
            check_for_warnings (bool):  If True, include warnings in the check.

        Returns:
            list:  A list of validation issues found. Each issue is a dictionary.
        """
        logger = logging.getLogger("hed.bids_file_group")
        logger.info(
            f"Starting validation of file group '{self.suffix}' (sidecars: {len(self.sidecar_dict)}, data files: {len(self.datafile_dict)})"
        )

        error_handler = ErrorHandler(check_for_warnings)
        issues = []

        logger.debug(f"Validating {len(self.sidecar_dict)} sidecars...")
        sidecar_issues = self.validate_sidecars(
            hed_schema, extra_def_dicts=extra_def_dicts, error_handler=error_handler
        )
        logger.info(f"Sidecar validation completed: {len(sidecar_issues)} issues found")
        issues += sidecar_issues

        logger.debug(
            f"Validating {len([f for f in self.datafile_dict.values() if f.has_hed])} HED-enabled data files..."
        )
        datafile_issues = self.validate_datafiles(
            hed_schema, extra_def_dicts=extra_def_dicts, error_handler=error_handler
        )
        logger.info(f"Data file validation completed: {len(datafile_issues)} issues found")
        issues += datafile_issues

        logger.info(f"File group '{self.suffix}' validation completed: {len(issues)} total issues")
        return issues

    def validate_sidecars(self, hed_schema, extra_def_dicts=None, error_handler=None):
        """Validate each sidecar with the definitions it inherits.

        Parameters:
            hed_schema (HedSchema):  HED schema for validation.
            extra_def_dicts (DefinitionDict): Extra definitions.
            error_handler (ErrorHandler):  Error handler to use.

        Returns:
            list:   A list of validation issues found. Each issue is a dictionary.
        """

        if not error_handler:
            error_handler = ErrorHandler(False)
        issues = []
        validator = SidecarValidator(hed_schema)
        for sidecar in self.sidecar_dict.values():
            def_dicts = self._inherited_def_dicts(sidecar, hed_schema)
            if extra_def_dicts:
                def_dicts += extra_def_dicts if isinstance(extra_def_dicts, list) else [extra_def_dicts]
            issues += validator.validate(
                sidecar.contents, extra_def_dicts=def_dicts or None, name=sidecar.file_path, error_handler=error_handler
            )
        return issues

    def _inherited_def_dicts(self, sidecar, hed_schema):
        """Return the definitions a sidecar inherits from the sidecars above it.

        Parameters:
            sidecar (BidsSidecarFile):  The sidecar whose inherited definitions are wanted.
            hed_schema (HedSchema):  Schema used to extract the definitions.

        Returns:
            list:  A list with one DefinitionDict, or an empty list if the sidecar inherits no definitions.

        Notes:
            - The sidecars that apply to this sidecar (BIDS inheritance) are merged top-down as for a data
              file, and the keys of this sidecar are dropped, since its entries replace them in the merge.
            - Issues in the inherited definitions are not returned: they are reported when the sidecar that
              holds them is validated.
        """
        own_keys = set(sidecar.contents.loaded_dict)
        merged = {}
        for directory in sorted(self.sidecar_dir_dict, key=len):
            for path in self.sidecar_dir_dict[directory]:
                parent = self.sidecar_dict[path]
                if parent is not sidecar and parent.is_sidecar_for(sidecar):
                    merged.update(parent.contents.loaded_dict)
        merged = {key: value for key, value in merged.items() if key not in own_keys}
        if not merged:
            return []
        def_dict = Sidecar(files=io.StringIO(json.dumps(merged)), name="inherited").get_def_dict(hed_schema)
        return [def_dict] if def_dict.defs else []

    def validate_datafiles(self, hed_schema, extra_def_dicts=None, error_handler=None):
        """Validate the datafiles and return an error list.

        Parameters:
            hed_schema (HedSchema):  Schema to apply to the validation.
            extra_def_dicts (DefinitionDict):  Extra definitions that come from outside.
            error_handler (ErrorHandler):  Error handler to use.

        Returns:
            list:    A list of validation issues found. Each issue is a dictionary.

        Notes: This will clear the contents of the datafiles if they were not previously set.
        """
        logger = logging.getLogger("hed.bids_file_group")

        if not error_handler:
            error_handler = ErrorHandler(False)
        issues = []

        hed_files = [f for f in self.datafile_dict.values() if f.has_hed]
        logger.debug(f"Processing {len(hed_files)} out of {len(self.datafile_dict)} data files with HED annotations")

        # A data file's sidecar is either one of the group's sidecar files, validated once each in
        # validate_sidecars, or a Sidecar merged from several of them (_get_tsv_sidecar), which nothing
        # else validates. Each distinct merged sidecar is validated here once, keyed on its content, and
        # a data file whose merged sidecar has errors is skipped, as TabularInput.validate would stop.
        group_sidecars = {id(sidecar.contents) for sidecar in self.sidecar_dict.values()}
        merged_sidecar_errors = {}
        for i, data_obj in enumerate(hed_files, 1):
            logger.debug(f"Validating data file {i}/{len(hed_files)}: {os.path.basename(data_obj.file_path)}")

            sidecar = data_obj.sidecar
            sidecar_has_errors = False
            if sidecar is not None and id(sidecar) not in group_sidecars:
                key = json.dumps(sidecar.loaded_dict, sort_keys=True)
                if key not in merged_sidecar_errors:
                    sidecar_issues = SidecarValidator(hed_schema).validate(
                        sidecar, extra_def_dicts=extra_def_dicts, name=sidecar.name, error_handler=error_handler
                    )
                    merged_sidecar_errors[key] = check_for_any_errors(sidecar_issues)
                    issues += sidecar_issues
                sidecar_has_errors = merged_sidecar_errors[key]

            had_contents = data_obj.contents
            # A file whose merged sidecar has errors is skipped, unless its header has a padded, blank or
            # repeated column name or it has an empty or ragged line: validate then reports only
            # TABULAR_INVALID (stage 0) and checks no row against the sidecar. A file that cannot even be loaded is skipped as it was before loading.
            try:
                data_obj.set_contents(overwrite=False)
            except HedFileError:
                if not sidecar_has_errors:
                    raise
                logger.debug(f"Skipping {os.path.basename(data_obj.file_path)}: its merged sidecar has errors")
                continue
            contents = data_obj.contents
            stage_zero = (
                contents.padded_columns
                or contents.blank_columns
                or contents.duplicate_columns
                or contents.line_problems
            )
            if sidecar_has_errors and not stage_zero:
                logger.debug(f"Skipping {os.path.basename(data_obj.file_path)}: its merged sidecar has errors")
                if not had_contents:
                    data_obj.clear_contents()
                continue
            file_issues = data_obj.contents.validate(
                hed_schema,
                extra_def_dicts=extra_def_dicts,
                name=data_obj.file_path,
                error_handler=error_handler,
                validate_sidecar=False,
            )

            if file_issues:
                logger.debug(f"File {os.path.basename(data_obj.file_path)}: {len(file_issues)} issues found")
            issues += file_issues

            if not had_contents:
                data_obj.clear_contents()

        logger.debug(f"Data file validation completed: {len(issues)} total issues from {len(hed_files)} files")
        return issues

    def _make_dir_dict(self, root_path):
        """Create dictionary directory paths keys and assign to self.sidecar_dir_dict.

        Parameters:
            root_path (str):  The root path of the BIDS dataset.

        Note: Creates dictionary with directories as keys and list of sidecars in that directory as values.

        """
        self.sidecar_dir_dict = {}
        for root, dirs, files in os.walk(root_path, topdown=True):
            # Sorted so the order is the same on every file system (Linux returns entries in hash order).
            dirs.sort()
            sidecar_list = []
            for r_file in sorted(files):
                file_path = os.path.join(os.path.realpath(root), r_file)
                if file_path in self.sidecar_dict:
                    sidecar_list.append(file_path)
            if not sidecar_list:
                continue
            self.sidecar_dir_dict[os.path.realpath(root)] = sidecar_list

    def _make_datafile_dict(self, root_path, tsv_list):
        """Sets the dictionary of BIDS Tabular file objects for the give list of tabular files.

        Parameters:
            root_path (str):  The root path of the BIDS dataset.
            tsv_list (list):  A list of paths to the tabular files.

        """
        self.datafile_dict = {}
        for file_path in tsv_list:
            tsv_obj = BidsTabularFile(file_path)
            if os.path.getsize(file_path) == 0:
                continue
            if tsv_obj.bad:
                self.bad_files[file_path] = f"{file_path} violates BIDS naming convention for {str(tsv_obj.bad)}"
                continue
            tsv_obj.set_sidecar(self._get_tsv_sidecar(root_path, tsv_obj))
            try:
                # Trimmed only to decide whether the file carries HED, so a header cell "HED " is validated
                # (and reported as a padded name) rather than skipped. The loaded column names are not trimmed.
                header = pd.read_csv(file_path, sep="\t", nrows=0, quoting=csv.QUOTE_NONE).columns
                column_headers = [str(name).strip(NAME_WHITESPACE) for name in header]
            except Exception as e:
                self.bad_files[file_path] = f"{file_path} does not have a valid column header: {str(e)}"
                continue
            if "HED" in column_headers or "HED_assembled" in column_headers or tsv_obj.sidecar:
                self.has_hed = True
                tsv_obj.has_hed = True
            self.datafile_dict[os.path.realpath(file_path)] = tsv_obj

    def _get_tsv_sidecar(self, root_path, tsv_obj):
        """Return the merged Sidecar for the tsv_obj

        Parameters:
            root_path (str):  The root path of the BIDS dataset.
            tsv_obj (BidsTabularFile):  The BIDS tabular file to get the sidecars for.

        Returns:
            Union[Sidecar, None]:  The merged Sidecar for the tsv_obj, if any.

        """
        path_components = [root_path] + io_util.get_path_components(root_path, tsv_obj.file_path)
        sidecar_list = []
        current_path = ""
        for comp in path_components:
            current_path = os.path.realpath(os.path.join(current_path, comp))
            candidate = self._get_sidecar_for_obj(tsv_obj, current_path)
            if candidate:
                sidecar_list.append(candidate)
        if len(sidecar_list) > 1:
            merged_name = "merged_" + io_util.get_basename(tsv_obj.file_path) + ".json"
            return BidsSidecarFile.merge_sidecar_list(sidecar_list, name=merged_name)
        elif len(sidecar_list) == 1:
            return sidecar_list[0].contents
        return None

    def _get_sidecar_for_obj(self, tsv_obj, current_path):
        """Return a single BidsSidecarFile relevant to obj from the sidecars in the current path.

        Parameters:
            tsv_obj (BidsTabularFile): A file whose sidecars are to be found.
            current_path (str):  The path of the directory whose sidecars are to be checked.

        Returns:
            Union[BidsSidecarFile, None]:  The BidsSidecarFile in current_path relevant to obj, if any.

        """
        sidecar_paths = self.sidecar_dir_dict.get(current_path, [])
        if not sidecar_paths:
            return None
        candidates = []
        for sidecar_path in sidecar_paths:
            sidecar = self.sidecar_dict[sidecar_path]
            if sidecar.is_sidecar_for(tsv_obj):
                candidates.append(sidecar)
        if len(candidates) == 1:
            return candidates[0]
        elif len(candidates) > 1:
            for candidate in candidates:
                self.bad_files[candidate] = (
                    f"Sidecar {str(candidate.file_path)} conflicts with other sidecars for {tsv_obj.file_path} in {current_path}"
                )
            return None
        return None

    def _make_sidecar_dict(self, json_files):
        """Create a dictionary of BidsSidecarFile objects for the specified entity type and set contents.

        Parameters:
            json_files (list):  A list of paths to the json files.

        Notes: sets the
            dict:   a dictionary of BidsSidecarFile objects keyed by real path for the specified suffix type.

        """

        self.sidecar_dict = {}
        for file_path in json_files:
            if os.path.getsize(file_path) == 0:
                continue
            sidecar_file = BidsSidecarFile(os.path.realpath(file_path))
            if sidecar_file.bad:
                self.bad_files[file_path] = f"{file_path} violates BIDS naming convention for {str(sidecar_file.bad)}"
                continue
            sidecar_file.set_contents(overwrite=False)
            if sidecar_file.load_error:
                self.bad_files[file_path] = f"{file_path} cannot be loaded: {sidecar_file.load_error}"
                continue
            if sidecar_file.has_hed:
                self.sidecar_dict[os.path.realpath(file_path)] = sidecar_file
                self.has_hed = True

    @staticmethod
    def create_file_group(root_path, file_list, suffix):
        """Construct a BidsFileGroup from a list of files sharing the given suffix.

        Parameters:
            root_path (str): Root path of the BIDS dataset.
            file_list (list[str]): List of file paths belonging to this suffix group.
            suffix (str): BIDS file suffix identifying this group (e.g. ``events``).

        Returns:
            BidsFileGroup or None: The constructed group, or None if it contains no sidecars or data files.

        """
        logger = logging.getLogger("hed.bids_file_group")
        logger.debug(f"Creating file group for suffix '{suffix}' from {len(file_list)} files")

        file_group = BidsFileGroup(root_path, file_list, suffix=suffix)

        if not file_group.sidecar_dict and not file_group.datafile_dict:
            logger.debug(f"File group '{suffix}' is empty (no sidecars or data files), returning None")
            return None

        logger.debug(f"File group '{suffix}' created successfully")
        return file_group
