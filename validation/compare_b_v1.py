"""Compare stage3b harmonized output against frozen B analysis data."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

try:
    from validation.comparison_reporting import (
        agreement_summary_lines,
        cohort_agreement_lines,
        issue_summary_lines,
        write_issue_summary,
    )
except ModuleNotFoundError as error:
    if error.name != "validation":
        raise
    from comparison_reporting import (
        agreement_summary_lines,
        cohort_agreement_lines,
        issue_summary_lines,
        write_issue_summary,
    )


def load_frozen_data(frozen_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load frozen B person-level and person-wave data."""
    person_path = frozen_dir / "derived" / "person" / "cmm_person_level.csv"
    wave_path = frozen_dir / "derived" / "person_wave" / "cmm_person_wave.csv"

    if not person_path.exists():
        raise FileNotFoundError(f"Frozen person data not found: {person_path}")
    if not wave_path.exists():
        raise FileNotFoundError(f"Frozen wave data not found: {wave_path}")

    person = pd.read_csv(person_path, dtype={"id": "string", "household_id": "string"})
    wave = pd.read_csv(wave_path, dtype={"id": "string"})
    return person, wave


def load_harmonized_data(harmonized_path: Path) -> pd.DataFrame:
    """Load stage3b harmonized person-wave CSV or Parquet."""
    if not harmonized_path.exists():
        raise FileNotFoundError(f"Harmonized data not found: {harmonized_path}")
    if harmonized_path.suffix.lower() == ".csv":
        return pd.read_csv(harmonized_path, dtype={"person_id": "string"}, low_memory=False)
    if harmonized_path.suffix.lower() == ".parquet":
        return pd.read_parquet(harmonized_path)
    raise ValueError("Harmonized data must be CSV or Parquet")


def normalize_id(df: pd.DataFrame, id_col: str = "id") -> pd.DataFrame:
    """Add cohort-prefixed person_id for matching."""
    df = df.copy()
    raw_id = df[id_col].astype("string").str.strip()
    if raw_id.str.endswith(".0", na=False).any():
        raw_id = raw_id.str.replace(r"\.0$", "", regex=True)
    prefix = df["cohort"].astype("string") + "|"
    already_prefixed = pd.Series(
        [
            pd.notna(value) and str(value).startswith(str(cohort_prefix))
            for value, cohort_prefix in zip(raw_id, prefix, strict=True)
        ],
        index=df.index,
    )
    df["person_id"] = raw_id.where(already_prefixed, prefix + raw_id)
    return df


