"""Tests for the metadata-only static coverage portal."""

from pathlib import Path

import yaml

from tools.build_coverage_portal import build_portal, portal_data

_MAPPING = (
    Path(__file__).resolve().parents[1] / "src/aging_cohort_harmonizer/mappings/harmonization.yaml"
)


def test_portal_profiles_show_wave_coverage_and_no_sample_data():
    mapping = yaml.safe_load(_MAPPING.read_text(encoding="utf-8"))
    data = portal_data(mapping)

    standard = {item["name"]: item for item in data["profiles"]["standard"]}
    b_v1 = {item["name"]: item for item in data["profiles"]["B_v1"]}
    share_adl = standard["adl_count"]["cohorts"]["SHARE"]
    share_adl_wave_3 = next(item for item in share_adl if item["wave"] == 3)
    assert share_adl_wave_3["status"] == "structural_unavailable"
    share_b_death = b_v1["death"]["cohorts"]["SHARE"]
    share_death_wave_3 = next(item for item in share_b_death if item["wave"] == 3)
    assert share_death_wave_3["status"] == "mapped"
    charls_standard_diabetes = standard["diabetes_self_report"]["cohorts"]["CHARLS"][0]
    charls_b_diabetes = b_v1["diabetes_self_report"]["cohorts"]["CHARLS"][0]
    assert charls_standard_diabetes["status"] == "pending_review"
    assert charls_b_diabetes["status"] == "mapped"
    assert "death" not in standard
    assert "sample_count" not in str(data).lower()


def test_portal_build_writes_static_page_without_local_paths(tmp_path):
    output = tmp_path / "portal" / "index.html"
    build_portal(_MAPPING, output)

    page = output.read_text(encoding="utf-8")
    assert "Aging-cohort variable coverage" in page
    assert "B_v1" in page
    assert "structurally unavailable" in page
    assert "F:/" not in page
    assert "E:/" not in page
    assert "person-1" not in page
