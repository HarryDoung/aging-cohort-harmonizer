"""Synthetic profile checks for identifier construction and survey design."""

from copy import deepcopy
from pathlib import Path

import pandas as pd
import pyreadstat
import pytest
import yaml

import aging_cohort_harmonizer
from aging_cohort_harmonizer.config import merge_profile
from aging_cohort_harmonizer.errors import ConfigError, InputError, QualityError
from aging_cohort_harmonizer.ids_design import build_design_keys
from aging_cohort_harmonizer.survey_design import (
    design_degrees_of_freedom,
    select_cluster_key,
    select_survey_design,
)

_FIXTURES = Path(__file__).parent / "fixtures" / "synthetic"
_MAPPING = Path(aging_cohort_harmonizer.__file__).parent / "mappings" / "harmonization.yaml"


@pytest.fixture(scope="module")
def profiles():
    document = yaml.safe_load(_MAPPING.read_text(encoding="utf-8"))
    return {name: merge_profile(document, name) for name in ("standard", "B_v1", "A1_v1")}


def test_person_and_household_keys_follow_profile(profiles):
    share = pd.DataFrame({"mergeid": ["001", "002"], "country": [1, 2], "hhid7": ["003", "003"]})
    keys = build_design_keys(share, profiles["standard"], "SHARE", analysis_wave=7)
    assert keys.person_id.tolist() == ["SHARE|001", "SHARE|002"]
    assert keys.household_id.tolist() == ["SHARE|1|003", "SHARE|2|003"]
    assert keys.psu.isna().all()

    hrs = pd.DataFrame({"hhidpn": ["001"], "hhid": ["003"], "raestrat": [10], "raehsamp": [2]})
    keys = build_design_keys(hrs, profiles["standard"], "HRS")
    assert keys.person_id.tolist() == ["HRS|001"]
    assert keys.household_id.tolist() == ["HRS|003"]
    assert keys.stratum.tolist() == ["HRS|10"]
    assert keys.psu.tolist() == ["HRS|10|2"]
    assert keys.singleton_psu.tolist() == [True]


def test_klosa_baseline_design_uses_raw_ed_and_checks_nesting(profiles):
    frame = pd.DataFrame(
        {
            "pid": ["001", "002", "003", "004"],
            "hhid": [1, 2, 3, 4],
            "r1iwstat": [1, 1, 1, 0],
            "raestrat": [10, 10, 20, 20],
            "raw_w1.ed": [31, 32, 33, 31],
            "raeclust": [71, 72, 73, 74],
            "r1wtresp": [2, 3, 4, 5],
        }
    )
    mapping = profiles["A1_v1"]
    keys = build_design_keys(frame, mapping, "KLoSA", analysis_wave=1)
    assert keys.psu.iloc[:3].tolist() == ["KLoSA|31", "KLoSA|32", "KLoSA|33"]
    assert pd.isna(keys.psu.iloc[3])
    assert keys.singleton_psu.tolist() == [False, False, True, False]
    assert build_design_keys(frame, mapping, "KLoSA", analysis_wave=2).psu.isna().all()

    design = select_survey_design(frame, mapping, "KLoSA", analysis_wave=2)
    assert design.weight_variable.tolist() == ["r1wtresp"] * 4
    assert design.eligible.tolist() == [True, True, True, False]
    assert design_degrees_of_freedom(design) == 1
    assert select_cluster_key(frame, mapping, "KLoSA", role="primary_model").iloc[0] == "001"
    assert (
        select_cluster_key(frame, mapping, "KLoSA", role="weighted_sensitivity").iloc[0]
        == "KLoSA|10|31"
    )

    with pytest.raises(QualityError, match="more than one stratum"):
        build_design_keys(frame.assign(r1iwstat=1), mapping, "KLoSA")


