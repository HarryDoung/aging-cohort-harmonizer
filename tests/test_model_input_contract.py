"""Synthetic tests for B model input contracts."""

import pandas as pd

from validation.check_model_input_contract import (
    INTERVAL_REQUIRED,
    PERSON_REQUIRED,
    check_b_contract,
    render_report,
)


def test_b_contract_passes_complete_synthetic_tables():
    person = pd.DataFrame({column: [1] for column in PERSON_REQUIRED})
    intervals = pd.DataFrame({column: [1] for column in INTERVAL_REQUIRED})
    person["cohort"] = "HRS"
    person["id"] = "p1"
    intervals["cohort"] = "HRS"
    intervals["id"] = "p1"
    intervals["interval"] = 1

    result = check_b_contract(person, intervals)

    assert result == {"person": [], "person_wave": []}
    assert "PASS" in render_report(result)


def test_b_contract_reports_missing_columns_without_data_values():
    result = check_b_contract(
        pd.DataFrame({"cohort": ["HRS"], "id": ["p1"]}),
        pd.DataFrame({"cohort": ["HRS"], "id": ["p1"], "interval": [1]}),
    )

    assert result["person"]
    assert result["person_wave"]
    assert "p1" not in render_report(result)


def test_b_contract_reports_duplicate_keys():
    person = pd.DataFrame({column: [1, 1] for column in PERSON_REQUIRED})
    intervals = pd.DataFrame({column: [1, 1] for column in INTERVAL_REQUIRED})
    person["cohort"] = "HRS"
    person["id"] = "p1"
    intervals["cohort"] = "HRS"
    intervals["id"] = "p1"
    intervals["interval"] = 1

    result = check_b_contract(person, intervals)

    assert "duplicate_key:cohort,id" in result["person"]
    assert "duplicate_key:cohort,id,interval" in result["person_wave"]
