"""Synthetic tests for aggregate model-result comparisons."""

from pathlib import Path

import pandas as pd
import pytest

from validation.compare_aggregate_tables import compare_tables, report_markdown


def test_aggregate_comparison_matches_numeric_values_with_tolerance():
    reference = pd.DataFrame({"outcome": ["death"], "estimate": [1.0], "ci_low": [0.8]})
    candidate = pd.DataFrame({"outcome": ["death"], "estimate": [1.000001], "ci_low": [0.8]})

    issues = compare_tables(reference, candidate, keys=["outcome"], tolerance=1e-5)

    assert issues.empty


def test_aggregate_comparison_detects_missing_and_value_mismatch():
    reference = pd.DataFrame({"outcome": ["death", "adl"], "estimate": [1.0, 2.0], "p": [0.2, 0.1]})
    candidate = pd.DataFrame(
        {"outcome": ["death", "composite"], "estimate": [1.2, 2.0], "p": [0.2, 0.1]}
    )

    issues = compare_tables(reference, candidate, keys=["outcome"])

    assert set(map(tuple, issues.to_records(index=False))) == {
        ("row_left_only", "__row__"),
        ("row_right_only", "__row__"),
        ("value_mismatch", "estimate"),
    }


def test_aggregate_report_suppresses_small_cells():
    issues = pd.DataFrame({"issue": ["value_mismatch"] * 2, "variable": ["estimate"] * 2})

    report = report_markdown(
        Path("reference.csv"),
        Path("candidate.csv"),
        issues,
        threshold=5,
    )

    assert "<5" in report
    assert "reference.csv" in report


def test_aggregate_comparison_rejects_duplicate_keys():
    reference = pd.DataFrame({"outcome": ["death", "death"], "estimate": [1.0, 1.1]})
    candidate = pd.DataFrame({"outcome": ["death"], "estimate": [1.0]})

    with pytest.raises(ValueError, match="keys must be unique"):
        compare_tables(reference, candidate, keys=["outcome"])
