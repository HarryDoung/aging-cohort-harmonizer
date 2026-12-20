"""Check B_v1 and A1_v1 key/design partitions against frozen source outputs.

The report contains only pass/fail statements and cohort labels. It never writes
person-level identifiers, source values, or cell counts.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from aging_cohort_harmonizer.config import load_config
from aging_cohort_harmonizer.ids_design import build_person_id
from aging_cohort_harmonizer.reader import read_cohort
from aging_cohort_harmonizer.survey_design import select_survey_design


def _input_mapping(
    config: dict[str, Any], cohort: str, profile: str, waves: list[int] | None = None
) -> dict[str, Any]:
    """Create a narrow reader mapping for identifiers and design source fields."""
    mapping = config["mapping"]
    person = mapping["variables"]["source_person_id"]["cohorts"][cohort]["source"]
    local = config["cohorts"][cohort]
    master = local.get("join", {}).get("master") or next(iter(local["files"]))
    optional = []
    if profile == "B_v1":
        static = {"HRS": ["raestrat", "raehsamp"], "KLoSA": ["raestrat"], "SHARE": ["country"]}
        sources = [person, *(f"{master}.{name}" for name in static.get(cohort, []))]
        if cohort != "HRS":
            optional = [
                f"{master}.{template.format(wave=wave)}"
                for wave in (waves or [])
                for template in _household_candidates(cohort)
            ]
    else:
        sources = [
            person,
            f"{master}.r1iwstat",
            f"{master}.raestrat",
            f"{master}.r1wtresp",
            "raw_w1.ed",
            "raw_w1.w01wgt_c",
        ]
    return {
        "optional_sources": optional,
        "variables": {
            "design_validation_inputs": {
                "cohorts": {
                    cohort: {
                        "source": sources,
                    }
                }
            },
        },
    }


def partition_equivalent(left: pd.Series, right: pd.Series) -> bool:
    """Return whether two nullable keys induce the same grouping partition."""
    if not left.index.equals(right.index):
        return False
    if not left.isna().equals(right.isna()):
        return False
    paired = pd.DataFrame({"left": left, "right": right}).dropna().drop_duplicates()
    if paired.empty:
        return True
    return bool(
        paired.groupby("left", dropna=False)["right"].nunique().le(1).all()
        and paired.groupby("right", dropna=False)["left"].nunique().le(1).all()
    )


def _reference_design(config: dict[str, Any], cohort: str, people: pd.DataFrame) -> pd.DataFrame:
    """Rebuild the frozen Taylor grouping from source columns at the frozen onset wave."""
    waves = sorted(people["onset_wave"].astype(int).unique())
    local = config["cohorts"][cohort]
    master = local.get("join", {}).get("master") or next(iter(local["files"]))
    source = read_cohort(
        cohort,
        {**local, "files": {master: local["files"][master]}, "join": None},
        _input_mapping(config, cohort, "B_v1", waves),
    )
    frame = source.data.rename(columns=str.lower)
    frame["key"] = _person_key(build_person_id(frame, config["mapping"], cohort))
    frame = people[["key", "onset_wave"]].merge(
        frame, on="key", how="left", validate="one_to_one", indicator=True
    )
    if not frame["_merge"].eq("both").all():
        raise ValueError(f"{cohort}: frozen person keys could not all be linked to source")

    if cohort == "HRS":
        stratum = _legacy_design_values(frame["raestrat"])
        psu = stratum + "|" + _legacy_design_values(frame["raehsamp"])
    else:
        psu = _wave_household(frame, cohort, "onset_wave")
        if cohort == "SHARE":
            stratum = _legacy_design_values(frame["country"])
            psu = stratum + "|" + psu
        elif cohort == "KLoSA":
            stratum = _legacy_design_values(frame["raestrat"]).fillna("MISSING_STRATUM")
        else:
            stratum = pd.Series("", index=frame.index, dtype="string")
    return pd.DataFrame({"stratum": stratum.fillna(""), "psu": psu})


def _person_key(person_ids: pd.Series) -> pd.Series:
    return person_ids.astype("string").str.strip().str.replace(r"(?<=\d)\.0$", "", regex=True)


def _legacy_design_values(series: pd.Series) -> pd.Series:
    """Apply the legacy Stata reader's missing-value semantics to design keys."""
    values = series.astype("string").str.strip()
    return values.mask(values.eq("") | values.str.fullmatch(r"\.[a-z]?", na=False))


