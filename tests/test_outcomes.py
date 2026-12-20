"""Synthetic checks for outcome rules and the formal profiles."""

from pathlib import Path

import pandas as pd
import pytest
import yaml

import aging_cohort_harmonizer
from aging_cohort_harmonizer.config import merge_profile, resolve_allow_negative
from aging_cohort_harmonizer.errors import ConfigError, InputError, QualityError
from aging_cohort_harmonizer.outcomes import (
    apply_binary,
    apply_count_range,
    death_followup_end_wave,
    derive_any_limitation,
    derive_death_wave,
    event_after_baseline_mask,
    make_death_date,
    post_death_response_mask,
    require_reviewed,
    resolve_death_date,
    structural_unavailable,
)

_MAPPING = Path(aging_cohort_harmonizer.__file__).parent / "mappings" / "harmonization.yaml"


@pytest.fixture(scope="module")
def profiles():
    mapping = yaml.safe_load(_MAPPING.read_text(encoding="utf-8"))
    return {name: merge_profile(mapping, name) for name in ("standard", "B_v1", "A1_v1")}


def test_pending_count_stays_blocked_with_only_a_profile_range_override(profiles):
    """T13: A reviewed range does not resolve a pending missing-code policy."""
    spec = profiles["A1_v1"]["variables"]["adl_count"]
    with pytest.raises(ConfigError, match=r"variables\.adl_count\.cohorts\.KLoSA\.missing"):
        require_reviewed(spec, "KLoSA", "A1_v1", variable_name="adl_count")


@pytest.mark.parametrize(
    ("cohort", "structural_waves"),
    [("HRS", [1]), ("ELSA", []), ("SHARE", [3]), ("CHARLS", []), ("MHAS", []), ("KLoSA", [])],
)
def test_b_v1_adl_applies_legacy_rule_while_standard_remains_pending(
    profiles, cohort, structural_waves
):
    """T13: Only the legacy ADL profile can run with these mapped sources."""
    standard = profiles["standard"]["variables"]["adl_count"]
    with pytest.raises(ConfigError, match=rf"variables\.adl_count\.cohorts\.{cohort}\.missing"):
        require_reviewed(standard, cohort, "standard", variable_name="adl_count")

    legacy = profiles["B_v1"]["variables"]["adl_count"]
    require_reviewed(legacy, cohort, "B_v1", variable_name="adl_count")
    spec = legacy["cohorts"][cohort]
    assert spec.get("structural_unavailable_waves", []) == structural_waves
    raw = pd.Series([0, "3", 6, 7, 97, -8, 2.5, ".d", "bad", None, "."])
    result = apply_count_range(
        raw,
        None,
        spec["valid_range"],
        missing=spec["missing"],
        legacy_missing=spec["legacy_missing"],
        warn_values=spec.get("warn_values", ()),
    )
    # B builds numeric input and retains counts that belong to np.arange(7).
    b_numeric = pd.to_numeric(raw, errors="coerce")
    b_count = b_numeric.where(b_numeric.isin(range(7))).astype("Int64")
    pd.testing.assert_series_equal(result.value, b_count)
    assert result.missing_reason.tolist() == [
        pd.NA,
        pd.NA,
        pd.NA,
        "invalid_value",
        "invalid_value",
        "invalid_value",
        "invalid_value",
        "extended_missing",
        "invalid_value",
        "system_missing",
        "system_missing",
    ]
    assert result.warning_mask.tolist() == [False, False, cohort == "KLoSA"] + [False] * 8


def test_pending_death_codes_require_explicit_status_rule(profiles):
    standard = profiles["standard"]["variables"]["wave_interview_status"]
    with pytest.raises(ConfigError, match=r"wave_interview_status\.cohorts\.ELSA\.death_codes"):
        require_reviewed(
            standard,
            "ELSA",
            "standard",
            variable_name="wave_interview_status",
            require_death_codes=True,
        )
    legacy = profiles["B_v1"]["variables"]["death"]
    require_reviewed(legacy, "ELSA", "B_v1", variable_name="death", require_death_codes=True)
    require_reviewed(
        profiles["A1_v1"]["variables"]["death"], "KLoSA", "A1_v1", variable_name="death"
    )


@pytest.mark.parametrize(
    ("fields", "expected_field"),
    [
        ({"status": "pending_codebook_review"}, "status"),
        ({"valid_range": "pending_codebook_review"}, "valid_range"),
        ({"missing": {"status": "pending_codebook_review"}}, "missing"),
        ({"death_codes": "pending_codebook_review"}, "death_codes"),
    ],
)
def test_pending_rule_error_points_to_effective_field(fields, expected_field):
    spec = {"cohorts": {"HRS": fields}}
    with pytest.raises(ConfigError, match=rf"variables\.outcome\.cohorts\.HRS\.{expected_field}"):
        require_reviewed(spec, "HRS", "standard", variable_name="outcome")