def exclude_cohorts(
    frozen_person: pd.DataFrame,
    frozen_wave: pd.DataFrame,
    harmonized: pd.DataFrame,
    excluded: set[str],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Remove explicitly excluded cohorts from all comparison inputs.

    Parameters
    ----------
    frozen_person, frozen_wave, harmonized:
        Normalized comparison inputs containing a ``cohort`` column.
    excluded:
        Cohort names to remove. An empty set returns copies of all inputs.

    Returns
    -------
    tuple[pandas.DataFrame, pandas.DataFrame, pandas.DataFrame]
        Filtered person, wave, and harmonized frames.
    """
    if not excluded:
        return frozen_person.copy(), frozen_wave.copy(), harmonized.copy()
    missing_columns = [
        name
        for name, frame in (
            ("frozen person", frozen_person),
            ("frozen wave", frozen_wave),
            ("harmonized", harmonized),
        )
        if "cohort" not in frame.columns
    ]
    if missing_columns:
        raise ValueError(f"Cannot exclude cohorts without cohort columns: {missing_columns}")

    keep = lambda frame: ~frame["cohort"].astype("string").isin(excluded)
    return (
        frozen_person.loc[keep(frozen_person)].copy(),
        frozen_wave.loc[keep(frozen_wave)].copy(),
        harmonized.loc[keep(harmonized)].copy(),
    )


def compare_person_level(frozen: pd.DataFrame, harmonized: pd.DataFrame) -> pd.DataFrame:
    """Compare disease status at each B participant's entry wave."""
    required_frozen = {
        "person_id",
        "entry_wave",
        "entry_dm",
        "entry_hd",
        "entry_st",
        "covariate_wave",
        "hypertension_pre_onset",
    }
    missing_frozen = sorted(required_frozen.difference(frozen.columns))
    if missing_frozen:
        raise ValueError(f"Frozen B person file lacks comparison fields: {missing_frozen}")
    required_harmonized = {
        "person_id",
        "wave",
        "diabetes_self_report",
        "heart_disease",
        "stroke",
        "hypertension",
    }
    missing_harmonized = sorted(required_harmonized.difference(harmonized.columns))
    if missing_harmonized:
        raise ValueError(
            "The harmonized output cannot establish the B entry-wave disease comparison; "
            f"missing mapped fields: {missing_harmonized}"
        )
    frozen = frozen.copy()
    harmonized = harmonized.copy()
    frozen["entry_wave"] = pd.to_numeric(frozen["entry_wave"], errors="raise").astype(int)
    harmonized["wave"] = pd.to_numeric(harmonized["wave"], errors="raise").astype(int)
    entry = frozen.merge(
        harmonized[["person_id", "wave", "diabetes_self_report", "heart_disease", "stroke"]],
        left_on=["person_id", "entry_wave"],
        right_on=["person_id", "wave"],
        how="left",
        indicator=True,
        validate="one_to_one",
    )

    results = []
    metrics = {
        "entry_dm": {"compared": 0, "matched": 0},
        "entry_hd": {"compared": 0, "matched": 0},
        "entry_st": {"compared": 0, "matched": 0},
    }
    for _, row in entry.iterrows():
        pid = row["person_id"]
        match_status = row["_merge"]

        if match_status == "left_only":
            results.append(
                {
                    "person_id": pid,
                    "issue": "missing_in_harmonized",
                    "variable": None,
                    "frozen": None,
                    "harmonized": None,
                }
            )
            continue
        comparisons = [
            ("entry_dm", "entry_dm", "diabetes_self_report"),
            ("entry_hd", "entry_hd", "heart_disease"),
            ("entry_st", "entry_st", "stroke"),
        ]

        for var_name, frozen_col, harm_col in comparisons:
            f_val = row[frozen_col]
            h_val = row[harm_col]
            matches = (pd.isna(f_val) and pd.isna(h_val)) or (
                pd.notna(f_val) and pd.notna(h_val) and f_val == h_val
            )
            if pd.notna(f_val) or pd.notna(h_val):
                metrics[var_name]["compared"] += 1
                metrics[var_name]["matched"] += int(matches)

            # Handle missing values
            if pd.isna(f_val) and pd.isna(h_val):
                continue
            if pd.isna(f_val) != pd.isna(h_val):
                results.append(
                    {
                        "person_id": pid,
                        "issue": "missingness_mismatch",
                        "variable": var_name,
                        "frozen": f_val,
                        "harmonized": h_val,
                    }
                )
                continue

            if not matches:
                results.append(
                    {
                        "person_id": pid,
                        "issue": "value_mismatch",
                        "variable": var_name,
                        "frozen": f_val,
                        "harmonized": h_val,
                    }
                )

    optional_comparisons = [
        ("sex", "sex", "entry_wave"),
        ("education", "education", "entry_wave"),
        ("onset_age", "age", "onset_wave"),
        ("bmi_pre_onset", "body_mass_index", "bmi_source_wave"),
        ("smoking_pre_onset", "smoking", "covariate_wave"),
    ]
    for frozen_column, harmonized_column, wave_column in optional_comparisons:
        if (
            frozen_column not in frozen
            or wave_column not in frozen
            or harmonized_column not in harmonized
        ):
            continue
        selected = frozen.loc[
            frozen[wave_column].notna(), ["person_id", wave_column, frozen_column]
        ].rename(columns={frozen_column: "_frozen_value"})
        if selected.empty:
            metrics[frozen_column] = {"compared": 0, "matched": 0}
            continue
        selected[wave_column] = pd.to_numeric(selected[wave_column], errors="raise").astype(int)
        compared = selected.merge(
            harmonized[["person_id", "wave", harmonized_column]],
            left_on=["person_id", wave_column],
            right_on=["person_id", "wave"],
            how="left",
            indicator=True,
            validate="one_to_one",
        )
        metric = {"compared": 0, "matched": 0}
        for _, row in compared.iterrows():
            if row["_merge"] == "left_only":
                results.append(
                    {
                        "person_id": row["person_id"],
                        "issue": "covariate_wave_missing_in_harmonized",
                        "variable": frozen_column,
                        "frozen": row["_frozen_value"],
                        "harmonized": None,
                    }
                )
                continue
            frozen_value = row["_frozen_value"]
            mapped_value = row[harmonized_column]
            matches = (pd.isna(frozen_value) and pd.isna(mapped_value)) or (
                pd.notna(frozen_value)
                and pd.notna(mapped_value)
                and abs(float(frozen_value) - float(mapped_value)) <= 1e-8
            )
            if pd.notna(frozen_value) or pd.notna(mapped_value):
                metric["compared"] += 1
                metric["matched"] += int(matches)
            if not matches:
                results.append(
                    {
                        "person_id": row["person_id"],
                        "issue": "value_or_missingness_mismatch",
                        "variable": frozen_column,
                        "frozen": frozen_value,
                        "harmonized": mapped_value,
                    }
                )
        metrics[frozen_column] = metric

    covariate_people = frozen.loc[
        frozen["covariate_wave"].notna(),
        ["person_id", "covariate_wave", "hypertension_pre_onset"],
    ].copy()
    covariate_people["covariate_wave"] = pd.to_numeric(
        covariate_people["covariate_wave"], errors="raise"
    ).astype(int)
    hypertension = covariate_people.merge(
        harmonized[["person_id", "wave", "hypertension"]],
        left_on=["person_id", "covariate_wave"],
        right_on=["person_id", "wave"],
        how="left",
        indicator=True,
        validate="one_to_one",
    )
    for _, row in hypertension.iterrows():
        if row["_merge"] == "left_only":
            results.append(
                {
                    "person_id": row["person_id"],
                    "issue": "covariate_wave_missing_in_harmonized",
                    "variable": "hypertension_pre_onset",
                    "frozen": None,
                    "harmonized": None,
                }
            )
            continue
        frozen_value = row["hypertension_pre_onset"]
        mapped_value = row["hypertension"]
        matches = (pd.isna(frozen_value) and pd.isna(mapped_value)) or (
            pd.notna(frozen_value) and pd.notna(mapped_value) and frozen_value == mapped_value
        )
        if pd.notna(frozen_value) or pd.notna(mapped_value):
            metrics.setdefault("hypertension_pre_onset", {"compared": 0, "matched": 0})[
                "compared"
            ] += 1
            metrics["hypertension_pre_onset"]["matched"] += int(matches)
        if not matches:
            results.append(
                {
                    "person_id": row["person_id"],
                    "issue": "value_or_missingness_mismatch",
                    "variable": "hypertension_pre_onset",
                    "frozen": frozen_value,
                    "harmonized": mapped_value,
                }
            )

    result = pd.DataFrame(results)
    result.attrs["agreement"] = metrics
    return result


def compare_wave_outcomes(frozen: pd.DataFrame, harmonized: pd.DataFrame) -> pd.DataFrame:
    """Compare interview status and death events in frozen B risk intervals."""
    required_frozen = {"person_id", "wave", "event_death", "iwstat"}
    missing_frozen = sorted(required_frozen.difference(frozen.columns))
    if missing_frozen:
        raise ValueError(f"Frozen B wave file lacks comparison fields: {missing_frozen}")
    required_harmonized = {"person_id", "wave", "death_wave", "wave_interview_status"}
    missing_harmonized = sorted(required_harmonized.difference(harmonized.columns))
    if missing_harmonized:
        raise ValueError(
            "The harmonized output cannot establish the B death-event comparison; "
            f"missing mapped fields: {missing_harmonized}"
        )
    frozen = frozen.copy()
    harmonized = harmonized.copy()
    frozen["wave"] = pd.to_numeric(frozen["wave"], errors="raise").astype(int)
    harmonized["wave"] = pd.to_numeric(harmonized["wave"], errors="raise").astype(int)
    harm_wave = harmonized[["person_id", "wave", "death_wave", "wave_interview_status"]]
    if frozen.duplicated(["person_id", "wave"]).any():
        raise ValueError("Frozen B wave file has duplicate person-wave keys")
    if harm_wave.duplicated(["person_id", "wave"]).any():
        raise ValueError("Harmonized output has duplicate person-wave keys")
    merged = frozen.merge(
        harm_wave,
        on=["person_id", "wave"],
        how="left",
        indicator=True,
        validate="one_to_one",
    )

    results = []
    compared = 0
    matched = 0
    status_compared = 0
    status_matched = 0
    for _, row in merged.iterrows():
        pid = row["person_id"]
        wave = row["wave"]
        match_status = row["_merge"]

        if match_status == "left_only":
            results.append(
                {
                    "person_id": pid,
                    "wave": wave,
                    "issue": "wave_missing_in_harmonized",
                    "variable": None,
                    "frozen": None,
                    "harmonized": None,
                }
            )
            continue
        f_event = row["event_death"]
        death_wave = row["death_wave"]
        harmonized_event = pd.notna(death_wave) and int(death_wave) == int(wave)
        is_match = pd.notna(f_event) and bool(f_event) == harmonized_event
        compared += 1
        matched += int(is_match)
        if not is_match:
            results.append(
                {
                    "person_id": pid,
                    "wave": wave,
                    "issue": "death_event_mismatch",
                    "variable": "event_death",
                    "frozen": f_event,
                    "harmonized": harmonized_event,
                }
            )
        frozen_status = row["iwstat"]
        harmonized_status = row["wave_interview_status"]
        status_equal = (pd.isna(frozen_status) and pd.isna(harmonized_status)) or (
            pd.notna(frozen_status)
            and pd.notna(harmonized_status)
            and float(frozen_status) == float(harmonized_status)
        )
        if pd.notna(frozen_status) or pd.notna(harmonized_status):
            status_compared += 1
            status_matched += int(status_equal)
        if not status_equal:
            results.append(
                {
                    "person_id": pid,
                    "wave": wave,
                    "issue": "interview_status_mismatch",
                    "variable": "wave_interview_status",
                    "frozen": frozen_status,
                    "harmonized": harmonized_status,
                }
            )

    result = pd.DataFrame(results)
    result.attrs["agreement"] = {
        "event_death": {"compared": compared, "matched": matched},
        "wave_interview_status": {"compared": status_compared, "matched": status_matched},
    }
    return result


def compare_design_variables(frozen_person: pd.DataFrame, harmonized: pd.DataFrame) -> pd.DataFrame:
    """Compare design variables: stratum, psu, household."""
    # Frozen has: household_id, country
    # Harmonized has: household_id, stratum, psu

    harm_person = (
        harmonized.sort_values(["person_id", "wave"]).groupby("person_id").first().reset_index()
    )

    merged = frozen_person.merge(
        harm_person,
        on="person_id",
        how="outer",
        suffixes=("_frozen", "_harm"),
        indicator=True,
    )

    results = []
    for _, row in merged.iterrows():
        pid = row["person_id"]

        # Compare household_id
        f_hh = row.get("household_id_frozen")
        h_hh = row.get("household_id")
        if pd.notna(f_hh) and pd.notna(h_hh) and str(f_hh) != str(h_hh):
            results.append(
                {
                    "person_id": pid,
                    "issue": "household_mismatch",
                    "variable": "household_id",
                    "frozen": f_hh,
                    "harmonized": h_hh,
                }
            )

        # Note: stratum/psu may not be directly comparable due to prefix differences
        # This requires manual review

    return pd.DataFrame(results)


def generate_summary_report(
    person_results: pd.DataFrame,
    wave_results: pd.DataFrame,
    design_results: pd.DataFrame,
    excluded_cohorts: set[str] | None = None,
) -> str:
    """Generate summary comparison report."""
    excluded_cohorts = excluded_cohorts or set()
    lines = [
        "# B_v1 Variable Comparison Report",
        "",
        "Overall agreement rates use records with at least one observed value. The cohort section reports cohort-specific denominators. A rate and denominator are suppressed if the assessable, matched, or mismatched cell is below 5.",
        "",
        "## Entry-Wave Disease Status",
        *agreement_summary_lines(
            person_results.attrs.get("agreement", {}), include_denominator=True
        ),
        *issue_summary_lines(person_results),
        "",
        "## Interview Status and Death Events in Frozen Follow-up Intervals",
        *agreement_summary_lines(wave_results.attrs.get("agreement", {}), include_denominator=True),
        *issue_summary_lines(wave_results),
        "",
        "## Design Variables",
        "Not assessed by this variable comparator. Household, stratum, and PSU partitions are checked separately by the design validator.",
        "",
        "## Legacy Person-Level Covariates",
        *agreement_summary_lines(
            {
                key: value
                for key, value in person_results.attrs.get("agreement", {}).items()
                if key in {"sex", "education", "onset_age", "bmi_pre_onset", "smoking_pre_onset"}
            },
            include_denominator=True,
        ),
        *issue_summary_lines(
            person_results.loc[
                person_results.get("variable", pd.Series(dtype="string")).isin(
                    {"sex", "education", "onset_age", "bmi_pre_onset", "smoking_pre_onset"}
                )
            ]
        ),
    ]

    cohort_metrics = person_results.attrs.get("agreement_by_cohort", {})
    if cohort_metrics:
        lines.extend(["", "## Agreement by Cohort", *cohort_agreement_lines(cohort_metrics)])

    lines.append("")
    lines.append("## Notes")
    lines.append("- Frozen B data is in analysis-ready format (interval-based)")
    lines.append("- Harmonized data is in person-wave format (wave-based)")
    lines.append(
        "- Entry-wave disease status, pre-onset hypertension and behavioral covariates are compared at their configured waves; onset age is compared at onset wave."
    )
    if "MHAS" in excluded_cohorts:
        lines.append(
            "- The B_v1 mapping encodes the MHAS heart-attack fallback. MHAS records were excluded from this code-only comparison; the rule has synthetic-test coverage and requires an authorized local MHAS run."
        )
    else:
        lines.append(
            "- The B_v1 mapping encodes the MHAS heart-attack fallback. Any MHAS result must be generated and disclosure-reviewed by the account holder in the isolated local environment."
        )
    lines.append(
        "- ADL event reproduction is assessed in the separate sequence and risk-set report. Interview-status agreement is reported above."
    )

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Compare B_v1 harmonized output against frozen B data"
    )
    parser.add_argument(
        "--frozen-dir",
        type=Path,
        required=True,
        help="Path to frozen B analysis directory (contains derived/person and derived/person_wave)",
    )
    parser.add_argument(
        "--harmonized",
        type=Path,
        required=True,
        help="Path to harmonized person-wave CSV or Parquet file",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("comparison_report.md"),
        help="Output report path",
    )
    parser.add_argument(
        "--exclude-cohort",
        action="append",
        default=[],
        metavar="COHORT",
        help=(
            "Filter a cohort from comparison inputs. Repeat for multiple cohorts. "
            "This runs after files are loaded and does not protect data in mixed input files. "
            "Inputs used where MHAS must remain outside AI access must already contain no MHAS rows."
        ),
    )
    args = parser.parse_args()

    # Load data
    print("Loading frozen B data...")
    frozen_person, frozen_wave = load_frozen_data(args.frozen_dir)
    frozen_person = normalize_id(frozen_person)
    frozen_wave = normalize_id(frozen_wave)

    print("Loading harmonized data...")
    harmonized = load_harmonized_data(args.harmonized)
    harmonized = normalize_id(harmonized, id_col="person_id")
    frozen_person, frozen_wave, harmonized = exclude_cohorts(
        frozen_person,
        frozen_wave,
        harmonized,
        set(args.exclude_cohort),
    )
    active_cohorts = set(harmonized["cohort"].dropna().astype(str))
    frozen_person = frozen_person.loc[frozen_person["cohort"].isin(active_cohorts)].copy()
    frozen_wave = frozen_wave.loc[frozen_wave["cohort"].isin(active_cohorts)].copy()

    # Run comparisons
    print("Comparing person-level data...")
    person_results = compare_person_level(frozen_person, harmonized)
    person_results.attrs["agreement_by_cohort"] = {
        cohort: {
            **compare_person_level(
                frozen_person.loc[frozen_person["cohort"].eq(cohort)],
                harmonized.loc[harmonized["cohort"].eq(cohort)],
            ).attrs.get("agreement", {}),
            **compare_wave_outcomes(
                frozen_wave.loc[frozen_wave["cohort"].eq(cohort)],
                harmonized.loc[harmonized["cohort"].eq(cohort)],
            ).attrs.get("agreement", {}),
        }
        for cohort in sorted(active_cohorts)
    }

    print("Comparing wave-level data...")
    wave_results = compare_wave_outcomes(frozen_wave, harmonized)

    design_results = pd.DataFrame(columns=["issue", "variable"])

    # Generate report
    report = generate_summary_report(
        person_results,
        wave_results,
        design_results,
        set(args.exclude_cohort),
    )
    args.output.write_text(report, encoding="utf-8")

    print(f"\nReport written to: {args.output}")
    print("Aggregate issue tables are in the report and companion CSV files.")

    # Save detailed results
    write_issue_summary(person_results, args.output.with_suffix(".person_details.csv"))
    write_issue_summary(wave_results, args.output.with_suffix(".wave_details.csv"))
    write_issue_summary(design_results, args.output.with_suffix(".design_details.csv"))


if __name__ == "__main__":
    main()