def validate_b_design(
    config_path: Path, mapping_path: Path, frozen_dir: Path, candidate_person: Path
) -> list[str]:
    """Compare the existing B_v1 export with frozen household and Taylor grouping rules."""
    config = load_config(config_path, mapping_path=mapping_path, profile="B_v1")
    person_path = frozen_dir / "derived/person/cmm_person_level.csv"
    columns = ["cohort", "id", "entry_wave", "onset_wave", "household_id"]
    dtype = {"id": "string", "household_id": "string", "stratum": "string", "psu": "string"}
    frozen = pd.read_csv(person_path, usecols=columns, dtype=dtype)
    candidate = pd.read_csv(candidate_person, usecols=[*columns, "stratum", "psu"], dtype=dtype)
    if set(candidate["cohort"]) != set(config["cohorts"]):
        raise ValueError("Candidate export cohort set does not match the validation config")
    for table in (frozen, candidate):
        table["key"] = table["cohort"].astype("string") + "|" + _person_key(table["id"])
        for wave in ("entry_wave", "onset_wave"):
            table[wave] = pd.to_numeric(table[wave], errors="raise").astype("Int64")
    results = []
    for cohort in config["cohorts"]:
        reference = frozen.loc[frozen["cohort"].eq(cohort)].set_index("key").sort_index()
        observed = candidate.loc[candidate["cohort"].eq(cohort)].set_index("key").sort_index()
        if (
            reference.empty
            or not reference.index.is_unique
            or not observed.index.is_unique
            or reference.index.hasnans
            or not observed.index.equals(reference.index)
            or reference[["entry_wave", "onset_wave"]].isna().any().any()
            or not reference[["entry_wave", "onset_wave"]].equals(
                observed[["entry_wave", "onset_wave"]]
            )
        ):
            results.append(f"{cohort}: person_and_wave_alignment=fail, design_checks=not_assessed")
            continue
        household_match = observed["household_id"].equals(reference["household_id"])
        weight_spec = config["mapping"]["variables"]["person_weight"]["cohorts"][cohort]
        structural = observed["onset_wave"].isin(
            weight_spec.get("structural_unavailable_waves", [])
        )
        structural_match = observed.loc[structural, ["stratum", "psu"]].isna().all().all()
        assessed = observed.loc[~structural].reset_index()
        stratum_status = psu_status = "not_assessed"
        if not assessed.empty:
            legacy = _reference_design(config, cohort, assessed)
            stratum_match = partition_equivalent(assessed["stratum"].fillna(""), legacy["stratum"])
            psu_match = partition_equivalent(assessed["psu"], legacy["psu"])
            stratum_status = "pass" if stratum_match else "fail"
            psu_status = "pass" if psu_match else "fail"
        results.append(
            f"{cohort}: household_key={'pass' if household_match else 'fail'}, "
            f"stratum_partition={stratum_status}, psu_partition={psu_status}, "
            f"structural_wave_design={'pass' if structural_match else 'fail'}"
        )
    return results


def _household_candidates(cohort: str) -> list[str]:
    """Return B's sensitivity-analysis household fallback order."""
    if cohort == "ELSA":
        return ["hh{wave}hhid", "hh{wave}hhidc"]
    if cohort == "SHARE":
        return ["hhid{wave}", "hh{wave}hhidc", "hh{wave}hhid"]
    if cohort == "CHARLS":
        return ["hhidc", "hhid"]
    return ["unhhid"] if cohort == "MHAS" else ["hhid"]


def _wave_household(frame: pd.DataFrame, cohort: str, selector: str) -> pd.Series:
    """Select the legacy B household column for each person's configured wave."""
    candidates = _household_candidates(cohort)
    waves = pd.to_numeric(frame[selector], errors="raise").astype(int)
    result = pd.Series(pd.NA, index=frame.index, dtype="string")
    for wave in waves.unique():
        rows = waves.eq(wave)
        candidate = next(
            (
                term.format(wave=wave).lower()
                for term in candidates
                if term.format(wave=wave).lower() in frame
            ),
            None,
        )
        if candidate is None:
            raise ValueError(f"{cohort}: no configured household field for {selector}")
        result.loc[rows] = _legacy_design_values(frame.loc[rows, candidate])
    return result


