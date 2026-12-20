"""Tests for local configuration loading and mapping profile merges."""

from __future__ import annotations

import pytest
import yaml

from aging_cohort_harmonizer.config import load_config, merge_profile, resolve_allow_negative
from aging_cohort_harmonizer.errors import ConfigError


@pytest.mark.parametrize(
    ("variable_value", "cohort_value", "expected"),
    [
        (True, False, False),
        (False, True, True),
        (True, None, True),
        (False, None, False),
    ],
)
def test_resolve_allow_negative_prefers_cohort_override(
    variable_value, cohort_value, expected
) -> None:
    """Resolve cohort-specific permission first, then fall back to variable default."""
    variable_spec = {"allow_negative": variable_value}
    cohort_spec = {} if cohort_value is None else {"allow_negative": cohort_value}

    assert resolve_allow_negative(variable_spec, cohort_spec) is expected


def test_load_config_resolves_paths_and_validates_schema(tmp_path, monkeypatch) -> None:
    """Expand environment paths and resolve them relative to the config file."""
    source_root = tmp_path / "source files"
    source_root.mkdir()
    monkeypatch.setenv("CMM_SOURCE_ROOT", str(source_root))
    config_path = tmp_path / "local_config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "cohorts": {
                    "Demo": {
                        "files": {
                            "core": {
                                "path": "${CMM_SOURCE_ROOT}/demo.dta",
                                "format": "stata",
                                "version": "synthetic",
                            }
                        },
                        "waves": [1],
                    }
                },
                "profiles": ["standard"],
            }
        ),
        encoding="utf-8",
    )

    loaded = load_config(config_path)

    assert loaded["cohorts"]["Demo"]["files"]["core"]["path"] == str(
        (source_root / "demo.dta").resolve()
    )

    mapping_path = tmp_path / "mapping.yaml"
    mapping_path.write_text(
        yaml.safe_dump(
            {
                "variables": {"example": {"waves": [1, 2]}},
                "profiles": {"B_v1": {"variables": {"example": {"waves": [3]}}}},
            }
        ),
        encoding="utf-8",
    )
    profiled = load_config(config_path, mapping_path=mapping_path, profile="B_v1")
    assert profiled["mapping"]["variables"]["example"]["waves"] == [3]


def test_load_config_reports_unresolved_paths_and_field_paths(tmp_path, monkeypatch) -> None:
    """Raise clear ConfigError messages for unresolved variables and bad fields."""
    monkeypatch.delenv("CMM_SOURCE_ROOT", raising=False)
    config_path = tmp_path / "local_config.yaml"
    config = {
        "schema_version": 1,
        "cohorts": {
            "Demo": {
                "files": {
                    "core": {
                        "path": "${CMM_SOURCE_ROOT}/demo.dta",
                        "format": "stata",
                        "version": "synthetic",
                    }
                },
                "waves": [1],
            }
        },
        "profiles": ["standard"],
    }
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    with pytest.raises(ConfigError, match="CMM_SOURCE_ROOT"):
        load_config(config_path)

    del config["cohorts"]["Demo"]["files"]["core"]["version"]
    config["cohorts"]["Demo"]["files"]["core"]["path"] = "demo.dta"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    with pytest.raises(ConfigError, match=r"cohorts\.Demo\.files\.core\.version"):
        load_config(config_path)


def test_load_config_reports_yaml_syntax_errors(tmp_path) -> None:
    """Wrap YAML parser failures in the package configuration error type."""
    config_path = tmp_path / "invalid.yaml"
    config_path.write_text("cohorts: [\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="Invalid YAML"):
        load_config(config_path)


def test_merge_profile_replaces_lists_nulls_and_profile_scalar() -> None:
    """Apply overlays recursively while retaining the documented replacement rules."""
    mapping = {
        "variables": {
            "adl_count": {
                "cohorts": {
                    "KLoSA": {
                        "waves": [1, 2],
                        "valid_range": [0, 3],
                        "wave_overrides": {7: {"source": "r7wtresp", "when_present": False}},
                    }
                }
            }
        },
        "trim": {"lower_quantile": 0.02, "upper_quantile": 0.98},
        "profiles": {
            "B_v1": {
                "variables": {
                    "adl_count": {
                        "cohorts": {
                            "KLoSA": {
                                "waves": [3],
                                "valid_range": None,
                                "wave_overrides": {
                                    7: {"source": "r7wtrespc", "when_present": True}
                                },
                            }
                        }
                    }
                },
                "trim": {"lower_quantile": 0.01},
            }
        },
    }

    result = merge_profile(mapping, "B_v1")
    klosa = result["variables"]["adl_count"]["cohorts"]["KLoSA"]

    assert klosa["waves"] == [3]
    assert klosa["valid_range"] is None
    assert klosa["wave_overrides"][7] == {
        "source": "r7wtrespc",
        "when_present": True,
    }
    assert result["trim"] == {"lower_quantile": 0.01}
    assert mapping["variables"]["adl_count"]["cohorts"]["KLoSA"]["waves"] == [1, 2]


def test_mapping_schema_accepts_and_validates_allow_negative(tmp_path) -> None:
    """Allow variable and cohort negative-value settings only as booleans."""
    mapping_path = tmp_path / "mapping.yaml"
    mapping_path.write_text(
        yaml.safe_dump(
            {
                "mapping_version": "synthetic",
                "variables": {
                    "change_score": {
                        "allow_negative": True,
                        "cohorts": {"HRS": {"allow_negative": False}},
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    valid_mapping = merge_profile(yaml.safe_load(mapping_path.read_text()), "standard")
    assert valid_mapping["variables"]["change_score"]["allow_negative"] is True
    assert valid_mapping["variables"]["change_score"]["cohorts"]["HRS"]["allow_negative"] is False

    invalid_mapping = {"variables": {"change_score": {"allow_negative": "yes"}}}
    with pytest.raises(ConfigError, match=r"variables\.change_score\.allow_negative"):
        merge_profile(invalid_mapping, "standard")

    negative_range_without_permission = {
        "variables": {
            "change_score": {
                "valid_range": [-20, 20],
                "cohorts": {"HRS": {"valid_range": [-20, 20]}},
            }
        }
    }
    with pytest.raises(
        ConfigError,
        match=r"variables\.change_score\.cohorts\.HRS\.allow_negative",
    ):
        merge_profile(negative_range_without_permission, "standard")

    variable_range_without_permission = {"variables": {"change_score": {"valid_range": [-20, 20]}}}
    with pytest.raises(ConfigError, match=r"variables\.change_score\.allow_negative"):
        merge_profile(variable_range_without_permission, "standard")

    variable_allowed_but_cohort_denied = {
        "variables": {
            "change_score": {
                "allow_negative": True,
                "cohorts": {"HRS": {"allow_negative": False, "valid_range": [-20, 20]}},
            }
        }
    }
    with pytest.raises(
        ConfigError,
        match=r"variables\.change_score\.cohorts\.HRS\.allow_negative",
    ):
        merge_profile(variable_allowed_but_cohort_denied, "standard")

    cohort_allowed_override = {
        "variables": {
            "change_score": {
                "valid_range": [-20, 20],
                "cohorts": {"HRS": {"allow_negative": True}},
            }
        }
    }
    assert (
        merge_profile(cohort_allowed_override, "standard")["variables"]["change_score"]["cohorts"][
            "HRS"
        ]["allow_negative"]
        is True
    )