@pytest.mark.parametrize(
    ("fixture", "expected"),
    [("share_core.dta", "r7wtrespc"), ("share_core_no_r7wtrespc.dta", "r7wtresp")],
)
def test_share_w7_weight_uses_override_only_when_column_present(profiles, fixture, expected):
    frame, _ = pyreadstat.read_dta(_FIXTURES / fixture)
    frame["onset_wave"] = 7
    mapping = profiles["B_v1"]
    design = select_survey_design(frame, mapping, "SHARE")
    assert design.weight_variable.eq(expected).all()
    pd.testing.assert_series_equal(
        design.survey_weight, frame[expected].astype("Float64").rename("survey_weight")
    )
    design = select_survey_design(frame.assign(**{expected: pd.NA}), mapping, "SHARE")
    assert design.weight_variable.eq(expected).all()
    assert not design.eligible.any()


def test_entry_household_and_onset_psu_use_their_own_wave_rules(profiles):
    frame = pd.DataFrame(
        {
            "idauniq": ["001", "002", "003", "004"],
            "entry_wave": [1, 2, 1, None],
            "onset_wave": [2, 1, 2, None],
            "hh1hhidc": ["A", "B", "", "C"],
            "hh2hhidc": ["C", None, None, "D"],
            "hh2hhid": ["preferred", "alternate", None, "D"],
            "r1wtresp": [2, 0, 3, 4],
            "r2wtresp": [4, 3, 2, 1],
        },
        index=[8, 3, 8, 1],
    )
    mapping = profiles["B_v1"]
    keys = build_design_keys(frame, mapping, "ELSA")
    assert keys.household_id.iloc[0] == "1:A"
    assert keys.household_id.iloc[1:].isna().all()
    design = select_survey_design(frame, mapping, "ELSA")
    assert design.psu.iloc[:2].tolist() == ["ELSA|preferred", "ELSA|B"]
    assert design.psu.iloc[2:].isna().all()
    assert design.survey_weight.iloc[:3].tolist() == [4, 0, 2]
    assert design.eligible.tolist() == [True, False, False, False]
    assert design.singleton_psu.tolist() == [True, False, False, False]
    with pytest.raises(QualityError, match="degrees of freedom"):
        design_degrees_of_freedom(design)

    with pytest.raises(InputError, match="r2wtresp"):
        select_survey_design(frame.drop(columns="r2wtresp"), mapping, "ELSA")
    with pytest.raises(InputError, match="hh2hhid or hh2hhidc"):
        select_survey_design(frame.drop(columns=["hh2hhid", "hh2hhidc"]), mapping, "ELSA")


def test_klosa_b_v1_keeps_household_psu_and_legacy_missing_stratum(profiles):
    design = select_survey_design(
        pd.DataFrame({"onset_wave": [2], "r2wtresp": [1], "hhid": ["001"], "raestrat": [None]}),
        profiles["B_v1"],
        "KLoSA",
    )
    assert design.psu.tolist() == ["KLoSA|001"]
    assert design.stratum.tolist() == ["KLoSA|MISSING_STRATUM"]
    assert design.eligible.tolist() == [True]


def test_standard_analysis_wave_selects_weights_and_preserves_raw_invalid_weights(profiles):
    frame = pd.DataFrame(
        {"wave": [1, 2, 2, 1], "r1wtresp": [2, 5, 9, ".d"], "r2wtresp": [1, -0.5, float("inf"), 4]}
    )
    design = select_survey_design(frame, profiles["standard"], "ELSA")
    assert design.survey_weight.iloc[:3].tolist() == [2, -0.5, float("inf")]
    assert pd.isna(design.survey_weight.iloc[3])
    assert design.weight_variable.tolist() == ["r1wtresp", "r2wtresp", "r2wtresp", "r1wtresp"]
    assert design.eligible.tolist() == [True, False, False, False]


@pytest.mark.parametrize("person_id", [None, ""])
def test_missing_person_identifier_is_a_quality_error(profiles, person_id):
    frame = pd.DataFrame(
        {
            "hhidpn": ["001", person_id],
            "hhid": ["003", "004"],
            "raestrat": [10, 10],
            "raehsamp": [1, 2],
        }
    )
    with pytest.raises(QualityError, match="missing person identifier"):
        build_design_keys(frame, profiles["standard"], "HRS")


