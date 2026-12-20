"""Fixture-level assertions for the T01-T13 synthetic edge cases."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyreadstat
import pytest
import yaml

from aging_cohort_harmonizer.errors import QualityError
from aging_cohort_harmonizer.missing import normalize_missing
from aging_cohort_harmonizer.reader import read_cohort
from tools.make_synthetic import COHORT_WAVES, _fix_stata_timestamp, _source_fields

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "synthetic"
TRAP_IDS = {f"T{number:02d}" for number in range(1, 14)}


def _read_fixture(name: str) -> tuple[pd.DataFrame, object]:
    """Read a committed hand-built Stata fixture with user missings retained."""
    return pyreadstat.read_dta(str(FIXTURES / name), user_missing=True)


def _assert_diabetes_columns_are_numeric_user_missing(
    frame: pd.DataFrame,
    metadata: object,
    expected_count: int | None = None,
) -> None:
    """Require all diabetes-wave fields to be labeled numeric Stata user-missing columns."""
    columns = [column for column in frame if column.lower().endswith("diabe")]
    if expected_count is not None:
        assert len(columns) == expected_count
    else:
        assert columns
    for column in columns:
        assert metadata.missing_user_values.get(column) == ["d"], (
            f"metadata.missing_user_values: {column}"
        )
        assert metadata.readstat_variable_types.get(column) != "string", column
        assert metadata.column_names_to_labels.get(column), column


def test_T03_hrs_diabetes_fixture_has_all_required_missing_cases() -> None:
    """T03: verify system missing, declared .d, and undeclared sentinel in HRS data."""
    hrs, metadata = _read_fixture("hrs_core.dta")
    _assert_diabetes_columns_are_numeric_user_missing(hrs, metadata, expected_count=16)
    diabetes_columns = [column for column in hrs if column.lower().endswith("diabe")]
    for column in diabetes_columns:
        diabetes = hrs[column]
        assert metadata.missing_user_values[column] == ["d"]
        assert diabetes.iloc[1] == "d"
        assert pd.isna(diabetes.iloc[3])
        assert diabetes.iloc[4] == 97.0

        with pytest.raises(QualityError, match="97"):
            normalize_missing(
                diabetes,
                {"status": "reviewed", "codes": {".d": "dont_know"}},
                [0, 1],
                column,
                metadata_missing_codes=metadata.missing_user_values[column],
            )


def test_fixture_manifest_documents_each_trap_id() -> None:
    """Keep a one-to-one manifest entry and test reference for every trap ID."""
    manifest = json.loads((FIXTURES / "trap_manifest.json").read_text(encoding="utf-8"))

    assert manifest["synthetic_only"] is True
    assert set(manifest["traps"]) == TRAP_IDS
    trap_register = (ROOT / "tests" / "TRAPS.md").read_text(encoding="utf-8")
    for trap_id in TRAP_IDS:
        assert trap_id in trap_register


def test_normalized_stata_timestamps_make_generated_files_byte_stable(tmp_path) -> None:
    """Keep Stata fixture bytes deterministic after timestamp normalization."""
    frame = pd.DataFrame({"synthetic_value": [1.0, 2.0]})
    first = tmp_path / "first.dta"
    second = tmp_path / "second.dta"
    pyreadstat.write_dta(frame, first)
    pyreadstat.write_dta(frame, second)
    original = second.read_bytes()
    start = original.index(b"<timestamp>") + len(b"<timestamp>")
    end = original.index(b"</timestamp>", start)
    old_timestamp = original[start:end]
    different_timestamp = b"\x1101 Jan 1999 00:00"
    assert len(different_timestamp) == len(old_timestamp)
    second.write_bytes(original[:start] + different_timestamp + original[end:])
    assert first.read_bytes() != second.read_bytes()

    _fix_stata_timestamp(first)
    _fix_stata_timestamp(second)

    assert first.read_bytes() == second.read_bytes()


def test_each_cohort_fixture_contains_its_mapped_source_columns() -> None:
    """Keep fixture schemas aligned with mapped field names and wave columns."""
    mapping = yaml.safe_load(
        (ROOT / "src/aging_cohort_harmonizer/mappings/metadata_scan_targets.yaml").read_text(
            encoding="utf-8"
        )
    )
    manifest = json.loads((FIXTURES / "trap_manifest.json").read_text(encoding="utf-8"))
    for cohort, waves in COHORT_WAVES.items():
        assert manifest["cohorts"][cohort]["waves"] == waves
        expected: dict[str, set[str]] = {}
        for variable in mapping["variables"].values():
            for file_name, column in _source_fields(variable, cohort):
                expected.setdefault(file_name, set()).add(column)
        for file_name, columns in expected.items():
            fixture, _ = _read_fixture(f"{cohort.lower()}_{file_name}.dta")
            assert columns <= set(fixture.columns), (
                cohort,
                file_name,
                columns - set(fixture.columns),
            )


def test_T01_cross_cohort_and_cross_country_key_collisions() -> None:
    """T01: use the same fictional person IDs in all six cohort fixtures."""
    ids = []
    for cohort in ["hrs", "elsa", "share", "charls", "mhas", "klosa"]:
        frame, _ = _read_fixture(f"{cohort}_{'harmonized' if cohort == 'klosa' else 'core'}.dta")
        id_column = next(
            (column for column in ["pid", "synthetic_person_id"] if column in frame),
            None,
        )
        if id_column is None:
            candidates = [
                column
                for column in frame
                if column.lower() in {"hhidpn", "idauniq", "mergeid", "unhhidnp"}
            ]
            id_column = candidates[0]
        ids.append(set(frame[id_column].astype(str)))
    assert all(ids[0] == cohort_ids for cohort_ids in ids[1:])

    share, _ = _read_fixture("share_core.dta")
    same_household = share["hhid1"].astype(str).eq("000101")
    assert share.loc[same_household, "country"].nunique() == 2


def test_T02_single_psu_stratum_is_present() -> None:
    """T02: retain one distinct PSU in a synthetic HRS stratum."""
    hrs, _ = _read_fixture("hrs_core.dta")
    stratum_one = hrs.loc[hrs["raestrat"] == 1, "raehsamp"]

    assert stratum_one.nunique() == 1


def test_T04_klosa_join_fixture_keeps_overlapping_country_columns() -> None:
    """T04: prefix overlapping KLoSA country fields during the configured joins."""
    mapping_path = (
        ROOT / "src" / "aging_cohort_harmonizer" / "mappings" / "metadata_scan_targets.yaml"
    )
    mapping = yaml.safe_load(mapping_path.read_text(encoding="utf-8"))
    local_config = {
        "waves": [1, 2, 3, 4, 5, 6, 7, 8],
        "files": {
            "harmonized": {
                "path": str(FIXTURES / "klosa_harmonized.dta"),
                "format": "stata",
                "version": "synthetic",
            },
            "raw_w1": {
                "path": str(FIXTURES / "klosa_raw_w1.dta"),
                "format": "stata",
                "version": "synthetic",
            },
            "eol": {
                "path": str(FIXTURES / "klosa_eol.dta"),
                "format": "stata",
                "version": "synthetic",
            },
        },
        "join": {
            "key": {"name": "pid", "dtype": "string"},
            "master": "harmonized",
            "how": "left",
            "cardinality": {"raw_w1": "one_to_one", "eol": "one_to_one"},
            "columns": ["harmonized.country", "raw_w1.country"],
            "column_prefixes": {"raw_w1": "raw_w1.", "eol": "eol."},
        },
    }

    result = read_cohort("KLoSA", local_config, mapping)

    assert "country" in result.data
    assert "raw_w1.country" in result.data
    assert "_x" not in " ".join(result.data.columns)
    assert "_y" not in " ".join(result.data.columns)
    assert result.data["pid"].tolist() == ["000001", "000002", "000003", "000004", "000005"]


def test_T05_klosa_pid_leading_zeroes_survive_stata_and_csv() -> None:
    """T05: preserve leading zeroes in both serializations of the synthetic IDs."""
    for stem in ["klosa_harmonized", "klosa_raw_w1"]:
        stata, _ = _read_fixture(f"{stem}.dta")
        csv = pd.read_csv(FIXTURES / f"{stem}.csv", dtype={"pid": "string"})
        assert stata["pid"].tolist()[0] == "000001"
        assert csv["pid"].tolist()[0] == "000001"


def test_T06_klosa_stratum_missing_value_is_present() -> None:
    """T06: include a missing stratum value in the KLoSA harmonized fixture."""
    klosa, _ = _read_fixture("klosa_harmonized.dta")

    assert klosa["raestrat"].isna().any()


def test_T07_klosa_ed_crosses_strata() -> None:
    """T07: joining KLoSA by PID maps ED 11 to two synthetic strata."""
    harmonized, _ = _read_fixture("klosa_harmonized.dta")
    raw, _ = _read_fixture("klosa_raw_w1.dta")
    joined = harmonized[["pid", "raestrat"]].merge(
        raw[["pid", "ed"]], on="pid", validate="one_to_one"
    )

    assert joined.loc[joined["ed"] == 11, "raestrat"].nunique() == 2


def test_T08_share_w7_weight_column_variants() -> None:
    """T08: provide paired SHARE W7 fixture variants for the optional weight."""
    with_alternate, with_meta = _read_fixture("share_core.dta")
    without_alternate, without_meta = _read_fixture("share_core_no_r7wtrespc.dta")

    assert "r7wtrespc" in with_alternate
    assert "r7wtresp" in with_alternate
    assert "r7wtrespc" not in without_alternate
    assert "r7wtresp" in without_alternate

    # Both variants must keep typed user-missing metadata and labels.
    for frame, meta in ((with_alternate, with_meta), (without_alternate, without_meta)):
        _assert_diabetes_columns_are_numeric_user_missing(frame, meta, expected_count=8)


def test_T08_diabetes_metadata_assertion_rejects_old_broken_variant(tmp_path) -> None:
    """T08: prove the regression assertions reject a rewritten string-column file."""
    source_path = FIXTURES / "share_core.dta"
    frame, metadata = pyreadstat.read_dta(str(source_path), user_missing=True)
    broken_path = tmp_path / "share_old_style_broken.dta"
    pyreadstat.write_dta(
        frame.drop(columns=["r7wtrespc"]),
        broken_path,
        column_labels=[
            metadata.column_names_to_labels[column] for column in frame if column != "r7wtrespc"
        ],
    )
    broken_frame, broken_metadata = pyreadstat.read_dta(str(broken_path), user_missing=True)
    with pytest.raises(AssertionError, match="metadata.missing_user_values"):
        _assert_diabetes_columns_are_numeric_user_missing(broken_frame, broken_metadata)


def test_T09_elsa_mapped_household_key_fixture() -> None:
    """T09: use only mapped hhidc family fields, without unmapped hhid columns."""
    elsa, _ = _read_fixture("elsa_core.dta")

    for wave in COHORT_WAVES["ELSA"]:
        assert f"hh{wave}hhid" not in elsa
        assert f"hh{wave}hhidc" in elsa


def test_T10_invalid_weight_and_missing_psu_values() -> None:
    """T10: exercise missing/nonpositive weights and missing household PSU."""
    elsa, _ = _read_fixture("elsa_core.dta")

    assert (elsa["r1wtresp"] == 0).any()
    assert (elsa["r1wtresp"] == -0.5).any()
    assert elsa["r1wtresp"].isna().any()
    assert elsa["hh1hhidc"].isna().any() or elsa["hh1hhidc"].eq("").any()


def test_T11_structural_and_undeclared_wave_case() -> None:
    """T11: distinguish SHARE's declared structural gap from an undeclared gap."""
    manifest = json.loads((FIXTURES / "trap_manifest.json").read_text(encoding="utf-8"))
    case = manifest["traps"]["T11"]["wave_case"]
    mapping = yaml.safe_load(
        (ROOT / "src/aging_cohort_harmonizer/mappings/metadata_scan_targets.yaml").read_text(
            encoding="utf-8"
        )
    )
    source_waves = mapping["variables"]["age"]["cohorts"]["SHARE"]["waves"]

    assert set(case["source_waves"]) == set(source_waves)
    assert set(case["structural_unavailable_waves"]) == {3}
    assert set(case["undeclared_absent_waves"]) == {10}


