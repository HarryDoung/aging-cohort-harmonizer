"""Data-quality checks and structured quality reports."""

from __future__ import annotations

from typing import Any

import pandas as pd

from aging_cohort_harmonizer.errors import InputError

_COLUMNS = ["severity", "rule_id", "cohort", "wave", "variable", "message", "action"]
_COVERAGE_FINDINGS = {
    "pending_review": ("warning", "Review the codebook and mapping before deriving this outcome."),
    "structural_unavailable": ("info", "Keep the structural gap in the coverage record."),
    "not_in_source": ("info", "Use a reviewed source if this outcome is needed."),
    "error": ("error", "Correct the source or mapping before using this outcome."),
}
_STRUCTURAL_REASONS = {"structural_unavailable", "not_in_source"}


def check(
    frame: pd.DataFrame, cfg: dict[str, Any], coverage: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Summarize outcome and coverage findings for local review.

    Parameters
    ----------
    frame
        Harmonized data with cohort, wave, and the available outcome flags.
    cfg
        Local configuration with the merged mapping. Legacy-rule findings
        use the effective cohort mapping.
    coverage
        Optional coverage by cohort, wave and variable from the same run.

    Returns
    -------
    pandas.DataFrame
        Findings with severity, rule_id, cohort, wave, variable, message and
        action. Date conflicts are person-level and have no wave. Reports
        contain rule presence and configuration metadata.

    Raises
    ------
    InputError
        If the frame or coverage lacks required grouping columns.
    """
    if not {"cohort", "wave"}.issubset(frame):
        raise InputError("Quality checks require cohort and wave columns")
    findings: list[tuple[str, str, str, Any, str, str, str]] = []
    mapped: dict[tuple[str, int], set[str]] = {}
    if coverage is not None:
        required = ["cohort", "wave", "variable", "status"]
        if not set(required).issubset(coverage):
            raise InputError("Quality coverage requires cohort, wave, variable and status columns")
        for cohort, wave, variable, status in coverage[required].itertuples(index=False, name=None):
            if status == "mapped":
                mapped.setdefault((cohort, wave), set()).add(variable)
            elif status in _COVERAGE_FINDINGS:
                severity, action = _COVERAGE_FINDINGS[status]
                findings.append(
                    (
                        severity,
                        status,
                        cohort,
                        wave,
                        variable,
                        f"Outcome coverage is {status}.",
                        action,
                    )
                )

    variables = cfg.get("mapping", {}).get("variables", {})
    warning_variables = {
        column.removesuffix("__warning"): column for column in frame if column.endswith("__warning")
    }
    # Date conflicts repeat across waves in the long table.
    if "death_date_conflict" in frame:
        for cohort, group in frame.groupby("cohort", sort=False):
            if group["death_date_conflict"].eq(True).any():
                findings.append(
                    (
                        "warning",
                        "death_date_conflict",
                        cohort,
                        None,
                        "death",
                        "Valid core and exit interview dates disagree.",
                        "Review the source dates and the configured precedence.",
                    )
                )

    for (cohort, wave), group in frame.groupby(["cohort", "wave"], sort=False):
        if "post_death_response" in group and group["post_death_response"].eq(True).any():
            findings.append(
                (
                    "error",
                    "post_death_response",
                    cohort,
                    wave,
                    "death",
                    "A response follows a recorded death wave.",
                    "Reconcile interview status and death coding before analysis.",
                )
            )
        for variable, column in warning_variables.items():
            spec = variables.get(variable, {}).get("cohorts", {}).get(cohort, {})
            flagged = group[column].eq(True).any()
            if spec.get("legacy_missing"):
                if coverage is not None:
                    applied = variable in mapped.get((cohort, wave), ())
                else:
                    applied = flagged
                    if not spec.get("legacy_binary_rule"):
                        reason = group.get(f"{variable}__missing_reason")
                        if reason is not None:
                            applied |= (~reason.dropna().isin(_STRUCTURAL_REASONS)).any()
                        if variable in group:
                            applied |= group[variable].notna().any()
                if applied:
                    findings.append(
                        (
                            "warning",
                            "legacy_missing",
                            cohort,
                            wave,
                            variable,
                            "The active profile used its legacy missing-value rule.",
                            "Review missing-value handling when interpreting this outcome.",
                        )
                    )
                if spec.get("legacy_binary_rule"):
                    continue
            if flagged:
                findings.append(
                    (
                        "warning",
                        "flagged_outcome_value",
                        cohort,
                        wave,
                        variable,
                        "An outcome value was retained with a warning.",
                        "Review the configured warning values before analysis.",
                    )
                )

    report = pd.DataFrame.from_records(findings, columns=_COLUMNS).drop_duplicates(
        ignore_index=True
    )
    return report.astype({"wave": "Int64"})
