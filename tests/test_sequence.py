"""Synthetic regression tests for B_v1 sequence and interval derivation."""

import pandas as pd
import pytest

from aging_cohort_harmonizer.errors import ConfigError, QualityError
from aging_cohort_harmonizer.sequence import build_b_sequence_tables


def _waves(person_id, diabetes, heart, stroke, adl, *, death_wave=None):
    rows = []
    for index, wave in enumerate(range(1, 5)):
        rows.append(
            {
                "cohort": "HRS",
                "person_id": f"HRS|{person_id}",
                "wave": wave,
                "year": 2000 + wave * 2,
                "wave_interview_status": 5 if death_wave == wave else 1,
                "diabetes_self_report": diabetes[index],
                "heart_disease": heart[index],
                "stroke": stroke[index],
                "age": 48 + wave,
                "sex": 0,
                "education": 2,
                "body_mass_index": 25.0,
                "smoking": 0,
                "hypertension": 0,
                "adl_count": adl[index],
                "adl_count__missing_reason": pd.NA,
                "death_wave": death_wave,
                "death_followup_end_wave": 4,
                "household_id": "hh-1",
                "survey_weight": 2.0,
                "weight_variable": f"r{wave}wtcrnh",
                "stratum": "HRS|1",
                "psu": "HRS|1|1",
                "singleton_psu": False,
            }
        )
    return rows


def test_ordered_sequence_exports_b_model_tables_and_adl_event():
    frame = pd.DataFrame(_waves("001", [0, 1, 1, 1], [0, 0, 1, 1], [0, 0, 0, 0], [0, 0, 0, 1]))

    person, intervals = build_b_sequence_tables(frame)

    row = person.iloc[0]
    assert row["id"] == "001"
    assert row["group"] == "DM->CVD"
    assert row["first_disease_history"] == "incident"
    assert row["incident_eligible_common"] == 1
    assert row["onset_wave"] == 3
    assert row["onset_age"] == 51
    assert row["household_id"] == "hh-1"
    assert row["survey_weight"] == 2.0
    assert intervals["wave"].tolist() == [4]
    assert intervals["interval"].tolist() == [1]
    assert intervals["event_adl"].tolist() == [1]
    assert intervals["adl_followup_valid"].tolist() == [True]
    assert "onset_year" not in intervals


def test_prevalent_sequence_and_death_interval_follow_b_rules():
    frame = pd.DataFrame(
        _waves("002", [1, 1, 1, 1], [0, 0, 1, 1], [0, 0, 0, 0], [0, 0, 0, 0], death_wave=4)
    )

    person, intervals = build_b_sequence_tables(frame)

    assert person.iloc[0]["first_disease_history"] == "prevalent_at_entry"
    assert person.iloc[0]["incident_eligible_common"] == 0
    assert person.iloc[0]["event_death"] == 1
    assert intervals["wave"].tolist() == [4]
    assert intervals["event_death"].tolist() == [1]


def test_same_wave_sequence_is_kept_but_not_incident_eligible():
    frame = pd.DataFrame(_waves("003", [0, 0, 1, 1], [0, 0, 1, 1], [0, 0, 0, 0], [0, 0, 0, 0]))

    person, intervals = build_b_sequence_tables(frame)

    assert person.iloc[0]["group"] == "DM+CVD same wave"
    assert person.iloc[0]["first_disease_history"] == "unordered"
    assert person.iloc[0]["incident_eligible_common"] == 0
    assert intervals["wave"].tolist() == [4]


def test_same_wave_sequence_at_entry_uses_frozen_b_legacy_label():
    frame = pd.DataFrame(_waves("005", [1, 1, 1, 1], [1, 1, 1, 1], [0, 0, 0, 0], [0, 0, 0, 0]))
    frame["age"] += 5

    person, intervals = build_b_sequence_tables(frame)

    expected = "DM+CVD at entry (order unknown)"
    assert person.iloc[0]["entry_wave"] == person.iloc[0]["onset_wave"] == 1
    assert person.iloc[0]["group"] == expected
    assert intervals["group"].eq(expected).all()


def test_duplicate_person_wave_key_is_rejected():
    frame = pd.DataFrame(_waves("004", [0, 1, 1, 1], [0, 0, 0, 1], [0, 0, 0, 0], [0, 0, 0, 0]))
    frame = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)

    with pytest.raises(QualityError, match="duplicate cohort-person-wave"):
        build_b_sequence_tables(frame)


def test_missing_required_sequence_input_is_reported():
    with pytest.raises(ConfigError, match="missing columns"):
        build_b_sequence_tables(pd.DataFrame({"cohort": ["HRS"]}))
