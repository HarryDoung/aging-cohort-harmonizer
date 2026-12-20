"""Regression tests for A1-specific ADL/IADL comparison fields."""

import pandas as pd

from validation.compare_a1_v1 import compare_baseline_characteristics


def test_a1_specific_adl_iadl_fields_are_compared():
    frozen = pd.DataFrame(
        {
            "pid": ["001"],
            "diabetes": [1],
            "r1hibpe": [0],
            "r1hearte": [1],
            "r1stroke": [0],
            "adl_count": [2],
            "iadl_count": [1],
        }
    )
    harmonized = pd.DataFrame(
        {
            "pid": ["001"],
            "diabetes_self_report": [1],
            "hypertension": [0],
            "heart_disease": [1],
            "stroke": [0],
            "a1_adl_count": [2],
            "a1_iadl_count": [1],
        }
    )
    mapped = {
        "diabetes_self_report",
        "hypertension",
        "heart_disease",
        "stroke",
        "a1_adl_count",
        "a1_iadl_count",
    }

    result = compare_baseline_characteristics(frozen, harmonized, mapped)

    assert "adl_count" in result.attrs["assessed_variables"]
    assert "iadl_count" in result.attrs["assessed_variables"]
    assert "adl_count" not in result.attrs["not_assessed"]
    assert "iadl_count" not in result.attrs["not_assessed"]
    assert result.attrs["agreement"]["adl_count"] == {"compared": 1, "matched": 1}
    assert result.attrs["agreement"]["iadl_count"] == {"compared": 1, "matched": 1}
