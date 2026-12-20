"""Check B model-input and risk-set invariants without writing row values."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

try:
    from validation.check_model_input_contract import read_table
except ModuleNotFoundError as error:
    if error.name != "validation":
        raise
    from check_model_input_contract import read_table

GROUPS = {
    "DM->CVD",
    "CVD->DM",
    "DM+CVD same wave",
    "DM+CVD at entry (order unknown)",
}
ORDERED_GROUPS = {"DM->CVD", "CVD->DM"}
ONSET_COLUMNS = {"dm_onset_wave", "hd_onset_wave", "st_onset_wave"}
PERSON_EXTRA = {
    "first_disease_history",
    "death_wave",
    "adl_event_wave",
    "onset_wave",
    *ONSET_COLUMNS,
}


def _missing(frame: pd.DataFrame, required: set[str], label: str) -> list[str]:
    absent = sorted(required.difference(frame.columns))
    return [f"{label}_missing_columns"] if absent else []


def _numeric(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    return frame[columns].apply(pd.to_numeric, errors="coerce")


def check_contract_columns(person: pd.DataFrame, intervals: pd.DataFrame) -> list[str]:
    failures = []
    person_required = {
        "cohort",
        "id",
        "group",
        "onset_wave",
        "death_wave",
        "adl_event_wave",
        "first_disease_history",
        "household_id",
        "death_followup_end_wave",
        *ONSET_COLUMNS,
    }
    failures.extend(_missing(person, person_required, "person"))
    interval_required = {
        "cohort",
        "id",
        "group",
        "interval",
        "wave",
        "year",
        "interval_years",
        "event_adl",
        "event_death",
        "event_adl_or_death",
        "adl_followup_valid",
        "adl_state",
    }
    failures.extend(_missing(intervals, interval_required, "interval"))
    if {"cohort", "id"}.issubset(person) and person[["cohort", "id"]].isna().any().any():
        failures.append("person_key_missing")
    if {"cohort", "id", "interval"}.issubset(intervals) and intervals[
        ["cohort", "id", "interval"]
    ].isna().any().any():
        failures.append("interval_key_missing")
    if "cohort" in person and "country" not in person and person["cohort"].eq("SHARE").any():
        failures.append("person_missing_country_for_share")
    return failures


def check_group_alignment(person: pd.DataFrame, intervals: pd.DataFrame) -> list[str]:
    keys = ["cohort", "id"]
    if not set(keys + ["group"]).issubset(person) or not set(keys + ["group"]).issubset(intervals):
        return ["group_alignment_not_assessed"]
    if person.duplicated(keys).any() or intervals[keys].isna().any().any():
        return ["group_alignment_not_assessed"]
    labels = (
        person[keys + ["group"]].drop_duplicates(keys).rename(columns={"group": "person_group"})
    )
    merged = intervals[keys + ["group"]].merge(labels, on=keys, how="left", validate="many_to_one")
    if merged["person_group"].isna().any() or merged["group"].ne(merged["person_group"]).any():
        return ["group_alignment_failed"]
    return []


def check_onset_groups(person: pd.DataFrame) -> list[str]:
    required = {"group", "onset_wave", "entry_wave", *ONSET_COLUMNS}
    if not required.issubset(person):
        return ["onset_group_not_assessed"]
    if person["group"].isna().any() or not person["group"].isin(GROUPS).all():
        return ["invalid_group_label"]
    onset = _numeric(person, ["entry_wave", "onset_wave", *ONSET_COLUMNS])
    cvd = onset[["hd_onset_wave", "st_onset_wave"]].where(lambda x: x.gt(0)).min(axis=1)
    dm = onset["dm_onset_wave"]
    same = dm.gt(0) & cvd.gt(0) & dm.eq(cvd)
    expected = pd.Series(pd.NA, index=person.index, dtype="string")
    expected.loc[same] = "DM+CVD same wave"
    expected.loc[dm.lt(cvd) & dm.gt(0) & cvd.gt(0)] = "DM->CVD"
    expected.loc[cvd.lt(dm) & dm.gt(0) & cvd.gt(0)] = "CVD->DM"
    observed = person["group"].astype("string")
    at_entry = same & onset["onset_wave"].eq(onset["entry_wave"])
    expected.loc[at_entry] = "DM+CVD at entry (order unknown)"
    known = expected.notna()
    return (
        ["onset_group_inconsistent"]
        if known.any() and observed[known].ne(expected[known]).any()
        else []
    )


def check_interval_structure(person: pd.DataFrame, intervals: pd.DataFrame) -> list[str]:
    required = {"cohort", "id", "interval", "wave", "year", "interval_years"}
    if not required.issubset(intervals):
        return ["interval_structure_not_assessed"]
    failures = []
    if intervals[["cohort", "id", "interval"]].isna().any().any():
        failures.append("interval_key_missing")
    if intervals.duplicated(["cohort", "id", "interval"]).any():
        failures.append("interval_key_duplicate")
    if (
        not _numeric(intervals, ["interval", "wave", "year", "interval_years"])["interval_years"]
        .gt(0)
        .all()
    ):
        failures.append("nonpositive_interval_years")
    for _, group in intervals.sort_values(["cohort", "id", "interval"]).groupby(
        ["cohort", "id"], sort=False
    ):
        if not group["interval"].is_monotonic_increasing or group["interval"].duplicated().any():
            failures.append("interval_not_strictly_increasing")
        if not group["wave"].is_monotonic_increasing or group["wave"].duplicated().any():
            failures.append("wave_not_strictly_increasing")
        if not group["year"].is_monotonic_increasing or group["year"].duplicated().any():
            failures.append("wave_or_year_not_increasing")
    return sorted(set(failures))


def check_event_invariants(person: pd.DataFrame, intervals: pd.DataFrame) -> list[str]:
    required = {"cohort", "id", "event_adl", "event_death", "event_adl_or_death"}
    if not required.issubset(intervals):
        return ["event_invariants_not_assessed"]
    failures = []
    flags = _numeric(intervals, ["event_adl", "event_death", "event_adl_or_death"])
    if not flags.isin([0, 1]).all().all():
        failures.append("event_flag_out_of_domain")
    if not flags["event_adl_or_death"].eq(flags[["event_adl", "event_death"]].max(axis=1)).all():
        failures.append("composite_event_inconsistent")
    ordered = intervals.sort_values(["cohort", "id", "interval"])
    for event_column in ("event_adl", "event_death"):
        event = ordered[event_column].eq(1)
        if event.groupby([ordered["cohort"], ordered["id"]]).sum().gt(1).any():
            failures.append(f"duplicate_{event_column}")
    death = ordered["event_death"].eq(1)
    death_cumulative = death.groupby([ordered["cohort"], ordered["id"]]).cumsum()
    if (death_cumulative.gt(0) & ~death).any():
        failures.append("interval_after_death")
    if "household_id" in person and person["household_id"].isna().any():
        failures.append("cluster_key_missing")
    if {"cohort", "id", "wave", "event_adl", "event_death"}.issubset(ordered) and {
        "cohort",
        "id",
        "onset_wave",
        "death_wave",
        "adl_event_wave",
    }.issubset(person):
        fields = person[
            ["cohort", "id", "onset_wave", "death_wave", "adl_event_wave"]
        ].drop_duplicates(["cohort", "id"])
        joined = ordered.merge(fields, on=["cohort", "id"], how="left", validate="many_to_one")
        wave = pd.to_numeric(joined["wave"], errors="coerce")
        onset = pd.to_numeric(joined["onset_wave"], errors="coerce")
        if (
            joined["event_adl"].eq(1)
            & wave.lt(pd.to_numeric(joined["adl_event_wave"], errors="coerce"))
        ).any():
            failures.append("adl_event_before_declared_event_wave")
        if (
            joined["event_death"].eq(1)
            & wave.lt(pd.to_numeric(joined["death_wave"], errors="coerce"))
        ).any():
            failures.append("death_event_before_declared_event_wave")
        if (joined["event_adl_or_death"].eq(0) & wave.lt(onset)).any():
            failures.append("interval_before_onset")
    if {"adl_followup_valid", "adl_state"}.issubset(ordered):
        missing_adl = (
            ordered["adl_followup_valid"].eq(True)
            & ordered["adl_state"].isna()
            & ordered["event_death"].eq(0)
        )
        if missing_adl.any():
            failures.append("adl_observation_missing_in_valid_interval")
    return sorted(set(failures))


def check_b_risk_set_invariants(
    person: pd.DataFrame, intervals: pd.DataFrame
) -> dict[str, list[str]]:
    """Return metadata-only failure codes for the B input and risk-set checks."""
    failures = check_contract_columns(person, intervals)
    if failures:
        return {"contract": failures, "risk_set": ["contract_failed"]}
    risk_failures = []
    risk_failures.extend(check_group_alignment(person, intervals))
    risk_failures.extend(check_onset_groups(person))
    risk_failures.extend(check_interval_structure(person, intervals))
    risk_failures.extend(check_event_invariants(person, intervals))
    return {"contract": [], "risk_set": sorted(set(risk_failures))}


def render_report(results: dict[str, list[str]]) -> str:
    lines = ["# B Risk-Set Invariant Check", ""]
    for section, failures in results.items():
        lines.append(f"## {section}")
        lines.append("- PASS" if not failures else "- FAIL")
        for failure in failures:
            lines.append(f"- {failure}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--person", type=Path, required=True)
    parser.add_argument("--person-wave", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = check_b_risk_set_invariants(read_table(args.person), read_table(args.person_wave))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_report(result), encoding="utf-8")
    return 0 if all(not failures for failures in result.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
