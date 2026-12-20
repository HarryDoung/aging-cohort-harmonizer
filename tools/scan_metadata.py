"""Locally scan mapped Stata columns without recording row-level data or counts.

The scan reports variable metadata, missing-code kinds, sentinel candidates,
and range flags without frequencies or row-level records.
Run this script in a standalone local environment covered by the data agreements.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd
import pyreadstat
import yaml

from aging_cohort_harmonizer.missing import is_common_sentinel

WAVE_TOKEN = re.compile(r"\{wave\}")
EXTENDED_MISSING = re.compile(r"^\.?[a-z]$", re.IGNORECASE)


def resolve_path(value: str, config_dir: Path) -> Path:
    """Expand environment variables and resolve a local input path."""
    expanded = os.path.expandvars(value)
    unresolved = re.search(r"\$\{[^}]+\}", expanded)
    if unresolved:
        raise ValueError(f"Unresolved environment variable in path: {value}")
    path = Path(expanded)
    if not path.is_absolute():
        path = config_dir / path
    return path.resolve()


def _source_fields(
    variable: dict[str, Any], cohort: str, waves: list[int]
) -> list[tuple[str, str]]:
    """Return unique file/column pairs declared for one mapped variable."""
    cohort_spec = variable.get("cohorts", {}).get(cohort, {})
    source = cohort_spec.get("source")
    if source is None:
        return []

    source_items = source if isinstance(source, list) else [source]
    declared_waves = cohort_spec.get("waves", waves)
    if not declared_waves:
        declared_waves = waves
    fields: list[tuple[str, str]] = []
    for source_item in source_items:
        if not isinstance(source_item, str):
            continue
        file_name, separator, column_template = source_item.partition(".")
        if not separator:
            file_name, column_template = "core", source_item
        columns = [column_template.format(wave=wave) for wave in declared_waves]
        if "{wave}" not in column_template:
            columns = [column_template]
        fields.extend((file_name, column) for column in columns)
    return list(dict.fromkeys(fields))


def _read_stata(
    path: Path, columns: list[str], file_format: str
) -> tuple[pd.DataFrame, Any, set[str]]:
    """Read selected Stata columns and return available source column names."""
    if file_format == "stata":
        if path.suffix.lower() != ".dta":
            raise ValueError(f"Expected a .dta file for format=stata: {path.name}")
        return _read_dta_columns(path, columns)
    if file_format != "stata_zip":
        raise ValueError(f"Unsupported Stata input format: {file_format}")
    if path.suffix.lower() != ".zip":
        raise ValueError(f"Expected a .zip file for format=stata_zip: {path.name}")

    with tempfile.TemporaryDirectory(prefix="aging_harmonizer_scan_") as temp_dir:
        with zipfile.ZipFile(path) as archive:
            stata_members = [name for name in archive.namelist() if name.lower().endswith(".dta")]
            if len(stata_members) != 1:
                raise ValueError(
                    f"Expected one .dta member in {path.name}, found {len(stata_members)}"
                )
            extracted = Path(temp_dir) / Path(stata_members[0]).name
            with archive.open(stata_members[0]) as source, extracted.open("wb") as target:
                shutil.copyfileobj(source, target)
        return _read_dta_columns(extracted, columns)


def _read_dta_columns(path: Path, columns: list[str]) -> tuple[pd.DataFrame, Any, set[str]]:
    """Inspect column names, then read only requested columns that exist."""
    _, metadata = pyreadstat.read_dta(str(path), metadataonly=True, user_missing=True)
    actual_names = {str(name).lower(): str(name) for name in metadata.column_names}
    available = set(actual_names)
    selected = [actual_names[column.lower()] for column in columns if column.lower() in available]
    if not selected:
        return pd.DataFrame(), metadata, available
    # Keep tagged missing values intact while avoiding inconsistent numeric
    # values observed in pyreadstat's pandas output on repeated CHARLS reads.
    data, full_metadata = pyreadstat.read_dta(
        str(path), usecols=selected, user_missing=True, output_format="dict"
    )
    return pd.DataFrame(data), full_metadata, available


def _metadata_map(metadata: Any, attribute: str) -> dict[str, Any]:
    """Normalize a pyreadstat metadata mapping to lowercase column keys."""
    values = getattr(metadata, attribute, {}) or {}
    return {str(key).lower(): value for key, value in values.items()}


def _scan_column(
    frame: pd.DataFrame,
    column: str,
    metadata: Any,
    valid_range: list[float] | None,
    missing_codes: dict[Any, str] | None = None,
) -> dict[str, Any]:
    """Summarize metadata and check ranges after excluding mapped missing codes."""
    actual_name = next((name for name in frame.columns if name.lower() == column.lower()), None)
    if actual_name is None:
        return {"source_column": column, "status": "column_not_found"}

    series = frame[actual_name]
    missing_user_values = _metadata_map(metadata, "missing_user_values").get(column.lower(), [])
    missing_tokens = {_canonical_extended_missing(value) for value in missing_user_values}
    observed_extensions = sorted(
        {
            _canonical_extended_missing(value)
            for value in series.dropna().unique()
            if isinstance(value, str)
            and EXTENDED_MISSING.fullmatch(str(value).strip())
            and (
                str(value).strip().startswith(".")
                or _canonical_extended_missing(value) in missing_tokens
            )
        }
    )

    numeric = pd.to_numeric(series, errors="coerce")
    numeric_present = numeric.notna()
    observed_sentinels = sorted(
        {
            _format_numeric(float(value))
            for value in numeric.loc[numeric_present].unique()
            if is_common_sentinel(float(value))
        }
    )
    sentinel_values: set[str] = set()
    has_other_out_of_range = False
    out_of_range_directions: set[str] = set()
    if valid_range is not None and len(valid_range) == 2:
        low, high = valid_range
        declared_numeric = pd.to_numeric(
            pd.Series(list(missing_codes or {}), dtype="object"), errors="coerce"
        ).dropna()
        outside = numeric.loc[
            numeric_present & ~numeric.isin(declared_numeric) & ((numeric < low) | (numeric > high))
        ]
        for value in outside.unique():
            number = float(value)
            out_of_range_directions.add(
                "below_valid_range" if number < low else "above_valid_range"
            )
            if is_common_sentinel(number):
                sentinel_values.add(_format_numeric(number))
            else:
                has_other_out_of_range = True

    variable_labels = _metadata_map(metadata, "column_names_to_labels")
    actual = next(
        (name for name in metadata.column_names if name.lower() == column.lower()), column
    )
    labels_by_original = getattr(metadata, "variable_value_labels", {}) or {}
    actual_value_labels = labels_by_original.get(actual, {})

    return {
        "source_column": column,
        "dtype": str(series.dtype),
        "variable_label": variable_labels.get(column.lower()),
        "value_labels": {str(key): str(value) for key, value in actual_value_labels.items()},
        "system_missing_present": bool(series.isna().any()),
        "observed_system_missing_codes": ["."] if series.isna().any() else [],
        "declared_extended_missing_codes": sorted(missing_tokens),
        "observed_extended_missing_codes": observed_extensions,
        "valid_range": valid_range,
        "sentinel_code_candidates": observed_sentinels,
        "out_of_range_sentinel_codes": sorted(sentinel_values),
        "has_other_out_of_range": has_other_out_of_range,
        "out_of_range_directions": sorted(out_of_range_directions),
        "frequencies_recorded": False,
    }


def _canonical_extended_missing(value: Any) -> str:
    """Normalize dotted and undotted pyreadstat user-missing codes."""
    return f".{str(value).strip().lstrip('.').lower()}"


def _format_numeric(value: float) -> str:
    """Format sentinel values without exposing irrelevant decimal suffixes."""
    return str(int(value)) if value.is_integer() else str(value)


def scan(config_path: Path, mapping_path: Path, output_path: Path) -> None:
    """Scan mapped columns and write only local metadata summaries."""
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    mapping = yaml.safe_load(mapping_path.read_text(encoding="utf-8"))
    config_dir = config_path.parent
    variables = mapping.get("variables", {})
    report: dict[str, Any] = {"scan_version": 1, "cohorts": {}}

    for cohort, cohort_config in config.get("cohorts", {}).items():
        files = cohort_config["files"]
        cohort_report: dict[str, Any] = {"files": {}, "variables": {}}
        requested: dict[str, set[str]] = {name: set() for name in files}
        variable_fields: dict[str, list[tuple[str, str]]] = {}
        for variable_name, variable in variables.items():
            fields = _source_fields(variable, cohort, cohort_config.get("waves", []))
            variable_fields[variable_name] = fields
            for file_name, column in fields:
                if file_name not in requested:
                    raise ValueError(
                        f"{cohort}.{variable_name}: source file '{file_name}' "
                        "is not declared under this cohort's files"
                    )
                requested[file_name].add(column)

        for file_name, file_config in files.items():
            file_path = resolve_path(file_config["path"], config_dir)
            if not file_path.is_file():
                raise FileNotFoundError(f"{cohort}.{file_name}: input file not found: {file_path}")
            if file_config["format"] not in {"stata", "stata_zip"}:
                raise ValueError(
                    f"{cohort}.{file_name}: unsupported format {file_config['format']}"
                )
            columns = sorted(requested[file_name])
            if not columns:
                cohort_report["files"][file_name] = {
                    "version": file_config["version"],
                    "status": "no_mapped_columns",
                }
                continue
            frame, metadata, available_columns = _read_stata(
                file_path, columns, file_config["format"]
            )
            cohort_report["files"][file_name] = {
                "version": file_config["version"],
                "status": "scanned",
                "selected_columns": columns,
                "all_requested_columns_found": all(
                    column.lower() in available_columns for column in columns
                ),
            }
            for variable_name, fields in variable_fields.items():
                for source_file, column in fields:
                    if source_file != file_name:
                        continue
                    variable = variables[variable_name]
                    cohort_spec = variable.get("cohorts", {}).get(cohort, {})
                    column_range = cohort_spec.get("valid_range", variable.get("valid_range"))
                    if column_range == "pending_codebook_review":
                        column_range = None
                    missing = cohort_spec.get("missing", variable.get("missing"))
                    missing_codes = missing.get("codes") if isinstance(missing, dict) else None
                    variable_report = cohort_report["variables"].setdefault(variable_name, [])
                    variable_report.append(
                        _scan_column(frame, column, metadata, column_range, missing_codes)
                    )

        report["cohorts"][cohort] = cohort_report

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def main() -> int:
    """Parse arguments, run the local metadata scan, and report completion."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="Ignored local_config.yaml")
    parser.add_argument("--mapping", type=Path, required=True, help="Package mapping YAML")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("metadata_scan") / "metadata_summary.json",
        help="Local ignored output path; no frequencies or IDs are written",
    )
    args = parser.parse_args()
    scan(args.config.resolve(), args.mapping.resolve(), args.output.resolve())
    print(f"Metadata summary written locally to {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
