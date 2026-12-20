"""Multi-cohort result assembly and coverage aggregation tests."""

import pandas as pd

from aging_cohort_harmonizer.coverage import coverage_matrix
from aging_cohort_harmonizer.mapping import CombinedData, harmonize


def test_coverage_matrix_sorts_and_deduplicates_cohort_records():
    rows = pd.DataFrame(
        [
            ["B", 2, "x", "mapped", "r2x", ()],
            ["A", 1, "x", "pending_review", None, ()],
        ],
        columns=[
            "cohort",
            "wave",
            "variable",
            "status",
            "source_column",
            "structural_unavailable_waves",
        ],
    )
    combined = coverage_matrix([rows, rows.iloc[[0]]])
    assert combined[["cohort", "wave", "variable"]].values.tolist() == [
        ["A", 1, "x"],
        ["B", 2, "x"],
    ]
    assert coverage_matrix([]).empty


def test_harmonize_combines_cohort_data_and_frequency_free_reports():
    def run_one(cfg, cohort):
        data = pd.DataFrame(
            {
                "cohort": [cohort],
                "person_id": [f"{cohort}|001"],
                "household_id": [f"{cohort}|hh"],
                "wave": [1],
            }
        )
        coverage = pd.DataFrame(
            [[cohort, 1, "death", "pending_review", None, ()]],
            columns=[
                "cohort",
                "wave",
                "variable",
                "status",
                "source_column",
                "structural_unavailable_waves",
            ],
        )
        quality = pd.DataFrame(
            [["warning", "pending_review", cohort, 1, "death", "pending.", "review"]],
            columns=["severity", "rule_id", "cohort", "wave", "variable", "message", "action"],
        )
        from aging_cohort_harmonizer.pipeline import HarmonizedCohort

        return HarmonizedCohort(data, coverage, "standard", quality)

    import aging_cohort_harmonizer.mapping as mapping_module

    original = mapping_module.harmonize_cohort
    mapping_module.harmonize_cohort = run_one
    try:
        result = harmonize(
            {
                "profile": "standard",
                "schema_version": 1,
                "mapping": {"mapping_version": "synthetic"},
                "cohorts": {"B": {}, "A": {}},
            }
        )
    finally:
        mapping_module.harmonize_cohort = original

    assert isinstance(result, CombinedData)
    assert result.data["cohort"].tolist() == ["B", "A"]
    assert result.data["person_id"].dtype.name == "string"
    assert result.coverage["cohort"].tolist() == ["A", "B"]
    assert result.quality["cohort"].tolist() == ["A", "B"]
    assert result.metadata["mapping_version"] == "synthetic"
    assert result.metadata["profile"] == "standard"
