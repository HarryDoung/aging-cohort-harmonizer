"""Exercise the isolated label and pooled-estimate audit using synthetic CSVs."""

import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from validation.check_b_group_and_meta import (
    META_COHORTS,
    SAME_WAVE,
    SAME_WAVE_AT_ENTRY,
    _label_checks,
)
from validation.run_b_taylor import _load_frozen_model_helpers


def _write(root, name, data):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    data.to_csv(path, index=False)


def test_same_wave_explanation_requires_wave_evidence_and_preserves_ordered_labels():
    ref = pd.DataFrame({"group": pd.Series(["legacy", "DM->CVD"], dtype="string")})
    candidate = pd.DataFrame({"group": pd.Series([SAME_WAVE, SAME_WAVE], dtype="string")})

    assert _label_checks(ref.iloc[:1], candidate.iloc[:1], pd.Series([True])) == ("fail", "pass")
    assert _label_checks(ref.iloc[:1], candidate.iloc[:1], pd.Series([False])) == ("fail", "fail")
    assert _label_checks(ref, candidate, pd.Series([True, True])) == ("fail", "fail")


@pytest.mark.parametrize("label", [SAME_WAVE, SAME_WAVE_AT_ENTRY])
def test_same_wave_explanation_accepts_both_frozen_b_labels(label):
    ref = pd.DataFrame({"group": pd.Series(["legacy"], dtype="string")})
    candidate = pd.DataFrame({"group": pd.Series([label], dtype="string")})

    assert _label_checks(ref, candidate, pd.Series([True])) == ("fail", "pass")


def test_cli_checks_labels_and_repools_both_saved_estimate_tables(tmp_path):
    pytest.importorskip("statsmodels.api")
    pytest.importorskip("scipy")
    roots = {name: tmp_path / name for name in ("frozen", "models", "taylor", "mh", "five")}
    people = pd.DataFrame(
        {
            "cohort": sorted(META_COHORTS),
            "id": "001",
            "group": "legacy private text",
            "dm_onset_wave": 2,
            "hd_onset_wave": 2,
            "st_onset_wave": float("nan"),
        }
    )
    intervals = people[["cohort", "id", "group"]].assign(interval=1)
    _write(roots["frozen"], "derived/person/cmm_person_level.csv", people)
    _write(roots["frozen"], "derived/person_wave/cmm_person_wave.csv", intervals)
    _write(
        roots["mh"],
        "harmonized_person_level.csv",
        people.loc[people["cohort"].eq("MHAS")].assign(group=SAME_WAVE),
    )
    _write(
        roots["mh"],
        "harmonized_model_intervals.csv",
        intervals.loc[intervals["cohort"].eq("MHAS")].assign(group=SAME_WAVE),
    )
    _write(
        roots["five"],
        "harmonized_person_level.csv",
        people.loc[people["cohort"].ne("MHAS")].assign(group=SAME_WAVE),
    )
    _write(
        roots["five"],
        "harmonized_model_intervals.csv",
        intervals.loc[intervals["cohort"].ne("MHAS")].assign(group=SAME_WAVE),
    )
    helpers = _load_frozen_model_helpers(tmp_path, tmp_path)
    for weighted in (False, True):
        version = {"weight_version": "raw"} if weighted else {"baseline_setting": "collapse_2plus"}
        estimates = people[["cohort"]].assign(
            specification="incident_core",
            outcome="event_adl",
            status="ok",
            beta=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6],
            se=0.1,
            events=30,
            **version,
        )
        meta = {
            "specification": "incident_core",
            "outcome": "event_adl",
            **(version if weighted else {}),
            **helpers.random_effects(estimates),
        }
        prefix, file, summary = (
            ("taylor", "survey_weight_cohort_estimates.csv", "survey_weight_meta.csv")
            if weighted
            else ("models", "cohort_cloglog_estimates.csv", "random_effects_meta.csv")
        )
        _write(roots[prefix], file, estimates)
        _write(roots[prefix], summary, pd.DataFrame([meta]))
        _write(
            roots["mh"],
            f"b_candidate_{prefix}/{file}",
            estimates.loc[estimates["cohort"].eq("MHAS")],
        )
        _write(
            roots["five"],
            f"b_candidate_{prefix}/{file}",
            estimates.loc[estimates["cohort"].ne("MHAS")],
        )
    output = tmp_path / "audit.md"
    script = Path(__file__).resolve().parents[1] / "validation/check_b_group_and_meta.py"
    command = [
        sys.executable,
        str(script),
        "--frozen-dir",
        str(roots["frozen"]),
        "--reference-models",
        str(roots["models"]),
        "--reference-taylor",
        str(roots["taylor"]),
        "--mhas-output",
        str(roots["mh"]),
        "--mhas-reports",
        str(roots["mh"]),
        "--five-output",
        str(roots["five"]),
        "--five-reports",
        str(roots["five"]),
        "--output",
        str(output),
    ]

    subprocess.run(command, check=True, cwd=tmp_path)
    report = output.read_text(encoding="utf-8")
    assert report.count("same-wave explanation=pass") == 4
    assert report.count("Pooled REML / modified Hartung-Knapp comparison: pass") == 2
    assert "legacy private text" not in report
    assert "001" not in report

    (roots["models"] / "random_effects_meta.csv").unlink()
    subprocess.run(command, check=True, cwd=tmp_path)
    report = output.read_text(encoding="utf-8")
    assert "frozen pooled meta table was not provided" in report
    assert report.count("Pooled REML / modified Hartung-Knapp comparison: pass") == 1

    bad_meta = pd.read_csv(roots["taylor"] / "survey_weight_meta.csv").assign(hr=9)
    _write(roots["taylor"], "survey_weight_meta.csv", bad_meta)
    subprocess.run(command, check=True, cwd=tmp_path)
    report = output.read_text(encoding="utf-8")
    assert report.count("Pooled REML / modified Hartung-Knapp comparison: fail") == 1
    assert "Fields with differences: hr." in report


def test_cli_rejects_combined_export_for_separate_scope(tmp_path):
    pytest.importorskip("statsmodels.api")
    pytest.importorskip("scipy")
    roots = {name: tmp_path / name for name in ("frozen", "combined", "reports")}
    people = pd.DataFrame(
        {
            "cohort": sorted(META_COHORTS),
            "id": "001",
            "group": "legacy",
            "dm_onset_wave": 2,
            "hd_onset_wave": 2,
            "st_onset_wave": float("nan"),
        }
    )
    intervals = people[["cohort", "id", "group"]].assign(interval=1)
    _write(roots["frozen"], "derived/person/cmm_person_level.csv", people)
    _write(roots["frozen"], "derived/person_wave/cmm_person_wave.csv", intervals)
    _write(roots["combined"], "harmonized_person_level.csv", people)
    _write(roots["combined"], "harmonized_model_intervals.csv", intervals)
    script = Path(__file__).resolve().parents[1] / "validation/check_b_group_and_meta.py"
    with pytest.raises(subprocess.CalledProcessError):
        subprocess.run(
            [
                sys.executable,
                str(script),
                "--frozen-dir",
                str(roots["frozen"]),
                "--mhas-output",
                str(roots["combined"]),
                "--mhas-reports",
                str(roots["reports"]),
                "--five-output",
                str(roots["combined"]),
                "--five-reports",
                str(roots["reports"]),
                "--output",
                str(tmp_path / "audit.md"),
            ],
            check=True,
            cwd=tmp_path,
        )
