"""Tests for survey-year resolution, interview dates and status-wave checks."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

import aging_cohort_harmonizer
from aging_cohort_harmonizer.config import merge_profile
from aging_cohort_harmonizer.errors import ConfigError, QualityError
from aging_cohort_harmonizer.wave import (
    check_status_waves,
    construct_interview_date,
    observed_status_waves,
    resolve_survey_year,
    wave_year_table,
)

_MAPPING_FILE = Path(aging_cohort_harmonizer.__file__).parent / "mappings" / "harmonization.yaml"


@pytest.fixture(scope="module")
def mapping_document() -> dict:
    return yaml.safe_load(_MAPPING_FILE.read_text(encoding="utf-8"))


def test_standard_hrs_uses_iwendy_and_leaves_bad_years_missing(mapping_document) -> None:
    """standard: HRS reads r{wave}iwendy; missing or out-of-range years stay NA."""
    mapping = merge_profile(mapping_document, "standard")
    frame = pd.DataFrame({"r5iwendy": [2000.0, 2001.0, np.nan, 1900.0, ".d", 2000.5]})

    result = resolve_survey_year(frame, mapping, "HRS", 5)

    assert result.source_column == "r5iwendy"
    assert result.values.tolist()[:2] == [2000, 2001]
    assert result.values.iloc[2:].isna().all()
    assert result.year_source.tolist()[:2] == ["reported", "reported"]
    assert result.missing_reason.tolist()[2:] == [
        "system_missing",
        "out_of_range",
        "extended_missing",
        "invalid_value",
    ]


def test_candidate_order_prefers_iwy_then_iwyear(mapping_document) -> None:
    """Pick the first existing candidate per wave."""
    mapping = merge_profile(mapping_document, "standard")
    both = pd.DataFrame({"r2iwy": [2004], "r2iwyear": [2005]})
    only_second = pd.DataFrame({"r2iwyear": [2005]})

    assert resolve_survey_year(both, mapping, "ELSA", 2).source_column == "r2iwy"
    assert resolve_survey_year(only_second, mapping, "ELSA", 2).values.tolist() == [2005]


def test_standard_without_candidate_column_reports_reason(mapping_document) -> None:
    """No candidate column under fallback none yields NA with a reason."""
    mapping = merge_profile(mapping_document, "standard")

    result = resolve_survey_year(pd.DataFrame({"other": [1]}), mapping, "CHARLS", 1)

    assert result.source_column is None
    assert result.values.isna().all()
    assert result.missing_reason.tolist() == ["no_candidate_column"]


def test_b_v1_falls_back_per_value_and_share_w3_is_2010(mapping_document) -> None:
    """B_v1: unusable reported years fall back to wave_years row by row."""
    mapping = merge_profile(mapping_document, "B_v1")
    frame = pd.DataFrame({"r3iwy": [2009.0, np.nan, 2050.0]})

    result = resolve_survey_year(frame, mapping, "SHARE", 3)

    assert result.values.tolist() == [2009, 2010, 2010]
    assert result.year_source.tolist() == ["reported", "wave_years", "wave_years"]
    assert result.missing_reason.isna().all()


def test_b_v1_hrs_uses_frozen_table_even_when_iwendy_exists(mapping_document) -> None:
    """B_v1: HRS candidates are null, so every row takes the frozen year."""
    mapping = merge_profile(mapping_document, "B_v1")
    frame = pd.DataFrame({"r5iwendy": [2001.0, 2002.0]})

    result = resolve_survey_year(frame, mapping, "HRS", 5)

    assert result.source_column is None
    assert result.values.tolist() == [2000, 2000]
    assert result.year_source.tolist() == ["wave_years", "wave_years"]


def test_fallback_wave_absent_from_table_is_config_error(mapping_document) -> None:
    """A wave missing from wave_years is a configuration error, not silent NA."""
    mapping = merge_profile(mapping_document, "B_v1")

    with pytest.raises(ConfigError, match="wave_years.CHARLS.years has no entry for wave 5"):
        resolve_survey_year(pd.DataFrame({"r5iwy": [2020]}), mapping, "CHARLS", 5)


def test_wave_year_table_normalizes_string_and_integer_keys() -> None:
    """YAML string keys and integer keys both map to integer waves."""
    mapping = {"wave_years": {"X": {"years": {"1": 2001, 2: 2003}}}}

    assert wave_year_table(mapping, "X") == {1: 2001, 2: 2003}


def test_a1_scalar_date_truncates_with_int_and_flags_bad_dates(mapping_document) -> None:
    """A1_v1 scalar_date: int() components, day 15, impossible dates are NaT."""
    mapping = merge_profile(mapping_document, "A1_v1")
    frame = pd.DataFrame(
        {"r2iwy": [2008.0, 2008.9, 2008.0, np.nan], "r2iwm": [3.0, 7.6, 13.0, 4.0]}
    )

    result = construct_interview_date(frame, mapping, "KLoSA", 2)

    assert result.constructor == "scalar_date"
    assert result.values.iloc[:2].tolist() == [
        pd.Timestamp("2008-03-15"),
        pd.Timestamp("2008-07-15"),
    ]
    assert result.values.iloc[2:].isna().all()
    assert result.missing_reason.tolist() == [pd.NA, pd.NA, "invalid_date", "system_missing"]


def test_a1_baseline_uses_coerce_constructor(mapping_document) -> None:
    """baseline=True selects to_datetime_coerce, which rejects fractional parts."""
    mapping = merge_profile(mapping_document, "A1_v1")
    frame = pd.DataFrame({"r1iwy": [2006, 2006.5], "r1iwm": [5, 5]})

    result = construct_interview_date(frame, mapping, "KLoSA", 1, baseline=True)

    assert result.constructor == "to_datetime_coerce"
    assert result.values.iloc[0] == pd.Timestamp("2006-05-15")
    assert pd.isna(result.values.iloc[1])
    assert result.missing_reason.iloc[1] == "invalid_value"


def test_interview_date_missing_column_is_quality_error(mapping_document) -> None:
    """An absent configured date column fails loudly."""
    mapping = merge_profile(mapping_document, "A1_v1")

    with pytest.raises(QualityError, match="r3iwm"):
        construct_interview_date(pd.DataFrame({"r3iwy": [2010]}), mapping, "KLoSA", 3)


def test_observed_status_waves_ignores_file_prefix_and_other_columns() -> None:
    """Detect r{wave}iwstat columns only."""
    columns = ["r1iwstat", "r3iwstat", "r10iwstat", "r1iwstatx", "hhid"]

    assert observed_status_waves(columns, "core.r{wave}iwstat") == (1, 3, 10)


def test_check_status_waves_compares_status_and_year_table() -> None:
    """Mismatches against either the status waves or wave_years are reported."""
    mapping = {
        "variables": {"wave_interview_status": {"cohorts": {"X": {"waves": [1, 2, 3]}}}},
        "wave_years": {"X": {"years": {"1": 2001, "2": 2003}}},
    }

    with pytest.raises(QualityError, match=r"waves \[3\] in file but not in wave_years"):
        check_status_waves(mapping, "X", [1, 2, 3])
    with pytest.raises(QualityError, match=r"waves \[3\] in status waves but not in file"):
        check_status_waves(mapping, "X", [1, 2])

    mapping["wave_years"]["X"]["years"]["3"] = 2005
    check_status_waves(mapping, "X", [3, 2, 1])