def test_binary_values_reuse_missing_normalization_and_preserve_upstream_reason():
    index = [10, 6, 10, 8, 2, 4, 7, 5]
    raw = pd.Series([0, "1", 2, -1, 0.5, None, ".d", "x"], index=index, dtype=object, name="diabe")
    reason = pd.Series([pd.NA] * 5 + ["refused", pd.NA, pd.NA], index=index, dtype="string")
    out = apply_binary(raw, reason, missing={"codes": {".d": "dont_know"}}, allow_negative=True)
    pd.testing.assert_series_equal(
        out.value, pd.Series([0, 1] + [pd.NA] * 6, index=index, name="diabe", dtype="Int64")
    )
    assert out.missing_reason.tolist() == [
        pd.NA,
        pd.NA,
        "invalid_value",
        "invalid_value",
        "invalid_value",
        "refused",
        "dont_know",
        "invalid_value",
    ]
    assert out.missing_reason.index.equals(raw.index)
    assert out.warning_mask.index.equals(raw.index)
    assert not out.warning_mask.any()


def test_binary_honors_cohort_negative_permission_and_pending_rule():
    spec = {"allow_negative": True, "cohorts": {"HRS": {"allow_negative": False}}}
    raw = pd.Series([-1])
    with pytest.raises(QualityError, match="undeclared negative"):
        apply_binary(raw, allow_negative=resolve_allow_negative(spec, spec["cohorts"]["HRS"]))
    with pytest.raises(ConfigError, match=r"binary outcome\.missing is pending_codebook_review"):
        apply_binary(raw, missing="pending_codebook_review")


@pytest.mark.parametrize(
    ("variable", "expected", "negative_reason"),
    [
        ("diabetes_self_report", [0, 1, 2, -9, pd.NA, pd.NA, pd.NA], pd.NA),
        ("hypertension", [0, 1, pd.NA, pd.NA, pd.NA, pd.NA, pd.NA], "invalid_value"),
    ],
)
def test_charls_b_v1_legacy_binary_rules(profiles, variable, expected, negative_reason):
    raw = pd.Series([0, "1", 2, -9, ".d", "unknown", None])
    cfg = profiles["B_v1"]["variables"][variable]
    require_reviewed(cfg, "CHARLS", "B_v1", variable_name=variable)
    spec = cfg["cohorts"]["CHARLS"]
    out = apply_binary(
        raw, legacy_missing=spec["legacy_missing"], legacy_binary_rule=spec["legacy_binary_rule"]
    )
    assert out.value.tolist() == expected
    assert out.missing_reason.tolist()[3:] == [
        negative_reason,
        "extended_missing",
        "invalid_value",
        "system_missing",
    ]
    assert out.warning_mask.all()


@pytest.mark.parametrize(
    ("profile", "variable", "expected_six", "expected_warning"),
    [
        ("B_v1", "adl_count", 6, True),
        ("A1_v1", "adl_count", pd.NA, False),
        ("A1_v1", "iadl_count", pd.NA, False),
    ],
)
def test_klosa_profile_count_bounds(profiles, profile, variable, expected_six, expected_warning):
    raw = pd.Series([0, 3, 6, 7, 2.5, None], index=[11, 3, 8, 1, 30, 44])
    spec = profiles[profile]["variables"][variable]["cohorts"]["KLoSA"]
    result = apply_count_range(raw, None, spec["valid_range"], warn_values=(6,))
    assert result.value.tolist() == [0, 3, expected_six, pd.NA, pd.NA, pd.NA]
    assert result.warning_mask.tolist() == [False, False, expected_warning, False, False, False]
    assert result.missing_reason.tolist() == [
        pd.NA,
        pd.NA,
        pd.NA if expected_warning else "invalid_value",
        "invalid_value",
        "invalid_value",
        "system_missing",
    ]
    any_limitation = derive_any_limitation(result.value)
    assert any_limitation.dtype == "boolean"
    assert any_limitation.index.equals(raw.index)
    assert any_limitation.tolist() == [
        False,
        True,
        True if expected_warning else pd.NA,
        pd.NA,
        pd.NA,
        pd.NA,
    ]


@pytest.mark.parametrize("status", ["structural_unavailable", "not_in_source"])
def test_share_w3_or_unmapped_hba1c_have_structural_reasons(status):
    index = pd.Index([8, 8, 21], name="row")
    out = structural_unavailable(index, status)
    assert out.value.index.equals(index)
    assert out.value.isna().all()
    assert out.missing_reason.tolist() == [status] * len(index)
    assert not out.warning_mask.any()


def test_elsa_death_wave_is_observed_beyond_the_followup_cap(profiles):
    variables = profiles["B_v1"]["variables"]
    spec = variables["death"]["cohorts"]["ELSA"]
    waves = variables["wave_interview_status"]["cohorts"]["ELSA"]["waves"]
    status = pd.DataFrame(1, index=[31, 6], columns=waves)
    status.loc[31, 8] = 5
    assert derive_death_wave(status, waves, spec["death_codes"]).tolist() == [8, pd.NA]
    assert death_followup_end_wave(spec, waves) == 6
    assert death_followup_end_wave({}, waves) == 10


