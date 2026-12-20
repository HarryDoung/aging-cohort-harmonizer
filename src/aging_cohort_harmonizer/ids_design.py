"""Person, household, stratum, and PSU key construction."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from numbers import Integral
from typing import Any

import pandas as pd

from aging_cohort_harmonizer.errors import ConfigError, InputError, QualityError
from aging_cohort_harmonizer.wave import wave_column

_REFERENCE = re.compile(r"[A-Za-z_][\w.{}]*")
_STATA_MISSING = re.compile(r"\.[a-z]?", re.IGNORECASE)


@dataclass(frozen=True)
class DesignKeys:
    """Row-aligned identifiers and design keys, with a singleton-PSU mask."""

    person_id: pd.Series
    household_id: pd.Series
    stratum: pd.Series
    psu: pd.Series
    singleton_psu: pd.Series


def build_design_keys(
    frame: pd.DataFrame,
    mapping: Mapping[str, Any],
    cohort: str,
    *,
    analysis_wave: int | None = None,
) -> DesignKeys:
    """Construct person, household and design keys from a merged profile.

    Parameters
    ----------
    frame
        Wide cohort data with joined auxiliary columns such as `raw_w1.ed`.
        Per-person wave selectors are read from columns named by the wave rule.
    mapping
        Mapping for the selected profile.
    cohort
        Cohort key in the mapping.
    analysis_wave
        Common analysis wave if it is supplied by the caller.

    Returns
    -------
    DesignKeys
        Keys in original row order. Missing key components yield nullable strings.

    Raises
    ------
    ConfigError
        If required key rules are unspecified or invalid.
    InputError
        If a required source column is absent.
    QualityError
        If a person identifier is missing or a required PSU nesting check fails.
    """
    person_id = build_person_id(frame, mapping, cohort)
    household_id = _cluster_key(frame, mapping, cohort, analysis_wave).rename("household_id")
    stratum, psu = _design_columns(frame, mapping, cohort, analysis_wave)
    return DesignKeys(person_id, household_id, stratum, psu, _singleton_mask(stratum, psu))


def build_person_id(frame: pd.DataFrame, mapping: Mapping[str, Any], cohort: str) -> pd.Series:
    """Build cohort-prefixed person IDs for a wide cohort table.

    Parameters
    ----------
    frame, mapping, cohort
        Reader table, merged profile mapping and its cohort name.

    Returns
    -------
    pandas.Series
        String person keys in the original row order.

    Raises
    ------
    ConfigError, InputError, QualityError
        If the source declaration is invalid, the column is absent, or an ID
        is missing.
    """
    person = mapping.get("variables", {}).get("source_person_id", {}).get("cohorts", {})
    source = person.get(cohort, {}).get("source")
    if not isinstance(source, str):
        raise ConfigError(f"source_person_id.{cohort} requires one source column")
    source = source.removeprefix("core.").removeprefix("harmonized.")
    raw_id = _key_values(_source_column(frame, source, f"source_person_id.{cohort}"))
    if raw_id.isna().any():
        raise QualityError(f"{cohort}: missing person identifier")
    return (cohort + "|" + raw_id).rename("person_id")


def _cluster_key(
    frame: pd.DataFrame,
    mapping: Mapping[str, Any],
    cohort: str,
    analysis_wave: int | None,
    role: str = "key",
) -> pd.Series:
    spec = mapping.get("cluster_key", {}).get(cohort, {})
    if role not in spec:
        raise ConfigError(f"cluster_key.{cohort}.{role} is not configured")
    expression = spec[role]
    wave_rule = spec.get("wave_rule", "none") if role == "key" else "none"
    path = f"cluster_key.{cohort}.{role}"
    if expression is None:
        return _empty_key(frame)
    if role == "key" and spec.get("key_type") == "wave_household" and wave_rule == "none":
        raise ConfigError(f"{path}: wave household requires a wave rule")
    if wave_rule == "none":
        return _render_key(frame, expression, cohort, path)
    result = _empty_key(frame)
    for wave, rows in _wave_groups(frame, wave_rule, analysis_wave, path):
        values = _render_key(frame.loc[rows], expression, cohort, path, wave=wave)
        result.loc[rows] = values.array
    return result


def _design_columns(
    frame: pd.DataFrame,
    mapping: Mapping[str, Any],
    cohort: str,
    analysis_wave: int | None,
) -> tuple[pd.Series, pd.Series]:
    path = f"design.{cohort}"
    spec = mapping.get("design", {}).get(cohort)
    if spec is None:
        raise ConfigError(f"{path} is not configured")
    if spec.get("stratum") is None and spec.get("psu") is None:
        return (_empty_key(frame).rename("stratum"), _empty_key(frame).rename("psu"))

    survey_strata = _empty_key(frame).rename("stratum")
    survey_psus = _empty_key(frame).rename("psu")
    raw_psus = _empty_key(frame)
    wave_rule = spec.get("wave_rule", "none")
    baseline_only = spec.get("scope") == "W1_baseline_only"
    if baseline_only and analysis_wave is not None and analysis_wave != 1:
        return survey_strata, survey_psus
    active = pd.Series(True, index=frame.index)
    if baseline_only:
        active = (
            pd.to_numeric(_source_column(frame, "r1iwstat", path), errors="coerce")
            .eq(1)
            .fillna(False)
        )

    for wave, mask in _wave_groups(frame, wave_rule, analysis_wave, path):
        rows = mask & active
        subset = frame.loc[rows]
        selected = None
        if spec.get("household_candidates"):
            selected = _select_column(
                subset,
                [wave_column(term, wave) for term in spec["household_candidates"]],
                f"{path} wave {wave}",
            )
        fill = (spec.get("missing_stratum") or {}).get("legacy_value")
        keys = _render_key(subset, spec.get("stratum"), cohort, path, wave=wave)
        if fill is not None:
            # Scope the legacy placeholder to the cohort, like the observed strata.
            keys = keys.fillna(f"{cohort}|{fill}")
        elif wave_rule == "onset_wave":
            keys = keys.fillna("")
        survey_strata.loc[rows] = keys.array
        survey_psus.loc[rows] = _render_key(
            subset, spec.get("psu"), cohort, path, wave=wave, selected_household=selected
        ).array
        if spec.get("nesting"):
            # A composite key can conceal a raw PSU assigned to multiple strata.
            source = spec.get("default")
            raw_psus.loc[rows] = (
                _key_values(_source_column(subset, source, path))
                if source
                else survey_psus.loc[rows]
            ).array

    if spec.get("nesting"):
        pairs = pd.DataFrame({"psu": raw_psus, "stratum": survey_strata}).dropna()
        if pairs.groupby("psu")["stratum"].nunique().gt(1).any():
            raise QualityError(f"{path}: a PSU belongs to more than one stratum")
    return survey_strata, survey_psus


def _singleton_mask(stratum: pd.Series, psu: pd.Series) -> pd.Series:
    pairs = pd.DataFrame({"stratum": stratum, "psu": psu}).dropna()
    sizes = pairs.groupby("stratum")["psu"].nunique()
    return (stratum.isin(sizes.index[sizes.eq(1)]) & psu.notna()).rename("singleton_psu")


def _render_key(
    frame: pd.DataFrame,
    expression: str | None,
    cohort: str,
    path: str,
    *,
    wave: int = 0,
    selected_household: str | None = None,
) -> pd.Series:
    if expression is None:
        return _empty_key(frame)
    expression = wave_column(expression.replace("{entry_wave}", "{wave}"), wave)
    if expression.startswith("concat(") and expression.endswith(")"):
        terms = [term.strip() for term in expression[7:-1].split(",")]
        if len(terms) < 2:
            raise ConfigError(f"{path}: concat requires at least two components")
    elif _REFERENCE.fullmatch(expression):
        terms = [expression]
    else:
        raise ConfigError(f"{path}: invalid key expression")

    result = pd.Series("", index=frame.index, dtype="string")
    for term in terms:
        if len(terms) > 1 and re.fullmatch(r"'[^']*'", term):
            result += term[1:-1]
        elif term == "cohort":
            result += cohort
        elif term in {"entry_wave", "wave"} and wave:
            result += str(wave)
        elif term == "selected_household_id" and selected_household is not None:
            result += _key_values(frame[selected_household])
        elif _REFERENCE.fullmatch(term) and "{" not in term and term != "selected_household_id":
            result += _key_values(_source_column(frame, term, path))
        else:
            raise ConfigError(f"{path}: invalid key component")
    return result


def _wave_groups(
    frame: pd.DataFrame, rule: str, analysis_wave: int | None, path: str
) -> Iterator[tuple[int, pd.Series]]:
    if rule in {"none", "baseline_wave"}:
        yield (0 if rule == "none" else 1), pd.Series(True, index=frame.index)
        return
    if rule == "analysis_wave" and analysis_wave is not None:
        if (
            isinstance(analysis_wave, bool)
            or not isinstance(analysis_wave, Integral)
            or analysis_wave < 1
        ):
            raise ConfigError(f"{path}: analysis_wave must be a positive integer")
        yield int(analysis_wave), pd.Series(True, index=frame.index)
        return
    if rule not in {"analysis_wave", "onset_wave", "entry_wave"}:
        raise ConfigError(f"{path}: unsupported wave rule {rule!r}")
    selectors = ["analysis_wave", "wave"] if rule == "analysis_wave" else [rule]
    raw = frame[_select_column(frame, selectors, path)]
    numeric = pd.to_numeric(raw, errors="coerce")
    present = _key_values(raw).notna()
    valid = numeric.ge(1) & numeric.mod(1).eq(0)
    if (present & ~valid.fillna(False)).any():
        raise QualityError(f"{path}: wave selector must contain positive integers")
    for wave in sorted(numeric.loc[valid.fillna(False)].unique()):
        yield int(wave), numeric.eq(wave).fillna(False)


def _select_column(frame: pd.DataFrame, candidates: Sequence[str], path: str) -> str:
    columns = {str(column).lower(): column for column in frame.columns}
    for name in candidates:
        if name.lower() in columns:
            return columns[name.lower()]
    raise InputError(f"{path}: missing source column (expected {' or '.join(candidates)})")


def _source_column(frame: pd.DataFrame, name: str, path: str) -> pd.Series:
    return frame[_select_column(frame, [name], path)]


def _key_values(values: pd.Series) -> pd.Series:
    strings = values.astype("string").str.strip()
    return strings.mask(
        strings.eq("")
        | strings.str.fullmatch(_STATA_MISSING, na=False)
        | strings.isin(["<NA>", "nan"])
    )


def _empty_key(frame: pd.DataFrame) -> pd.Series:
    return pd.Series(pd.NA, index=frame.index, dtype="string")
