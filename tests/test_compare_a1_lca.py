from __future__ import annotations

import pandas as pd
import pytest

from validation.compare_a1_lca import compare_a1_tables


def _write_tables(path, *, changed=False):
    path.mkdir()
    pd.DataFrame(
        {
            "classes": [2, 3],
            "n": [100, 100],
            "AIC": [10.0, 11.0],
            "BIC": [12.0, 13.0],
            "entropy": [0.8, 0.7],
            "min_assigned_class_share": [0.4, 0.2],
        }
    ).to_csv(path / "lca_model_selection.csv", index=False)
    pd.DataFrame(
        {
            "class_id": [1, 2],
            "n": [60, 40 if not changed else 39],
            "age_mean": [65.0, 70.0],
        }
    ).to_csv(path / "class_profile.csv", index=False)
    pd.DataFrame(
        {
            "feature": ["adl", "adl"],
            "category_code": [0, 1],
            "class_id": [1, 1],
            "conditional_probability": [0.8, 0.2 if not changed else 0.25],
        }
    ).to_csv(path / "lca_feature_probabilities.csv", index=False)


def test_a1_lca_comparison_reports_table_and_suppresses_small_cells(tmp_path):
    reference = tmp_path / "reference"
    candidate = tmp_path / "candidate"
    _write_tables(reference)
    _write_tables(candidate, changed=True)

    issues = compare_a1_tables(reference, candidate)

    assert set(issues["table"]) == {"class_profile", "lca_feature_probabilities"}
    assert set(issues["variable"]) == {"n", "conditional_probability"}


def test_a1_lca_comparison_lists_all_missing_tables(tmp_path):
    with pytest.raises(FileNotFoundError, match="lca_model_selection.csv") as error:
        compare_a1_tables(tmp_path / "reference", tmp_path / "candidate")

    message = str(error.value)
    assert "class_profile.csv" in message
    assert "lca_feature_probabilities.csv" in message
