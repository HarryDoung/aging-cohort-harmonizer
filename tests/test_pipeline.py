"""Exercise the configured outcome pipeline from synthetic Stata input."""

import subprocess
import sys
from pathlib import Path

import pandas as pd
import pyreadstat
import pytest
import yaml

from aging_cohort_harmonizer.config import load_config
from aging_cohort_harmonizer.errors import ConfigError, InputError, PendingReviewError, QualityError
from aging_cohort_harmonizer.pipeline import harmonize_cohort

_MAPPING = (
    Path(__file__).resolve().parents[1] / "src/aging_cohort_harmonizer/mappings/harmonization.yaml"
)


def _config(tmp_path, cohort, waves, files, profile, *, join=None):
    sources = {}
    for name, frame in files.items():
        path = tmp_path / f"{name}.dta"
        pyreadstat.write_dta(frame, path)
        sources[name] = {"path": path.name, "format": "stata", "version": "synthetic"}
    entry = {"waves": waves, "files": sources}
    if join:
        entry["join"] = join
    path = tmp_path / "local_config.yaml"
    path.write_text(
        yaml.safe_dump({"schema_version": 1, "cohorts": {cohort: entry}, "profiles": [profile]}),
        encoding="utf-8",
    )
    return load_config(path, mapping_path=_MAPPING, profile=profile)


def test_standard_death_is_gated_and_default_reports_pending(tmp_path):
    source = pd.DataFrame(
        {
            "hhidpn": ["001"],
            "r1iwstat": [5],
            "r1diabe": [1],
            "r1hearte": [0],
            "r1stroke": [0],
            "r1hibpe": [0],
        }
    )
    cfg = _config(tmp_path, "HRS", [1], {"core": source}, "standard")
    with pytest.raises(PendingReviewError, match=r"standard: variables\.death\.cohorts\.HRS"):
        harmonize_cohort(cfg, "HRS", outcomes=["death"])

    result = harmonize_cohort(cfg, "HRS")
    assert result.data["diabetes_self_report"].tolist() == [1]
    assert "death_wave" not in result.data
    assert "death_date" not in result.data
    covered = result.coverage.set_index(["variable", "wave"])
    assert covered.loc[("death", 1), "status"] == "pending_review"
    assert covered.loc[("diabetes_medication", 1), "status"] == "pending_review"
    assert covered.loc[("adl_count", 1), "status"] == "structural_unavailable"
    quality = result.quality.set_index(["variable", "rule_id"])
    assert quality.loc[("death", "pending_review"), "severity"] == "warning"
    assert quality.loc[("adl_count", "structural_unavailable"), "severity"] == "info"


def test_default_run_rejects_missing_death_cohort_in_configured_profile(tmp_path):
    source = pd.DataFrame({"idauniq": ["001"]})
    cfg = _config(tmp_path, "ELSA", [1], {"core": source}, "B_v1")
    del cfg["mapping"]["variables"]["death"]["cohorts"]["ELSA"]
    with pytest.raises(ConfigError, match=r"B_v1: variables\.death\.cohorts\.ELSA") as error:
        harmonize_cohort(cfg, "ELSA")
    assert type(error.value) is ConfigError


