"""Schema tests for wave, design, weight and cluster sections of the mapping."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from aging_cohort_harmonizer.config import load_config, merge_profile
from aging_cohort_harmonizer.errors import ConfigError

_SECTIONS: dict[str, Any] = {
    "variables": {
        "stroke": {"cohorts": {"HRS": {"source": "core.r{wave}stroke", "waves": [1, 2]}}}
    },
    "wave_years": {"SHARE": {"data_version": None, "years": {1: 2004, 2: 2006, 3: 2010}}},
    "survey_year": {
        "valid_range": [1980, 2035],
        "cohorts": {
            "SHARE": {
                "candidates": ["r{wave}iwy", "r{wave}iwyear"],
                "fallback": "per_value_wave_years",
            }
        },
    },
    "interview_date": {
        "KLoSA": {
            "year": "r{wave}iwy",
            "month": "r{wave}iwm",
            "day": 15,
            "constructor": "scalar_date",
        }
    },
    "design": {
        "HRS": {
            "stratum": "concat(cohort, '|', raestrat)",
            "psu": "concat(cohort, '|', raestrat, '|', raehsamp)",
            "status": "available_design_fields",
            "nesting": "strict",
        },
        "KLoSA": {
            "stratum": "concat(cohort, '|', raestrat)",
            "psu": "concat(cohort, '|', ed)",
            "alternatives": ["raeclust"],
            "default": "ed",
            "status": "available_design_fields",
            "nesting": "required",
            "scope": "W1_baseline_only",
            "missing_stratum": {
                "legacy_value": "MISSING_STRATUM",
                "behavior": "reproduce_and_warn",
                "report": "proportion_only",
            },
        },
    },
    "weight": {
        "SHARE": {
            "source": "r{wave}wtresp",
            "wave_rule": "onset_wave",
            "wave_overrides": {7: {"source": "r7wtrespc", "when_present": True}},
        }
    },
    "cluster_key": {
        "ELSA": {
            "key": "concat(entry_wave, ':', hh{entry_wave}hhidc)",
            "key_type": "wave_household",
            "wave_rule": "entry_wave",
        },
        "checks": {"ed_nested_in_stratum": "assert each ed maps to exactly one raestrat"},
    },
    "singleton_psu": {"action": "report_and_center_on_grand_mean", "note": "legacy"},
}


def _mapping() -> dict[str, Any]:
    return copy.deepcopy(_SECTIONS)


def _set(mapping: dict[str, Any], path: tuple[Any, ...], value: Any) -> None:
    target = mapping
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value


def test_mapping_schema_accepts_stage3b_sections() -> None:
    """Accept the documented section 5.1 structures in the standard mapping."""
    merged = merge_profile(_mapping(), "standard")

    assert merged["weight"]["SHARE"]["wave_overrides"][7]["when_present"] is True
    assert merged["wave_years"]["SHARE"]["years"][3] == 2010


@pytest.mark.parametrize(
    ("path", "value", "field"),
    [
        (
            ("design", "HRS", "status"),
            "design_fields_not_in_current_mapping",
            "design.HRS.status",
        ),
        (("weight", "SHARE", "wave_rule"), "onset", "weight.SHARE.wave_rule"),
        (("weight", "SHARE", "wave_rule"), "disease_onset_wave", "weight.SHARE.wave_rule"),
        (("weight", "SHARE", "wave_rul"), "onset_wave", "weight.SHARE"),
        (("wave_years", "SHARE", "years", 3), 2010.5, "wave_years.SHARE.years.3"),
        (
            ("interview_date", "KLoSA", "constructor"),
            "to_numeric",
            "interview_date.KLoSA.constructor",
        ),
        (("cluster_key", "ELSA", "key_type"), "household", "cluster_key.ELSA.key_type"),
        (
            ("survey_year", "cohorts", "SHARE", "fallback"),
            "fixed",
            "survey_year.cohorts.SHARE.fallback",
        ),
        (("singleton_psu", "action"), "drop", "singleton_psu.action"),
        (
            ("variables", "stroke", "cohorts", "HRS", "legacy_missing"),
            "drop",
            "variables.stroke.cohorts.HRS.legacy_missing",
        ),
    ],
)
def test_mapping_schema_rejects_invalid_stage3b_values(path, value, field) -> None:
    """Report the field path of an invalid enum, type or unknown key."""
    mapping = _mapping()
    _set(mapping, path, value)

    with pytest.raises(ConfigError, match=re.escape(f"Invalid mapping field {field}:")):
        merge_profile(mapping, "standard")


def test_profile_overlay_merges_design_and_validates_result() -> None:
    """Merge a partial profile overlay onto standard and validate the merged result."""
    mapping = _mapping()
    mapping["profiles"] = {
        "B_v1": {"design": {"HRS": {"wave_rule": "onset_wave", "note": "design_psu"}}}
    }

    merged = merge_profile(mapping, "B_v1")

    assert merged["design"]["HRS"]["status"] == "available_design_fields"
    assert merged["design"]["HRS"]["wave_rule"] == "onset_wave"


def test_invalid_profile_section_is_rejected_when_selected() -> None:
    """Profile contents are checked after merging, so each profile must be merged once."""
    mapping = _mapping()
    mapping["profiles"] = {"B_v1": {"weight": {"SHARE": {"wave_rule": "onset"}}}}

    merge_profile(mapping, "standard")
    with pytest.raises(ConfigError, match=re.escape("weight.SHARE.wave_rule")):
        merge_profile(mapping, "B_v1")


def test_formal_mapping_loads_all_profiles(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Load the packaged mapping through the example local configuration."""
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("CMM_SOURCE_ROOT", str(tmp_path))
    config_path = root / "local_config.example.yaml"
    standard = load_config(config_path, profile="standard")["mapping"]
    legacy_b = load_config(config_path, profile="B_v1")["mapping"]
    legacy_a1 = load_config(config_path, profile="A1_v1")["mapping"]

    assert standard["survey_year"]["cohorts"]["HRS"] == {
        "candidates": ["r{wave}iwendy"],
        "fallback": "none",
    }
    assert legacy_b["survey_year"]["cohorts"]["HRS"] == {
        "candidates": None,
        "fallback": "per_value_wave_years",
    }
    assert legacy_b["wave_years"]["HRS"]["years"] == {
        str(wave): year for wave, year in enumerate(range(1992, 2023, 2), start=1)
    }
    assert legacy_b["wave_years"]["SHARE"]["years"]["3"] == 2010
    for cohort, spec in legacy_b["wave_years"].items():
        waves = legacy_b["variables"]["wave_interview_status"]["cohorts"][cohort]["waves"]
        assert set(map(int, spec["years"])) == set(waves)
        assert legacy_b["design"][cohort]["wave_rule"] == "onset_wave"
        assert legacy_b["weight"][cohort]["wave_rule"] == "onset_wave"
    assert legacy_b["weight"]["SHARE"]["wave_overrides"]["7"] == {
        "source": "r7wtrespc",
        "when_present": True,
    }
    assert legacy_b["weight"]["SHARE"]["source"] == "r{wave}wtresp"
    assert legacy_b["cluster_key"]["SHARE"]["wave_rule"] == "entry_wave"
    assert legacy_b["trim"] == {"lower_quantile": 0.01, "upper_quantile": 0.99}

    scan_targets = yaml.safe_load(
        (root / "src/aging_cohort_harmonizer/mappings/metadata_scan_targets.yaml").read_text(
            encoding="utf-8"
        )
    )
    for name, variable in scan_targets["variables"].items():
        for cohort, spec in variable["cohorts"].items():
            if "missing" in spec:
                assert standard["variables"][name]["cohorts"][cohort]["missing"] == spec["missing"]

    for variable in ("diabetes_self_report", "heart_disease", "stroke"):
        spec = legacy_b["variables"][variable]["cohorts"]["CHARLS"]
        assert spec["missing"] == {"codes": {}}
        assert spec["legacy_missing"] == "coerce_all_to_na"
        assert spec["legacy_binary_rule"] == "compare_one_on_response"
        assert spec["valid_range"] is None
    assert (
        legacy_b["variables"]["hypertension"]["cohorts"]["CHARLS"]["legacy_binary_rule"]
        == "zero_one_or_na"
    )
    medication = legacy_b["variables"]["diabetes_medication"]["cohorts"]["CHARLS"]
    assert medication["missing"] == "pending_codebook_review"
    assert "legacy_missing" not in medication
    assert legacy_b["design"]["KLoSA"]["default"] == "hhid"
    assert legacy_b["design"]["KLoSA"]["nesting"] is None

    assert legacy_a1["weight"]["KLoSA"] == {"source": "r1wtresp", "wave_rule": "baseline_wave"}
    assert legacy_a1["design"]["KLoSA"]["default"] == "raw_w1.ed"
    assert legacy_a1["interview_date"]["KLoSA"]["constructor"] == "scalar_date"
    assert legacy_a1["interview_date"]["KLoSA"]["baseline_constructor"] == "to_datetime_coerce"
    assert legacy_a1["variables"]["death"]["cohorts"]["KLoSA"]["date_precedence"] == "eol_then_core"
