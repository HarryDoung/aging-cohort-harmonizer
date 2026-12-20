"""Create a five-cohort B_v1 config without reading cohort data.

The utility is intended for the account holder's isolated environment.  It
reads only the YAML configuration structure, removes the MHAS cohort, and
forces the B_v1 profile.  Source paths and versions are preserved verbatim.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

REQUIRED_COHORTS = ("HRS", "ELSA", "SHARE", "CHARLS", "KLoSA")


def make_non_mhas_config(document: dict[str, Any]) -> dict[str, Any]:
    """Return a B_v1 configuration containing the five non-MHAS cohorts.

    Parameters
    ----------
    document:
        Parsed local configuration.  The function does not resolve paths or
        open any cohort files.

    Returns
    -------
    dict[str, Any]
        A deep-copied configuration with MHAS removed and ``profiles`` set to
        ``["B_v1"]``.

    Raises
    ------
    TypeError
        If the document has no mapping of cohorts.
    ValueError
        If the document misses one of the five required non-MHAS cohorts.
    """

    cohorts = document.get("cohorts")
    if not isinstance(cohorts, dict):
        raise TypeError("configuration must contain a cohorts mapping")

    missing = [name for name in REQUIRED_COHORTS if name not in cohorts]
    if missing:
        present = ", ".join(str(name) for name in cohorts) or "(none)"
        raise ValueError(
            "configuration is missing required non-MHAS cohorts: "
            + ", ".join(missing)
            + f"; current cohorts: {present}. Use a config containing the five non-MHAS input files."
        )

    result = deepcopy(document)
    result["cohorts"] = {name: deepcopy(cohorts[name]) for name in REQUIRED_COHORTS}
    result["profiles"] = ["B_v1"]
    return result


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""

    parser = argparse.ArgumentParser(
        description="Remove MHAS from a local config for non-MHAS B_v1 validation."
    )
    parser.add_argument("--input", required=True, type=Path, help="source local YAML")
    parser.add_argument("--output", required=True, type=Path, help="destination YAML")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Read, transform, and write a local configuration."""

    args = build_parser().parse_args(argv)
    source = args.input.resolve()
    destination = args.output.resolve()
    if not source.is_file():
        raise FileNotFoundError(f"configuration not found: {source}")

    document = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise TypeError("configuration root must be a mapping")

    transformed = make_non_mhas_config(document)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        yaml.safe_dump(transformed, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    print("Wrote five-cohort B_v1 configuration without MHAS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
