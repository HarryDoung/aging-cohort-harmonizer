"""Regression tests for local Stage 4 comparison safeguards."""

import pandas as pd
import pytest

import validation.compare_a1_v1 as a1_comparison
from validation.compare_a1_v1 import (
    compare_baseline_characteristics,
    compare_dates,
    compare_design_variables,
)
from validation.compare_b_v1 import (
    compare_person_level,
    compare_wave_outcomes,
    exclude_cohorts,
    generate_summary_report,
    normalize_id,
)
from validation.comparison_reporting import (
    aggregate_issues,
    agreement_summary_lines,
    cohort_agreement_lines,
)
from validation.validate_design_partitions import partition_equivalent


def test_aggregate_issues_suppresses_small_cells_and_drops_row_values():
    results = pd.DataFrame(
        {
            "person_id": ["private-id-1", "private-id-2", "private-id-3", "private-id-4"],
            "issue": ["value_mismatch"] * 4,
            "variable": ["age"] * 4,
            "frozen": [61, 62, 63, 64],
            "harmonized": [60, 61, 62, 63],
        }
    )

    summary = aggregate_issues(results)

    assert summary.to_dict("records") == [
        {"issue": "value_mismatch", "variable": "age", "records": "<5"}
    ]
    assert "person_id" not in summary.columns
    assert "frozen" not in summary.columns
    assert "harmonized" not in summary.columns


def test_agreement_denominators_are_reported_with_component_cell_suppression():
    metrics = {
        "safe": {"age": {"compared": 10, "matched": 10}},
        "unsafe": {"rare_error": {"compared": 20, "matched": 17}},
        "small_total": {"few": {"compared": 4, "matched": 4}},
    }

    lines = agreement_summary_lines(metrics["safe"], include_denominator=True)
    assert lines == ["- age: 100.0% agreement (n=10)"]
    assert agreement_summary_lines(metrics["unsafe"], include_denominator=True) == [
        "- rare_error: rate and denominator suppressed (cell threshold 5)"
    ]
    assert agreement_summary_lines(metrics["small_total"], include_denominator=True) == [
        "- few: rate and denominator suppressed (cell threshold 5)"
    ]
    assert cohort_agreement_lines({"HRS": metrics["safe"], "SHARE": metrics["unsafe"]}) == [
        "- HRS | age: 100.0% agreement (n=10)",
        "- SHARE | rare_error: rate and denominator suppressed (cell threshold 5)",
    ]


def test_b_person_comparison_fails_when_required_mapped_fields_are_missing():
    frozen = pd.DataFrame(
        {
            "person_id": pd.Series(dtype="string"),
            "entry_wave": pd.Series(dtype="int64"),
            "entry_dm": pd.Series(dtype="float64"),
            "entry_hd": pd.Series(dtype="float64"),
            "entry_st": pd.Series(dtype="float64"),
            "covariate_wave": pd.Series(dtype="float64"),
            "hypertension_pre_onset": pd.Series(dtype="float64"),
        }
    )
    harmonized = pd.DataFrame(
        {"person_id": pd.Series(dtype="string"), "wave": pd.Series(dtype="int64")}
    )

    with pytest.raises(ValueError, match="cannot establish the B entry-wave disease comparison"):
        compare_person_level(frozen, harmonized)


def test_a1_baseline_comparison_fails_when_required_source_fields_are_missing():
    frozen = pd.DataFrame({"pid": pd.Series(dtype="string")})
    harmonized = pd.DataFrame({"pid": pd.Series(dtype="string")})

    with pytest.raises(ValueError, match="lacks comparison fields"):
        compare_baseline_characteristics(frozen, harmonized)


def test_b_id_normalization_preserves_meaningful_zero_padding():
    frame = pd.DataFrame(
        {
            "cohort": ["KLoSA", "HRS", "HRS"],
            "id": pd.Series(["0012", "34.0", "HRS|56.0"], dtype="string"),
        }
    )

    result = normalize_id(frame)

    assert result["person_id"].tolist() == ["KLoSA|0012", "HRS|34", "HRS|56"]


