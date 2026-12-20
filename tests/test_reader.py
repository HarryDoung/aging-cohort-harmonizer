"""Tests for cohort reading and configured file joins."""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pyreadstat
import pytest

from aging_cohort_harmonizer.errors import InputError
from aging_cohort_harmonizer.reader import _normalize_join_key, read_cohort


def _write_stata(frame: pd.DataFrame, path) -> None:
    """Write a hand-built synthetic Stata file for reader tests."""
    pyreadstat.write_dta(frame, path)


def test_read_cohort_loads_selected_columns_and_left_joins_with_prefixes(tmp_path) -> None:
    """T05: preserve leading-zero KLoSA IDs and report left-join match rate."""
    harmonized_path = tmp_path / "harmonized.dta"
    raw_path = tmp_path / "raw_w1.dta"
    _write_stata(
        pd.DataFrame(
            {
                "pid": ["001", "002"],
                "r1diabe": [1.0, 0.0],
                "not_needed": [90.0, 91.0],
            }
        ),
        harmonized_path,
    )
    _write_stata(
        pd.DataFrame({"pid": ["001"], "ed": [11.0], "w01wgt_c": [2.5]}),
        raw_path,
    )
    cohort_config = {
        "waves": [1],
        "files": {
            "harmonized": {
                "path": str(harmonized_path),
                "format": "stata",
                "version": "synthetic",
            },
            "raw_w1": {
                "path": str(raw_path),
                "format": "stata",
                "version": "synthetic",
            },
        },
        "join": {
            "key": {"name": "pid", "dtype": "string"},
            "master": "harmonized",
            "how": "left",
            "cardinality": {"raw_w1": "one_to_one"},
            "column_prefixes": {"raw_w1": "raw_w1."},
        },
    }
    mapping = {
        "variables": {
            "diabetes": {"cohorts": {"KLoSA": {"source": "harmonized.r{wave}diabe", "waves": [1]}}},
            "cluster": {"cohorts": {"KLoSA": {"source": "raw_w1.ed"}}},
            "weight": {"cohorts": {"KLoSA": {"source": "raw_w1.w01wgt_c"}}},
        }
    }

    result = read_cohort("KLoSA", cohort_config, mapping)

    assert list(result.data.columns) == [
        "pid",
        "r1diabe",
        "raw_w1.ed",
        "raw_w1.w01wgt_c",
    ]
    assert result.data["pid"].tolist() == ["001", "002"]
    assert result.data.loc[0, "raw_w1.ed"] == 11.0
    assert pd.isna(result.data.loc[1, "raw_w1.ed"])
    assert result.unmatched_rates == {"raw_w1": 0.5}


def test_read_cohort_reports_missing_source_column_with_context(tmp_path) -> None:
    """Include cohort, file, field, path, and remediation in reader errors."""
    source_path = tmp_path / "source.dta"
    _write_stata(pd.DataFrame({"present": [1.0]}), source_path)
    config = {
        "waves": [1],
        "files": {
            "core": {
                "path": str(source_path),
                "format": "stata",
                "version": "synthetic",
            }
        },
    }
    mapping = {"variables": {"example": {"cohorts": {"HRS": {"source": "core.missing_field"}}}}}

    with pytest.raises(InputError) as error:
        read_cohort("HRS", config, mapping)

    message = str(error.value)
    assert "HRS.core" in message
    assert "missing_field" in message
    assert str(source_path) in message
    assert "source version" in message


def test_read_cohort_rejects_duplicate_one_to_one_join_keys(tmp_path) -> None:
    """Fail declared one-to-one joins when an auxiliary key is duplicated."""
    master_path = tmp_path / "master.dta"
    child_path = tmp_path / "child.dta"
    _write_stata(pd.DataFrame({"pid": ["001"], "measure": [1.0]}), master_path)
    _write_stata(pd.DataFrame({"pid": ["001", "001"], "ed": [1.0, 2.0]}), child_path)
    config = {
        "waves": [1],
        "files": {
            "harmonized": {
                "path": str(master_path),
                "format": "stata",
                "version": "synthetic",
            },
            "raw_w1": {
                "path": str(child_path),
                "format": "stata",
                "version": "synthetic",
            },
        },
        "join": {
            "key": "pid",
            "master": "harmonized",
            "cardinality": {"raw_w1": "one_to_one"},
            "column_prefixes": {"raw_w1": "raw_w1."},
        },
    }

    with pytest.raises(InputError, match="join key is not unique"):
        read_cohort("KLoSA", config, {"variables": {}})


def test_read_cohort_rejects_merge_suffix_columns(tmp_path) -> None:
    """T04: detect ambiguous suffixes when a join prefix is configured incorrectly."""
    master_path = tmp_path / "master.dta"
    child_path = tmp_path / "child.dta"
    _write_stata(
        pd.DataFrame({"pid": ["001"], "ed": [10.0], "measure": [1.0]}),
        master_path,
    )
    _write_stata(pd.DataFrame({"pid": ["001"], "ed": [11.0]}), child_path)
    config = {
        "waves": [1],
        "files": {
            "harmonized": {
                "path": str(master_path),
                "format": "stata",
                "version": "synthetic",
            },
            "raw_w1": {
                "path": str(child_path),
                "format": "stata",
                "version": "synthetic",
            },
        },
        "join": {
            "key": "pid",
            "master": "harmonized",
            "cardinality": {"raw_w1": "one_to_one"},
            "column_prefixes": {"raw_w1": ""},
        },
    }
    mapping = {
        "variables": {
            "cluster": {"cohorts": {"KLoSA": {"source": "harmonized.ed"}}},
            "raw_cluster": {"cohorts": {"KLoSA": {"source": "raw_w1.ed"}}},
        }
    }

    with pytest.raises(InputError, match="ambiguous suffix columns"):
        read_cohort("KLoSA", config, mapping)


def test_numeric_join_key_uses_declared_zero_padded_stata_format() -> None:
    """Retain display zeros when the Stata numeric format declares zero padding."""
    metadata = SimpleNamespace(original_variable_types={"pid": "%08.0g"})

    normalized = _normalize_join_key(pd.Series([12.0]), metadata, "pid", "KLoSA", "raw_w1")

    assert normalized.tolist() == ["00000012"]