def test_share_first_death_respects_actual_profile_waves(profiles):
    standard = profiles["standard"]["variables"]["wave_interview_status"]["cohorts"]["SHARE"]
    b_v1 = profiles["B_v1"]["variables"]["death"]["cohorts"]["SHARE"]
    status = pd.DataFrame(1, index=[2, 19, 3], columns=b_v1["waves"])
    status[2] = pd.Series([pd.NA, "6", None], index=status.index)
    status.loc[2, [3, 4]] = 5
    status.loc[19, 4] = 5
    pd.testing.assert_series_equal(
        derive_death_wave(status, list(reversed(b_v1["waves"])), b_v1["death_codes"]),
        pd.Series([3, 2, pd.NA], index=status.index, dtype="Int64", name="death_wave"),
    )
    assert standard["structural_unavailable_waves"] == [3]
    assert derive_death_wave(status.drop(columns=3), standard["waves"], [5, 6]).tolist() == [
        4,
        2,
        pd.NA,
    ]
    with pytest.raises(InputError, match=r"waves \[3\]"):
        derive_death_wave(status.drop(columns=3), b_v1["waves"], b_v1["death_codes"])


def test_make_death_date_preserves_index_and_rejects_invalid_components():
    index = [8, 3, 3, 6, 10, 2, 4, 20, 11, 98]
    year = pd.Series([2006, 2006, 2006, None, 2006, 2006.5, 1500, 2006, 2006, "bad"], index=index)
    month = pd.Series([3, 0, 13, 3, ".d", 3, 2, 2.5, ".", 2], index=index)
    out = make_death_date(year, month)
    expected = pd.Series(pd.NaT, index=index, dtype="datetime64[ns]", name="death_date")
    expected.iloc[0] = pd.Timestamp("2006-03-15")
    pd.testing.assert_series_equal(out.value, expected)
    assert out.missing_reason.tolist() == [
        pd.NA,
        "invalid_value",
        "invalid_value",
        "system_missing",
        "extended_missing",
        "invalid_value",
        "invalid_value",
        "invalid_value",
        "system_missing",
        "invalid_value",
    ]


def test_klosa_eol_priority_conflict_and_event_after_baseline(profiles):
    index = [9, 5, 3, 5, 7, 12]
    spec = profiles["A1_v1"]["variables"]["death"]["cohorts"]["KLoSA"]
    core = pd.Series(
        pd.to_datetime([None, "2006-02-15", "2006-03-15", "2006-04-15", None, None]), index=index
    )
    eol = pd.Series(
        pd.to_datetime(["2006-01-15", None, "2006-03-15", "2006-05-15", None, "2006-02-15"]),
        index=index,
    )
    chosen = resolve_death_date(core, eol, spec["date_precedence"])
    assert chosen.date.index.equals(core.index)
    assert chosen.date_source.tolist() == ["eol", "core", "eol", "eol", pd.NA, "eol"]
    assert chosen.date_conflict.tolist() == [False, False, False, True, False, False]
    assert chosen.date.iloc[3] == pd.Timestamp("2006-05-15")
    assert chosen.date.iloc[1] == core.iloc[1]
    baseline = pd.Series(pd.Timestamp("2006-02-15"), index=index)
    baseline.iloc[5] = pd.NaT
    assert event_after_baseline_mask(chosen.date, baseline).tolist() == [
        False,
        False,
        True,
        True,
        False,
        False,
    ]


def test_post_death_response_mask_checks_only_later_completed_interviews():
    index = [11, 8, 8, 3, 6, 2, 7]
    status = pd.DataFrame(
        {"wave": [1, 2, 3, 4, 5, None, 8], "status": [1, 1, "1", 5, 1, 1, None]}, index=index
    )
    death = pd.Series([2, 2, 2, 2, pd.NA, 2, 2], index=index, dtype="Int64")
    expected = pd.Series(
        [False, False, True, False, False, False, False], index=index, name="post_death_response"
    )
    pd.testing.assert_series_equal(post_death_response_mask(status, death, [1]), expected)


def test_rowwise_outcome_rejects_mismatched_indices():
    with pytest.raises(InputError, match="identical indices"):
        make_death_date(pd.Series([2006, 2007], index=[2, 4]), pd.Series([2, 3], index=[4, 2]))


@pytest.mark.parametrize("codes", [None, [], "pending_codebook_review", [True], [float("nan")]])
def test_death_wave_rejects_unconfigured_or_invalid_codes(codes):
    with pytest.raises(ConfigError, match="death_codes requires explicit"):
        derive_death_wave(pd.DataFrame({1: [5]}), [1], codes)


def test_followup_cap_has_to_be_a_configured_wave():
    with pytest.raises(ConfigError, match="followup_cap_wave must be a configured status wave"):
        death_followup_end_wave({"followup_cap_wave": 6}, [1, 2, 4, 8])