def test_b_entry_disease_comparison_uses_each_persons_entry_wave():
    frozen = pd.DataFrame(
        {
            "person_id": ["HRS|p1"],
            "entry_wave": [2],
            "entry_dm": [1],
            "entry_hd": [0],
            "entry_st": [0],
            "covariate_wave": [2],
            "hypertension_pre_onset": [0],
        }
    )
    harmonized = pd.DataFrame(
        {
            "person_id": ["HRS|p1", "HRS|p1"],
            "wave": [1, 2],
            "diabetes_self_report": [0, 1],
            "heart_disease": [0, 0],
            "stroke": [0, 0],
            "hypertension": [0, 0],
        }
    )

    assert compare_person_level(frozen, harmonized).empty


def test_b_person_comparison_covers_legacy_demographic_and_behavioral_fields():
    frozen = pd.DataFrame(
        {
            "person_id": ["HRS|p1"],
            "entry_wave": [1],
            "entry_dm": [1],
            "entry_hd": [0],
            "entry_st": [0],
            "covariate_wave": [1],
            "hypertension_pre_onset": [0],
            "onset_wave": [2],
            "sex": [1],
            "education": [2],
            "onset_age": [66],
            "bmi_source_wave": [1],
            "bmi_pre_onset": [24.5],
            "smoking_pre_onset": [1],
        }
    )
    harmonized = pd.DataFrame(
        {
            "person_id": ["HRS|p1", "HRS|p1"],
            "wave": [1, 2],
            "diabetes_self_report": [1, 1],
            "heart_disease": [0, 0],
            "stroke": [0, 0],
            "hypertension": [0, 0],
            "sex": [1, 1],
            "education": [2, 2],
            "age": [65, 66],
            "body_mass_index": [24.5, 25.0],
            "smoking": [1, 1],
        }
    )

    result = compare_person_level(frozen, harmonized)

    assert result.empty
    for variable in ["sex", "education", "onset_age", "bmi_pre_onset", "smoking_pre_onset"]:
        assert result.attrs["agreement"][variable] == {"compared": 1, "matched": 1}


def test_b_death_event_comparison_matches_frozen_interval_flag():
    frozen = pd.DataFrame(
        {
            "person_id": ["HRS|p1", "HRS|p1"],
            "wave": [2, 3],
            "event_death": [0, 1],
            "iwstat": [1, 5],
        }
    )
    harmonized = pd.DataFrame(
        {
            "person_id": ["HRS|p1", "HRS|p1"],
            "wave": [2, 3],
            "death_wave": [3, 3],
            "wave_interview_status": [1, 5],
        }
    )

    assert compare_wave_outcomes(frozen, harmonized).empty


def test_a1_common_baseline_variables_compare_without_row_level_report():
    a1 = pd.DataFrame(
        {
            "pid": ["0001"],
            "diabetes": [1],
            "r1hibpe": [0],
            "r1hearte": [1],
            "r1stroke": [0],
            "adl_count": [1],
            "iadl_count": [2],
        }
    )
    harmonized = pd.DataFrame(
        {
            "pid": ["0001"],
            "diabetes_self_report": [1],
            "hypertension": [0],
            "heart_disease": [1],
            "stroke": [0],
            "adl_count": [1],
            "iadl_count": [2],
        }
    )

    assert compare_baseline_characteristics(a1, harmonized).empty


def test_a1_baseline_comparison_includes_frozen_adjustment_fields():
    a1 = pd.DataFrame(
        {
            "pid": ["0001"],
            "diabetes": [1],
            "r1hibpe": [0],
            "r1hearte": [1],
            "r1stroke": [0],
            "adl_count": [1],
            "iadl_count": [2],
            "age": [65],
            "female": [1],
            "education_group": [0],
            "bmi": [22.0],
            "r1wtresp": [1.5],
            "rural": [1],
            "partnered": [1],
            "income_log2": [3.0],
        }
    )
    harmonized = pd.DataFrame(
        {
            "pid": ["0001"],
            "diabetes_self_report": [1],
            "hypertension": [0],
            "heart_disease": [1],
            "stroke": [0],
            "adl_count": [1],
            "iadl_count": [2],
            "age": [65],
            "female": [True],
            "education_group": [0],
            "bmi": [22.0],
            "survey_weight": [1.5],
            "rural": [1],
            "partnered": [1],
            "income_log2": [3.0],
        }
    )

    result = compare_baseline_characteristics(a1, harmonized)

    assert result.empty
    assert set(result.attrs["assessed_variables"]) >= {
        "age",
        "female",
        "education_group",
        "bmi",
        "survey_weight",
        "rural",
        "partnered",
        "income_log2",
    }


