"""Synthetic tests for B risk-set invariant checks."""

import subprocess
import sys
from pathlib import Path

import pandas as pd

from validation.check_b_risk_set_invariants import check_b_risk_set_invariants, render_report


def _tables():
    person = pd.DataFrame(
        {
            "cohort": ["HRS"],
            "id": ["p1"],
            "group": ["DM->CVD"],
            "onset_wave": [2],
            "entry_wave": [1],
            "death_wave": [4],
            "adl_event_wave": [3],
            "first_disease_history": ["incident"],
            "dm_onset_wave": [2],
            "hd_onset_wave": [4],
            "st_onset_wave": [float("nan")],
            "country": [float("nan")],
            "household_id": ["h1"],
            "death_followup_end_wave": [4],
        }
    )
    intervals = pd.DataFrame(
        {
            "cohort": ["HRS", "HRS"],
            "id": ["p1", "p1"],
            "group": ["DM->CVD", "DM->CVD"],
            "interval": [1, 2],
            "wave": [3, 4],
            "year": [2010, 2012],
            "interval_years": [2.0, 2.0],
            "event_adl": [0, 1],
            "event_death": [0, 0],
            "event_adl_or_death": [0, 1],
            "adl_followup_valid": [True, True],
            "adl_state": [0, 1],
        }
    )
    return person, intervals


def test_complete_synthetic_input_passes():
    person, intervals = _tables()
    result = check_b_risk_set_invariants(person, intervals)
    assert result == {"contract": [], "risk_set": []}
    assert "PASS" in render_report(result)


def test_group_mismatch_is_blocking():
    person, intervals = _tables()
    intervals.loc[0, "group"] = "CVD->DM"
    result = check_b_risk_set_invariants(person, intervals)
    assert "group_alignment_failed" in result["risk_set"]


def test_missing_onset_columns_is_reported_without_values():
    person, intervals = _tables()
    person = person.drop(columns=["first_disease_history", "st_onset_wave"])
    result = check_b_risk_set_invariants(person, intervals)
    report = render_report(result)
    assert "person_missing_columns" in report
    assert "p1" not in report


def test_nonpositive_interval_is_reported():
    person, intervals = _tables()
    intervals.loc[0, "interval_years"] = 0
    result = check_b_risk_set_invariants(person, intervals)
    assert "nonpositive_interval_years" in result["risk_set"]


def test_adl_then_death_is_valid_in_raw_intervals():
    person, intervals = _tables()
    intervals.loc[1, "event_death"] = 1
    result = check_b_risk_set_invariants(person, intervals)
    assert result == {"contract": [], "risk_set": []}


def test_interval_gaps_from_nonresponse_are_valid():
    person, intervals = _tables()
    intervals["interval"] = [2, 4]
    intervals["wave"] = [4, 6]
    intervals["year"] = [2012, 2016]
    intervals["interval_years"] = [2.0, 4.0]
    result = check_b_risk_set_invariants(person, intervals)
    assert result == {"contract": [], "risk_set": []}


def test_same_wave_at_entry_group_is_valid():
    person, intervals = _tables()
    person.loc[0, "group"] = "DM+CVD at entry (order unknown)"
    person.loc[0, "onset_wave"] = 1
    person.loc[0, "entry_wave"] = 1
    person.loc[0, "dm_onset_wave"] = 1
    person.loc[0, "hd_onset_wave"] = 1
    intervals["group"] = "DM+CVD at entry (order unknown)"
    result = check_b_risk_set_invariants(person, intervals)
    assert result == {"contract": [], "risk_set": []}


def test_share_requires_country_and_event_wave_consistency():
    person, intervals = _tables()
    person.loc[0, "cohort"] = "SHARE"
    intervals["cohort"] = "SHARE"
    person.loc[0, "adl_event_wave"] = 5
    intervals.loc[1, "event_adl"] = 1
    intervals.loc[1, "event_adl_or_death"] = 1
    result = check_b_risk_set_invariants(person, intervals)
    assert "person_missing_country_for_share" not in result["contract"]
    assert "adl_event_before_declared_event_wave" in result["risk_set"]


def test_cli_writes_status_only_report(tmp_path):
    person, intervals = _tables()
    person_path = tmp_path / "person.csv"
    interval_path = tmp_path / "intervals.csv"
    report_path = tmp_path / "report.md"
    person.to_csv(person_path, index=False)
    intervals.to_csv(interval_path, index=False)
    script = Path(__file__).resolve().parents[1] / "validation" / "check_b_risk_set_invariants.py"
    completed = subprocess.run(
        [
            sys.executable,
            str(script),
            "--person",
            str(person_path),
            "--person-wave",
            str(interval_path),
            "--output",
            str(report_path),
        ],
        check=False,
        cwd=script.parents[1],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0
    report = report_path.read_text(encoding="utf-8")
    assert "PASS" in report
    assert "p1" not in report


def test_preflight_cli_returns_machine_readable_status(tmp_path):
    person, intervals = _tables()
    person_path = tmp_path / "person.csv"
    interval_path = tmp_path / "intervals.csv"
    report_path = tmp_path / "preflight.md"
    person.to_csv(person_path, index=False)
    intervals.to_csv(interval_path, index=False)
    script = Path(__file__).resolve().parents[1] / "validation" / "run_b_preflight.py"
    completed = subprocess.run(
        [
            sys.executable,
            str(script),
            "--person",
            str(person_path),
            "--person-wave",
            str(interval_path),
            "--output",
            str(report_path),
        ],
        check=False,
        cwd=script.parents[1],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0
    report = report_path.read_text(encoding="utf-8")
    assert '"status": "pass"' in report
    assert "p1" not in report
