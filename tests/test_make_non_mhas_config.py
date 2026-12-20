"""Tests for the isolated five-cohort configuration helper."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from validation.make_non_mhas_config import make_non_mhas_config


def test_make_non_mhas_config_removes_mhas_and_forces_b_profile() -> None:
    source = {
        "schema_version": 1,
        "mapping_file": "mapping.yaml",
        "cohorts": {
            name: {"files": {"core": {"path": f"{name}.dta"}}}
            for name in ("HRS", "ELSA", "SHARE", "CHARLS", "MHAS", "KLoSA")
        },
        "profiles": ["standard"],
    }

    result = make_non_mhas_config(source)

    assert list(result["cohorts"]) == ["HRS", "ELSA", "SHARE", "CHARLS", "KLoSA"]
    assert result["profiles"] == ["B_v1"]
    assert source["profiles"] == ["standard"]
    assert "MHAS" in source["cohorts"]


def test_make_non_mhas_config_preserves_paths_and_nested_values() -> None:
    source = {
        "cohorts": {
            name: {"files": {"core": {"path": f"${{ROOT}}/{name}.dta", "version": name}}}
            for name in ("HRS", "ELSA", "SHARE", "CHARLS", "MHAS", "KLoSA")
        },
        "output": {"formats": ["csv"]},
    }

    result = make_non_mhas_config(source)

    assert result["cohorts"]["HRS"]["files"]["core"]["path"] == "${ROOT}/HRS.dta"
    assert result["cohorts"]["KLoSA"]["files"]["core"]["version"] == "KLoSA"
    assert result["output"] == {"formats": ["csv"]}


def test_make_non_mhas_config_requires_all_non_mhas_cohorts() -> None:
    with pytest.raises(ValueError, match="missing required non-MHAS cohorts: KLoSA"):
        make_non_mhas_config({"cohorts": {name: {} for name in ("HRS", "ELSA", "SHARE", "CHARLS")}})


def test_cli_writes_yaml_without_reading_source_files(tmp_path: Path) -> None:
    source = tmp_path / "local_config.yaml"
    destination = tmp_path / "five.yaml"
    document = {
        "cohorts": {
            name: {"files": {"core": {"path": f"C:/private/{name}.dta"}}}
            for name in ("HRS", "ELSA", "SHARE", "CHARLS", "MHAS", "KLoSA")
        }
    }
    source.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")

    from validation.make_non_mhas_config import main

    assert main(["--input", str(source), "--output", str(destination)]) == 0
    written = yaml.safe_load(destination.read_text(encoding="utf-8"))
    assert "MHAS" not in written["cohorts"]
    assert written["profiles"] == ["B_v1"]
