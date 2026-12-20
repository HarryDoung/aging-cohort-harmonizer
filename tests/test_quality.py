"""Quality summaries disclose rule presence and never serialize person rows."""

import pandas as pd
import pytest

from aging_cohort_harmonizer.errors import InputError
from aging_cohort_harmonizer.quality import check


def test_quality_report_has_one_finding_per_wave_without_person_records():
    frame = pd.DataFrame(
        {
            "cohort": ["Demo"] * 4,
            "wave": [1, 1, 2, 2],
            "person_id": ["Demo|private-A", "Demo|private-B"] * 2,
            "post_death_response": pd.array([True, True, False, pd.NA], dtype="boolean"),
        }
    )
    report = check(frame, {})

    assert list(report) == [
        "severity",
        "rule_id",
        "cohort",
        "wave",
        "variable",
        "message",
        "action",
    ]
    assert report[["severity", "rule_id", "cohort", "wave", "variable"]].values.tolist() == [
        ["error", "post_death_response", "Demo", 1, "death"]
    ]
    assert "private-" not in report.to_json(orient="records")


def test_legacy_count_can_be_checked_without_coverage():
    frame = pd.DataFrame(
        {
            "cohort": ["Demo"] * 3,
            "wave": [1, 2, 3],
            "adl_count": pd.array([0, None, None], dtype="Int64"),
            "adl_count__warning": [False] * 3,
            "adl_count__missing_reason": [pd.NA, "system_missing", "structural_unavailable"],
        }
    )
    cfg = {
        "mapping": {
            "variables": {
                "adl_count": {"cohorts": {"Demo": {"legacy_missing": "coerce_all_to_na"}}}
            }
        }
    }
    report = check(frame, cfg)
    assert report[["rule_id", "wave"]].values.tolist() == [
        ["legacy_missing", 1],
        ["legacy_missing", 2],
    ]


def test_bad_quality_input_reports_missing_group_columns():
    with pytest.raises(InputError, match="cohort and wave"):
        check(pd.DataFrame(), {})
    with pytest.raises(InputError, match="cohort, wave, variable and status"):
        check(pd.DataFrame(columns=["cohort", "wave"]), {}, pd.DataFrame())
