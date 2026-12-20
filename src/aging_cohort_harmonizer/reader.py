"""Read configured cohort files and perform declared one-to-one joins."""

from __future__ import annotations

import math
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
import pyreadstat

from aging_cohort_harmonizer.errors import ConfigError, InputError


@dataclass(frozen=True)
class CohortData:
    """Data and source metadata returned by :func:`read_cohort`.

    Attributes
    ----------
    cohort
        Cohort identifier used in the local configuration.
    data
        Master table with configured left joins applied.
    metadata
        Pyreadstat metadata keyed by configured file name.
    unmatched_rates
        Left-side non-match proportions for each joined auxiliary file.
    source_columns
        Column names before usecols selection, keyed by file name.
    """

    cohort: str
    data: pd.DataFrame
    metadata: dict[str, Any]
    unmatched_rates: dict[str, float]
    source_columns: dict[str, tuple[str, ...]] = field(default_factory=dict)


def read_cohort(
    cohort: str,
    cohort_config: dict[str, Any],
    mapping: dict[str, Any],
) -> CohortData:
    """Read mapped columns for a cohort and apply configured auxiliary joins.

    Parameters
    ----------
    cohort
        Cohort name, such as ``HRS`` or ``KLoSA``.
    cohort_config
        One cohort entry from the validated local configuration.
    mapping
        Mapping document containing a ``variables`` dictionary.

    Returns
    -------
    CohortData
        The configured master table, source metadata, and join match rates.

    Raises
    ------
    ConfigError
        If the cohort configuration or mapping references an undeclared file.
    InputError
        If a file, required column, format, or join constraint is invalid.
    """
    files = cohort_config.get("files")
    if not isinstance(files, dict) or not files:
        raise ConfigError(f"{cohort}: configuration must declare at least one file")
    variables = mapping.get("variables", {})
    if not isinstance(variables, dict):
        raise ConfigError("Mapping field 'variables' must be a mapping")

    requested = {file_name: set() for file_name in files}
    optional_requested = {file_name: set() for file_name in files}
    for variable_name, variable in variables.items():
        cohort_spec = variable.get("cohorts", {}).get(cohort, {})
        sources = _source_fields(
            cohort_spec,
            cohort_config.get("waves", []),
        )
        for file_name, column in sources:
            if file_name not in requested:
                raise ConfigError(
                    f"{cohort}.{variable_name}: source file '{file_name}' "
                    "is not declared in the local config"
                )
            requested[file_name].add(column)

    optional_sources = mapping.get("optional_sources", [])
    if not isinstance(optional_sources, list) or not all(
        isinstance(source, str) for source in optional_sources
    ):
        raise ConfigError("optional_sources must be a list of source column strings")
    for source in optional_sources:
        file_name, separator, column = source.partition(".")
        if not separator:
            file_name, column = "core", file_name
        if file_name not in optional_requested:
            raise ConfigError(f"{cohort}: optional source references undeclared file '{file_name}'")
        optional_requested[file_name].add(column)

    join_config = cohort_config.get("join")
    join_key: str | None = None
    master_file: str
    child_files: list[str]
    if join_config:
        master_file = join_config.get("master", "")
        key_config = join_config.get("key")
        join_key = key_config.get("name") if isinstance(key_config, dict) else key_config
        child_files = list(join_config.get("cardinality", {}))
        if master_file not in files or not join_key or not child_files:
            raise ConfigError(
                f"{cohort}.join must declare a configured master, key, and child cardinalities"
            )
        for child_file in child_files:
            if child_file not in files:
                raise ConfigError(f"{cohort}.join references undeclared child file '{child_file}'")
            requested[child_file].add(join_key)
        requested[master_file].add(join_key)
        for qualified_column in join_config.get("columns", []):
            source_file, separator, source_column = qualified_column.partition(".")
            if not separator or source_file not in files:
                raise ConfigError(
                    f"{cohort}.join.columns contains an invalid source field '{qualified_column}'"
                )
            requested[source_file].add(source_column)
    else:
        if len(files) != 1:
            raise ConfigError(f"{cohort}: multiple files require an explicit join specification")
        master_file = next(iter(files))
        child_files = []

    tables: dict[str, pd.DataFrame] = {}
    metadata: dict[str, Any] = {}
    source_columns: dict[str, tuple[str, ...]] = {}
    for file_name, file_config in files.items():
        tables[file_name], metadata[file_name], source_columns[file_name] = _read_file(
            cohort,
            file_name,
            file_config,
            sorted(requested[file_name]),
            sorted(optional_requested[file_name]),
        )

    if not join_config:
        return CohortData(cohort, tables[master_file], metadata, {}, source_columns)

    assert join_key is not None
    master = tables[master_file].copy()
    master_key = _find_column(master, join_key)
    master["__aging_join_key"] = _normalize_join_key(
        master[master_key], metadata[master_file], master_key, cohort, master_file
    )
    _require_unique_join_key(master["__aging_join_key"], cohort, master_file)
    unmatched_rates: dict[str, float] = {}
    prefix_config = join_config.get("column_prefixes", {})
    how = join_config.get("how", "left")
    if how != "left":
        raise ConfigError(f"{cohort}.join.how currently supports only 'left'")

    for child_file in child_files:
        child = tables[child_file].copy()
        child_key = _find_column(child, join_key)
        child["__aging_join_key"] = _normalize_join_key(
            child[child_key], metadata[child_file], child_key, cohort, child_file
        )
        _require_unique_join_key(child["__aging_join_key"], cohort, child_file)
        child = child.drop(columns=[child_key])
        prefix = prefix_config.get(child_file, f"{child_file}.")
        child = child.rename(
            columns={
                column: f"{prefix}{column}"
                for column in child.columns
                if column != "__aging_join_key"
            }
        )
        indicator_name = "__aging_join_status"
        if indicator_name in master or indicator_name in child:
            raise InputError(f"{cohort}: reserved join column collision in {child_file}")
        try:
            master = master.merge(
                child,
                on="__aging_join_key",
                how="left",
                validate=join_config.get("cardinality", {}).get(child_file, "one_to_one"),
                indicator=indicator_name,
                sort=False,
            )
        except pd.errors.MergeError as error:
            raise InputError(
                f"{cohort}.{child_file}: join cardinality check failed for key '{join_key}': {error}"
            ) from error
        unmatched_rates[child_file] = (
            float(master[indicator_name].eq("left_only").mean()) if len(master) else 0.0
        )
        master = master.drop(columns=[indicator_name])

    master = master.drop(columns=["__aging_join_key"])
    suffix_columns = [column for column in master.columns if column.endswith(("_x", "_y"))]
    if suffix_columns:
        raise InputError(
            f"{cohort}: merge created ambiguous suffix columns {suffix_columns}; "
            "declare source prefixes for same-named columns"
        )
    return CohortData(cohort, master, metadata, unmatched_rates, source_columns)


