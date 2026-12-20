"""Run disclosure-safe B_v1 household, stratum and PSU partition checks."""

from __future__ import annotations

import argparse
from pathlib import Path

try:
    from validation.validate_design_partitions import validate_b_design
except ModuleNotFoundError as error:
    if error.name != "validation":
        raise
    from validate_design_partitions import validate_b_design


def main(argv: list[str] | None = None) -> int:
    """Run B_v1 design checks and write only pass/fail results."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--mapping", type=Path, required=True)
    parser.add_argument("--frozen-b-dir", type=Path, required=True)
    parser.add_argument("--candidate-person", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    results = [
        "# B_v1 design partition checks",
        "",
        *validate_b_design(
            args.config.resolve(),
            args.mapping.resolve(),
            args.frozen_b_dir.resolve(),
            args.candidate_person.resolve(),
        ),
        "",
        "The report contains no identifiers, source values, counts or row-level records.",
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(results) + "\n", encoding="utf-8")
    print(f"B_v1 design partition report written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
