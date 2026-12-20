"""Compare frozen and B_v1 sequence, ADL and risk sets in the private environment."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

try:
    from validation.run_b_taylor import _load_frozen_model_helpers
except ModuleNotFoundError as error:
    if error.name != "validation":
        raise
    from run_b_taylor import _load_frozen_model_helpers

PERSON_KEY = ["cohort", "id"]
INTERVAL_KEY = [*PERSON_KEY, "interval"]
PERSON_VALUES = [
    "group",
    "subgroup",
    "entry_wave",
    "onset_wave",
    "onset_year",
    "onset_age",
    "dm_onset_wave",
    "hd_onset_wave",
    "st_onset_wave",
    "first_disease",
    "first_disease_onset_wave",
    "first_disease_history",
    "incident_eligible_original",
    "incident_eligible_common",
    "first_disease_duration_years",
    "first_report_gap_years",
    "adl_at_onset",
    "adl_event_wave",
    "event_adl",
    "death_wave",
    "event_death",
    "death_followup_end_wave",
    "last_wave_observed",
]
INTERVAL_VALUES = [
    "group",
    "wave",
    "year",
    "interval_years",
    "iwstat",
    "adl_available_wave",
    "adl_followup_valid",
    "adl_state",
    "event_adl",
    "event_death",
    "event_adl_or_death",
]
GROUP_CATEGORIES = {
    "DM->CVD": "DM first",
    "CVD->DM": "CVD first",
    "DM+CVD same wave": "Same wave",
}


def compare_section(
    reference: pd.DataFrame, candidate: pd.DataFrame, keys: list[str], values: list[str]
) -> list[str]:
    """Return comparison status and suppressed discrepancy counts without keys or values."""
    selected = keys + values
    for label, table in (("reference", reference), ("candidate", candidate)):
        missing = sorted(set(selected).difference(table.columns))
        if missing:
            raise ValueError(f"{label} lacks comparison columns: {', '.join(missing)}")
        if table[keys].isna().any().any() or table.duplicated(keys).any():
            raise ValueError(f"{label} has missing or duplicate comparison keys")
    if reference.empty and candidate.empty:
        return ["- Not assessed: both sides are empty"]

    joined = reference[selected].merge(
        candidate[selected], on=keys, how="outer", indicator=True, suffixes=("_ref", "_new")
    )
    findings = []

    def record(label: str, count: int) -> None:
        if count:
            findings.append(f"- {label}: {count if count >= 5 else '<5'}")

    record("Reference-only rows", joined["_merge"].eq("left_only").sum())
    record("Candidate-only rows", joined["_merge"].eq("right_only").sum())
    common = joined.loc[joined["_merge"].eq("both")]
    for name in values:
        left, right = common[f"{name}_ref"], common[f"{name}_new"]
        observed = left.notna() & right.notna()
        record(f"{name} / missingness mismatch", left.isna().ne(right.isna()).sum())
        left, right = left[observed], right[observed]
        if pd.api.types.is_numeric_dtype(left) and pd.api.types.is_numeric_dtype(right):
            matches = np.isclose(
                left.to_numpy(dtype=float), right.to_numpy(dtype=float), rtol=0, atol=1e-8
            )
        else:
            matches = left.eq(right).to_numpy(dtype=bool)
        record(f"{name} / value mismatch", (~matches).sum())
    return findings or ["- No discrepancies found"]


def summarize_group_transitions(
    reference: pd.DataFrame, candidate: pd.DataFrame, keys: list[str]
) -> list[str]:
    """Summarize mismatching labels on matched rows without displaying raw labels."""
    matched = reference[keys + ["group"]].merge(
        candidate[keys + ["group"]],
        on=keys,
        suffixes=("_reference", "_candidate"),
        validate="one_to_one",
    )
    left = matched["group_reference"].astype("string")
    right = matched["group_candidate"].astype("string")
    equal = left.eq(right).fillna(False) | (left.isna() & right.isna())
    if equal.all():
        return ["- No group differences among matched rows"]

    def categories(values: pd.Series) -> pd.Series:
        return values.map(GROUP_CATEGORIES).fillna("Other label").mask(values.isna(), "Missing")

    transitions = pd.DataFrame(
        {"reference": categories(left[~equal]), "candidate": categories(right[~equal])}
    )
    counts = transitions.value_counts(sort=False).sort_index()
    return [
        f"- {old} → {new}: {count if count >= 5 else '<5'}" for (old, new), count in counts.items()
    ]


def main() -> int:
    """Read four private CSVs and write one aggregate Markdown report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen-dir", required=True, type=Path)
    parser.add_argument("--person", required=True, type=Path)
    parser.add_argument("--intervals", required=True, type=Path)
    parser.add_argument("--cohort", required=True, action="append")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    scope = set(args.cohort)
    reference_person_path = args.frozen_dir / "derived/person/cmm_person_level.csv"
    reference_intervals_path = args.frozen_dir / "derived/person_wave/cmm_person_wave.csv"
    input_paths = [
        reference_person_path,
        reference_intervals_path,
        args.person,
        args.intervals,
    ]
    missing = [str(path) for path in input_paths if not path.is_file()]
    if missing:
        parser.error("Missing input files:\n" + "\n".join(missing))
    resolved_inputs = {path.resolve() for path in input_paths}
    if len(resolved_inputs) != len(input_paths):
        parser.error("The four comparison inputs must be distinct files")
    if args.output.suffix.lower() != ".md":
        parser.error("--output must be a Markdown (.md) path")

    def read(path: Path, label: str, *, person_table: bool) -> pd.DataFrame:
        frame = pd.read_csv(path, dtype={"id": "string", "household_id": "string"})
        frame = frame.loc[frame["cohort"].isin(scope)]
        if person_table and set(frame["cohort"]) != scope:
            raise ValueError(f"{label} lacks person records for at least one requested cohort")
        return frame

    reference_person = read(reference_person_path, "reference", person_table=True)
    reference_intervals = read(reference_intervals_path, "reference", person_table=False)
    candidate_person = read(args.person, "candidate", person_table=True)
    candidate_intervals = read(args.intervals, "candidate", person_table=False)
    sections = [
        (
            "Person sequence and events",
            compare_section(reference_person, candidate_person, PERSON_KEY, PERSON_VALUES),
        ),
        (
            "Follow-up intervals and ADL events",
            compare_section(
                reference_intervals, candidate_intervals, INTERVAL_KEY, INTERVAL_VALUES
            ),
        ),
        (
            "Group transitions in matched person rows (reference to candidate)",
            summarize_group_transitions(reference_person, candidate_person, PERSON_KEY),
        ),
        (
            "Group transitions in matched interval rows (reference to candidate)",
            summarize_group_transitions(reference_intervals, candidate_intervals, INTERVAL_KEY),
        ),
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    helpers = _load_frozen_model_helpers(args.output.parent, args.output.parent)
    for specification in helpers.SPECS:
        for outcome in helpers.OUTCOMES:
            reference_risk = helpers.risk_set(
                reference_person, reference_intervals, outcome, specification
            )
            candidate_risk = helpers.risk_set(
                candidate_person, candidate_intervals, outcome, specification
            )
            findings = compare_section(
                reference_risk,
                candidate_risk,
                INTERVAL_KEY,
                ["group", "wave", "year", "interval_years", outcome],
            )
            sections.append((f"{specification} / {outcome}", findings))

    lines = [
        "# B_v1 Sequence, ADL and Risk-Set Comparison",
        "",
        f"Scope: {', '.join(sorted(scope))}.",
        "Positive discrepancy counts below 5 are suppressed. No person identifiers or raw values are included.",
        "Group transitions use fixed categories. Other label includes any label outside the canonical set.",
        "Risk sets use the frozen B eligibility and complete-case rules on both inputs.",
    ]
    for heading, findings in sections:
        lines.extend(["", f"## {heading}", *findings])
    args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
