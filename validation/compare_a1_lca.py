"""Compare aggregate A1 latent-class outputs without exposing row data."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

try:
    from validation.compare_aggregate_tables import compare_tables, report_markdown
except ModuleNotFoundError as error:
    if error.name != "validation":
        raise
    from compare_aggregate_tables import compare_tables, report_markdown


TABLE_SPECS = {
    "lca_model_selection": {
        "keys": ["classes"],
        "values": ["n", "AIC", "BIC", "entropy", "min_assigned_class_share"],
    },
    "class_profile": {
        "keys": ["class_id"],
        "values": None,
    },
    "lca_feature_probabilities": {
        "keys": ["feature", "category_code", "class_id"],
        "values": ["conditional_probability"],
    },
}


def _read(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"A1 aggregate table not found: {path}")
    if path.suffix.lower() != ".csv":
        raise ValueError("A1 aggregate comparison accepts CSV files only")
    return pd.read_csv(path, low_memory=False)


def _check_directory(path: Path) -> None:
    """Fail with the complete list of missing A1 aggregate files."""
    missing = [
        str(path / f"{table_name}.csv")
        for table_name in TABLE_SPECS
        if not (path / f"{table_name}.csv").exists()
    ]
    if missing:
        raise FileNotFoundError(
            "A1 LCA comparison directory is incomplete. Missing files:\n- " + "\n- ".join(missing)
        )


def compare_a1_tables(reference_dir: Path, candidate_dir: Path) -> pd.DataFrame:
    """Return aggregate issues across the three A1 LCA output tables."""
    _check_directory(reference_dir)
    _check_directory(candidate_dir)
    issues = []
    for table_name, spec in TABLE_SPECS.items():
        reference = _read(reference_dir / f"{table_name}.csv")
        candidate = _read(candidate_dir / f"{table_name}.csv")
        values = spec["values"]
        if values is None:
            values = sorted(
                set(reference.columns).intersection(candidate.columns).difference(spec["keys"])
            )
        table_issues = compare_tables(
            reference,
            candidate,
            keys=spec["keys"],
            values=values,
            tolerance=1e-8,
        )
        if not table_issues.empty:
            table_issues = table_issues.assign(table=table_name)
            issues.append(table_issues)
    if not issues:
        return pd.DataFrame(columns=["table", "issue", "variable"])
    return pd.concat(issues, ignore_index=True)[["table", "issue", "variable"]]


def main() -> int:
    """Write a disclosure-conscious A1 LCA comparison report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-dir", type=Path, required=True)
    parser.add_argument("--candidate-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    issues = compare_a1_tables(args.reference_dir.resolve(), args.candidate_dir.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = report_markdown(args.reference_dir, args.candidate_dir, issues, threshold=5)
    args.output.write_text(report, encoding="utf-8")
    issues.to_csv(args.output.with_suffix(".details.csv"), index=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
