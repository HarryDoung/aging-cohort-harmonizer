"""Test the A1 outcome fitter inputs with hand-built longitudinal rows."""

import pandas as pd

from validation.check_a1_outcomes import _cif_inputs, build_survival_inputs


def test_cif_uses_frozen_numeric_sort_order_without_changing_export_ids():
    survival = pd.DataFrame({"pid": ["10", "2"]})

    assert _cif_inputs(survival).sort_values("pid")["pid"].tolist() == [2, 10]
    assert survival["pid"].tolist() == ["10", "2"]


def test_survival_uses_harmonized_baseline_followup_and_death_dates():
    waves = pd.DataFrame(
        {
            "cohort": ["KLoSA"] * 4,
            "person_id": pd.Series(["KLoSA|001", "KLoSA|002"] * 2, dtype="string"),
            "wave": [1, 1, 2, 2],
            "interview_date": pd.to_datetime(
                ["2006-01-15", "2006-01-15", "2008-01-15", "2008-01-15"]
            ),
            "baseline_date": pd.to_datetime(["2006-01-15", None, None, None]),
            "death_date": pd.to_datetime(["2007-01-15", "2007-01-15", None, None]),
            "death_event": [True, False, False, False],
            "a1_adl_count": [0, 0, 1, 0],
            "a1_iadl_count": pd.array([0, 0, pd.NA, 1], dtype="Float64"),
            "age": [70, 71, None, None],
            "female": pd.array([True, False, pd.NA, pd.NA], dtype="boolean"),
            "education_group": [1, 2, None, None],
            "rural": [0, 1, None, None],
            "partnered": [1, 0, None, None],
            "income_log2": [5, 6, None, None],
        }
    )
    assigned = pd.DataFrame({"pid": ["002", "001"], "class_id": [2, 1]})

    result = build_survival_inputs(waves, assigned)

    assert result["pid"].tolist() == ["002", "001"]
    assert result["class_id"].tolist() == [2, 1]
    assert result["death_event"].tolist() == [0, 1]
    assert result["last_interview_date"].eq(pd.Timestamp("2008-01-15")).all()
    assert result["r2adlwb"].tolist() == [0.0, 1.0]
    assert result["r2iadlb"].iloc[0] == 1.0
    assert pd.isna(result["r2iadlb"].iloc[1])
    assert pd.isna(result["death_time_years"].iloc[0])
    assert result["death_time_years"].iloc[1] == 365 / 365.25
