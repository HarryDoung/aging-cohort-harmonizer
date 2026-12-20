"""Normalize declared missing codes while preserving their reasons."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from numbers import Real
from typing import Any

import pandas as pd

from aging_cohort_harmonizer.errors import ConfigError, QualityError

_EXTENDED_MISSING = re.compile(r"^\.?[a-z]$", re.IGNORECASE)
_COMMON_POSITIVE_SENTINEL = re.compile(r"^9{1,5}[789]$")
_PENDING = "pending_codebook_review"


@dataclass(frozen=True)
class MissingAudit:
    """Frequency-free audit summary for one source variable.

    Attributes
    ----------
    status
        ``pending_review`` or ``normalized``.
    observed_missing_codes
        Distinct missing-code representations found, without counts.
    system_missing_present
        Whether system missing values occurred.
    """

    status: str
    observed_missing_codes: tuple[str, ...]
    system_missing_present: bool


@dataclass(frozen=True)
class MissingNormalization:
    """Normalized values, reason labels, and audit metadata for a source series."""

    values: pd.Series | None
    missing_reason: pd.Series | None
    audit: MissingAudit


def normalize_missing(
    values: pd.Series,
    missing: Any,
    valid_range: Any = None,
    variable_name: str = "<unnamed>",
    allow_negative: bool = False,
    metadata_missing_codes: Iterable[Any] | None = None,
) -> MissingNormalization:
    """Normalize reviewed missing codes and retain an auditable reason per row.

    Parameters
    ----------
    values
        Source variable values, potentially containing Stata extended missing
        strings such as ``.d`` and ``.r``.
    missing
        ``pending_codebook_review`` or a mapping with ``codes`` from source
        representations to reason labels. A plain code-to-reason mapping is also
        accepted.
    valid_range
        Two-element inclusive numeric range, ``None``, or
        ``pending_codebook_review``.
    variable_name
        Public harmonized or source variable name used in quality errors.
    allow_negative
        Explicitly allow negative numeric values when no reviewed missing-code
        mapping declares them as sentinels.
    metadata_missing_codes
        User-missing codes from the Stata reader metadata. This disambiguates an
        undotted letter such as ``d`` from an ordinary string response.

    Returns
    -------
    MissingNormalization
        Pending definitions return audit metadata and no normalized output.
        Reviewed definitions return nullable numeric values and a parallel
        ``missing_reason`` series.

    Raises
    ------
    ConfigError
        If a reviewed missing-code or range definition is malformed.
    QualityError
        If an undeclared Stata extended missing or negative sentinel is found.
    """
    if not isinstance(values, pd.Series):
        raise ConfigError(f"{variable_name}: missing normalization expects a pandas Series")

    code_reasons, is_pending = _parse_missing_config(missing, variable_name)
    valid_bounds, range_pending = _parse_valid_range(valid_range, variable_name)
    metadata_codes = {_code_key(code) for code in (metadata_missing_codes or [])}
    observed_codes, has_system_missing = _observed_missing_codes(values, metadata_codes)
    audit_only = is_pending or range_pending
    if audit_only:
        return MissingNormalization(
            None,
            None,
            MissingAudit("pending_review", tuple(observed_codes), has_system_missing),
        )

    normalized_values: list[Any] = []
    reasons: list[Any] = []
    declared_keys = {_code_key(code): reason for code, reason in code_reasons.items()}
    recognized_codes: set[str] = set()
    unknown_extended: set[str] = set()
    unknown_negative: set[str] = set()
    unknown_positive: set[str] = set()

    for value in values.tolist():
        if _is_missing(value):
            normalized_values.append(pd.NA)
            reasons.append("system_missing")
            continue

        code_key = _code_key(value)
        is_letter_code = isinstance(value, str) and _EXTENDED_MISSING.fullmatch(value.strip())
        code_is_confirmed = not is_letter_code or _is_extended_missing(value, metadata_codes)
        if code_key in declared_keys and code_is_confirmed:
            recognized_codes.add(code_key)
            normalized_values.append(pd.NA)
            reasons.append(declared_keys[code_key])
            continue

        if code_key in declared_keys and not code_is_confirmed:
            normalized_values.append(pd.NA)
            reasons.append("invalid_value")
            continue

        if _is_extended_missing(value, metadata_codes):
            unknown_extended.add(_canonical_extended_code(value))
            normalized_values.append(pd.NA)
            reasons.append(pd.NA)
            continue

        numeric = _to_number(value)
        if numeric is None:
            normalized_values.append(pd.NA)
            reasons.append("invalid_value")
            continue

        negative_sentinel = numeric < 0 and not allow_negative
        if negative_sentinel:
            unknown_negative.add(_code_key(numeric))
            normalized_values.append(pd.NA)
            reasons.append(pd.NA)
        elif valid_bounds is not None and not valid_bounds[0] <= numeric <= valid_bounds[1]:
            if numeric > 0 and is_common_sentinel(numeric):
                unknown_positive.add(_code_key(numeric))
                normalized_values.append(pd.NA)
                reasons.append(pd.NA)
            else:
                normalized_values.append(pd.NA)
                reasons.append("invalid_value")
        else:
            normalized_values.append(numeric)
            reasons.append(pd.NA)

    if unknown_extended or unknown_negative or unknown_positive:
        details = []
        if unknown_extended:
            details.append(f"undeclared Stata extended missing code(s) {sorted(unknown_extended)}")
        if unknown_negative:
            details.append(f"undeclared negative value(s) {sorted(unknown_negative)}")
        if unknown_positive:
            details.append(f"undeclared positive sentinel code(s) {sorted(unknown_positive)}")
        raise QualityError(
            f"{variable_name}: {'; '.join(details)}; "
            "review the missing-code mapping before standardization"
        )

    return MissingNormalization(
        pd.Series(normalized_values, index=values.index, dtype="Float64", name=values.name),
        pd.Series(reasons, index=values.index, dtype="string", name="__missing_reason"),
        MissingAudit("normalized", tuple(sorted(recognized_codes)), has_system_missing),
    )


def _parse_missing_config(missing: Any, variable_name: str) -> tuple[dict[Any, str], bool]:
    """Validate the missing-code section and return code-to-reason pairs."""
    if missing == _PENDING:
        return {}, True
    if missing is None:
        return {}, False
    if not isinstance(missing, dict):
        raise ConfigError(f"{variable_name}: missing must be a mapping, null, or pending status")

    status = missing.get("status")
    if status == _PENDING:
        return {}, True
    codes = missing.get("codes", missing)
    if not isinstance(codes, dict):
        raise ConfigError(f"{variable_name}: missing.codes must be a mapping")
    codes = {key: value for key, value in codes.items() if key != "status"}
    if any(not isinstance(reason, str) or not reason for reason in codes.values()):
        raise ConfigError(f"{variable_name}: each missing code needs a non-empty reason label")
    return codes, False


def _parse_valid_range(
    valid_range: Any, variable_name: str
) -> tuple[tuple[float, float] | None, bool]:
    """Validate an optional inclusive numeric range."""
    if valid_range == _PENDING:
        return None, True
    if valid_range is None:
        return None, False
    if (
        not isinstance(valid_range, (list, tuple))
        or len(valid_range) != 2
        or not all(isinstance(bound, Real) and math.isfinite(float(bound)) for bound in valid_range)
        or float(valid_range[0]) > float(valid_range[1])
    ):
        raise ConfigError(f"{variable_name}: valid_range must be two ordered finite numbers")
    return (float(valid_range[0]), float(valid_range[1])), False


def _observed_missing_codes(values: pd.Series, metadata_codes: set[str]) -> tuple[list[str], bool]:
    """Collect distinct special-missing representations without frequencies."""
    observed: set[str] = set()
    system_missing = False
    for value in values.tolist():
        if _is_missing(value):
            system_missing = True
        elif _is_extended_missing(value, metadata_codes):
            observed.add(_canonical_extended_code(value))
        elif isinstance(value, Real) and not isinstance(value, bool):
            number = float(value)
            if math.isfinite(number) and number < 0 and number.is_integer():
                observed.add(_code_key(number))
    return sorted(observed), system_missing


def _is_extended_missing(value: Any, metadata_codes: set[str]) -> bool:
    """Distinguish dotted Stata tokens and metadata-confirmed undotted codes."""
    if not isinstance(value, str):
        return False
    stripped = value.strip()
    if not _EXTENDED_MISSING.fullmatch(stripped):
        return False
    return stripped.startswith(".") or _canonical_extended_code(stripped) in metadata_codes


def _code_key(value: Any) -> str:
    """Canonicalize numeric and Stata extended-missing code representations."""
    if isinstance(value, str):
        stripped = value.strip()
        if _EXTENDED_MISSING.fullmatch(stripped):
            return _canonical_extended_code(stripped)
        numeric = _to_number(stripped)
        if numeric is not None and numeric.is_integer():
            return str(int(numeric))
        return stripped
    if isinstance(value, Real) and not isinstance(value, bool):
        numeric = float(value)
        if math.isfinite(numeric) and numeric.is_integer():
            return str(int(numeric))
    return str(value).strip()


def _canonical_extended_code(value: str) -> str:
    """Normalize Stata's dotted and undotted letters to a dotted code."""
    return f".{value.strip().lstrip('.').lower()}"


def is_common_sentinel(value: Any) -> bool:
    """Return whether an integer matches a common survey sentinel pattern.

    Negative sentinels include -1 through -9 and repeated-nine patterns such as
    -99 or -999. Positive sentinels include repeated-nine endings such as 97–99,
    997–999, and their longer counterparts.
    """
    numeric = _to_number(value)
    if numeric is None or not numeric.is_integer():
        return False
    integer = int(numeric)
    if integer < 0:
        magnitude = str(abs(integer))
        return len(magnitude) == 1 or bool(_COMMON_POSITIVE_SENTINEL.fullmatch(magnitude))
    if integer > 0:
        return bool(_COMMON_POSITIVE_SENTINEL.fullmatch(str(integer)))
    return False


def _is_missing(value: Any) -> bool:
    """Return true for pandas, NumPy, and Python scalar missing values."""
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _to_number(value: Any) -> float | None:
    """Parse finite numeric values without converting missing tokens to numbers."""
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, Real):
        numeric = float(value)
        return numeric if math.isfinite(numeric) else None
    if isinstance(value, str):
        try:
            numeric = float(value.strip())
        except ValueError:
            return None
        return numeric if math.isfinite(numeric) else None
    return None