def test_a1_design_comparison_checks_partition_membership():
    frozen = pd.DataFrame(
        {
            "pid": ["001", "002", "003"],
            "r1iwstat": [1, 1, 0],
            "raestrat": [1, 1, 2],
            "ed": [10, 10, 20],
        }
    )
    same_partition = pd.DataFrame(
        {
            "pid": ["001", "002", "003"],
            "stratum": ["KLoSA|9", "KLoSA|9", None],
            "psu": ["KLoSA|100", "KLoSA|100", None],
        }
    )
    mismatch = same_partition.copy()
    mismatch.loc[1, "psu"] = "KLoSA|101"

    assert compare_design_variables(frozen, same_partition).empty
    result = compare_design_variables(frozen, mismatch)
    assert result[["issue", "variable"]].to_dict("records") == [
        {"issue": "design_partition_mismatch", "variable": "psu_partition"}
    ]


def test_a1_pending_adl_variables_are_excluded_from_comparison():
    a1 = pd.DataFrame(
        {
            "pid": ["0001"],
            "diabetes": [1],
            "r1hibpe": [0],
            "r1hearte": [1],
            "r1stroke": [0],
            "adl_count": [1],
            "iadl_count": [2],
        }
    )
    harmonized = pd.DataFrame(
        {
            "pid": ["0001"],
            "diabetes_self_report": [1],
            "hypertension": [0],
            "heart_disease": [1],
            "stroke": [0],
            "adl_count": [1],
            "iadl_count": [2],
        }
    )

    result = compare_baseline_characteristics(
        a1,
        harmonized,
        {"diabetes_self_report", "hypertension", "heart_disease", "stroke"},
    )

    assert result.empty
    assert result.attrs["not_assessed"] == ["adl_count", "iadl_count"]


def test_b_comparison_uses_profile_derived_heart_disease():
    frozen = pd.DataFrame(
        {
            "person_id": ["MHAS|a", "MHAS|b", "MHAS|c", "HRS|d"],
            "entry_wave": [1, 4, 4, 1],
            "entry_dm": [0, 0, 0, 0],
            "entry_hd": [1, 1, 0, 0],
            "entry_st": [0, 0, 0, 0],
            "covariate_wave": [1, 4, 4, 1],
            "hypertension_pre_onset": [0, 0, 0, 0],
        }
    )
    harmonized = pd.DataFrame(
        {
            "person_id": ["MHAS|a", "MHAS|b", "MHAS|c", "HRS|d"],
            "wave": [1, 4, 4, 1],
            "diabetes_self_report": [0, 0, 0, 0],
            "heart_disease": [1, 1, 0, 0],
            "stroke": [0, 0, 0, 0],
            "hypertension": [0, 0, 0, 0],
        }
    )

    result = compare_person_level(frozen, harmonized)

    assert result.empty
    assert result.attrs["agreement"]["entry_hd"] == {"compared": 4, "matched": 4}


def test_design_partition_equivalence_ignores_key_label_but_checks_membership():
    assert partition_equivalent(
        pd.Series(["stratum-A", "stratum-A", "stratum-B"]),
        pd.Series(["1", "1", "2"]),
    )
    assert not partition_equivalent(
        pd.Series(["stratum-A", "stratum-A", "stratum-B"]),
        pd.Series(["1", "2", "2"]),
    )


def test_b_exclude_cohorts_filters_all_comparison_inputs():
    person = pd.DataFrame({"cohort": ["HRS", "MHAS"], "id": ["1", "2"]})
    wave = pd.DataFrame({"cohort": ["HRS", "MHAS"], "id": ["1", "2"]})
    harmonized = pd.DataFrame({"cohort": ["HRS", "MHAS"], "person_id": ["HRS|1", "MHAS|2"]})

    filtered_person, filtered_wave, filtered_harmonized = exclude_cohorts(
        person, wave, harmonized, {"MHAS"}
    )

    assert filtered_person["cohort"].tolist() == ["HRS"]
    assert filtered_wave["cohort"].tolist() == ["HRS"]
    assert filtered_harmonized["cohort"].tolist() == ["HRS"]