def test_b_v1_elsa_outcomes_keep_death_beyond_cap(tmp_path):
    waves = list(range(1, 11))
    columns = {"IDAUNIQ": ["0001", "0002"]}
    for wave in waves:
        columns[f"r{wave}iwstat"] = [5 if wave == 8 else 1, 1]
        columns[f"r{wave}adla"] = [2.5 if wave == 8 else 6, 0]
        columns[f"r{wave}diabe"] = [-18 if wave == 8 else 1, 0]
    cfg = _config(tmp_path, "ELSA", waves, {"core": pd.DataFrame(columns)}, "B_v1")
    result = harmonize_cohort(cfg, "ELSA", outcomes=["diabetes_self_report", "adl_count", "death"])
    assert result.profile == "B_v1"
    rows = result.data.set_index(["person_id", "wave"])
    at_death = rows.loc[("ELSA|0001", 8)]
    assert at_death["death_wave"] == 8
    assert at_death["death_followup_end_wave"] == 6
    assert at_death["wave_interview_status"] == 5
    assert not at_death["post_death_response"]
    assert rows.loc[("ELSA|0001", 9), "post_death_response"]
    assert pd.isna(rows.loc[("ELSA|0002", 9), "death_wave"])
    assert pd.isna(at_death["diabetes_self_report"])
    assert at_death["diabetes_self_report__missing_reason"] == "refused"
    assert pd.isna(at_death["adl_count"])
    assert at_death["adl_count__missing_reason"] == "invalid_value"
    assert rows.loc[("ELSA|0001", 9), "adl_any_limitation"]
    assert not rows.loc[("ELSA|0001", 9), "adl_count__warning"]
    covered = result.coverage.set_index(["variable", "wave"])
    assert covered.loc[("death", 8), "source_column"] == "core.r8iwstat"
    assert covered.loc[("diabetes_self_report", 8), "source_column"] == "core.r8diabe"
    issues = result.quality.loc[result.quality["severity"].eq("error"), ["wave", "rule_id"]]
    assert issues.values.tolist() == [[9, "post_death_response"], [10, "post_death_response"]]


def test_b_v1_default_run_exports_person_sequence_and_model_intervals(tmp_path):
    waves = [1, 2, 3, 4]
    columns = {
        "hhidpn": ["0001", "0002"],
        "hhid": ["h1", "h2"],
        "raestrat": [10, 10],
        "raehsamp": [1, 2],
        "ragender": [1, 2],
        "raeduc": [2, 4],
    }
    for wave in waves:
        columns[f"r{wave}iwstat"] = [1, 1]
        columns[f"r{wave}agey_b"] = [49 + wave, 50 + wave]
        columns[f"r{wave}bmi"] = [25, 27]
        columns[f"r{wave}smoken"] = [0, 1]
        columns[f"r{wave}diabe"] = [int(wave >= 2), int(wave >= 3)]
        columns[f"r{wave}hearte"] = [int(wave >= 3), int(wave >= 2)]
        columns[f"r{wave}stroke"] = [0, 0]
        columns[f"r{wave}hibpe"] = [0, 1]
        columns[f"r{wave}wtresp"] = [2.0, 3.0]
        columns[f"r{wave}wtcrnh"] = [2.0, 3.0]
    for wave in [2, 3, 4]:
        columns[f"r{wave}adl5a"] = [1 if wave == 4 else 0, 0]

    cfg = _config(tmp_path, "HRS", waves, {"core": pd.DataFrame(columns)}, "B_v1")
    cfg["mapping"]["variables"]["wave_interview_status"]["cohorts"]["HRS"]["waves"] = waves
    cfg["mapping"]["wave_years"]["HRS"]["years"] = {
        str(wave): 1992 + 2 * (wave - 1) for wave in waves
    }
    result = harmonize_cohort(cfg, "HRS")

    assert result.person is not None
    assert result.model_intervals is not None
    people = result.person.set_index("id")
    assert people.loc["0001", "group"] == "DM->CVD"
    assert people.loc["0001", "first_disease_history"] == "incident"
    assert people.loc["0001", "incident_eligible_common"] == 1
    assert people.loc["0001", "household_id"] == "h1"
    assert people.loc["0001", "weight_variable"] == "r3wtcrnh"
    assert result.model_intervals.query("id == '0001'")["event_adl"].tolist() == [1]
    from validation.check_model_input_contract import check_b_contract

    assert check_b_contract(result.person, result.model_intervals) == {
        "person": [],
        "person_wave": [],
    }


