"""Check whether exported tables contain the fields required by B model code."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

PERSON_REQUIRED = {
    "cohort",
    "id",
    "group",
    "incident_eligible_common",
    "adl_at_onset",
    "onset_year",
    "death_followup_end_wave",
    "onset_age",
    "sex",
    "education",
    "household_id",
    "first_disease_duration_years",
    "first_report_gap_years",
    "hypertension_pre_onset",
    "bmi_pre_onset",
    "smoking_pre_onset",
    "survey_weight",
    "weight_variable",
    "stratum",
    "psu",
}
INTERVAL_REQUIRED = {
    "cohort",
    "id",
    "group",
    "interval",
    "wave",
    "adl_followup_valid",
    "adl_state",
    "event_adl",
    "event_death",
    "event_adl_or_death",
    "year",
    "interval_years",
    "iwstat",
    "adl_available_wave",
}


def read_table(path: Path) -> pd.DataFrame:
    """Read a CSV or Parquet model-input table."""
    if not path.exists():
        raise FileNotFoundError(f"Model input not found: {path}")
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path, low_memory=False)
    if path.suffix.lower() == ".parquet":
        return pd.read_parquet(path)
    raise ValueError("Model input must be CSV or Parquet")


def check_table(
    frame: pd.DataFrame,
    required: set[str],
    *,
    key: list[str] | None = None,
) -> list[str]:
    """Return metadata-only contract failures for one table."""
    failures = [f"missing_columns:{','.join(sorted(required.difference(frame.columns)))}"]
    if failures == ["missing_columns:"]:
        failures = []
    if key and set(key).issubset(frame.columns) and frame.duplicated(key).any():
        failures.append(f"duplicate_key:{','.join(key)}")
    return failures


def check_b_contract(person: pd.DataFrame, intervals: pd.DataFrame) -> dict[str, list[str]]:
    """Check the column and key contract consumed by B's risk-set code."""
    return {
        "person": check_table(person, PERSON_REQUIRED, key=["cohort", "id"]),
        "person_wave": check_table(intervals, INTERVAL_REQUIRED, key=["cohort", "id", "interval"]),
    }


def render_report(results: dict[str, list[str]]) -> str:
    """Render a metadata-only contract report."""
    lines = ["# B Model Input Contract", ""]
    for table, failures in results.items():
        lines.append(f"## {table}")
        lines.append("- PASS" if not failures else "- FAIL")
        for failure in failures:
            lines.append(f"- {failure}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    """Run the B model-input contract check."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--person", type=Path, required=True)
    parser.add_argument("--person-wave", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    results = check_b_contract(read_table(args.person), read_table(args.person_wave))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_report(results), encoding="utf-8")
    return 0 if all(not failures for failures in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