@pytest.mark.parametrize("bad", [2.5, 0, -1, "x"])
@pytest.mark.parametrize("column", ["entry_wave", "onset_wave"])
def test_non_positive_integer_wave_selector_is_a_quality_error(profiles, column, bad):
    frame = pd.DataFrame(
        {
            "idauniq": ["001", "002"],
            "entry_wave": [1, 2],
            "onset_wave": [2, 1],
            "hh1hhidc": ["A", "B"],
            "hh2hhidc": ["C", "D"],
            "hh2hhid": ["E", "F"],
            "r1wtresp": [2, 3],
            "r2wtresp": [4, 5],
        }
    ).assign(**{column: [1, bad]})
    call = build_design_keys if column == "entry_wave" else select_survey_design
    with pytest.raises(QualityError, match="wave selector must contain positive integers"):
        call(frame, profiles["B_v1"], "ELSA")


@pytest.fixture
def share_key_inputs(profiles):
    frame = pd.DataFrame({"mergeid": ["001"], "country": [1], "hhid7": ["003"]}, index=[9])
    return frame, deepcopy(profiles["standard"])


def test_person_identifier_requires_one_source_column(share_key_inputs):
    frame, mapping = share_key_inputs
    mapping["variables"]["source_person_id"]["cohorts"]["SHARE"]["source"] = ["mergeid", "country"]

    with pytest.raises(ConfigError, match=r"source_person_id\.SHARE requires one source column"):
        build_design_keys(frame, mapping, "SHARE", analysis_wave=7)


@pytest.mark.parametrize(
    ("section", "message"),
    [
        ("cluster_key", r"cluster_key\.SHARE\.key is not configured"),
        ("design", r"design\.SHARE is not configured"),
    ],
)
def test_required_key_configuration_is_missing(share_key_inputs, section, message):
    frame, mapping = share_key_inputs
    del mapping[section]["SHARE"]

    with pytest.raises(ConfigError, match=message):
        build_design_keys(frame, mapping, "SHARE", analysis_wave=7)


@pytest.mark.parametrize(
    ("overrides", "analysis_wave", "message"),
    [
        pytest.param(
            {"wave_rule": "none"}, 7, "wave household requires a wave rule", id="missing-wave-rule"
        ),
        pytest.param(
            {"key": "concat(country)"}, 7, "concat requires at least two", id="short-concat"
        ),
        pytest.param(
            {"key": "country + hhid7"}, 7, "invalid key expression", id="invalid-expression"
        ),
        pytest.param(
            {"key": "concat(country, 7)"}, 7, "invalid key component", id="invalid-component"
        ),
        pytest.param({}, 0, "analysis_wave must be a positive integer", id="invalid-fixed-wave"),
        pytest.param(
            {"wave_rule": "unknown_wave"},
            7,
            "unsupported wave rule 'unknown_wave'",
            id="unknown-rule",
        ),
    ],
)
def test_invalid_household_key_configuration(share_key_inputs, overrides, analysis_wave, message):
    frame, mapping = share_key_inputs
    mapping["cluster_key"]["SHARE"].update(overrides)

    with pytest.raises(ConfigError, match=rf"cluster_key\.SHARE\.key: {message}"):
        build_design_keys(frame, mapping, "SHARE", analysis_wave=analysis_wave)


def test_null_household_key_configuration_returns_aligned_missing_key(share_key_inputs):
    frame, mapping = share_key_inputs
    mapping["cluster_key"]["SHARE"]["key"] = None

    keys = build_design_keys(frame.drop(columns="hhid7"), mapping, "SHARE", analysis_wave=7)

    assert keys.person_id.tolist() == ["SHARE|001"]
    pd.testing.assert_series_equal(
        keys.household_id,
        pd.Series(pd.NA, index=frame.index, name="household_id", dtype="string"),
    )