def test_b_v1_share_w3_is_available_for_death_but_structural_for_adl(tmp_path):
    waves = [1, 2, 4, 5, 6, 7, 8, 9]
    columns = {
        "mergeid": ["001"],
        **{f"r{wave}iwstat": [6 if wave == 3 else 1] for wave in range(1, 10)},
        **{f"r{wave}adla": [1] for wave in waves},
    }
    cfg = _config(tmp_path, "SHARE", waves, {"core": pd.DataFrame(columns)}, "B_v1")
    result = harmonize_cohort(cfg, "SHARE", outcomes=["adl_count", "death"])
    row = result.data.set_index("wave").loc[3]
    assert row["death_wave"] == 3
    assert pd.isna(row["adl_any_limitation"])
    assert row["adl_count__missing_reason"] == "structural_unavailable"
    covered = result.coverage.set_index(["variable", "wave"])
    assert covered.loc[("death", 3), "status"] == "mapped"
    assert covered.loc[("adl_count", 3), "status"] == "structural_unavailable"
    w3_findings = result.quality.loc[result.quality["wave"].eq(3), "rule_id"]
    assert w3_findings.tolist() == ["structural_unavailable"]


@pytest.mark.parametrize(
    ("cohort", "id_column", "waves"),
    [
        ("ELSA", "idauniq", range(1, 11)),
        ("SHARE", "mergeid", [1, 2, 4, 5, 6, 7, 8, 9]),
    ],
)
def test_b_v1_default_run_reads_wave_specific_primary_keys_and_weight_candidates(
    tmp_path, cohort, id_column, waves
):
    columns = {id_column: ["001"], "ragender": [1], "raeducl": [2]}
    for wave in waves:
        for suffix, value in {
            "iwstat": 1,
            "agey": 60,
            "smoken": 0,
            "diabe": int(wave >= 2),
            "rxdiab": 0,
            "hearte": int(wave >= 4),
            "stroke": 0,
            "hibpe": 0,
            "adla": 0,
        }.items():
            columns[f"r{wave}{suffix}"] = [value]
        if cohort != "SHARE" or wave != 7:
            columns[f"r{wave}wtresp"] = [2.0]
        if cohort == "ELSA":
            columns[f"hh{wave}hhidc"] = ["010"]
            if wave in {2, 4, 6, 8}:
                columns[f"r{wave}mbmi"] = [26]
        else:
            columns[f"hhid{wave}"] = ["010"]
            columns[f"r{wave}bmi"] = [26]
    if cohort == "SHARE":
        columns.update(country=[1], hhid3=["010"], r3iwstat=[0], r7wtrespc=[3.0])

    cfg = _config(tmp_path, cohort, list(waves), {"core": pd.DataFrame(columns)}, "B_v1")
    waves_result = harmonize_cohort(cfg, cohort).data.set_index("wave")

    if cohort == "ELSA":
        assert waves_result.loc[4, "household_id"] == "4:010"
        assert waves_result.loc[4, "psu"] == "ELSA|010"
    else:
        assert waves_result.loc[4, "household_id"] == "1.0:4:010"
        assert waves_result.loc[7, "weight_variable"] == "r7wtrespc"
        assert pd.isna(waves_result.loc[3, "survey_weight"])
        assert waves_result.loc[3, "wave_interview_status"] == 0


def test_b_v1_mhas_heart_disease_uses_wave_specific_heart_attack_fallback(tmp_path):
    source = pd.DataFrame(
        {
            "unhhidnp": ["person-1", "person-2", "person-3"],
            "r1hrtatte": [1, 0, 0],
            "r2hrtatte": [0, 1, 0],
            "r3hrtatte": [0, 0, 0],
            "r4hearte": [0, 0, 0],
            "r4hrtatte": [1, 0, 0],
            "r5hearte": [1, 0, pd.NA],
            "r5hrtatte": [0, 1, 1],
            "r6hearte": [pd.NA, 0, 0],
            "r6hrtatte": [0, 0, 0],
        }
    )
    cfg = _config(
        tmp_path,
        "MHAS",
        [1, 2, 3, 4, 5, 6],
        {"core": source},
        "B_v1",
    )

    result = harmonize_cohort(cfg, "MHAS", outcomes=["heart_disease"])
    values = result.data.pivot(index="person_id", columns="wave", values="heart_disease")

    assert values.loc["MHAS|person-1", 1] == 1
    assert values.loc["MHAS|person-2", 2] == 1
    assert values.loc["MHAS|person-1", 4] == 1
    assert values.loc["MHAS|person-2", 5] == 1
    assert values.loc["MHAS|person-3", 5] == 1
    rescued = result.data.query("person_id == 'MHAS|person-3' and wave == 5").iloc[0]
    assert pd.isna(rescued["heart_disease__missing_reason"])
    assert rescued["heart_disease__warning"]
    assert values.loc["MHAS|person-3", 6] == 0
    assert pd.isna(values.loc["MHAS|person-1", 6])
    mapped = result.coverage.query("variable == 'heart_disease'")
    assert mapped["status"].eq("mapped").all()
    assert mapped.set_index("wave").loc[1, "source_column"] == "core.r1hrtatte"
    assert mapped.set_index("wave").loc[4, "source_column"] == "core.r4hearte"