def _source_fields(cohort_spec: dict[str, Any], default_waves: list[int]) -> list[tuple[str, str]]:
    """Expand source declarations to unique file and column pairs."""
    fields: list[tuple[str, str]] = []
    declared_waves = cohort_spec.get("waves", default_waves) or default_waves
    configured_waves = set(default_waves)
    waves = [wave for wave in declared_waves if wave in configured_waves]
    if not waves and declared_waves:
        return []
    source_by_wave = cohort_spec.get("source_by_wave", {})
    source = cohort_spec.get("source")
    if not source_by_wave and source is None:
        return []

    for wave in waves:
        wave_source = source_by_wave.get(str(wave), source_by_wave.get(wave, source))
        source_items = wave_source if isinstance(wave_source, list) else [wave_source]
        for item in source_items:
            if not isinstance(item, str):
                continue
            file_name, separator, template = item.partition(".")
            if not separator:
                file_name, template = "core", item
            column = template.format(wave=wave)
            fields.append((file_name, column))
    return list(dict.fromkeys(fields))


def _read_file(
    cohort: str,
    file_name: str,
    file_config: dict[str, Any],
    columns: list[str],
    optional_columns: list[str] | None = None,
) -> tuple[pd.DataFrame, Any, tuple[str, ...]]:
    """Read one configured Stata file with missing-value tokens preserved."""
    path = Path(file_config.get("path", "")).expanduser().resolve()
    file_format = file_config.get("format")
    if not path.is_file():
        raise InputError(
            f"{cohort}.{file_name}.path resolved to '{path}', which is not a file. "
            "Check local_config.yaml and the source file version."
        )
    if file_format not in {"stata", "stata_zip"}:
        raise InputError(
            f"{cohort}.{file_name}.format='{file_format}' is unsupported for '{path}'. "
            "Use 'stata' or 'stata_zip'."
        )
    try:
        if file_format == "stata":
            return _read_dta(path, cohort, file_name, columns, optional_columns=optional_columns)
        with tempfile.TemporaryDirectory(prefix="aging_harmonizer_read_") as temp_dir:
            with zipfile.ZipFile(path) as archive:
                members = [name for name in archive.namelist() if name.lower().endswith(".dta")]
                if len(members) != 1:
                    raise InputError(
                        f"{cohort}.{file_name}: expected one .dta member in '{path}', "
                        f"found {len(members)}"
                    )
                extracted = Path(temp_dir) / Path(members[0]).name
                with archive.open(members[0]) as source, extracted.open("wb") as target:
                    shutil.copyfileobj(source, target)
            return _read_dta(
                extracted,
                cohort,
                file_name,
                columns,
                source_path=path,
                optional_columns=optional_columns,
            )
    except (OSError, ValueError, pyreadstat.PyreadstatError, zipfile.BadZipFile) as error:
        if isinstance(error, InputError):
            raise
        raise InputError(
            f"{cohort}.{file_name}: could not read '{path}' using format '{file_format}'. "
            f"Check the file version and Stata format. Details: {error}"
        ) from error