def validate_a1_design(config_path: Path, mapping_path: Path, a1_data_dir: Path) -> list[str]:
    """Check A1 W1 eligibility, weights, and design partitions."""
    config = load_config(config_path, mapping_path=mapping_path, profile="A1_v1")
    local = config["cohorts"]["KLoSA"]
    source = read_cohort("KLoSA", local, _input_mapping(config, "KLoSA", "A1_v1"))
    frame = source.data.copy()
    frame["person_id"] = build_person_id(frame, config["mapping"], "KLoSA")
    baseline = pd.read_csv(
        a1_data_dir / "a1_baseline_cohort.csv", dtype={"pid": "string"}, low_memory=False
    )
    baseline["person_id"] = "KLoSA|" + baseline["pid"].str.strip()
    baseline_weights = baseline[["person_id", "r1wtresp"]].merge(
        frame[["person_id", "r1wtresp"]],
        on="person_id",
        how="left",
        suffixes=("_a1", "_source"),
        validate="one_to_one",
        indicator=True,
    )
    baseline_weight_match = bool(
        baseline_weights["_merge"].eq("both").all()
        and pd.to_numeric(baseline_weights["r1wtresp_a1"], errors="coerce")
        .sub(pd.to_numeric(baseline_weights["r1wtresp_source"], errors="coerce"))
        .abs()
        .le(1e-6)
        .all()
    )
    design = select_survey_design(frame, config["mapping"], "KLoSA")
    responding = pd.to_numeric(frame["r1iwstat"], errors="coerce").eq(1)
    weight_match = bool(
        pd.to_numeric(frame.loc[responding, "r1wtresp"], errors="coerce").notna().all()
        and pd.to_numeric(frame.loc[responding, "raw_w1.w01wgt_c"], errors="coerce").notna().all()
        and (pd.to_numeric(frame.loc[responding, "r1wtresp"], errors="coerce") > 0).all()
        and np.allclose(
            pd.to_numeric(frame.loc[responding, "r1wtresp"], errors="coerce").to_numpy(),
            pd.to_numeric(frame.loc[responding, "raw_w1.w01wgt_c"], errors="coerce").to_numpy(),
            rtol=1e-6,
        )
    )
    nested = partition_equivalent(
        design.stratum.loc[responding].reset_index(drop=True),
        frame.loc[responding, "raestrat"].astype("string").reset_index(drop=True),
    )
    psu_pairs = (
        pd.DataFrame(
            {
                "stratum": frame.loc[responding, "raestrat"].astype("string"),
                "psu": frame.loc[responding, "raw_w1.ed"].astype("string"),
            }
        )
        .dropna()
        .drop_duplicates()
    )
    minimum_psus = bool(psu_pairs.groupby("stratum")["psu"].nunique().ge(2).all())
    eligible_match = bool(design.eligible.loc[responding].all())
    return [
        "KLoSA: W1 respondent eligibility=" + ("pass" if eligible_match else "fail"),
        "KLoSA: r1wtresp vs raw_w1.w01wgt_c=" + ("pass" if weight_match else "fail"),
        "KLoSA: A1 baseline weights vs source=" + ("pass" if baseline_weight_match else "fail"),
        "KLoSA: stratum partition=" + ("pass" if nested else "fail"),
        "KLoSA: minimum two PSUs per stratum=" + ("pass" if minimum_psus else "fail"),
    ]


def main() -> None:
    """Run local design checks and write a disclosure-safe report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--mapping", type=Path, required=True)
    parser.add_argument("--frozen-b-dir", type=Path, required=True)
    parser.add_argument("--candidate-person", type=Path, required=True)
    parser.add_argument("--a1-data-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    results = [
        "# Design partition checks",
        "",
        *validate_b_design(args.config, args.mapping, args.frozen_b_dir, args.candidate_person),
        "",
        *validate_a1_design(args.config, args.mapping, args.a1_data_dir),
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(results) + "\n", encoding="utf-8")
    print("Design partition report written")


if __name__ == "__main__":
    main()