def test_a1_v1_uses_joined_eol_date_and_strict_baseline(tmp_path):
    core = pd.DataFrame(
        {
            "pid": ["0001", "0002", "0003"],
            "r1iwy": [2006, 2006, 2006],
            "r1iwm": [1, 2, 1],
            "radyear": [2006, 2006, None],
            "radmonth": [2, 2, None],
        }
    )
    eol = pd.DataFrame({"pid": ["0001"], "raxyear": [2006], "raxmonth": [3]})
    join = {
        "master": "harmonized",
        "key": {"name": "pid", "dtype": "string"},
        "cardinality": {"eol": "one_to_one"},
        "column_prefixes": {"eol": "exit_"},
    }
    cfg = _config(tmp_path, "KLoSA", [1, 2], {"harmonized": core, "eol": eol}, "A1_v1", join=join)
    result = harmonize_cohort(cfg, "KLoSA", outcomes=["death"])
    rows = result.data.set_index(["person_id", "wave"])
    assert rows.loc[("KLoSA|0001", 1), "death_date"] == pd.Timestamp("2006-03-15")
    assert rows.loc[("KLoSA|0001", 2), "death_date_source"] == "eol"
    assert rows.loc[("KLoSA|0001", 2), "death_date_conflict"]
    assert rows.loc[("KLoSA|0001", 1), "death_event"]
    assert rows.loc[("KLoSA|0002", 1), "death_date_source"] == "core"
    assert not rows.loc[("KLoSA|0002", 1), "death_event"]
    assert pd.isna(rows.loc[("KLoSA|0003", 1), "death_date"])
    assert not rows.loc[("KLoSA|0003", 1), "death_event"]
    assert result.quality["rule_id"].tolist() == ["death_date_conflict"]
    assert result.quality["wave"].isna().all()
    with pytest.raises(ConfigError, match=r"adl_count\.cohorts\.KLoSA\.missing"):
        harmonize_cohort(cfg, "KLoSA", outcomes=["adl_count"])


def test_a1_v1_derives_iadl_after_missing_rule_is_reviewed(tmp_path):
    source = pd.DataFrame({"pid": ["001", "002", "003"], "r1iadlb": [3, 4, None]})
    cfg = _config(tmp_path, "KLoSA", [1], {"harmonized": source}, "A1_v1")
    with pytest.raises(ConfigError, match=r"iadl_count\.cohorts\.KLoSA\.missing"):
        harmonize_cohort(cfg, "KLoSA", outcomes=["iadl_count"])

    # Supply a reviewed rule for this synthetic input only.
    cfg["mapping"]["variables"]["iadl_count"]["cohorts"]["KLoSA"]["missing"] = {"codes": {}}
    result = harmonize_cohort(cfg, "KLoSA", outcomes=["iadl_count"])
    assert result.data["iadl_count"].tolist() == [3, pd.NA, pd.NA]
    assert result.data["iadl_any_limitation"].tolist() == [True, pd.NA, pd.NA]
    assert result.data["iadl_count__missing_reason"].tolist() == [
        pd.NA,
        "invalid_value",
        "system_missing",
    ]


def test_required_outcome_source_absence_is_reported_by_reader(tmp_path):
    cfg = _config(tmp_path, "ELSA", [1], {"core": pd.DataFrame({"idauniq": ["001"]})}, "B_v1")
    with pytest.raises(InputError, match="r1adla"):
        harmonize_cohort(cfg, "ELSA", outcomes=["adl_count"])