def test_T12_klosa_weight_crosscheck_mismatch() -> None:
    """T12: make one KLoSA respondent's baseline weight disagree with raw W1."""
    harmonized, _ = _read_fixture("klosa_harmonized.dta")
    raw, _ = _read_fixture("klosa_raw_w1.dta")
    joined = harmonized[["pid", "r1wtresp"]].merge(
        raw[["pid", "w01wgt_c"]], on="pid", validate="one_to_one"
    )

    assert (~np.isclose(joined["r1wtresp"], joined["w01wgt_c"], rtol=1e-6)).any()


def test_T13_mapping_pending_status_is_present() -> None:
    """T13: keep the codebook-dependent mapping visibly pending in fixture metadata."""
    mapping = yaml.safe_load(
        (ROOT / "src/aging_cohort_harmonizer/mappings/metadata_scan_targets.yaml").read_text(
            encoding="utf-8"
        )
    )

    variables = mapping["variables"]
    still_pending = [
        ("age", "HRS"),
        ("body_mass_index", "MHAS"),
        ("adl_count", "HRS"),
        ("iadl_count", "HRS"),
        ("person_weight", "HRS"),
        ("diabetes_self_report", "CHARLS"),
        ("diabetes_medication", "CHARLS"),
        ("heart_disease", "CHARLS"),
        ("stroke", "CHARLS"),
        ("hypertension", "CHARLS"),
        ("education", "ELSA"),
        ("education", "CHARLS"),
        ("klosa_eol_date_candidates", "KLoSA"),
    ]
    for variable, cohort in still_pending:
        assert variables[variable]["cohorts"][cohort]["missing"] == "pending_codebook_review", (
            variable,
            cohort,
        )

    assert mapping["missing_review_basis"]
    for variable, spec in variables.items():
        for cohort, cohort_spec in spec.get("cohorts", {}).items():
            missing = cohort_spec.get("missing")
            if missing is None or missing == "pending_codebook_review":
                continue
            assert isinstance(missing, dict) and isinstance(missing.get("codes"), dict), (
                variable,
                cohort,
            )