def test_b_summary_states_whether_mhas_was_excluded():
    empty_person = pd.DataFrame()
    empty_wave = pd.DataFrame()
    empty_design = pd.DataFrame()

    excluded = generate_summary_report(empty_person, empty_wave, empty_design, {"MHAS"})
    included = generate_summary_report(empty_person, empty_wave, empty_design)

    assert "MHAS records were excluded" in excluded
    assert "Any MHAS result must be generated" in included


def test_b_summary_does_not_claim_reported_interview_status_is_unassessed():
    report = generate_summary_report(pd.DataFrame(), pd.DataFrame(), pd.DataFrame())

    assert (
        "ADL event reproduction is assessed in the separate sequence and risk-set report" in report
    )
    assert "Interview-status agreement is reported above" in report


def test_a1_cli_runs_design_and_interview_date_comparisons(tmp_path, monkeypatch):
    a1_baseline = pd.DataFrame(
        {
            "pid": ["000001"],
            "diabetes": [0],
            "r1hibpe": [0],
            "r1hearte": [0],
            "r1stroke": [0],
            "adl_count": [0],
            "iadl_count": [1],
            "raestrat": [1],
            "ed": [2],
            "r1iwstat": [1],
            "radyear": [2006],
            "radmonth": [3],
        }
    )
    harmonized = pd.DataFrame(
        {
            "cohort": ["KLoSA"],
            "person_id": ["KLoSA|000001"],
            "pid": ["000001"],
            "wave": [1],
            "diabetes_self_report": [0],
            "hypertension": [0],
            "heart_disease": [0],
            "stroke": [0],
            "adl_count": [0],
            "iadl_count": [1],
            "stratum": ["KLoSA|1"],
            "psu": ["KLoSA|2"],
            "interview_date": ["2006-03-15"],
        }
    )
    monkeypatch.setattr(a1_comparison, "load_a1_baseline", lambda _: a1_baseline)
    monkeypatch.setattr(a1_comparison, "load_harmonized_data", lambda _: harmonized)
    monkeypatch.setattr(
        a1_comparison,
        "load_mapped_variables",
        lambda _: {"diabetes_self_report", "hypertension", "heart_disease", "stroke"},
    )
    report_path = tmp_path / "a1-comparison.md"
    monkeypatch.setattr(
        "sys.argv",
        [
            "compare_a1_v1.py",
            "--a1-data-dir",
            str(tmp_path),
            "--harmonized",
            str(tmp_path / "harmonized.csv"),
            "--output",
            str(report_path),
        ],
    )

    a1_comparison.main()

    report = report_path.read_text(encoding="utf-8")
    assert "KLoSA W1 stratum and PSU grouping partitions agree" in report
    assert "Not assessed: frozen A1 baseline lacks W1 interview year/month fields" in report


def test_a1_date_comparison_does_not_treat_mortality_dates_as_interview_dates():
    frozen = pd.DataFrame({"pid": ["p1"], "radyear": [1998], "radmonth": [2]})
    harmonized = pd.DataFrame({"pid": ["p1"], "interview_date": ["2006-03-15"]})

    result = compare_dates(frozen, harmonized)

    assert result.empty
    assert "radyear/radmonth are not used" in result.attrs["not_assessed"]


def test_a1_date_comparison_checks_year_and_month_when_reference_fields_exist():
    frozen = pd.DataFrame({"pid": ["p1"], "r1iwy": [2006], "r1iwm": [3]})
    harmonized = pd.DataFrame({"pid": ["p1"], "interview_date": ["2006-03-15"]})
    assert compare_dates(frozen, harmonized).empty

    harmonized.loc[0, "interview_date"] = "2006-04-15"
    result = compare_dates(frozen, harmonized)
    assert result[["issue", "variable"]].to_dict("records") == [
        {"issue": "interview_date_mismatch", "variable": "baseline_date"}
    ]
