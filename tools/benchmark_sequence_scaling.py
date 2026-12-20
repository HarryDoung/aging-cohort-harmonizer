"""Benchmark B_v1 sequence construction on fully synthetic person-wave data."""

from __future__ import annotations

import argparse
import time
import tracemalloc
from pathlib import Path

import pandas as pd

from aging_cohort_harmonizer.sequence import build_b_sequence_tables


def synthetic_person_waves(persons: int, waves: int = 8) -> pd.DataFrame:
    """Build hand-authored records for a sequence-transform scaling check."""
    rows = []
    for person in range(persons):
        for wave in range(1, waves + 1):
            rows.append(
                {
                    "cohort": "HRS",
                    "person_id": f"HRS|synthetic-{person:08d}",
                    "wave": wave,
                    "year": 2000 + (wave - 1) * 2,
                    "wave_interview_status": 1,
                    "diabetes_self_report": int(wave >= 3),
                    "heart_disease": int(wave >= 4),
                    "stroke": 0,
                    "age": 50 + wave * 2,
                    "sex": 1,
                    "education": 2,
                    "body_mass_index": 25.0,
                    "smoking": 0,
                    "hypertension": 0,
                    "adl_count": int(wave >= 6),
                    "death_wave": pd.NA,
                    "death_followup_end_wave": waves,
                    "household_id": f"HRS|hh-{person // 2:08d}",
                    "survey_weight": 1.0,
                    "weight_variable": "synthetic_weight",
                    "stratum": "HRS|synthetic-stratum",
                    "psu": f"HRS|synthetic-psu-{person // 10:08d}",
                }
            )
    return pd.DataFrame.from_records(rows)


def benchmark_size(persons: int) -> tuple[float, float, int, int]:
    """Return elapsed seconds, traced peak MiB, person rows, and interval rows."""
    tracemalloc.start()
    frame = synthetic_person_waves(persons)
    started = time.perf_counter()
    person_table, interval_table = build_b_sequence_tables(frame)
    elapsed = time.perf_counter() - started
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return elapsed, peak_bytes / (1024 * 1024), len(person_table), len(interval_table)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="+", default=[100, 1000, 5000])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if any(size < 1 for size in args.sizes):
        parser.error("all synthetic sizes must be positive integers")

    rows = [(size, *benchmark_size(size)) for size in sorted(set(args.sizes))]
    lines = [
        "# Synthetic B_v1 sequence scaling",
        "",
        "All rows are hand-authored synthetic data. Timings cover sequence-table construction only, not input reading, harmonization, or model fitting. Memory is Python-traced peak allocation, not total process working set.",
        "",
        "| Synthetic persons | Input person-wave rows | Output person rows | Output interval rows | Seconds | Traced peak MiB |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    lines.extend(
        f"| {size} | {size * 8} | {people} | {intervals} | {seconds:.3f} | {memory:.2f} |"
        for size, seconds, memory, people, intervals in rows
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Synthetic scaling report written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