def test_b_v1_checks_status_waves_outside_selected_columns(tmp_path):
    waves = list(range(1, 11))
    columns = {"idauniq": ["001"], **{f"r{wave}iwstat": [1] for wave in [*waves, 11]}}
    cfg = _config(tmp_path, "ELSA", waves, {"core": pd.DataFrame(columns)}, "B_v1")
    with pytest.raises(QualityError, match=r"waves \[11\] in file but not in status waves"):
        harmonize_cohort(cfg, "ELSA", outcomes=["death"])


def test_b_v1_emits_legacy_person_covariates_from_synthetic_source(tmp_path):
    waves = list(range(1, 17))
    source = {
        "hhidpn": ["p1", "p2", "p3", "p4"],
        "hhid": ["h1", "h2", "h3", "h4"],
        "raestrat": [1, 1, 2, 2],
        "raehsamp": [1, 2, 1, 2],
        "ragender": [1, 2, 1, 9],
        "raeduc": [1, 2, 4, 9],
    }
    for wave in waves:
        source[f"r{wave}iwstat"] = [1, 1, 1, 1]
        source[f"r{wave}agey_b"] = [65, 70, 75, 80]
        source[f"r{wave}bmi"] = [11, 12, 70, 71]
        source[f"r{wave}smoken"] = [0, 1, 2, 1]
        source[f"r{wave}diabe"] = [0, 0, 0, 0]
        source[f"r{wave}hearte"] = [0, 0, 0, 0]
        source[f"r{wave}stroke"] = [0, 0, 0, 0]
        source[f"r{wave}hibpe"] = [0, 0, 0, 0]
        source[f"r{wave}adl5a"] = [0, 0, 0, 0]
        source[f"r{wave}wtresp"] = [1, 1, 1, 1]
        source[f"r{wave}wtcrnh"] = [1, 1, 1, 1]
    cfg = _config(tmp_path, "HRS", waves, {"core": pd.DataFrame(source)}, "B_v1")

    result = harmonize_cohort(cfg, "HRS")

    first_wave = result.data.query("wave == 1").set_index("person_id")
    assert first_wave["age"].tolist() == [65, 70, 75, 80]
    assert first_wave["sex"].tolist() == [0, 1, 0, pd.NA]
    assert first_wave["education"].tolist() == [1, 2, 3, pd.NA]
    assert first_wave["body_mass_index"].tolist() == [pd.NA, 12, 70, pd.NA]
    assert first_wave["smoking"].tolist() == [0, 1, pd.NA, 1]
    coverage = result.coverage.set_index(["variable", "wave"])
    assert coverage.loc[("smoking", 1), "status"] == "mapped"


