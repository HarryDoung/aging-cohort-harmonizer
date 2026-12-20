"""Compare stage3b harmonized output against frozen A1 analysis data."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

try:
    from validation.comparison_reporting import (
        agreement_summary_lines,
        issue_summary_lines,
        write_issue_summary,
    )
except ModuleNotFoundError as error:
    if error.name != "validation":
        raise
    from comparison_reporting import (
        agreement_summary_lines,
        issue_summary_lines,
        write_issue_summary,
    )


def load_a1_baseline(data_dir: Path) -> pd.DataFrame:
    """Load A1 baseline cohort data."""
    baseline_path = data_dir / "a1_baseline_cohort.csv"
    if not baseline_path.exists():
        raise FileNotFoundError(f"A1 baseline data not found: {baseline_path}")
    return pd.read_csv(baseline_path, dtype={"pid": "string"}, low_memory=False)


def _canonical_pid(value: object) -> str | pd.NA:
    """Normalize a numeric CSV suffix while preserving meaningful zero padding."""
    if pd.isna(value):
        return pd.NA
    text = str(value).strip()
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    return text


def load_harmonized_data(harmonized_path: Path) -> pd.DataFrame:
    """Load stage3b harmonized person-wave CSV or Parquet."""
    if not harmonized_path.exists():
        raise FileNotFoundError(f"Harmonized data not found: {harmonized_path}")
    if harmonized_path.suffix.lower() == ".csv":
        return pd.read_csv(harmonized_path, dtype={"person_id": "string"}, low_memory=False)
    if harmonized_path.suffix.lower() == ".parquet":
        return pd.read_parquet(harmonized_path)
    raise ValueError("Harmonized data must be CSV or Parquet")


def filter_klosa_baseline(harmonized: pd.DataFrame) -> pd.DataFrame:
    """Extract KLoSA baseline wave (wave=1) from harmonized data."""
    klosa = harmonized[harmonized["cohort"] == "KLoSA"].copy()
    baseline = klosa[klosa["wave"] == 1].copy()

    # Extract raw_id from person_id (format: KLoSA|raw_id)
    baseline["pid"] = baseline["person_id"].str.replace("KLoSA|", "", regex=False)
    baseline["pid"] = baseline["pid"].map(_canonical_pid).astype("string")

    # Select and rename columns to match A1 baseline structure
    # A1 uses: pid, raeclust, raestrat, r1wtresp, radyear, radmonth, r1agey, ragender, raeduc_k, etc.
    # Harmonized has: person_id, wave, age, sex, education, person_weight, etc.

    return baseline


def load_mapped_variables(harmonized_path: Path) -> set[str]:
    """Read mapped KLoSA wave-1 variables from the companion coverage table."""
    coverage_path = harmonized_path.parent / "coverage_matrix.csv"
    if not coverage_path.exists():
        raise FileNotFoundError(f"Coverage matrix not found: {coverage_path}")
    coverage = pd.read_csv(coverage_path)
    baseline = coverage.loc[coverage["cohort"].eq("KLoSA") & coverage["wave"].eq(1)]
    return set(baseline.loc[baseline["status"].eq("mapped"), "variable"])


def compare_baseline_characteristics(
    a1_baseline: pd.DataFrame,
    harmonized_baseline: pd.DataFrame,
    mapped_variables: set[str] | None = None,
) -> pd.DataFrame:
    """Compare the common A1-derived health and function baseline variables."""
    required_frozen = {
        "pid",
        "diabetes",
        "r1hibpe",
        "r1hearte",
        "r1stroke",
        "adl_count",
        "iadl_count",
    }
    missing_frozen = sorted(required_frozen.difference(a1_baseline.columns))
    if missing_frozen:
        raise ValueError(f"A1 baseline file lacks comparison fields: {missing_frozen}")
    required_harmonized = {
        "pid",
        "diabetes_self_report",
        "hypertension",
        "heart_disease",
        "stroke",
    }
    missing_harmonized = sorted(required_harmonized.difference(harmonized_baseline.columns))
    if missing_harmonized:
        raise ValueError(
            "The harmonized output cannot establish the A1 health/function comparison; "
            f"missing mapped fields: {missing_harmonized}"
        )
    a1_baseline = a1_baseline.copy()
    harmonized_baseline = harmonized_baseline.copy()
    a1_baseline["pid"] = a1_baseline["pid"].map(_canonical_pid).astype("string")
    harmonized_baseline["pid"] = harmonized_baseline["pid"].map(_canonical_pid).astype("string")

    uses_a1_adl_fields = "a1_adl_count" in harmonized_baseline
    uses_a1_iadl_fields = "a1_iadl_count" in harmonized_baseline
    comparisons = [
        ("diabetes", "diabetes", "diabetes_self_report"),
        ("hypertension", "r1hibpe", "hypertension"),
        ("heart_disease", "r1hearte", "heart_disease"),
        ("stroke", "r1stroke", "stroke"),
        (
            "adl_count",
            "adl_count" if uses_a1_adl_fields else "adl_count_a1",
            "a1_adl_count" if uses_a1_adl_fields else "adl_count_harm",
        ),
        (
            "iadl_count",
            "iadl_count" if uses_a1_iadl_fields else "iadl_count_a1",
            "a1_iadl_count" if uses_a1_iadl_fields else "iadl_count_harm",
        ),
    ]
    optional_comparisons = [
        ("age", "age_a1", "age_harm"),
        ("female", "female_a1", "female_harm"),
        ("education_group", "education_group_a1", "education_group_harm"),
        ("bmi", "bmi_a1", "bmi_harm"),
        ("survey_weight", "r1wtresp", "survey_weight"),
        ("rural", "rural_a1", "rural_harm"),
        ("partnered", "partnered_a1", "partnered_harm"),
        ("income_log2", "income_log2_a1", "income_log2_harm"),
    ]
    comparisons.extend(
        comparison
        for comparison in optional_comparisons
        if (
            comparison[1].removesuffix("_a1") in a1_baseline.columns
            and comparison[2].removesuffix("_harm") in harmonized_baseline.columns
        )
    )
    available_comparisons = []
    not_assessed = []
    for comparison in comparisons:
        variable, _, harmonized_column = comparison
        coverage_variable = harmonized_column.removesuffix("_harm")
        if mapped_variables is None or coverage_variable in mapped_variables:
            available_comparisons.append(comparison)
        else:
            not_assessed.append(variable)

    merged = a1_baseline.merge(
        harmonized_baseline,
        on="pid",
        how="left",
        suffixes=("_a1", "_harm"),
        indicator=True,
        validate="one_to_one",
    )

    results = []
    observed_comparisons = {variable: 0 for variable, _, _ in available_comparisons}
    metrics = {variable: {"compared": 0, "matched": 0} for variable, _, _ in available_comparisons}
    for _, row in merged.iterrows():
        pid = row["pid"]
        match_status = row["_merge"]

        if match_status == "left_only":
            results.append(
                {
                    "pid": pid,
                    "issue": "missing_in_harmonized",
                    "variable": None,
                    "a1": None,
                    "harmonized": None,
                }
            )
            continue
        for variable, a1_col, harm_col in available_comparisons:
            a1_val = row[a1_col]
            harm_val = row[harm_col]

            # Handle missing values
            if pd.isna(a1_val) and pd.isna(harm_val):
                continue
            observed_comparisons[variable] += 1
            matches = pd.notna(a1_val) and pd.notna(harm_val) and a1_val == harm_val
            metrics[variable]["compared"] += 1
            metrics[variable]["matched"] += int(matches)
            if pd.isna(a1_val) != pd.isna(harm_val):
                results.append(
                    {
                        "pid": pid,
                        "issue": "missingness_mismatch",
                        "variable": variable,
                        "a1": a1_val,
                        "harmonized": harm_val,
                    }
                )
                continue

            if not matches:
                results.append(
                    {
                        "pid": pid,
                        "issue": "value_mismatch",
                        "variable": variable,
                        "a1": a1_val,
                        "harmonized": harm_val,
                    }
                )

    not_assessed.extend(
        variable for variable, compared in observed_comparisons.items() if compared == 0
    )
    result = pd.DataFrame(results)
    result.attrs["not_assessed"] = not_assessed
    result.attrs["assessed_variables"] = [
        variable for variable, compared in observed_comparisons.items() if compared > 0
    ]
    result.attrs["agreement"] = metrics
    return result


def compare_design_variables(
    a1_baseline: pd.DataFrame, harmonized_baseline: pd.DataFrame
) -> pd.DataFrame:
    """Compare A1 and harmonized stratum/PSU partitions without exposing IDs."""
    required_a1 = {"pid", "raestrat", "ed"}
    required_harmonized = {"pid", "stratum", "psu"}
    if not required_a1.issubset(a1_baseline.columns) or not required_harmonized.issubset(
        harmonized_baseline.columns
    ):
        return pd.DataFrame(
            [{"pid": None, "issue": "design_fields_unavailable", "variable": "stratum_psu"}]
        )

    left = a1_baseline.copy()
    right = harmonized_baseline.copy()
    left["pid"] = left["pid"].map(_canonical_pid).astype("string")
    right["pid"] = right["pid"].map(_canonical_pid).astype("string")
    merged = left[["pid", "raestrat", "ed"]].merge(
        right[["pid", "stratum", "psu"]],
        on="pid",
        how="outer",
        validate="one_to_one",
        indicator=True,
    )
    results = []
    if merged["_merge"].eq("left_only").any():
        results.append({"pid": None, "issue": "design_person_set_mismatch", "variable": "pid"})
    matched = merged.loc[merged["_merge"].eq("both")].copy()
    if "r1iwstat" in left:
        respondent_ids = set(
            left.loc[pd.to_numeric(left["r1iwstat"], errors="coerce").eq(1), "pid"]
        )
        matched = matched.loc[matched["pid"].isin(respondent_ids)]
    if not matched.empty:
        frozen_stratum = matched["raestrat"].astype("string")
        harmonized_stratum = matched["stratum"].astype("string")
        frozen_psu = frozen_stratum + "|" + matched["ed"].astype("string")
        harmonized_psu = harmonized_stratum + "|" + matched["psu"].astype("string")
        for variable, agrees in (
            ("stratum_partition", _same_partition(frozen_stratum, harmonized_stratum)),
            ("psu_partition", _same_partition(frozen_psu, harmonized_psu)),
        ):
            if not agrees:
                results.append(
                    {"pid": None, "issue": "design_partition_mismatch", "variable": variable}
                )
    return pd.DataFrame(results)


def _same_partition(left: pd.Series, right: pd.Series) -> bool:
    """Return whether two aligned nullable key series induce the same partition."""
    if not left.isna().equals(right.isna()):
        return False
    pairs = pd.DataFrame({"left": left, "right": right}).dropna().drop_duplicates()
    if pairs.empty:
        return True
    return bool(
        pairs.groupby("left")["right"].nunique().le(1).all()
        and pairs.groupby("right")["left"].nunique().le(1).all()
    )


def compare_dates(a1_baseline: pd.DataFrame, harmonized_baseline: pd.DataFrame) -> pd.DataFrame:
    """Compare W1 interview dates only when the frozen source records them."""
    columns = ["pid", "issue", "variable"]
    if "pid" not in a1_baseline or "pid" not in harmonized_baseline:
        raise ValueError("A1 interview-date comparison requires pid on both inputs")
    if "baseline_date" in a1_baseline:
        reference = pd.to_datetime(a1_baseline["baseline_date"], errors="coerce")
    elif {"r1iwy", "r1iwm"}.issubset(a1_baseline):
        reference = pd.to_datetime(
            {"year": a1_baseline["r1iwy"], "month": a1_baseline["r1iwm"], "day": 15},
            errors="coerce",
        )
    else:
        result = pd.DataFrame(columns=columns)
        result.attrs["not_assessed"] = (
            "frozen A1 baseline lacks W1 interview year/month fields; "
            "radyear/radmonth are not used because they describe the core mortality-date source"
        )
        return result
    candidate_column = (
        "baseline_date" if "baseline_date" in harmonized_baseline else "interview_date"
    )
    if candidate_column not in harmonized_baseline:
        raise ValueError("Harmonized baseline lacks baseline_date and interview_date")
    left = pd.DataFrame({"pid": a1_baseline["pid"].map(_canonical_pid), "reference": reference})
    right = pd.DataFrame(
        {
            "pid": harmonized_baseline["pid"].map(_canonical_pid),
            "candidate": pd.to_datetime(harmonized_baseline[candidate_column], errors="coerce"),
        }
    )
    merged = left.merge(right, on="pid", how="left", validate="one_to_one", indicator=True)
    reference_month = merged["reference"].dt.to_period("M")
    candidate_month = merged["candidate"].dt.to_period("M")
    observed = reference_month.notna() | candidate_month.notna()
    equal = reference_month.eq(candidate_month)
    mismatches = merged.loc[(observed & ~equal) | merged["_merge"].eq("left_only"), ["pid"]].copy()
    mismatches["issue"] = "interview_date_mismatch"
    mismatches["variable"] = "baseline_date"
    return mismatches[columns]


def generate_summary_report(
    baseline_results: pd.DataFrame,
    design_results: pd.DataFrame,
    date_results: pd.DataFrame,
    not_assessed: list[str] | None = None,
    assessed_variables: list[str] | None = None,
) -> str:
    """Generate summary comparison report."""
    lines = [
        "# A1_v1 Variable Comparison Report",
        "",
        "Agreement rates use assessable KLoSA records. Denominators are shown when the assessable, matched, and mismatched cells are each at least 5. Smaller cells suppress both the rate and denominator.",
        "",
        "## Baseline Health and Function Comparison",
        *agreement_summary_lines(
            baseline_results.attrs.get("agreement", {}), include_denominator=True
        ),
        *(
            ["- No assessable observations were available."]
            if baseline_results.empty and not assessed_variables
            else ["- No mismatches in assessable comparisons."]
            if baseline_results.empty
            else issue_summary_lines(baseline_results)
        ),
        "Not assessed from the current output: "
        + (", ".join(not_assessed) if not_assessed else "none of the requested common fields"),
        "",
        "## Design Variable Comparison",
        *(
            ["- KLoSA W1 stratum and PSU grouping partitions agree."]
            if design_results.empty
            else issue_summary_lines(design_results)
        ),
        "",
        "## Interview Date Comparison",
        *(
            [f"- Not assessed: {date_results.attrs['not_assessed']}."]
            if date_results.attrs.get("not_assessed")
            else ["- No interview-month mismatches found in assessable records."]
            if date_results.empty
            else issue_summary_lines(date_results)
        ),
    ]

    lines.append("")
    lines.append("## Notes")
    lines.append("- A1 baseline cohort is KLoSA-only, wave 1")
    lines.append(
        "- Compared fields include mapped health/function variables and available A1 baseline covariates."
    )
    lines.append(
        "- ADL and IADL use the A1_v1-specific mapped fields a1_adl_count and a1_iadl_count."
    )
    lines.append(
        "- Design partitions and baseline covariates were compared against the supplied frozen baseline."
    )

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Compare A1_v1 harmonized output against frozen A1 data"
    )
    parser.add_argument(
        "--a1-data-dir",
        type=Path,
        required=True,
        help="Path to A1 derived data directory (contains a1_baseline_cohort.csv)",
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
        default=Path("a1_comparison_report.md"),
        help="Output report path",
    )

    args = parser.parse_args()

    # Load data
    print("Loading A1 baseline data...")
    a1_baseline = load_a1_baseline(args.a1_data_dir)

    print("Loading harmonized data...")
    harmonized = load_harmonized_data(args.harmonized)
    mapped_variables = load_mapped_variables(args.harmonized)

    # Filter to KLoSA baseline
    print("Extracting KLoSA baseline wave...")
    harm_baseline = filter_klosa_baseline(harmonized)

    # Run comparisons
    print("Comparing baseline characteristics...")
    baseline_results = compare_baseline_characteristics(
        a1_baseline, harm_baseline, mapped_variables
    )

    design_results = compare_design_variables(a1_baseline, harm_baseline)
    date_results = compare_dates(a1_baseline, harm_baseline)

    # Generate report
    report = generate_summary_report(
        baseline_results,
        design_results,
        date_results,
        baseline_results.attrs.get("not_assessed", []),
        baseline_results.attrs.get("assessed_variables", []),
    )
    args.output.write_text(report, encoding="utf-8")

    print(f"\nReport written to: {args.output}")
    print("Aggregate issue tables are in the report and companion CSV files.")

    # Save detailed results
    write_issue_summary(baseline_results, args.output.with_suffix(".baseline_details.csv"))
    write_issue_summary(design_results, args.output.with_suffix(".design_details.csv"))
    write_issue_summary(date_results, args.output.with_suffix(".date_details.csv"))


if __name__ == "__main__":
    main()
