"""Compare two aggregate CSV tables without exposing row values."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

try:
    from validation.comparison_reporting import aggregate_issues
except ModuleNotFoundError as error:
    if error.name != "validation":
        raise
    from comparison_reporting import aggregate_issues


def load_table(path: Path) -> pd.DataFrame:
    """Load an aggregate CSV with strings preserved for key columns."""
    if not path.exists():
        raise FileNotFoundError(f"Aggregate table not found: {path}")
    if path.suffix.lower() != ".csv":
        raise ValueError("Aggregate comparison currently accepts CSV files only")
    return pd.read_csv(path, low_memory=False)


def compare_tables(
    reference: pd.DataFrame,
    candidate: pd.DataFrame,
    *,
    keys: list[str],
    values: list[str] | None = None,
    tolerance: float = 1e-8,
) -> pd.DataFrame:
    """Compare aggregate rows by declared keys and numeric value columns.

    The returned frame is an internal row-level diagnostic. Callers should pass
    it through :func:`aggregate_issues` before sharing it.
    """
    missing_reference = sorted(set(keys).difference(reference.columns))
    missing_candidate = sorted(set(keys).difference(candidate.columns))
    if missing_reference or missing_candidate:
        raise ValueError(
            f"Missing comparison keys: reference={missing_reference}, candidate={missing_candidate}"
        )
    if values is None:
        values = sorted(set(reference.columns).intersection(candidate.columns).difference(keys))
    if not values:
        raise ValueError("No common value columns were supplied or detected")
    missing_values = {
        "reference": sorted(set(values).difference(reference.columns)),
        "candidate": sorted(set(values).difference(candidate.columns)),
    }
    if missing_values["reference"] or missing_values["candidate"]:
        raise ValueError(f"Missing comparison values: {missing_values}")

    left = reference[keys + values].copy()
    right = candidate[keys + values].copy()
    if left.duplicated(keys).any() or right.duplicated(keys).any():
        raise ValueError("Aggregate comparison keys must be unique in both tables")
    merged = left.merge(
        right, on=keys, how="outer", suffixes=("_reference", "_candidate"), indicator=True
    )

    issues: list[dict[str, object]] = []
    for _, row in merged.iterrows():
        if row["_merge"] != "both":
            issues.append({"issue": f"row_{row['_merge']}", "variable": "__row__"})
            continue
        for value in values:
            reference_value = row[f"{value}_reference"]
            candidate_value = row[f"{value}_candidate"]
            if pd.isna(reference_value) and pd.isna(candidate_value):
                continue
            if pd.isna(reference_value) != pd.isna(candidate_value):
                issues.append({"issue": "missingness_mismatch", "variable": value})
                continue
            try:
                equal = abs(float(reference_value) - float(candidate_value)) <= tolerance
            except (TypeError, ValueError):
                equal = str(reference_value) == str(candidate_value)
            if not equal:
                issues.append({"issue": "value_mismatch", "variable": value})
    return pd.DataFrame(issues, columns=["issue", "variable"])


def report_markdown(
    reference_path: Path,
    candidate_path: Path,
    issues: pd.DataFrame,
    *,
    threshold: int,
) -> str:
    """Render a disclosure-conscious aggregate comparison report."""
    summary = aggregate_issues(issues, threshold=threshold)
    lines = [
        "# Aggregate Results Comparison",
        "",
        f"Reference: `{reference_path.name}`",
        f"Candidate: `{candidate_path.name}`",
        "",
        "The report contains no comparison keys or source values. Cells below the disclosure threshold are suppressed.",
        "",
    ]
    if summary.empty:
        lines.append("- No discrepancies found")
    else:
        lines.extend(
            f"- {row.issue} / {row.variable or '(unspecified)'}: {row.records}"
            for row in summary.itertuples(index=False)
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    """Run an aggregate-only comparison from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--keys", nargs="+", required=True)
    parser.add_argument("--values", nargs="*")
    parser.add_argument("--tolerance", type=float, default=1e-8)
    parser.add_argument("--threshold", type=int, default=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    reference = load_table(args.reference)
    candidate = load_table(args.candidate)
    issues = compare_tables(
        reference,
        candidate,
        keys=args.keys,
        values=args.values or None,
        tolerance=args.tolerance,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        report_markdown(args.reference, args.candidate, issues, threshold=args.threshold),
        encoding="utf-8",
    )
    aggregate_issues(issues, threshold=args.threshold).to_csv(
        args.output.with_suffix(".details.csv"), index=False
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
