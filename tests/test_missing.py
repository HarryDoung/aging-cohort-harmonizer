"""Tests for source missing-code normalization and audit-only states."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from aging_cohort_harmonizer.errors import QualityError
from aging_cohort_harmonizer.missing import normalize_missing


def test_normalize_missing_preserves_declared_reasons() -> None:
    """Map declared sentinel codes to NA and retain a reason per row."""
    source = pd.Series([1, 0, -9, -8, np.nan], name="diabetes")
    missing = {
        "status": "reviewed",
        "codes": {-9: "dont_know", -8: "refused"},
    }

    result = normalize_missing(source, missing, [0, 1], "diabetes")

    assert result.values.iloc[:2].tolist() == [1.0, 0.0]
    assert result.values.iloc[2:].isna().all()
    assert result.missing_reason.iloc[:2].isna().all()
    assert result.missing_reason.iloc[2:].tolist() == [
        "dont_know",
        "refused",
        "system_missing",
    ]
    assert result.audit.observed_missing_codes == ("-8", "-9")
    assert result.audit.system_missing_present


@pytest.mark.parametrize("unknown_code", [-7, ".u"])
def test_normalize_missing_rejects_undeclared_sentinels(unknown_code) -> None:
    """Reject undeclared negative and Stata extended missing codes."""
    source = pd.Series([1, unknown_code], dtype="object")

    with pytest.raises(QualityError, match="undeclared"):
        normalize_missing(source, {"-9": "dont_know", ".d": "refused"}, [0, 1], "adl_count")


def test_normalize_missing_accepts_undotted_pyreadstat_extension() -> None:
    """Normalize pyreadstat's undotted extension letter to its Stata code."""
    result = normalize_missing(
        pd.Series([1.0, "d", 0.0]),
        {"status": "reviewed", "codes": {".d": "dont_know"}},
        [0, 1],
        "diabetes",
        metadata_missing_codes=["d"],
    )

    assert result.values.iloc[0] == 1.0
    assert pd.isna(result.values.iloc[1])
    assert result.values.iloc[2] == 0.0
    assert result.missing_reason.tolist() == [pd.NA, "dont_know", pd.NA]
    assert result.audit.observed_missing_codes == (".d",)


def test_undotted_letter_requires_metadata_or_mapping_confirmation() -> None:
    """Do not mistake an ordinary one-letter response for an extended missing."""
    unconfirmed = normalize_missing(
        pd.Series(["d"]),
        {"status": "reviewed", "codes": {".d": "dont_know"}},
        None,
        "letter_response",
    )
    confirmed = normalize_missing(
        pd.Series(["d"]),
        {"status": "reviewed", "codes": {".d": "dont_know"}},
        None,
        "letter_response",
        metadata_missing_codes=["d"],
    )

    assert unconfirmed.missing_reason.iloc[0] == "invalid_value"
    with_mapping_only = normalize_missing(
        pd.Series(["d"]),
        {"status": "reviewed", "codes": {".d": "dont_know"}},
        None,
        "letter_response",
    )
    assert confirmed.missing_reason.iloc[0] == "dont_know"
    assert with_mapping_only.missing_reason.iloc[0] == "invalid_value"


def test_undeclared_negative_sentinel_fails_without_valid_range() -> None:
    """Reject negative integer sentinels when a valid range is not configured."""
    with pytest.raises(QualityError, match="-9"):
        normalize_missing(
            pd.Series([42, -9]),
            {"status": "reviewed", "codes": {}},
            None,
            "income",
        )


def test_undeclared_negative_sentinel_fails_when_valid_range_includes_negatives() -> None:
    """Reject an undeclared negative sentinel even when negative values are in range."""
    with pytest.raises(QualityError, match="-9"):
        normalize_missing(
            pd.Series([-9, 2]),
            {"status": "reviewed", "codes": {}},
            [-20, 20],
            "change_score",
        )


@pytest.mark.parametrize("sentinel", [97, 98, 99, 997, 998, 999, 9997, 9998, 9999])
def test_undeclared_positive_sentinels_outside_range_fail(sentinel) -> None:
    """Reject common positive sentinels when they exceed the declared range."""
    with pytest.raises(QualityError, match=str(sentinel)):
        normalize_missing(
            pd.Series([1, sentinel]),
            {"status": "reviewed", "codes": {}},
            [0, 10],
            "binary_measure",
        )


def test_explicitly_allowed_negative_values_remain_numeric() -> None:
    """Permit meaningful negative values only when mapping explicitly allows them."""
    result = normalize_missing(
        pd.Series([-2.5, 0.0]),
        {"status": "reviewed", "codes": {}},
        None,
        "change_score",
        allow_negative=True,
    )

    assert result.values.tolist() == [-2.5, 0.0]


def test_negative_fraction_without_permission_fails() -> None:
    """Reject negative noninteger values unless the mapping explicitly allows them."""
    with pytest.raises(QualityError, match="undeclared negative value"):
        normalize_missing(
            pd.Series([-0.5]),
            {"status": "reviewed", "codes": {}},
            None,
            "change_score",
        )


def test_positive_sentinel_without_valid_range_remains_numeric() -> None:
    """Keep values such as 99 when no valid range establishes them as sentinels."""
    result = normalize_missing(
        pd.Series([99]),
        {"status": "reviewed", "codes": {}},
        None,
        "age",
    )

    assert result.values.iloc[0] == 99
    assert pd.isna(result.missing_reason.iloc[0])


def test_pending_definition_audits_codes_without_standardized_output() -> None:
    """T13: keep pending variables audit-only without standardized output or counts."""
    source = pd.Series([".r", -9, np.nan, 1], dtype="object")

    result = normalize_missing(
        source,
        "pending_codebook_review",
        "pending_codebook_review",
        "diabetes",
    )

    assert result.values is None
    assert result.missing_reason is None
    assert result.audit.status == "pending_review"
    assert result.audit.observed_missing_codes == ("-9", ".r")
    assert result.audit.system_missing_present


def test_out_of_range_values_are_marked_invalid_not_missing_sentinels() -> None:
    """Keep nonsentinel range violations distinct from declared missing codes."""
    result = normalize_missing(
        pd.Series([0, 1, 42]),
        {"status": "reviewed", "codes": {}},
        [0, 10],
        "binary_outcome",
    )

    assert result.values.iloc[:2].tolist() == [0.0, 1.0]
    assert pd.isna(result.values.iloc[2])
    assert result.missing_reason.iloc[:2].isna().all()
    assert result.missing_reason.iloc[2] == "invalid_value"
