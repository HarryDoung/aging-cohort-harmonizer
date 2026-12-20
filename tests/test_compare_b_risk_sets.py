"""Synthetic checks for the standalone B_v1 sequence and risk-set audit."""

import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from validation.compare_b_risk_sets import (
    INTERVAL_KEY,
    INTERVAL_VALUES,
    PERSON_KEY,
    PERSON_VALUES,
    compare_section,
    summarize_group_transitions,
)


def test_equal_row_counts_do_not_hide_different_members_or_events():
    frozen = pd.DataFrame({"id": ["001", "002"], "event": [0, 1]})
    candidate = pd.DataFrame({"id": ["001", "003"], "event": [1, 0]})

    assert compare_section(frozen, candidate, ["id"], ["event"]) == [
        "- Reference-only rows: <5",
        "- Candidate-only rows: <5",
        "- event / value mismatch: <5",
    ]
    assert (
        "Not assessed" in compare_section(frozen.iloc[:0], candidate.iloc[:0], ["id"], ["event"])[0]
    )


def test_group_diagnosis_reports_only_fixed_categories_and_suppresses_small_cells():
    frozen = pd.DataFrame(
        {"id": [str(key) for key in range(7)], "group": ["old private label"] * 6 + ["DM->CVD"]}
    )
    candidate = frozen.assign(group=["DM+CVD same wave"] * 5 + ["DM->CVD", None])

    assert summarize_group_transitions(frozen, candidate, ["id"]) == [
        "- DM first → Missing: <5",
        "- Other label → DM first: <5",
        "- Other label → Same wave: 5",
    ]


def test_risk_set_cli_uses_frozen_rules_on_both_inputs(tmp_path):
    pytest.importorskip("scipy")
    pytest.importorskip("statsmodels.api")
    person = pd.DataFrame({column: [1, 1] for column in PERSON_KEY + PERSON_VALUES})
    person = person.assign(
        cohort=["MHAS", "HRS"],
        id=["0001", "0002"],
        group="DM->CVD",
        adl_at_onset=0,
        death_followup_end_wave=8,
        onset_year=2000,
        sex=0,
        education=2,
        household_id="0123",
        hypertension_pre_onset=0,
        bmi_pre_onset=24.0,
        smoking_pre_onset=0,
    )
    intervals = pd.DataFrame({column: [1, 1] for column in INTERVAL_KEY + INTERVAL_VALUES})
    intervals = intervals.assign(
        cohort=person["cohort"],
        id=person["id"],
        group=person["group"],
        adl_followup_valid=True,
        adl_available_wave=True,
        wave=4,
        year=2002,
        event_death=0,
        interval_years=2,
    )

    frozen_root = tmp_path / "frozen"
    frozen_person = frozen_root / "derived/person/cmm_person_level.csv"
    frozen_intervals = frozen_root / "derived/person_wave/cmm_person_wave.csv"
    candidate_person = tmp_path / "person.csv"
    candidate_intervals = tmp_path / "intervals.csv"
    for path, frame in (
        (frozen_person, person),
        (frozen_intervals, intervals),
        (candidate_person, person.iloc[:1]),
        (candidate_intervals, intervals.iloc[:1]),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index=False)

    report = tmp_path / "comparison.md"
    script = Path(__file__).resolve().parents[1] / "validation/compare_b_risk_sets.py"
    command = [
        sys.executable,
        str(script),
        "--frozen-dir",
        str(frozen_root),
        "--person",
        str(candidate_person),
        "--intervals",
        str(candidate_intervals),
        "--output",
        str(report),
        "--cohort",
        "MHAS",
    ]

    subprocess.run(command, check=True, cwd=tmp_path)
    assert report.read_text(encoding="utf-8").count("No discrepancies found") == 14

    intervals.iloc[:1].assign(event_adl=0, event_adl_or_death=0).to_csv(
        candidate_intervals, index=False
    )
    subprocess.run(command, check=True, cwd=tmp_path)
    result = report.read_text(encoding="utf-8")
    assert "## Group transitions in matched person rows" in result
    assert "## incident_core / event_adl\n- event_adl / value mismatch: <5" in result
    assert "## incident_core / event_death\n- No discrepancies found" in result
    assert "0001" not in result
    assert "HRS" not in result
