from __future__ import annotations

import numpy as np
import pandas as pd

from validation.check_model_input_contract import INTERVAL_REQUIRED, PERSON_REQUIRED
from validation.run_b_models import (
    compare_meta_estimates,
    compare_model_estimates,
    prepare_model_inputs,
)
from validation.run_b_taylor import (
    build_taylor_design_data,
    compare_taylor_estimates,
    taylor_covariance,
)


def _tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    person = pd.DataFrame({column: [1] for column in PERSON_REQUIRED})
    person["cohort"] = "MHAS"
    person["id"] = "p1"
    person["group"] = "DM->CVD"
    intervals = pd.DataFrame({column: [1] for column in INTERVAL_REQUIRED})
    intervals["cohort"] = "MHAS"
    intervals["id"] = "p1"
    intervals["group"] = "DM->CVD"
    intervals["interval"] = 1
    return person, intervals


def test_prepare_model_inputs_checks_contract_and_uses_legacy_layout(tmp_path):
    person, intervals = _tables()
    person_path = tmp_path / "person.csv"
    intervals_path = tmp_path / "intervals.csv"
    person.to_csv(person_path, index=False)
    intervals.to_csv(intervals_path, index=False)

    work_dir = tmp_path / "candidate"
    prepare_model_inputs(person_path, intervals_path, work_dir)

    assert (work_dir / "derived/person/cmm_person_level.csv").exists()
    assert (work_dir / "derived/person_wave/cmm_person_wave.csv").exists()


def test_compare_model_estimates_filters_to_configured_cohort_and_aggregates(tmp_path):
    reference = pd.DataFrame(
        [
            {
                "specification": "incident_core",
                "outcome": "event_adl",
                "cohort": cohort,
                "baseline_setting": "collapse_2plus",
                "status": "ok",
                "beta": 0.1,
                "se": 0.05,
                "hr": 1.1,
                "ci_low": 1.0,
                "ci_high": 1.2,
                "p_value": 0.04,
            }
            for cohort in ("MHAS", "HRS")
        ]
    )
    candidate = reference.copy()
    candidate.loc[candidate["cohort"].eq("MHAS"), "hr"] = 1.2
    reference_path = tmp_path / "reference.csv"
    candidate_path = tmp_path / "candidate.csv"
    report_path = tmp_path / "comparison.md"
    reference.to_csv(reference_path, index=False)
    candidate.to_csv(candidate_path, index=False)

    compare_model_estimates(
        reference_path,
        candidate_path,
        report_path,
        cohorts={"MHAS"},
        threshold=5,
    )

    report = report_path.read_text(encoding="utf-8")
    assert "value_mismatch / hr: <5" in report
    assert "MHAS" not in report
    assert "1.2" not in report


def test_compare_meta_estimates_reports_only_aggregate_discrepancy(tmp_path):
    reference = pd.DataFrame(
        {
            "specification": ["incident_core"],
            "outcome": ["event_adl"],
            "status": ["ok"],
            "hr": [1.1],
            "ci_low": [1.0],
            "ci_high": [1.2],
            "tau2": [0.01],
            "I2_percent": [20.0],
            "included_cohorts": ["A|B|C"],
        }
    )
    candidate = reference.copy()
    candidate.loc[0, "hr"] = 1.3
    reference_path = tmp_path / "reference_meta.csv"
    candidate_path = tmp_path / "candidate_meta.csv"
    report_path = tmp_path / "meta_comparison.md"
    reference.to_csv(reference_path, index=False)
    candidate.to_csv(candidate_path, index=False)

    compare_meta_estimates(reference_path, candidate_path, report_path)

    report = report_path.read_text(encoding="utf-8")
    assert "value_mismatch / hr: <5" in report
    assert "1.3" not in report
    assert "A|B|C" not in report


def test_compare_taylor_estimates_filters_reference_to_configured_cohorts(tmp_path):
    columns = {
        "specification": ["incident_core", "incident_core"],
        "outcome": ["event_death", "event_death"],
        "cohort": ["MHAS", "HRS"],
        "weight_version": ["raw", "raw"],
        "status": ["ok", "ok"],
        "beta": [0.1, 0.2],
        "se": [0.05, 0.06],
        "hr": [1.1, 1.2],
        "ci_low": [1.0, 1.1],
        "ci_high": [1.2, 1.3],
        "design_df": [3, 4],
        "events": [10, 11],
    }
    reference_path = tmp_path / "reference.csv"
    candidate_path = tmp_path / "candidate.csv"
    report_path = tmp_path / "comparison.md"
    pd.DataFrame(columns).to_csv(reference_path, index=False)
    pd.DataFrame(columns).iloc[[0]].to_csv(candidate_path, index=False)

    compare_taylor_estimates(
        reference_path,
        candidate_path,
        report_path,
        cohorts={"MHAS"},
    )

    assert "No discrepancies found" in report_path.read_text(encoding="utf-8")


def test_taylor_design_data_preserves_raw_weight_and_empty_stratum_semantics():
    person = pd.DataFrame(
        {
            "id": ["p1", "p2"],
            "cohort": ["ELSA", "ELSA"],
            "onset_wave": [2, 3],
            "weight_variable": ["r2wtresp", "r3wtresp"],
            "survey_weight": [1.5, 2.5],
            "stratum": [pd.NA, ""],
            "psu": ["ELSA|h1", "ELSA|h2"],
        }
    )

    result = build_taylor_design_data(person)

    assert result.survey_weight.tolist() == [1.5, 2.5]
    assert result.survey_stratum.tolist() == ["", ""]
    assert result.survey_psu.tolist() == ["ELSA|h1", "ELSA|h2"]


def test_taylor_covariance_uses_centered_singleton_and_corrected_multi_psu_strata():
    class FakeModel:
        @staticmethod
        def score_obs(parameters):
            return [[1.0], [3.0], [5.0]]

        @staticmethod
        def hessian(parameters):
            return np.array([[-2.0]])

    class FakeFit:
        def __init__(self):
            self.params = np.array([0.0])
            self.model = FakeModel()

    data = pd.DataFrame(
        {
            "survey_stratum": ["A", "A", "B"],
            "survey_psu": ["a1", "a2", "b1"],
        }
    )
    design = pd.DataFrame({"const": [1.0, 1.0, 1.0]})

    covariance = taylor_covariance(FakeFit(), design, data)

    # Stratum A contributes 2/(2-1) * ((1-2)^2 + (3-2)^2) = 4.
    # Singleton B is centered on the grand PSU mean 3 and contributes 4.
    # Bread is 1/2 on each side, so covariance is (4 + 4) / 4 = 2.
    assert covariance[0, 0] == 2.0
