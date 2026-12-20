"""Create a local config copy containing only a selected cohort."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import yaml


def select_cohort(document: dict[str, Any], cohort: str) -> dict[str, Any]:
    """Return a copied local config with exactly one configured cohort."""
    cohorts = document.get("cohorts")
    if not isinstance(cohorts, dict):
        raise TypeError("configuration must contain a cohorts mapping")
    if cohort not in cohorts:
        available = ", ".join(sorted(cohorts))
        raise ValueError(f"cohort {cohort!r} is not configured. Available cohorts: {available}")
    selected = dict(document)
    selected["cohorts"] = {cohort: cohorts[cohort]}
    return selected


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--cohort", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.input.is_file():
        parser.error(f"configuration not found: {args.input}")
    if args.input.resolve() == args.output.resolve():
        parser.error("--output must be different from --input")
    document = yaml.safe_load(args.input.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        parser.error("configuration root must be a YAML mapping")
    try:
        selected = select_cohort(document, args.cohort)
    except (TypeError, ValueError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        yaml.safe_dump(selected, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    print(f"Wrote a local configuration for {args.cohort} only: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
