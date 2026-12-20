"""Synthetic regression checks for B design validation fallback behavior."""

import subprocess
import sys
from pathlib import Path

import pandas as pd
import pyreadstat
import pytest
import yaml

from validation.validate_design_partitions import _wave_household, validate_b_design

ROOT = Path(__file__).resolve().parents[1]
MAPPING = ROOT / "src/aging_cohort_harmonizer/mappings/harmonization.yaml"


def test_share_household_fallback_candidates_include_wave_specific_alternatives():
    frame = pd.DataFrame(
        {
            "entry_wave": [3, 4],
            "hh3hhidc": ["A", ""],
            "hh4hhidc": ["", "B"],
            "hh4hhid": ["", "C"],
        }
    )

    result = _wave_household(frame, "SHARE", "entry_wave")

    assert result.tolist() == ["A", "B"]


@pytest.fixture
def design_inputs(tmp_path):
    """Use actual Stata column selection and CSV reads for all five cohorts."""
    source_data = {
        "HRS": {"hhidpn": ["001", "002"], "raestrat": [1, 1], "raehsamp": [8, 8]},
        "ELSA": {"idauniq": ["001", "002"], "hh4hhidc": ["one", "two"]},
        "SHARE": {
            "mergeid": ["001", "002", "003"],
            "country": [1, 2, 2],
            "hh7hhidc": ["one", "one", "one"],
        },
        "CHARLS": {"ID": ["001", "002"], "hhid": ["one", "two"]},
        "KLoSA": {"pid": ["001", "002"], "raestrat": [None, None], "hhid": ["one", "two"]},
    }
    cohorts = {}
    frozen_people = []
    candidate_people = []
    for cohort, columns in source_data.items():
        path = tmp_path / f"{cohort}.dta"
        pyreadstat.write_dta(pd.DataFrame(columns), path)
        file = "harmonized" if cohort == "KLoSA" else "core"
        cohorts[cohort] = {
            "files": {file: {"path": str(path), "format": "stata", "version": "synthetic"}},
            "waves": [1, 4, 7],
        }
        for i, pid in enumerate(next(iter(columns.values()))):
            wave = {"SHARE": 7, "ELSA": 4}.get(cohort, 1)
            if cohort == "SHARE" and i == 2:
                wave = 3
            person = {
                "cohort": cohort,
                "id": pid,
                "entry_wave": wave,
                "onset_wave": wave,
                "household_id": None if wave == 3 else f"household-{i}",
            }
            frozen_people.append(person)
            strata = {"HRS": "stable", "SHARE": f"country-{i}", "KLoSA": "missing stratum"}
            candidate_people.append(
                {
                    **person,
                    "stratum": None if wave == 3 else strata.get(cohort, ""),
                    "psu": None if wave == 3 else ("shared" if cohort == "HRS" else f"psu-{i}"),
                }
            )
    config = tmp_path / "config.yaml"
    config.write_text(
        yaml.safe_dump({"schema_version": 1, "profiles": ["B_v1"], "cohorts": cohorts}),
        encoding="utf-8",
    )
    frozen_dir = tmp_path / "frozen"
    person_path = frozen_dir / "derived/person/cmm_person_level.csv"
    person_path.parent.mkdir(parents=True)
    pd.DataFrame(frozen_people).to_csv(person_path, index=False)
    candidate = pd.DataFrame(candidate_people)
    candidate_path = tmp_path / "candidate.csv"
    candidate.to_csv(candidate_path, index=False)
    return config, frozen_dir, candidate_path, candidate


def test_b_check_script_handles_all_five_cohorts_without_weight_columns(design_inputs, tmp_path):
    config, frozen_dir, candidate_path, _ = design_inputs
    output = tmp_path / "design.md"
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "validation/check_b_design_partitions.py"),
            "--config",
            str(config),
            "--mapping",
            str(MAPPING),
            "--frozen-b-dir",
            str(frozen_dir),
            "--candidate-person",
            str(candidate_path),
            "--output",
            str(output),
        ],
        check=True,
    )
    report = output.read_text(encoding="utf-8")
    for cohort in ("HRS", "ELSA", "SHARE", "CHARLS", "KLoSA"):
        assert (
            f"{cohort}: household_key=pass, stratum_partition=pass, psu_partition=pass, "
            "structural_wave_design=pass"
        ) in report


def test_b_check_reports_mismatched_partitions_and_missing_people(design_inputs):
    config, frozen_dir, candidate_path, candidate = design_inputs
    candidate.loc[candidate["cohort"].eq("HRS"), "psu"] = ["split", "other"]
    candidate = candidate.drop(candidate.index[candidate["cohort"].eq("SHARE")][0])
    candidate.to_csv(candidate_path, index=False)
    report = validate_b_design(config, MAPPING, frozen_dir, candidate_path)
    assert any(line.startswith("HRS:") and "psu_partition=fail" in line for line in report)
    assert "SHARE: person_and_wave_alignment=fail, design_checks=not_assessed" in report
