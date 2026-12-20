"""Wave and survey-year alignment.

This module resolves per-wave survey years and interview dates from a merged
mapping (see ``config.merge_profile``). It never reports row counts; outputs are
per-row values with parallel provenance and missing-reason series.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from numbers import Real
from typing import Any

import pandas as pd

from aging_cohort_harmonizer.errors import ConfigError, QualityError

_WAVE_PLACEHOLDER = "{wave}"
_EXTENDED_MISSING = re.compile(r"^\.?[a-z]$", re.IGNORECASE)
_FALLBACK_NONE = "none"
_FALLBACK_WAVE_YEARS = "per_value_wave_years"
_SCALAR_DATE = "scalar_date"
_TO_DATETIME_COERCE = "to_datetime_coerce"
_DEFAULT_DAY = 15


@dataclass(frozen=True)
class SurveyYearResult:
    """Survey year for one cohort and wave.

    Attributes
    ----------
    values
        Nullable ``Int64`` survey year per row.
    year_source
        ``reported`` when taken from the source column, ``wave_years`` when the
        configured year table supplied the value, otherwise NA.
    missing_reason
        Why a reported year was unusable (``system_missing``,
        ``extended_missing``, ``invalid_value``, ``out_of_range`` or
        ``no_candidate_column``). NA when ``values`` is present.
    source_column
        The first existing candidate column, or ``None``.
    """

    values: pd.Series
    year_source: pd.Series
    missing_reason: pd.Series
    source_column: str | None


@dataclass(frozen=True)
class InterviewDateResult:
    """Interview date for one cohort and wave."""

    values: pd.Series
    missing_reason: pd.Series
    year_column: str
    month_column: str
    constructor: str


def wave_column(template: str, wave: int) -> str:
    """Substitute ``{wave}`` in a column template."""
    if not isinstance(template, str) or not template:
        raise ConfigError("Column template must be a non-empty string")
    return template.replace(_WAVE_PLACEHOLDER, str(int(wave)))


def wave_year_table(mapping: Mapping[str, Any], cohort: str) -> dict[int, int]:
    """Return the configured wave-to-year table with integer wave keys.

    Raises
    ------
    ConfigError
        If the cohort has no ``wave_years`` entry or a key is not a wave number.
    """
    section = mapping.get("wave_years") or {}
    entry = section.get(cohort)
    if not isinstance(entry, Mapping) or not isinstance(entry.get("years"), Mapping):
        raise ConfigError(f"wave_years.{cohort}.years is not configured")
    table: dict[int, int] = {}
    for key, year in entry["years"].items():
        try:
            wave = int(str(key))
        except ValueError as error:
            raise ConfigError(f"wave_years.{cohort}.years key {key!r} is not a wave") from error
        table[wave] = int(year)
    return table


def resolve_survey_year(
    frame: pd.DataFrame,
    mapping: Mapping[str, Any],
    cohort: str,
    wave: int,
) -> SurveyYearResult:
    """Resolve the survey year of one wave using the merged profile rules.

    The first candidate column present in ``frame`` is used. Reported years
    that are missing, non-integer or outside ``survey_year.valid_range`` are
    NA under ``fallback: none``. Under ``fallback: per_value_wave_years`` each
    such row takes the year from ``wave_years``; with ``candidates: null``
    every row takes the table year.

    Raises
    ------
    ConfigError
        If the cohort is not configured, the fallback is unknown, or the
        fallback table has no entry for ``wave``.
    """
    section = mapping.get("survey_year") or {}
    spec = (section.get("cohorts") or {}).get(cohort)
    if not isinstance(spec, Mapping):
        raise ConfigError(f"survey_year.cohorts.{cohort} is not configured")
    bounds = _parse_year_range(section.get("valid_range"))
    candidates = spec.get("candidates") or []
    fallback = spec.get("fallback", _FALLBACK_NONE)

    fallback_year: int | None = None
    if fallback == _FALLBACK_WAVE_YEARS:
        table = wave_year_table(mapping, cohort)
        if int(wave) not in table:
            raise ConfigError(f"wave_years.{cohort}.years has no entry for wave {wave}")
        fallback_year = table[int(wave)]
    elif fallback != _FALLBACK_NONE:
        raise ConfigError(f"survey_year.cohorts.{cohort}.fallback {fallback!r} is not supported")
    if not candidates and fallback_year is None:
        raise ConfigError(f"survey_year.cohorts.{cohort} needs candidates or a wave_years fallback")

    source_column = next(
        (
            column
            for column in (wave_column(template, wave) for template in candidates)
            if column in frame.columns
        ),
        None,
    )

    years: list[Any] = []
    sources: list[Any] = []
    reasons: list[Any] = []
    raw_values = frame[source_column].tolist() if source_column is not None else [None] * len(frame)
    for raw in raw_values:
        if source_column is None:
            year, reason = None, ("no_candidate_column" if candidates else None)
        else:
            year, reason = _parse_year(raw, bounds)
        if year is not None:
            years.append(year)
            sources.append("reported")
            reasons.append(pd.NA)
        elif fallback_year is not None:
            years.append(fallback_year)
            sources.append("wave_years")
            reasons.append(pd.NA)
        else:
            years.append(pd.NA)
            sources.append(pd.NA)
            reasons.append(reason if reason is not None else pd.NA)

    index = frame.index
    return SurveyYearResult(
        pd.Series(years, index=index, dtype="Int64", name="survey_year"),
        pd.Series(sources, index=index, dtype="string", name="survey_year_source"),
        pd.Series(reasons, index=index, dtype="string", name="__missing_reason"),
        source_column,
    )


def construct_interview_date(
    frame: pd.DataFrame,
    mapping: Mapping[str, Any],
    cohort: str,
    wave: int,
    *,
    baseline: bool = False,
) -> InterviewDateResult:
    """Build interview dates from year and month columns plus a fixed day.

    ``scalar_date`` reproduces A1: each component is truncated with ``int()``
    before the date is built. ``to_datetime_coerce`` accepts only integer-valued
    components and coerces impossible dates to NaT. ``baseline=True`` selects
    ``baseline_constructor`` when configured.

    Raises
    ------
    ConfigError
        If the cohort has no ``interview_date`` entry or an unknown constructor.
    QualityError
        If a configured year or month column is absent from ``frame``.
    """
    spec = (mapping.get("interview_date") or {}).get(cohort)
    if not isinstance(spec, Mapping):
        raise ConfigError(f"interview_date.{cohort} is not configured")
    constructor = spec.get("constructor")
    if baseline and spec.get("baseline_constructor"):
        constructor = spec["baseline_constructor"]
    if constructor not in {_SCALAR_DATE, _TO_DATETIME_COERCE}:
        raise ConfigError(f"interview_date.{cohort}.constructor {constructor!r} is not supported")
    day = int(spec.get("day", _DEFAULT_DAY))
    year_column = wave_column(spec["year"], wave)
    month_column = wave_column(spec["month"], wave)
    absent = [column for column in (year_column, month_column) if column not in frame.columns]
    if absent:
        raise QualityError(f"interview_date.{cohort}: required column(s) {absent} not found")

    dates: list[Any] = []
    reasons: list[Any] = []
    for raw_year, raw_month in zip(
        frame[year_column].tolist(), frame[month_column].tolist(), strict=True
    ):
        year, year_reason = _parse_number(raw_year)
        month, month_reason = _parse_number(raw_month)
        reason = year_reason or month_reason
        if reason is not None:
            dates.append(pd.NaT)
            reasons.append(reason)
            continue
        if constructor == _SCALAR_DATE or (year.is_integer() and month.is_integer()):
            components = (int(year), int(month))
        else:
            dates.append(pd.NaT)
            reasons.append("invalid_value")
            continue
        try:
            dates.append(pd.Timestamp(year=components[0], month=components[1], day=day))
            reasons.append(pd.NA)
        except (ValueError, OverflowError):
            dates.append(pd.NaT)
            reasons.append("invalid_date")

    index = frame.index
    return InterviewDateResult(
        pd.Series(dates, index=index, dtype="datetime64[ns]", name="interview_date"),
        pd.Series(reasons, index=index, dtype="string", name="__missing_reason"),
        year_column,
        month_column,
        constructor,
    )


def observed_status_waves(columns: Iterable[str], template: str) -> tuple[int, ...]:
    """Return waves whose status column (e.g. ``r{wave}iwstat``) exists.

    A file prefix such as ``core.`` in ``template`` is ignored.
    """
    column_template = _strip_file_prefix(template)
    if _WAVE_PLACEHOLDER not in column_template:
        raise ConfigError(f"Status template {template!r} has no {_WAVE_PLACEHOLDER}")
    pattern = re.compile(
        "^"
        + re.escape(column_template).replace(re.escape(_WAVE_PLACEHOLDER), "([1-9][0-9]*)")
        + "$"
    )
    waves = {int(match.group(1)) for column in columns if (match := pattern.match(column))}
    return tuple(sorted(waves))


def check_status_waves(
    mapping: Mapping[str, Any],
    cohort: str,
    observed_waves: Iterable[int],
    status_variable: str = "wave_interview_status",
) -> None:
    """Check file status waves against configured status waves and year table.

    Every observed wave must be a configured status wave and vice versa. When
    the cohort has a ``wave_years`` table, its waves must equal the observed
    waves too.

    Raises
    ------
    ConfigError
        If the status variable is not configured for the cohort.
    QualityError
        If any of the wave sets differ.
    """
    variable = (mapping.get("variables") or {}).get(status_variable) or {}
    spec = (variable.get("cohorts") or {}).get(cohort)
    if not isinstance(spec, Mapping) or spec.get("waves") is None:
        raise ConfigError(f"variables.{status_variable}.cohorts.{cohort}.waves is not configured")
    observed = {int(wave) for wave in observed_waves}
    problems = _set_differences("status waves", observed, {int(w) for w in spec["waves"]})
    if cohort in (mapping.get("wave_years") or {}):
        problems += _set_differences("wave_years", observed, set(wave_year_table(mapping, cohort)))
    if problems:
        raise QualityError(f"{cohort} wave check failed: {'; '.join(problems)}")


def _set_differences(label: str, observed: set[int], configured: set[int]) -> list[str]:
    """Describe differences between observed and configured wave sets."""
    problems = []
    if observed - configured:
        problems.append(f"waves {sorted(observed - configured)} in file but not in {label}")
    if configured - observed:
        problems.append(f"waves {sorted(configured - observed)} in {label} but not in file")
    return problems


def _strip_file_prefix(template: str) -> str:
    """Drop a ``file.`` prefix that precedes the wave placeholder."""
    head, separator, tail = template.partition(".")
    if separator and _WAVE_PLACEHOLDER not in head:
        return tail
    return template


def _parse_year_range(valid_range: Any) -> tuple[int, int] | None:
    """Validate an optional inclusive survey-year range."""
    if valid_range is None:
        return None
    if (
        not isinstance(valid_range, (list, tuple))
        or len(valid_range) != 2
        or not all(isinstance(b, Real) and not isinstance(b, bool) for b in valid_range)
        or valid_range[0] > valid_range[1]
    ):
        raise ConfigError("survey_year.valid_range must be two ordered numbers")
    return int(valid_range[0]), int(valid_range[1])


def _parse_year(raw: Any, bounds: tuple[int, int] | None) -> tuple[int | None, str | None]:
    """Parse one reported year, returning the year or an unusable-value reason."""
    number, reason = _parse_number(raw)
    if reason is not None:
        return None, reason
    if not number.is_integer():
        return None, "invalid_value"
    year = int(number)
    if bounds is not None and not bounds[0] <= year <= bounds[1]:
        return None, "out_of_range"
    return year, None


def _parse_number(raw: Any) -> tuple[float | None, str | None]:
    """Parse a finite number without treating missing tokens as numbers."""
    if isinstance(raw, bool):
        return None, "invalid_value"
    if isinstance(raw, str):
        stripped = raw.strip()
        if _EXTENDED_MISSING.fullmatch(stripped):
            return None, "extended_missing"
        try:
            number = float(stripped)
        except ValueError:
            return None, "invalid_value"
    elif isinstance(raw, Real):
        number = float(raw)
    else:
        try:
            if raw is None or pd.isna(raw):
                return None, "system_missing"
        except (TypeError, ValueError):
            pass
        return None, "invalid_value"
    if math.isnan(number):
        return None, "system_missing"
    if not math.isfinite(number):
        return None, "invalid_value"
    return number, None
