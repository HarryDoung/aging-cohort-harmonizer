"""Fit B_v1 models from local candidate tables and optionally compare aggregates.

Run this script only in the account holder's isolated environment. Candidate
person and interval files, model output tables, and comparison inputs remain
under the supplied private directories.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

try:
    from validation.check_model_input_contract import check_b_contract, read_table, render_report
    from validation.compare_aggregate_tables import compare_tables, report_markdown
except ModuleNotFoundError as error:
    if error.name != "validation":
        raise
    from check_model_input_contract import check_b_contract, read_table, render_report
    from compare_aggregate_tables import compare_tables, report_markdown

MODEL_SCRIPT = Path(__file__).parent / "frozen_b_model" / "fit_models_meta.py"
MODEL_KEYS = ["specification", "outcome", "cohort", "baseline_setting"]
MODEL_VALUES = ["status", "beta", "se", "hr", "ci_low", "ci_high", "p_value"]
META_KEYS = ["specification", "outcome"]
META_VALUES = ["status", "hr", "ci_low", "ci_high", "tau2", "I2_percent", "included_cohorts"]
META_COHORTS = {"HRS", "ELSA", "SHARE", "CHARLS", "MHAS", "KLoSA"}


def prepare_model_inputs(person_path: Path, intervals_path: Path, work_dir: Path) -> None:
    """Validate candidate tables and stage them in the legacy model layout."""
    person = read_table(person_path)
    intervals = read_table(intervals_path)
    failures = check_b_contract(person, intervals)
    if any(failures.values()):
        raise ValueError(render_report(failures))

    person_target = work_dir / "derived" / "person" / "cmm_person_level.csv"
    interval_target = work_dir / "derived" / "person_wave" / "cmm_person_wave.csv"
    person_target.parent.mkdir(parents=True, exist_ok=True)
    interval_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(person_path, person_target)
    shutil.copy2(intervals_path, interval_target)


def compare_model_estimates(
    reference_path: Path,
    candidate_path: Path,
    output_path: Path,
    *,
    cohorts: set[str],
    threshold: int = 5,
) -> None:
    """Compare cohort model estimates without publishing keys or raw values."""
    reference = pd.read_csv(reference_path, low_memory=False)
    candidate = pd.read_csv(candidate_path, low_memory=False)
    missing = sorted(set(MODEL_KEYS + MODEL_VALUES).difference(reference.columns))
    candidate_missing = sorted(set(MODEL_KEYS + MODEL_VALUES).difference(candidate.columns))
    if missing or candidate_missing:
        raise ValueError(
            f"Model estimate columns missing: reference={missing}, candidate={candidate_missing}"
        )
    reference = reference.loc[reference["cohort"].isin(cohorts)]
    candidate = candidate.loc[candidate["cohort"].isin(cohorts)]
    issues = compare_tables(
        reference,
        candidate,
        keys=MODEL_KEYS,
        values=MODEL_VALUES,
        tolerance=1e-8,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        report_markdown(reference_path, candidate_path, issues, threshold=threshold),
        encoding="utf-8",
    )


def compare_meta_estimates(
    reference_path: Path,
    candidate_path: Path,
    output_path: Path,
    *,
    threshold: int = 5,
) -> None:
    """Compare pooled meta-estimates without publishing rows or values."""
    reference = pd.read_csv(reference_path, low_memory=False)
    candidate = pd.read_csv(candidate_path, low_memory=False)
    missing = sorted(set(META_KEYS + META_VALUES).difference(reference.columns))
    candidate_missing = sorted(set(META_KEYS + META_VALUES).difference(candidate.columns))
    if missing or candidate_missing:
        raise ValueError(
            f"Meta-estimate columns missing: reference={missing}, candidate={candidate_missing}"
        )
    issues = compare_tables(
        reference,
        candidate,
        keys=META_KEYS,
        values=META_VALUES,
        tolerance=1e-8,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        report_markdown(reference_path, candidate_path, issues, threshold=threshold),
        encoding="utf-8",
    )


def main() -> int:
    """Run the frozen B model fit against the candidate sequence tables."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--person", type=Path, required=True)
    parser.add_argument("--intervals", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--reference-estimates", type=Path)
    parser.add_argument("--comparison-report", type=Path)
    parser.add_argument("--reference-meta", type=Path)
    parser.add_argument("--meta-comparison-report", type=Path)
    args = parser.parse_args()

    person_path = args.person.resolve()
    intervals_path = args.intervals.resolve()
    work_dir = args.work_dir.resolve()
    output_dir = args.output_dir.resolve()
    person = read_table(person_path)
    if args.reference_meta and not META_COHORTS.issubset(
        set(person["cohort"].dropna().astype(str))
    ):
        parser.error("Pooled meta-estimate comparison requires model inputs for all six cohorts")
    prepare_model_inputs(person_path, intervals_path, work_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    environment = os.environ.copy()
    environment["CMM_DERIVED_DIR"] = str(work_dir / "derived")
    environment["CMM_MODEL_OUT_DIR"] = str(output_dir)
    environment.setdefault("OPENBLAS_NUM_THREADS", "1")
    environment.setdefault("OMP_NUM_THREADS", "1")
    subprocess.run(
        [sys.executable, str(MODEL_SCRIPT)],
        check=True,
        cwd=MODEL_SCRIPT.parent,
        env=environment,
    )

    if args.reference_estimates:
        if not args.comparison_report:
            parser.error("--comparison-report is required with --reference-estimates")
        cohorts = set(person["cohort"].dropna().astype(str))
        compare_model_estimates(
            args.reference_estimates.resolve(),
            output_dir / "cohort_cloglog_estimates.csv",
            args.comparison_report.resolve(),
            cohorts=cohorts,
        )
    elif args.comparison_report:
        parser.error("--reference-estimates is required with --comparison-report")
    if args.reference_meta:
        if not args.meta_comparison_report:
            parser.error("--meta-comparison-report is required with --reference-meta")
        compare_meta_estimates(
            args.reference_meta.resolve(),
            output_dir / "random_effects_meta.csv",
            args.meta_comparison_report.resolve(),
        )
    elif args.meta_comparison_report:
        parser.error("--reference-meta is required with --meta-comparison-report")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
