"""Disclosure-conscious summaries for local validation comparisons."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pandas as pd


def aggregate_issues(results: pd.DataFrame, *, threshold: int = 5) -> pd.DataFrame:
    """Aggregate mismatches by issue and variable, suppressing small cells.

    Row-level identifiers and compared values are deliberately excluded from
    the returned table.
    """
    columns = ["issue", "variable", "records"]
    if results.empty:
        return pd.DataFrame(columns=columns)

    grouped = (
        results.groupby(["issue", "variable"], dropna=False, sort=True)
        .size()
        .rename("count")
        .reset_index()
    )
    grouped["records"] = grouped["count"].map(
        lambda count: str(count) if count == 0 or count >= threshold else f"<{threshold}"
    )
    grouped["variable"] = grouped["variable"].fillna("")
    return grouped[columns]


def write_issue_summary(results: pd.DataFrame, path: Path, *, threshold: int = 5) -> None:
    """Write an aggregate-only CSV with small mismatch cells suppressed."""
    aggregate_issues(results, threshold=threshold).to_csv(path, index=False)


def issue_summary_lines(results: pd.DataFrame, *, threshold: int = 5) -> list[str]:
    """Format aggregate issue rows without exposing individual records."""
    summary = aggregate_issues(results, threshold=threshold)
    if summary.empty:
        return ["- No discrepancies found"]
    return [
        f"- {row.issue} / {row.variable or '(unspecified)'}: {row.records}"
        for row in summary.itertuples(index=False)
    ]


def agreement_summary_lines(
    metrics: Mapping[str, Mapping[str, int]],
    *,
    threshold: int = 5,
    include_denominator: bool = False,
) -> list[str]:
    """Format rates among records with at least one observed value."""
    lines = []
    for variable, values in sorted(metrics.items()):
        compared = values["compared"]
        matched = values["matched"]
        mismatched = compared - matched
        unsafe = compared < threshold or (0 < matched < threshold) or (0 < mismatched < threshold)
        if unsafe:
            detail = f"rate and denominator suppressed (cell threshold {threshold})"
        else:
            rate = matched / compared * 100
            detail = f"{rate:.1f}% agreement"
            if include_denominator:
                detail += f" (n={compared})"
        lines.append(f"- {variable}: {detail}")
    return lines or ["- No assessable variables"]


def cohort_agreement_lines(
    metrics: Mapping[str, Mapping[str, Mapping[str, int]]], *, threshold: int = 5
) -> list[str]:
    """Format cohort-by-variable agreement with disclosure-safe denominators."""
    lines = []
    for cohort in sorted(metrics):
        details = agreement_summary_lines(
            metrics[cohort], threshold=threshold, include_denominator=True
        )
        lines.extend(f"- {cohort} | {line.removeprefix('- ')}" for line in details)
    return lines or ["- No assessable cohort-variable comparisons"]
