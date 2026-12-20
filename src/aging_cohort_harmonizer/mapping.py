"""Multi-cohort harmonization and combined output construction."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from aging_cohort_harmonizer import __version__
from aging_cohort_harmonizer.config import load_config
from aging_cohort_harmonizer.coverage import coverage_matrix
from aging_cohort_harmonizer.errors import ConfigError
from aging_cohort_harmonizer.pipeline import harmonize_cohort


@dataclass(frozen=True)
class CombinedData:
    """Combined harmonized and B model-input tables with reports and metadata."""

    data: pd.DataFrame
    coverage: pd.DataFrame
    quality: pd.DataFrame
    metadata: dict[str, Any]
    person: pd.DataFrame | None = None
    model_intervals: pd.DataFrame | None = None


def harmonize(cfg: dict[str, Any]) -> CombinedData:
    """Harmonize configured cohorts and combine their data and reports.

    Parameters
    ----------
    cfg
        Validated local configuration with a merged mapping and active profile.

    Returns
    -------
    CombinedData
        Cohort-concatenated person-wave data, coverage, quality and metadata.

    Raises
    ------
    ConfigError, QualityError
        If any configured cohort fails, without returning a partial combined result.
    """
    if "mapping" not in cfg:
        raise ConfigError("A merged mapping is required to harmonize cohorts")
    cohort_results = []
    for cohort in cfg["cohorts"]:
        cohort_results.append(harmonize_cohort(cfg, cohort))

    data = pd.concat([result.data for result in cohort_results], ignore_index=True, sort=False)
    for key in ("person_id", "household_id", "psu", "stratum"):
        if key in data:
            data[key] = data[key].astype("string")
    coverage = coverage_matrix(result.coverage for result in cohort_results)
    quality = (
        pd.concat([result.quality for result in cohort_results], ignore_index=True)
        .drop_duplicates(ignore_index=True)
        .sort_values(["cohort", "wave", "rule_id", "variable"], kind="stable", na_position="last")
        .reset_index(drop=True)
    )
    person_tables = [result.person for result in cohort_results if result.person is not None]
    interval_tables = [
        result.model_intervals for result in cohort_results if result.model_intervals is not None
    ]
    person = pd.concat(person_tables, ignore_index=True, sort=False) if person_tables else None
    model_intervals = (
        pd.concat(interval_tables, ignore_index=True, sort=False) if interval_tables else None
    )
    if person is not None:
        for key in ("id", "household_id", "weight_variable", "stratum", "psu"):
            if key in person:
                person[key] = person[key].astype("string")
    if model_intervals is not None:
        for key in ("id", "weight_variable", "stratum", "psu"):
            if key in model_intervals:
                model_intervals[key] = model_intervals[key].astype("string")
    mapping = cfg["mapping"]
    metadata = {
        "tool_version": __version__,
        "mapping_version": mapping.get("mapping_version"),
        "profile": cfg.get("profile", "standard"),
        "schema_version": cfg.get("schema_version"),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    return CombinedData(data, coverage, quality, metadata, person, model_intervals)


def run_config(path, *, profile: str | None = None, mapping_path=None) -> CombinedData:
    """Load a local configuration and harmonize every configured cohort."""
    if profile is None:
        config_without_mapping = load_config(path)
        profiles = config_without_mapping.get("profiles", ["standard"])
        profile = profiles[0]
    config = load_config(path, mapping_path=mapping_path, profile=profile)
    return harmonize(config)
