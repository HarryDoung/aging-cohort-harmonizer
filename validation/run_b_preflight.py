"""Run the B model-input and risk-set checks as one metadata-only preflight."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from validation.check_b_risk_set_invariants import (
        check_b_risk_set_invariants,
        read_table,
        render_report,
    )
except ModuleNotFoundError as error:
    if error.name != "validation":
        raise
    from check_b_risk_set_invariants import check_b_risk_set_invariants, read_table, render_report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--person", type=Path, required=True)
    parser.add_argument("--person-wave", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    results = check_b_risk_set_invariants(read_table(args.person), read_table(args.person_wave))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = render_report(results)
    metadata = {
        "status": "pass" if all(not failures for failures in results.values()) else "fail",
        "checks": {
            section: "pass" if not failures else "fail" for section, failures in results.items()
        },
        "failure_categories": sorted(
            {failure for failures in results.values() for failure in failures}
        ),
    }
    args.output.write_text(
        report + "\n" + json.dumps(metadata, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )
    return 0 if metadata["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
