"""Derived outcome construction."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from numbers import Integral, Real
from typing import Any

import pandas as pd

from aging_cohort_harmonizer.errors import ConfigError, InputError, PendingReviewError
from aging_cohort_harmonizer.missing import _parse_valid_range, normalize_missing

_PENDING = "pending_codebook_review"
_REASON = "__missing_reason"


@dataclass(frozen=True)
class OutcomeColumn:
    """Row-aligned outcome values, missing reasons, and warning mask."""

    value: pd.Series
    missing_reason: pd.Series
    warning_mask: pd.Series


@dataclass(frozen=True)
class DeathDate:
    """Selected date, its source, and disagreement between valid dates."""

    date: pd.Series
    date_source: pd.Series
    date_conflict: pd.Series


def require_reviewed(
    var_cfg: Mapping[str, Any],
    cohort: str,
    profile: str,
    *,
    variable_name: str,
    require_death_codes: bool = False,
) -> None:
    """Validate the effective outcome rules in an already merged profile.

    Parameters
    ----------
    var_cfg
        Variable configuration, including overrides under cohorts.
    cohort, profile, variable_name
        Names used to resolve the configuration and identify errors.
    require_death_codes
        Require explicit codes for status-based mortality.

    Raises
    ------
    ConfigError
        If the cohort is undefined or a required field remains pending.
    """
    path = f"variables.{variable_name}.cohorts.{cohort}"
    cohort_cfg = var_cfg.get("cohorts", {}).get(cohort)
    if cohort_cfg is None:
        raise ConfigError(f"{profile}: {path} is not configured")
    for field in ("status", "missing", "valid_range", "death_codes"):
        value = cohort_cfg.get(field, var_cfg.get(field))
        if value == _PENDING or (isinstance(value, Mapping) and value.get("status") == _PENDING):
            raise PendingReviewError(f"{profile}: {path}.{field} is {_PENDING}")
    if require_death_codes:
        _status_codes(
            cohort_cfg.get("death_codes", var_cfg.get("death_codes")), f"{path}.death_codes"
        )


def apply_binary(
    values: pd.Series,
    reason: pd.Series | None = None,
    *,
    missing: Any = None,
    variable_name: str = "binary outcome",
    allow_negative: bool = False,
    legacy_missing: str | None = None,
    legacy_binary_rule: str | None = None,
) -> OutcomeColumn:
    """Apply reviewed binary normalization or the B_v1 CHARLS rule.

    Parameters
    ----------
    values, reason
        Source values or normalized values with aligned upstream reasons.
    missing, variable_name, allow_negative
        Missing-code configuration, diagnostic name and negative permission.
    legacy_missing, legacy_binary_rule
        B_v1 options. The compare_one_on_response rule preserves numeric
        disease history for a later comparison gated by interview status.

    Returns
    -------
    OutcomeColumn
        Nullable binary values or legacy numeric history, with the legacy
        path marked for downstream quality reporting.

    Raises
    ------
    ConfigError, InputError, QualityError
        For unresolved rules, unaligned indices or undeclared sentinel codes.
    """
    if legacy_missing is None and legacy_binary_rule is None:
        value, reasons = _normalize_numeric(values, missing, (0, 1), variable_name, allow_negative)
        warning = False
    elif legacy_missing == "coerce_all_to_na" and legacy_binary_rule in {
        "compare_one_on_response",
        "zero_one_or_na",
    }:
        # B's Stata read collapses extended missing values before numeric coercion.
        value, reasons = _coerce_legacy_numeric(values)
        warning = True
    else:
        raise ConfigError(f"{variable_name}: unsupported legacy binary rule")

    if legacy_binary_rule != "compare_one_on_response":
        invalid = value.notna() & ~value.isin([0, 1])
        value = value.mask(invalid).astype("Int64")
        reasons = reasons.mask(invalid, "invalid_value")
    return _outcome(value, reasons, pd.Series(warning, index=values.index), reason)


def apply_count_range(
    values: pd.Series,
    reason: pd.Series | None,
    valid_range: Any,
    *,
    warn_values: Sequence[int] = (),
    missing: Any = None,
    variable_name: str = "limitation count",
    allow_negative: bool = False,
    legacy_missing: str | None = None,
) -> OutcomeColumn:
    """Validate ADL or IADL counts and flag retained warning values.

    Parameters
    ----------
    values, reason
        Source or normalized counts and optional aligned upstream reasons.
    valid_range
        Reviewed inclusive bounds for integer counts.
    warn_values
        Values to retain and flag, such as KLoSA ADL 6 under B_v1.
    missing, variable_name, allow_negative
        Missing-code configuration, diagnostic name and negative permission
        for reviewed normalization.
    legacy_missing
        B_v1's coerce_all_to_na rule masks nonnumeric and out-of-range values
        without requiring a code-specific declaration.

    Returns
    -------
    OutcomeColumn
        Nullable integer counts with reasons and a warning mask.

    Raises
    ------
    ConfigError, InputError, QualityError
        For invalid bounds, unaligned indices or undeclared sentinel codes.
    """
    if valid_range is None:
        raise ConfigError(f"{variable_name}.valid_range: reviewed count bounds are required")
    if legacy_missing is None:
        value, reasons = _normalize_numeric(
            values, missing, valid_range, variable_name, allow_negative
        )
    elif legacy_missing == "coerce_all_to_na":
        bounds, pending = _parse_valid_range(valid_range, variable_name)
        if pending:
            raise ConfigError(f"{variable_name}.valid_range is {_PENDING}")
        if missing is not None:
            raise ConfigError(f"{variable_name}.missing must be null for legacy counts")
        value, reasons = _coerce_legacy_numeric(values)
        outside = value.notna() & ~value.between(*bounds)
        value = value.mask(outside)
        reasons = reasons.mask(outside, "invalid_value")
    else:
        raise ConfigError(f"{variable_name}: unsupported legacy count rule")
    fractional = value.notna() & value.mod(1).ne(0)
    value = value.mask(fractional).astype("Int64")
    reasons = reasons.mask(fractional, "invalid_value")
    return _outcome(value, reasons, value.isin(warn_values), reason)


def derive_any_limitation(count: pd.Series) -> pd.Series:
    """Return a nullable boolean for whether each normalized count exceeds zero."""
    return count.astype("Int64").gt(0).rename("any_limitation")


def structural_unavailable(index: pd.Index, status: str) -> OutcomeColumn:
    """Return missing values with a structural coverage reason.

    Raises
    ------
    ConfigError
        If status is neither structural_unavailable nor not_in_source.
    """
    if status not in {"structural_unavailable", "not_in_source"}:
        raise ConfigError("Expected structural_unavailable or not_in_source")
    return OutcomeColumn(
        pd.Series(pd.NA, index=index, dtype="Float64"),
        pd.Series(status, index=index, dtype="string", name=_REASON),
        pd.Series(False, index=index, name="warning_mask"),
    )


def derive_death_wave(
    status_wide: pd.DataFrame, waves: Sequence[int], death_codes: Sequence[int]
) -> pd.Series:
    """Return the earliest recorded death wave for each row as a nullable integer.

    Parameters
    ----------
    status_wide
        One row per person, with status columns named by integer wave numbers.
    waves
        Configured waves to examine. Only listed waves require a status column.
    death_codes
        Explicit numeric interview statuses identifying a death.

    Raises
    ------
    ConfigError, InputError
        If the wave or code configuration is invalid or a status column is absent
        or ambiguous.
    """
    ordered_waves = _ordered_waves(waves)
    codes = _status_codes(death_codes, "death_codes")
    absent = [wave for wave in ordered_waves if wave not in status_wide.columns]
    if absent:
        raise InputError(f"Missing interview status columns for waves {absent}")
    if status_wide.loc[:, ordered_waves].columns.has_duplicates:
        raise InputError("Interview status columns must be unique by wave")

    result = pd.Series(pd.NA, index=status_wide.index, dtype="Int64", name="death_wave")
    for wave in ordered_waves:
        is_death = pd.to_numeric(status_wide[wave], errors="coerce").isin(codes)
        result = result.mask(result.isna() & is_death, wave)
    return result


def death_followup_end_wave(cohort_cfg: Mapping[str, Any], waves: Sequence[int]) -> int:
    """Return the configured follow-up cap or the last configured status wave.

    The result is metadata for downstream risk-set construction.

    Raises
    ------
    ConfigError
        If configured waves are invalid or the cap is outside them.
    """
    ordered_waves = _ordered_waves(waves)
    cap = cohort_cfg.get("followup_cap_wave")
    if cap is None:
        return ordered_waves[-1]
    if isinstance(cap, bool) or not isinstance(cap, Integral) or cap not in ordered_waves:
        raise ConfigError("followup_cap_wave must be a configured status wave")
    return int(cap)


def make_death_date(year: pd.Series, month: pd.Series, *, day: int = 15) -> OutcomeColumn:
    """Build an A1 date candidate from aligned year and month columns.

    Returns
    -------
    OutcomeColumn
        Calendar dates at day and reasons for missing or invalid components.

    Raises
    ------
    ConfigError, InputError
        If day is invalid or the year and month indices differ.
    """
    _require_aligned(year, month)
    if isinstance(day, bool) or not isinstance(day, Integral) or not 1 <= day <= 31:
        raise ConfigError("death date day must be an integer from 1 to 31")
    numeric_year = pd.to_numeric(year, errors="coerce").astype("Float64")
    numeric_month = pd.to_numeric(month, errors="coerce").astype("Float64")
    valid_year = numeric_year.between(1, 9999) & numeric_year.mod(1).eq(0)
    valid_month = numeric_month.between(1, 12) & numeric_month.mod(1).eq(0)
    value = pd.to_datetime(
        {
            "year": numeric_year.where(valid_year, float("nan")).astype(float),
            "month": numeric_month.where(valid_month, float("nan")).astype(float),
            "day": day,
        },
        errors="coerce",
    )
    value = value.where(value.between(pd.Timestamp.min, pd.Timestamp.max))
    value = value.astype("datetime64[ns]").rename("death_date")

    year_reason, month_reason = _component_reasons(year), _component_reasons(month)
    month_extended = month_reason.eq("extended_missing").fillna(False)
    reasons = year_reason.fillna(month_reason).mask(month_extended, "extended_missing")
    reasons = reasons.mask(value.isna() & reasons.isna(), "invalid_value")
    return _outcome(value, reasons, pd.Series(False, index=year.index))


def resolve_death_date(
    core: pd.Series, eol: pd.Series, precedence: str = "eol_then_core"
) -> DeathDate:
    """Select a date from aligned candidates and flag disagreement.

    Returns
    -------
    DeathDate
        Chosen date, source label, and conflict mask.

    Raises
    ------
    ConfigError, InputError
        If precedence is unsupported or candidate indices differ.
    """
    _require_aligned(core, eol)
    if precedence != "eol_then_core":
        raise ConfigError(f"Unsupported death date precedence {precedence!r}")
    source = pd.Series(pd.NA, index=core.index, dtype="string", name="date_source")
    source = source.mask(core.notna(), "core").mask(eol.notna(), "eol")
    return DeathDate(
        eol.fillna(core).rename("death_date"),
        source,
        (core.notna() & eol.notna() & core.ne(eol)).rename("date_conflict"),
    )


def event_after_baseline_mask(death_date: pd.Series, baseline_date: pd.Series) -> pd.Series:
    """Flag deaths strictly after baseline in aligned datetime columns.

    Raises
    ------
    InputError
        If the column indices differ.
    """
    _require_aligned(death_date, baseline_date)
    return death_date.gt(baseline_date).rename("event_after_baseline")


def post_death_response_mask(
    status_long: pd.DataFrame, death_wave: pd.Series, respondent_codes: Sequence[int]
) -> pd.Series:
    """Flag responses occurring after each person's death wave.

    Parameters
    ----------
    status_long
        Long frame with wave and status columns.
    death_wave
        First recorded death wave for the person in each row, already aligned.
    respondent_codes
        Numeric codes identifying a completed response.

    Returns
    -------
    pandas.Series
        Boolean mask, false at the death wave and when death is unobserved.

    Raises
    ------
    ConfigError, InputError
        If codes are invalid or the inputs are incompatible.
    """
    _require_aligned(status_long, death_wave)
    if not {"wave", "status"}.issubset(status_long.columns):
        raise InputError("Long interview status requires wave and status columns")
    codes = _status_codes(respondent_codes, "respondent_codes")
    wave = pd.to_numeric(status_long["wave"], errors="coerce").astype("Float64")
    response = pd.to_numeric(status_long["status"], errors="coerce").isin(codes)
    later = wave.gt(death_wave).fillna(False)
    return (later & response).astype(bool).rename("post_death_response")


def _normalize_numeric(
    values: pd.Series, missing: Any, valid_range: Any, variable_name: str, allow_negative: bool
) -> tuple[pd.Series, pd.Series]:
    result = normalize_missing(values, missing, valid_range, variable_name, allow_negative)
    if result.values is None or result.missing_reason is None:
        field = "valid_range" if valid_range == _PENDING else "missing"
        raise ConfigError(f"{variable_name}.{field} is {_PENDING}")
    return result.values, result.missing_reason


def _component_reasons(values: pd.Series) -> pd.Series:
    tokens = values.astype("string").str.strip()
    reasons = pd.Series(pd.NA, index=values.index, dtype="string")
    reasons = reasons.mask(values.isna() | tokens.eq(".").fillna(False), "system_missing")
    extended = tokens.str.fullmatch(r"\.[a-z]", case=False, na=False)
    return reasons.mask(extended, "extended_missing")


def _coerce_legacy_numeric(values: pd.Series) -> tuple[pd.Series, pd.Series]:
    value = pd.to_numeric(values, errors="coerce").astype("Float64")
    reasons = _component_reasons(values)
    return value, reasons.mask(value.isna() & reasons.isna(), "invalid_value")


def _outcome(
    value: pd.Series,
    reasons: pd.Series,
    warning: pd.Series,
    upstream_reason: pd.Series | None = None,
) -> OutcomeColumn:
    if upstream_reason is not None:
        _require_aligned(value, upstream_reason)
        reasons = reasons.mask(
            value.isna() & upstream_reason.notna(), upstream_reason.astype("string")
        )
    return OutcomeColumn(value, reasons.rename(_REASON), warning.rename("warning_mask"))


def _require_aligned(left: pd.Series | pd.DataFrame, right: pd.Series) -> None:
    if not left.index.equals(right.index):
        raise InputError("Outcome inputs must have identical indices in row order")


def _ordered_waves(waves: Sequence[int]) -> list[int]:
    if not len(waves) or any(
        isinstance(wave, bool) or not isinstance(wave, Integral) or wave < 1 for wave in waves
    ):
        raise ConfigError("Status waves must be a non-empty sequence of positive integers")
    if len(set(waves)) != len(waves):
        raise ConfigError("Status waves must be unique")
    return sorted(waves)


def _status_codes(codes: Any, field: str) -> Sequence[int]:
    if (
        not isinstance(codes, (list, tuple))
        or not codes
        or any(
            isinstance(code, bool) or not isinstance(code, Real) or not math.isfinite(code)
            for code in codes
        )
    ):
        raise ConfigError(f"{field} requires explicit, finite numeric status codes")
    return codes