def test_a1_v1_emits_frozen_baseline_adjustment_fields(tmp_path):
    core_columns = {
        "pid": ["0001", "0002", "0003"],
        "ragender": [2, 1, None],
        "raeduc_k": [1, 4, 9],
        "r1agey": [65, 70, 75],
        "r1bmi": [9, 10, 71],
        "r1diablmt": [1, 0, None],
        "r1lunge": [0, 0, 0],
        "r1arthre": [0, 1, 0],
        "r1cancre": [0, 0, None],
        "r1psyche": [0, 0, 0],
        "r1adlwb": [0, 1, None],
        "r1iadlb": [0, 0, None],
        "r1cesd10a": [8, 10, None],
        "r1gripsum": [18, 27, None],
        "r1wtresp": [1.5, 2.0, 3.0],
        "raestrat": [1, 1, 1],
        "r1rural": [1, 0, 2],
        "r1mstat": [1, 4, 8],
        "r1itothhinc": [3, 7, -8],
        "r1iwstat": [1, 1, 1],
        "r1iwy": [2006, 2006, 2006],
        "r1iwm": [1, 2, 3],
        "radyear": [2006, 2006, 2006],
        "radmonth": [1, 2, 3],
        "r1diabe": [1, 1, 0],
        "r1hibpe": [0, 1, 0],
        "r1hearte": [0, 0, 1],
        "r1stroke": [0, 0, 0],
    }
    for wave in range(2, 9):
        core_columns[f"r{wave}agey"] = [65, 70, 75]
        core_columns[f"r{wave}bmi"] = [20, 25, 30]
        core_columns[f"r{wave}diabe"] = [1, 1, 0]
        core_columns[f"r{wave}rxdiab"] = [0, 0, 0]
        core_columns[f"r{wave}hibpe"] = [0, 1, 0]
        core_columns[f"r{wave}hearte"] = [0, 0, 1]
        core_columns[f"r{wave}stroke"] = [0, 0, 0]
    core_columns["r1rxdiab"] = [0, 0, 0]
    core = pd.DataFrame(core_columns)
    eol = pd.DataFrame({"pid": pd.Series(dtype="string"), "raxyear": [], "raxmonth": []})
    raw_w1 = pd.DataFrame(
        {"pid": ["0001", "0002", "0003"], "ed": [1, 2, 3], "w01wgt_c": [1.5, 2.0, 3.0]}
    )
    join = {
        "master": "harmonized",
        "key": {"name": "pid", "dtype": "string"},
        "cardinality": {"eol": "one_to_one", "raw_w1": "one_to_one"},
        "column_prefixes": {"eol": "exit_", "raw_w1": "raw_w1."},
    }
    cfg = _config(
        tmp_path,
        "KLoSA",
        [1],
        {"harmonized": core, "eol": eol, "raw_w1": raw_w1},
        "A1_v1",
        join=join,
    )

    result = harmonize_cohort(cfg, "KLoSA")

    rows = result.data.set_index("person_id")
    assert rows["female"].tolist() == [True, False, pd.NA]
    assert rows["education_group"].tolist() == [0, 1, 2]
    assert rows["bmi"].tolist() == [pd.NA, 10, pd.NA]
    assert rows["a1_diabetes_activity_limit"].tolist() == [1, 0, pd.NA]
    assert rows["a1_iadl_count"].tolist() == [0, 0, pd.NA]
    assert rows["survey_weight"].tolist() == [1.5, 2.0, 3.0]
    assert rows["rural"].tolist() == [1, 0, pd.NA]
    assert rows["partnered"].tolist() == [1, 0, 0]
    assert rows["income_log2"].tolist() == [2.0, 3.0, pd.NA]

    # Hand-computed features. The nondiabetic third record is outside A1.
    pd.DataFrame(
        {
            "pid": ["0001", "0002"],
            "diabetes_treatment": [0, 0],
            "multimorbidity": [0, 1],
            "functional_limitation": [0, 1],
            "depressive_symptoms": [0, 1],
            "bmi_group": [None, 0],
            "low_grip": [0, 1],
            "diabetes_activity_limit": [1, 0],
            "age": [65, 70],
            "female": [1, 0],
            "comorbidity_count": [0, 2],
            "adl_count": [0, 1],
            "iadl_count": [0, 0],
            "cesd10": [8, 10],
            "bmi": [None, 10],
            "grip_kg": [18, 27],
        }
    ).to_csv(tmp_path / "a1_baseline_cohort.csv", index=False)
    # The CLI uses the example file's raw-W1 and EOL prefixes.
    output = tmp_path / "reports" / "features.md"
    script = _MAPPING.parents[3] / "validation/check_a1_lca_features.py"
    subprocess.run(
        [
            sys.executable,
            str(script),
            "--main-file",
            str(tmp_path / "harmonized.dta"),
            "--w1-file",
            str(tmp_path / "raw_w1.dta"),
            "--eol-file",
            str(tmp_path / "eol.dta"),
            "--reference-dir",
            str(tmp_path),
            "--output",
            str(output),
        ],
        check=True,
    )
    report = output.read_text(encoding="utf-8")
    assert "## Main analysis cohort and features\n- No discrepancies found" in report
    assert "## Complete-case sensitivity cohort and features\n- No discrepancies found" in report
    assert "0001" not in report
    assert rows["stratum"].tolist() == ["KLoSA|1.0", "KLoSA|1.0", "KLoSA|1.0"]
    assert rows["psu"].tolist() == ["KLoSA|1.0", "KLoSA|2.0", "KLoSA|3.0"]
    assert rows["survey_eligible"].tolist() == [True, True, True]
    assert rows["interview_date"].tolist() == [
        pd.Timestamp("2006-01-15"),
        pd.Timestamp("2006-02-15"),
        pd.Timestamp("2006-03-15"),
    ]


