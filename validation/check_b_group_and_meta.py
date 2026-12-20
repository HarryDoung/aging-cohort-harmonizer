"""Audit B group labels and reproduce pooled estimates from two existing local runs."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import pandas as pd

try:
    from validation.compare_aggregate_tables import compare_tables
    from validation.run_b_models import META_COHORTS
    from validation.run_b_taylor import _load_frozen_model_helpers
except ModuleNotFoundError as error:
    if error.name != "validation":
        raise
    from compare_aggregate_tables import compare_tables
    from run_b_models import META_COHORTS
    from run_b_taylor import _load_frozen_model_helpers


FIVE_COHORTS = META_COHORTS - {"MHAS"}
PERSON_KEY = ["cohort", "id"]
INTERVAL_KEY = [*PERSON_KEY, "interval"]
ONSET_FIELDS = ["dm_onset_wave", "hd_onset_wave", "st_onset_wave"]
SAME_WAVE = "DM+CVD same wave"
SAME_WAVE_AT_ENTRY = "DM+CVD at entry (order unknown)"
META_VALUES = [
    "status",
    "k",
    "included_cohorts",
    "included_events",
    "beta",
    "se",
    "hr",
    "ci_low",
    "ci_high",
    "ci_method",
    "prediction_low",
    "prediction_high",
    "tau2",
    "Q",
    "I2_percent",
]


def _read_people(path: Path, keys: list[str], *, person: bool) -> pd.DataFrame:
    columns = [*keys, "group", *(ONSET_FIELDS if person else [])]
    frame = pd.read_csv(
        path, usecols=columns, dtype={"id": "string", "group": "string"}, low_memory=False
    )
    if frame[keys].isna().any().any() or frame.duplicated(keys).any():
        raise ValueError(f"{path.name}: missing or duplicate comparison keys")
    return frame


def _aligned(
    reference: pd.DataFrame, candidate: pd.DataFrame, keys: list[str]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    return reference.set_index(keys).sort_index(), candidate.set_index(keys).sort_index()


def _same_wave(frame: pd.DataFrame) -> pd.Series:
    dm = pd.to_numeric(frame["dm_onset_wave"], errors="raise")
    cvd = frame[ONSET_FIELDS[1:]].apply(pd.to_numeric, errors="raise").min(axis=1)
    return dm.gt(0) & cvd.gt(0) & dm.eq(cvd)


def _label_checks(
    reference: pd.DataFrame, candidate: pd.DataFrame, same_wave: pd.Series
) -> tuple[str, str]:
    if not reference.index.equals(candidate.index):
        return "not_assessed", "not_assessed"
    left, right = reference["group"], candidate["group"]
    equal = left.eq(right).fillna(False) | (left.isna() & right.isna())
    literal = "pass" if equal.all() else "fail"
    if equal.all():
        return literal, "no_mismatches"
    allowed = (
        same_wave.fillna(False)
        & right.isin([SAME_WAVE, SAME_WAVE_AT_ENTRY])
        & left.notna()
        & left.str.strip().ne("").fillna(False)
        & ~left.str.strip().isin(["DM->CVD", "CVD->DM"])
    )
    return literal, "pass" if allowed.loc[~equal].all() else "fail"


def audit_groups(frozen: Path, mh_output: Path, five_output: Path) -> list[str]:
    """Compare both full exports and test same-wave status from the onset columns."""
    reference_people = _read_people(
        frozen / "derived/person/cmm_person_level.csv", PERSON_KEY, person=True
    )
    reference_intervals = _read_people(
        frozen / "derived/person_wave/cmm_person_wave.csv", INTERVAL_KEY, person=False
    )
    reports = []
    for label, directory, cohorts in (
        ("MHAS", mh_output, {"MHAS"}),
        ("Other five cohorts", five_output, FIVE_COHORTS),
    ):
        reports.extend(["", f"### {label}"])
        candidate_people = _read_people(
            directory / "harmonized_person_level.csv", PERSON_KEY, person=True
        )
        candidate_intervals = _read_people(
            directory / "harmonized_model_intervals.csv", INTERVAL_KEY, person=False
        )
        if (
            set(candidate_people["cohort"]) != cohorts
            or set(candidate_intervals["cohort"]) != cohorts
        ):
            raise ValueError(
                f"{label}: candidate export cohort scope differs from the expected run"
            )
        people, new_people = _aligned(
            reference_people.loc[reference_people["cohort"].isin(cohorts)],
            candidate_people,
            PERSON_KEY,
        )
        if people.empty or not people.index.equals(new_people.index):
            reports.append("- Person keys: fail. Group-label reconciliation was not assessed.")
            continue
        same_on_both = (
            _same_wave(people)
            & _same_wave(new_people)
            & people["dm_onset_wave"].eq(new_people["dm_onset_wave"])
        )
        literal, semantic = _label_checks(people, new_people, same_on_both)
        reports.append(f"- Persons: literal labels={literal}, same-wave explanation={semantic}.")
        if semantic == "pass":
            labels = people.loc[people["group"].ne(new_people["group"]).fillna(True), "group"]
            reports.append(
                f"- One frozen spelling among person mismatches: {'yes' if labels.nunique() == 1 else 'no'}."
            )
        intervals, new_intervals = _aligned(
            reference_intervals.loc[reference_intervals["cohort"].isin(cohorts)],
            candidate_intervals,
            INTERVAL_KEY,
        )
        if intervals.empty or not intervals.index.equals(new_intervals.index):
            reports.append("- Intervals: comparison keys differ or no intervals are available.")
            continue
        interval_person = intervals.index.droplevel("interval")
        same_wave = pd.Series(same_on_both.reindex(interval_person).array, index=intervals.index)
        literal, semantic = _label_checks(intervals, new_intervals, same_wave)
        consistent = (
            all(
                table["group"]
                .reset_index(drop=True)
                .equals(persons["group"].reindex(interval_person).reset_index(drop=True))
                for table, persons in ((intervals, people), (new_intervals, new_people))
            )
            and interval_person.isin(people.index).all()
        )
        reports.append(
            f"- Intervals: literal labels={literal}, same-wave explanation={semantic}, "
            f"labels agree with their own person table={'pass' if consistent else 'fail'}."
        )
    return reports


def compare_pool(
    frozen_estimates: Path,
    frozen_meta: Path,
    mh_estimates: Path,
    five_estimates: Path,
    helpers: Any,
    *,
    weighted: bool,
) -> list[str]:
    """Re-pool the saved cohort fits using the frozen B estimator and compare all meta fields."""
    keys = ["specification", "outcome", *(["weight_version"] if weighted else ["baseline_setting"])]
    cohort_keys = [*keys, "cohort"]
    fields = ["status", "beta", "se", "events"]
    select = [*cohort_keys, *fields]
    reference = pd.read_csv(frozen_estimates, usecols=select)
    tables = []
    for path, expected in ((mh_estimates, {"MHAS"}), (five_estimates, FIVE_COHORTS)):
        frame = pd.read_csv(path, usecols=select)
        if set(frame["cohort"]) != expected:
            raise ValueError(f"{path.name}: unexpected cohort set in a candidate estimate table")
        tables.append(frame)
    fits = pd.concat(tables, ignore_index=True).sort_values("cohort")
    for frame in (reference, fits):
        if frame[cohort_keys].isna().any().any() or frame.duplicated(cohort_keys).any():
            raise ValueError("Cohort estimates contain invalid or duplicate keys")
        scopes = frame.groupby(keys)["cohort"].agg(set)
        if scopes.empty or not scopes.map(lambda scope: scope == META_COHORTS).all():
            raise ValueError(
                "Each model cell must have one estimate status for each of the six cohorts"
            )
        if not weighted and set(frame["baseline_setting"]) != {"collapse_2plus"}:
            raise ValueError("The main-model input must use the frozen primary baseline setting")
    cohort_issues = compare_tables(reference, fits, keys=cohort_keys, values=fields)
    lines = [
        f"- Cohort inputs (fit status, log HR, SE and events): {'pass' if cohort_issues.empty else 'fail'}.",
    ]
    if not frozen_meta.is_file():
        lines.append(
            "- Pooled REML / modified Hartung-Knapp comparison: "
            "not assessed (frozen pooled meta table was not provided)."
        )
        return lines
    pool_keys = keys if weighted else keys[:2]
    if weighted:
        fits = fits.loc[fits["status"].eq("ok")]
    pooled = pd.DataFrame(
        [
            {**dict(zip(pool_keys, key, strict=True)), **helpers.random_effects(group)}
            for key, group in fits.groupby(pool_keys)
        ]
    )
    meta = pd.read_csv(frozen_meta)
    if pooled.empty or meta.empty:
        return [*lines, "- Pooled estimate comparison: not assessed (empty meta table)."]
    pooled = pooled.reindex(columns=[*pool_keys, *META_VALUES])
    reference_fields = set(pool_keys + META_VALUES)
    if not reference_fields.issubset(meta.columns):
        raise ValueError("Frozen meta table is missing required comparison fields")
    issues = compare_tables(meta, pooled, keys=pool_keys, values=META_VALUES)
    lines.append(
        f"- Pooled REML / modified Hartung-Knapp comparison: {'pass' if issues.empty else 'fail'}."
    )
    if not issues.empty:
        fields_with_differences = ", ".join(sorted(issues["variable"].unique()))
        lines.append(f"- Fields with differences: {fields_with_differences}.")
    return lines


def main() -> int:
    """Run the audit locally and write one Markdown status report."""
    parser = argparse.ArgumentParser(description=__doc__)
    for option in (
        "frozen-dir",
        "reference-models",
        "reference-taylor",
        "mhas-output",
        "mhas-reports",
        "five-output",
        "five-reports",
        "output",
    ):
        parser.add_argument(f"--{option}", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.suffix.lower() != ".md":
        parser.error("--output must be a Markdown file")
    lines = [
        "# B_v1 Group Labels and Six-Cohort Pooled Estimates",
        "",
        "Only comparison statuses and field names are reported. Numeric tolerance is absolute 1e-8.",
        "",
        "## Full-export group labels",
        *audit_groups(args.frozen_dir, args.mhas_output, args.five_output),
    ]
    helpers = _load_frozen_model_helpers(output.parent, output.parent)
    for heading, reference_dir, candidate_subdir, estimates, meta, weighted in (
        (
            "Main complementary log-log models",
            args.reference_models,
            "b_candidate_models",
            "cohort_cloglog_estimates.csv",
            "random_effects_meta.csv",
            False,
        ),
        (
            "Taylor-weighted sensitivity",
            args.reference_taylor,
            "b_candidate_taylor",
            "survey_weight_cohort_estimates.csv",
            "survey_weight_meta.csv",
            True,
        ),
    ):
        lines.extend(
            [
                "",
                f"## {heading}",
                *compare_pool(
                    reference_dir / estimates,
                    reference_dir / meta,
                    args.mhas_reports / candidate_subdir / estimates,
                    args.five_reports / candidate_subdir / estimates,
                    helpers,
                    weighted=weighted,
                ),
            ]
        )
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Aggregate report written to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
