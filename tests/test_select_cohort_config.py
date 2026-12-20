"""Tests for creating a one-cohort config without reading cohort data."""

import subprocess
import sys
from pathlib import Path

import pytest

from validation.select_cohort_config import select_cohort


def test_select_cohort_preserves_other_settings_and_filters_cohorts():
    source = {
        "version": 1,
        "mapping": "harmonization.yaml",
        "cohorts": {"KLoSA": {"files": {}}, "MHAS": {"files": {}}},
    }

    selected = select_cohort(source, "KLoSA")

    assert selected["version"] == source["version"]
    assert selected["mapping"] == source["mapping"]
    assert list(selected["cohorts"]) == ["KLoSA"]
    assert list(source["cohorts"]) == ["KLoSA", "MHAS"]


def test_select_cohort_rejects_missing_cohort():
    with pytest.raises(ValueError, match="Available cohorts: HRS, KLoSA"):
        select_cohort({"cohorts": {"KLoSA": {}, "HRS": {}}}, "MHAS")


def test_cli_rejects_missing_cohorts_mapping_and_same_output(tmp_path):
    script = Path(__file__).resolve().parents[1] / "validation" / "select_cohort_config.py"
    source = tmp_path / "source.yaml"
    source.write_text("version: 1\n", encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--input",
            str(source),
            "--cohort",
            "KLoSA",
            "--output",
            str(source),
        ],
        check=False,
        cwd=script.parents[1],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "--output must be different" in result.stderr

    output = tmp_path / "selected.yaml"
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--input",
            str(source),
            "--cohort",
            "KLoSA",
            "--output",
            str(output),
        ],
        check=False,
        cwd=script.parents[1],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "configuration must contain a cohorts mapping" in result.stderr
