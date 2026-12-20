"""Run the prepared, metadata-only and comparison portions of Stage 4 locally.

This script is intended for the registered account holder to run in an
environment that AI tools cannot access. It never prints rows, identifiers or
source values. Person-level outputs remain in the private output directory.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path


def run(command: list[str], *, cwd: Path) -> None:
    """Run a local command and stop on a non-zero exit code."""
    print(f"Running: {Path(command[0]).name} {' '.join(command[1:])}")
    completed = subprocess.run(command, cwd=cwd, check=False)
    if completed.returncode:
        raise SystemExit(completed.returncode)


def find_harmonized(output_dir: Path) -> Path:
    """Return the generated person-wave file."""
    for name in ("harmonized_person_wave.csv", "harmonized_person_wave.parquet"):
        candidate = output_dir / name
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"No harmonized person-wave output in {output_dir}")


def write_pending(report_dir: Path, message: str) -> None:
    """Write a metadata-only pending report."""
    (report_dir / "stage4_pending.md").write_text(
        f"# Stage 4 pending item\n\n- {message}\n", encoding="utf-8"
    )


def main() -> int:
    """Run the prepared local Stage 4 sequence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--code-root", type=Path, default=Path.cwd())
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--mapping", type=Path, required=True)
    parser.add_argument("--frozen-b-dir", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--report-dir", type=Path, required=True)
    parser.add_argument("--reference-model-estimates", type=Path)
    parser.add_argument("--reference-meta-estimates", type=Path)
    parser.add_argument("--run-taylor", action="store_true")
    parser.add_argument("--reference-taylor-estimates", type=Path)
    parser.add_argument("--reference-taylor-meta", type=Path)
    parser.add_argument("--skip-run", action="store_true")
    args = parser.parse_args()
    if (args.reference_taylor_estimates or args.reference_taylor_meta) and not args.run_taylor:
        parser.error("--reference-taylor-* requires --run-taylor")

    code_root = args.code_root.resolve()
    output_dir = args.output_dir.resolve()
    report_dir = args.report_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    if not args.skip_run:
        run(
            [
                sys.executable,
                "-m",
                "aging_cohort_harmonizer.cli",
                "run",
                str(args.config.resolve()),
                "--profile",
                "B_v1",
                "--mapping",
                str(args.mapping.resolve()),
                "--output-dir",
                str(output_dir),
            ],
            cwd=code_root,
        )

    harmonized = find_harmonized(output_dir)
    if args.frozen_b_dir:
        run(
            [
                sys.executable,
                "validation/compare_b_v1.py",
                "--frozen-dir",
                str(args.frozen_b_dir.resolve()),
                "--harmonized",
                str(harmonized),
                "--output",
                str(report_dir / "b_v1_comparison_report.md"),
            ],
            cwd=code_root,
        )

    person_level = output_dir / "harmonized_person_level.csv"
    model_intervals = output_dir / "harmonized_model_intervals.csv"
    if person_level.exists() and model_intervals.exists():
        run(
            [
                sys.executable,
                "validation/check_model_input_contract.py",
                "--person",
                str(person_level),
                "--person-wave",
                str(model_intervals),
                "--output",
                str(report_dir / "b_model_input_contract.md"),
            ],
            cwd=code_root,
        )
        if importlib.util.find_spec("statsmodels") and importlib.util.find_spec("scipy"):
            model_command = [
                sys.executable,
                "validation/run_b_models.py",
                "--person",
                str(person_level),
                "--intervals",
                str(model_intervals),
                "--work-dir",
                str(output_dir / "model_fit_work"),
                "--output-dir",
                str(report_dir / "b_candidate_models"),
            ]
            if args.reference_model_estimates:
                model_command.extend(
                    [
                        "--reference-estimates",
                        str(args.reference_model_estimates.resolve()),
                        "--comparison-report",
                        str(report_dir / "b_model_estimates_comparison.md"),
                    ]
                )
            if args.reference_meta_estimates:
                model_command.extend(
                    [
                        "--reference-meta",
                        str(args.reference_meta_estimates.resolve()),
                        "--meta-comparison-report",
                        str(report_dir / "b_meta_estimates_comparison.md"),
                    ]
                )
            run(model_command, cwd=code_root)
            if args.run_taylor:
                taylor_command = [
                    sys.executable,
                    "validation/run_b_taylor.py",
                    "--person",
                    str(person_level),
                    "--intervals",
                    str(model_intervals),
                    "--work-dir",
                    str(output_dir / "taylor_fit_work"),
                    "--output-dir",
                    str(report_dir / "b_candidate_taylor"),
                ]
                if args.reference_taylor_estimates:
                    taylor_command.extend(
                        [
                            "--reference-estimates",
                            str(args.reference_taylor_estimates.resolve()),
                            "--comparison-report",
                            str(report_dir / "b_taylor_estimates_comparison.md"),
                        ]
                    )
                if args.reference_taylor_meta:
                    taylor_command.extend(
                        [
                            "--reference-meta",
                            str(args.reference_taylor_meta.resolve()),
                            "--meta-comparison-report",
                            str(report_dir / "b_taylor_meta_comparison.md"),
                        ]
                    )
                run(taylor_command, cwd=code_root)
            has_reference = args.reference_model_estimates or args.reference_meta_estimates
            model_fit_status = "compared" if has_reference else "fitted_without_reference"
            if args.run_taylor:
                model_fit_status += "; taylor_run"
        else:
            write_pending(
                report_dir,
                "Candidate model inputs passed the field/key contract, but B model fitting is pending because scipy/statsmodels are unavailable in this environment.",
            )
            model_fit_status = "pending_missing_model_dependencies"
    else:
        write_pending(
            report_dir,
            "B_v1 person-level sequence or model-interval export is missing. Check the run output and active code snapshot.",
        )
        model_fit_status = "pending_model_input_export"

    metadata = {
        "profile": "B_v1",
        "harmonized_file": harmonized.name,
        "model_input_contract": "checked"
        if person_level.exists() and model_intervals.exists()
        else "pending_model_input_export",
        "model_fit": model_fit_status,
        "cohort_model_comparison": "requested"
        if args.reference_model_estimates
        else "not_requested",
        "meta_model_comparison": "requested" if args.reference_meta_estimates else "not_requested",
        "taylor_sensitivity": "requested" if args.run_taylor else "not_requested",
        "source_rows_and_identifiers_shared": False,
    }
    (report_dir / "stage4_run_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    print(f"Stage 4 prepared run completed. Reports remain in {report_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