def test_b_v1_klosa_adl_uses_profile_source_and_keeps_warning(tmp_path):
    source = pd.DataFrame({"pid": ["001"], "r1adlfiveb": [6], "r1adlwb": [0]})
    cfg = _config(tmp_path, "KLoSA", [1], {"harmonized": source}, "B_v1")
    result = harmonize_cohort(cfg, "KLoSA", outcomes=["adl_count"])
    row = result.data.iloc[0]
    assert row["adl_count"] == 6
    assert row["adl_any_limitation"]
    assert row["adl_count__warning"]
    assert result.coverage["source_column"].tolist() == ["harmonized.r1adlfiveb"]
    assert result.quality["rule_id"].tolist() == ["legacy_missing", "flagged_outcome_value"]


def test_b_v1_klosa_reads_design_from_the_harmonized_master(tmp_path):
    columns = {"pid": ["001"], "hhid": ["010"], "raestrat": [1], "ragender": [1], "raeducl": [2]}
    waves = list(range(1, 9))
    for wave in waves:
        for suffix, value in {
            "iwstat": 1,
            "agey": 60,
            "smoken": 0,
            "bmi": 26,
            "diabe": int(wave >= 2),
            "rxdiab": 0,
            "hearte": int(wave >= 3),
            "stroke": 0,
            "hibpe": 0,
            "adlfiveb": 0,
            "wtresp": 2,
            "iwy": 2004 + 2 * wave,
        }.items():
            columns[f"r{wave}{suffix}"] = [value]
    cfg = _config(tmp_path, "KLoSA", waves, {"harmonized": pd.DataFrame(columns)}, "B_v1")

    result = harmonize_cohort(cfg, "KLoSA")

    person = result.person.iloc[0]
    assert person["household_id"] == "010"
    assert person["psu"] == "KLoSA|010"
    assert person["weight_variable"] == "r3wtresp"
    assert result.data.loc[result.data["wave"].eq(3), "year"].item() == 2010


def test_charls_legacy_binary_warning_is_reported_once_per_wave(tmp_path):
    source = pd.DataFrame({"ID": ["001", "002"], "r1diabe": [1, 0]})
    cfg = _config(tmp_path, "CHARLS", [1], {"core": source}, "B_v1")
    result = harmonize_cohort(cfg, "CHARLS", outcomes=["diabetes_self_report"])
    assert result.data["diabetes_self_report"].tolist() == [1, 0]
    assert result.quality[["severity", "rule_id", "wave", "variable"]].values.tolist() == [
        ["warning", "legacy_missing", 1, "diabetes_self_report"],
    ]


def test_a1_v1_non_klosa_death_is_structural_unavailable(tmp_path):
    """A1_v1 mortality analysis is KLoSA-only; other cohorts are structurally unavailable."""
    source = pd.DataFrame(
        {
            "hhidpn": ["001", "002"],
            "r1iwstat": [1, 1],
            "r1diabe": [1, 0],
            "r1hearte": [0, 1],
            "r1stroke": [0, 0],
            "r1hibpe": [1, 0],
            "r1iwendy": [2000, 2000],
        }
    )
    cfg = _config(tmp_path, "HRS", [1], {"core": source}, "A1_v1")
    result = harmonize_cohort(cfg, "HRS")
    death_cov = result.coverage[result.coverage["variable"] == "death"]
    assert death_cov["status"].tolist() == ["structural_unavailable"]
    quality_death = result.quality[result.quality["variable"] == "death"]
    assert quality_death["severity"].tolist() == ["info"]
    assert quality_death["rule_id"].tolist() == ["structural_unavailable"]

    with pytest.raises(PendingReviewError, match=r"outside the configured mortality scope"):
        harmonize_cohort(cfg, "HRS", outcomes=["death"])
