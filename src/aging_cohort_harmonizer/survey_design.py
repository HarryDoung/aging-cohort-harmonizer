"""Survey weight and complex-design metadata handling."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from aging_cohort_harmonizer.errors import ConfigError, QualityError
from aging_cohort_harmonizer.ids_design import (
    _cluster_key,
    _design_columns,
    _empty_key,
    _select_column,
    _singleton_mask,
    _wave_groups,
)
from aging_cohort_harmonizer.wave import wave_column


@dataclass(frozen=True)
class SurveyDesign:
    """Raw weights and source columns, design keys and eligibility flags."""

    survey_weight: pd.Series
    weight_variable: pd.Series
    stratum: pd.Series
    psu: pd.Series
    eligible: pd.Series
    singleton_psu: pd.Series


def select_survey_design(
    frame: pd.DataFrame,
    mapping: Mapping[str, Any],
    cohort: str,
    *,
    analysis_wave: int | None = None,
) -> SurveyDesign:
    """Select raw weights and design keys using the merged profile.

    Parameters
    ----------
    frame
        Wide source columns and any per-person wave selectors required by the
        profile. Joined auxiliary columns use their file prefix.
    mapping
        Merged profile containing the weight and design rules.
    cohort
        Cohort key in the mapping.
    analysis_wave
        Common wave for a rule using analysis_wave, if supplied by the caller.

    Returns
    -------
    SurveyDesign
        Row-aligned weights, source names and keys. The eligibility mask selects
        positive finite weights and complete keys where a design is configured.

    Raises
    ------
    ConfigError
        If the weight or design configuration is invalid.
    InputError
        If a required weight or design column is absent.
    QualityError
        If wave selectors are invalid or required PSU nesting fails.
    """
    path = f"weight.{cohort}"
    spec = mapping.get("weight", {}).get(cohort)
    if spec is None:
        raise ConfigError(f"{path} is not configured")
    weight = pd.Series(pd.NA, dtype="Float64", index=frame.index, name="survey_weight")
    source_names = _empty_key(frame).rename("weight_variable")
    source = spec.get("source")
    wave_rule = spec.get("wave_rule", "analysis_wave")
    if source is not None:
        overrides = spec.get("wave_overrides", {})
        for wave, rows in _wave_groups(frame, wave_rule, analysis_wave, path):
            default = wave_column(source, wave)
            override = overrides.get(str(wave), overrides.get(wave))
            candidates = [default]
            if override is not None:
                candidates = [wave_column(override["source"], wave)]
                if override.get("when_present"):
                    candidates.append(default)
            chosen = _select_column(frame, candidates, f"{path} wave {wave}")
            weight.loc[rows] = pd.to_numeric(frame.loc[rows, chosen], errors="coerce").array
            source_names.loc[rows] = chosen

    design_wave = 1 if wave_rule == "baseline_wave" else analysis_wave
    stratum, psu = _design_columns(frame, mapping, cohort, design_wave)
    eligible = (weight.gt(0) & np.isfinite(weight)).fillna(False)
    if mapping["design"][cohort].get("psu") is not None:
        eligible &= stratum.notna() & psu.notna()
    eligible = eligible.rename("survey_eligible")
    singleton = _singleton_mask(stratum.where(eligible), psu.where(eligible))
    return SurveyDesign(weight, source_names, stratum, psu, eligible, singleton)


def select_cluster_key(
    frame: pd.DataFrame,
    mapping: Mapping[str, Any],
    cohort: str,
    *,
    analysis_wave: int | None = None,
    role: str = "key",
) -> pd.Series:
    """Select the configured household or model cluster key for each row.

    Parameters
    ----------
    frame
        Wide source fields and any configured per-person wave selectors.
    mapping
        Merged profile containing cluster_key.
    cohort
        Cohort key in the mapping.
    analysis_wave
        Common analysis wave for wave-specific households.
    role
        Field in the cohort's cluster_key entry. A1_v1 also configures
        primary_model and weighted_sensitivity.

    Returns
    -------
    pd.Series
        Nullable cluster keys in source row order.

    Raises
    ------
    ConfigError
        If the requested key rule is absent or invalid.
    InputError
        If a required source column is absent.
    QualityError
        If a wave selector contains invalid values.
    """
    return _cluster_key(frame, mapping, cohort, analysis_wave, role).rename("cluster_key")


def design_degrees_of_freedom(design: SurveyDesign) -> int:
    """Return the number of eligible PSU-stratum pairs minus eligible strata.

    Parameters
    ----------
    design
        Selected survey design and row eligibility mask.

    Returns
    -------
    int
        Design degrees of freedom.

    Raises
    ------
    QualityError
        If the resulting design degrees of freedom are below one.
    """
    pairs = (
        pd.DataFrame(
            {"stratum": design.stratum[design.eligible], "psu": design.psu[design.eligible]}
        )
        .dropna()
        .drop_duplicates()
    )
    degrees = len(pairs) - pairs["stratum"].nunique()
    if degrees < 1:
        raise QualityError("Survey design degrees of freedom must be at least one")
    return degrees