def _read_dta(
    read_path: Path,
    cohort: str,
    file_name: str,
    columns: list[str],
    source_path: Path | None = None,
    optional_columns: list[str] | None = None,
) -> tuple[pd.DataFrame, Any, tuple[str, ...]]:
    """Read requested columns after a metadata-only availability check."""
    metadata_path = source_path or read_path
    _, metadata = pyreadstat.read_dta(str(read_path), metadataonly=True, user_missing=True)
    actual_names = {str(name).lower(): str(name) for name in metadata.column_names}
    missing = [column for column in columns if column.lower() not in actual_names]
    if missing:
        raise InputError(
            f"{cohort}.{file_name} is missing mapped field(s) {missing} in '{metadata_path}'. "
            "Check the configured source version and mapping field names."
        )
    selected = [actual_names[column.lower()] for column in columns]
    selected.extend(
        actual_names[column.lower()]
        for column in (optional_columns or [])
        if column.lower() in actual_names and actual_names[column.lower()] not in selected
    )
    frame, data_metadata = pyreadstat.read_dta(str(read_path), usecols=selected, user_missing=True)
    return (
        _canonicalize_user_missing_values(frame, data_metadata),
        data_metadata,
        tuple(metadata.column_names),
    )


def _canonicalize_user_missing_values(frame: pd.DataFrame, metadata: Any) -> pd.DataFrame:
    """Replace metadata-confirmed dotted or undotted codes with canonical tokens."""
    result = frame.copy()
    declared_by_column = getattr(metadata, "missing_user_values", {}) or {}
    normalized_columns = {str(name).lower(): name for name in result.columns}
    for declared_column, codes in declared_by_column.items():
        actual_column = normalized_columns.get(str(declared_column).lower())
        if actual_column is None:
            continue
        canonical_codes = {f".{str(code).strip().lstrip('.').lower()}" for code in codes}
        raw_codes = {str(code).strip().lstrip(".").lower() for code in codes}

        def normalize_value(
            value: Any,
            confirmed_codes: set[str] = raw_codes,
            canonical_tokens: set[str] = canonical_codes,
        ) -> Any:
            if not isinstance(value, str):
                return value
            stripped = value.strip()
            if stripped.lower().lstrip(".") in confirmed_codes:
                return f".{stripped.lstrip('.').lower()}"
            if stripped.lower() in canonical_tokens:
                return stripped.lower()
            return value

        result[actual_column] = result[actual_column].map(normalize_value)
    return result


def _find_column(frame: pd.DataFrame, column: str) -> str:
    """Return the actual spelling of a requested input column."""
    for candidate in frame.columns:
        if candidate.lower() == column.lower():
            return candidate
    raise InputError(f"Required join key '{column}' was not read from its source file")


def _normalize_join_key(
    values: pd.Series,
    metadata: Any,
    column: str,
    cohort: str,
    file_name: str,
) -> pd.Series:
    """Convert numeric Stata IDs to stable strings and preserve display zero padding."""
    display_formats = getattr(metadata, "original_variable_types", {}) or {}
    format_value = next(
        (value for name, value in display_formats.items() if name.lower() == column.lower()),
        "",
    )
    width_match = re.fullmatch(r"%0(\d+)\.\d+[fg]", str(format_value).lower())
    width = int(width_match.group(1)) if width_match else None

    def format_value(value: Any) -> Any:
        if pd.isna(value):
            return pd.NA
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            numeric = float(value)
            if numeric.is_integer():
                result = str(int(numeric))
                return result.zfill(width) if width else result
        return str(value).strip()

    normalized = values.map(format_value).astype("string")
    if normalized.isna().any():
        raise InputError(f"{cohort}.{file_name}: join key '{column}' contains missing values")
    return normalized


def _require_unique_join_key(values: pd.Series, cohort: str, file_name: str) -> None:
    """Reject duplicate or missing keys before a configured one-to-one join."""
    if values.isna().any():
        raise InputError(f"{cohort}.{file_name}: join key contains missing values")
    if values.duplicated().any():
        raise InputError(f"{cohort}.{file_name}: join key is not unique")
