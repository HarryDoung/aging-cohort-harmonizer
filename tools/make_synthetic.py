"""Generate deterministic, hand-constructed cohort fixtures for tests.

All values in these fixtures are fictional constants authored in this script.
No source datasets, codebook distributions, or observed counts are read.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyreadstat
import yaml

COHORT_WAVES = {
    "HRS": list(range(1, 17)),
    "ELSA": list(range(1, 11)),
    "SHARE": [1, 2, 4, 5, 6, 7, 8, 9],
    "CHARLS": [1, 2, 3, 4],
    "MHAS": [1, 2, 3, 4, 5, 6],
    "KLoSA": list(range(1, 9)),
}
ROW_COUNT = 5
PERSON_IDS = ["000001", "000002", "000003", "000004", "000005"]
HOUSEHOLD_IDS = ["000101", "000101", "000203", "000304", "000405"]
COUNTRIES = ["DE", "FR", "DE", "ES", "FR"]
FIXED_STATA_TIMESTAMP = b"\x1101 Jan 2000 00:00"

TRAPS = {
    "T01": "Fictional person IDs overlap across cohorts. SHARE household 000101 occurs in two countries.",
    "T02": "At least one synthetic stratum contains only one PSU.",
    "T03": "Mapped diabetes includes system missing, user-missing d, and an undeclared positive sentinel.",
    "T04": "KLoSA master and raw W1 files both contain country, requiring explicit prefixes.",
    "T05": "KLoSA pid values are strings with leading zeros in harmonized and raw W1 files.",
    "T06": "KLoSA raestrat has a missing value in one record.",
    "T07": "KLoSA enumeration district 11 appears under two strata across different pid values.",
    "T08": "SHARE has a W7 file with r7wtrespc and a paired version without that column.",
    "T09": "ELSA mapping uses hh{wave}hhidc only; the fixture omits the unused hh{wave}hhid family.",
    "T10": "A survey weight contains missing, zero, and negative values, and a PSU candidate is missing.",
    "T11": "The manifest records an undeclared absent wave and a separately declared structural absence.",
    "T12": "KLoSA r1wtresp differs from raw_w1.w01wgt_c for one pid.",
    "T13": (
        "Codebook-dependent missing rules in the scan-target mapping remain pending; "
        "reviewed rules use explicit codes with a recorded review basis."
    ),
}


def _source_fields(variable: dict[str, Any], cohort: str) -> list[tuple[str, str]]:
    """Expand mapping source declarations for one cohort into file columns."""
    cohort_spec = variable.get("cohorts", {}).get(cohort, {})
    source = cohort_spec.get("source")
    if source is None:
        return []
    sources = source if isinstance(source, list) else [source]
    waves = cohort_spec.get("waves", COHORT_WAVES[cohort]) or COHORT_WAVES[cohort]
    fields: list[tuple[str, str]] = []
    for item in sources:
        if not isinstance(item, str):
            continue
        file_name, separator, column_template = item.partition(".")
        if not separator:
            file_name, column_template = "core", item
        columns = [column_template.format(wave=wave) for wave in waves]
        if "{wave}" not in column_template:
            columns = [column_template]
        fields.extend((file_name, column) for column in columns)
    return list(dict.fromkeys(fields))


def _synthetic_values(column: str, cohort: str) -> list[Any]:
    """Return small deterministic values for a source variable by its name."""
    lower = column.lower()
    if lower in {"pid", "hhidpn", "idauniq", "mergeid", "unhhidnp"}:
        return PERSON_IDS.copy()
    if lower in {"hhid", "hhidc", "hhid1", "hh1hhidc", "hh1hhid"} or "hhid" in lower:
        return HOUSEHOLD_IDS.copy()
    if lower == "country":
        return COUNTRIES.copy()
    if lower == "raestrat":
        return [1.0, 1.0, 2.0, 2.0, np.nan if cohort == "KLoSA" else 2.0]
    if lower in {"ed", "communityid", "raehsamp", "raeclust"}:
        return [11.0, 12.0, 11.0, 13.0, 14.0]
    if lower.endswith("iwstat"):
        return [1.0, 1.0, 5.0, 6.0, 2.0]
    if lower.endswith("diabe"):
        return [1.0, "d", 0.0, np.nan, 97.0]
    if lower.endswith(("wtresp", "wtcrnh", "wtrespb", "wtrespc", "w01wgt_c")):
        values: list[Any] = [1.0, 2.0, 3.0, 4.0, 5.0]
        if cohort != "KLoSA" and lower != "w01wgt_c":
            values[2] = 0.0
            values[3] = -0.5
            values[4] = np.nan
        return values
    if "age" in lower:
        return [58.0, 64.0, 71.0, 77.0, 83.0]
    if "bmi" in lower:
        return [18.5, 23.0, 26.0, 30.0, 34.0]
    if "adl" in lower or "iadl" in lower:
        return [0.0, 1.0, 2.0, 3.0, 4.0]
    if lower in {"ragender", "gender"}:
        return [1.0, 2.0, 1.0, 2.0, 1.0]
    return [0.0, 1.0, 2.0, 1.0, 0.0]


def _frame_for_file(
    cohort: str,
    file_name: str,
    columns: set[str],
) -> pd.DataFrame:
    """Build a fictional five-row table with cohort-specific trap values."""
    ordered = sorted(columns)
    frame = pd.DataFrame({column: _synthetic_values(column, cohort) for column in ordered})

    if file_name in {"core", "harmonized"}:
        person_column = next(
            (
                column
                for column in frame.columns
                if column.lower() in {"pid", "hhidpn", "idauniq", "mergeid", "unhhidnp"}
            ),
            None,
        )
        if person_column is None:
            person_column = "synthetic_person_id"
            frame[person_column] = PERSON_IDS
        if cohort == "KLoSA":
            frame[person_column] = PERSON_IDS
            frame["country"] = COUNTRIES
            if "r1wtresp" in frame.columns:
                frame["r1wtresp"] = [1.0, 2.0, 3.0, 4.0, 5.0]
        if cohort == "SHARE":
            frame["country"] = COUNTRIES
        if cohort == "ELSA":
            frame["hh1hhidc"] = HOUSEHOLD_IDS
            frame = frame.drop(
                columns=[f"hh{wave}hhid" for wave in COHORT_WAVES["ELSA"]],
                errors="ignore",
            )
            frame.loc[4, "hh1hhidc"] = pd.NA
        if cohort == "HRS" and "raehsamp" in frame.columns:
            frame["raehsamp"] = [1.0, 1.0, 2.0, 3.0, 4.0]
        if cohort in {"HRS", "ELSA", "SHARE", "CHARLS", "MHAS", "KLoSA"}:
            frame[person_column] = PERSON_IDS

    if cohort == "SHARE" and file_name == "core":
        frame["hhid7"] = ["000101", "000101", "000203", "000304", "000405"]
        frame["r7wtrespc"] = [1.0, 1.2, 1.4, 1.6, 1.8]
    if cohort == "KLoSA" and file_name == "raw_w1":
        frame["pid"] = PERSON_IDS
        frame["ed"] = [11.0, 12.0, 11.0, 13.0, 14.0]
        frame["w01wgt_c"] = [1.0, 2.1, 3.0, 4.0, 5.0]
        frame["country"] = COUNTRIES
    if cohort == "KLoSA" and file_name == "eol":
        frame = frame.iloc[[2, 3]].copy()
        frame["pid"] = [PERSON_IDS[2], PERSON_IDS[3]]
        frame["raxyear"] = [2018.0, 2020.0]
        frame["raxmonth"] = [4.0, 8.0]

    return frame


def _fix_stata_timestamp(path: Path) -> None:
    """Replace pyreadstat's wall-clock timestamp with a byte-stable fixture value."""
    content = path.read_bytes()
    start_tag = b"<timestamp>"
    end_tag = b"</timestamp>"
    start = content.find(start_tag)
    if start < 0:
        raise ValueError(f"Stata fixture has no timestamp tag: {path}")
    value_start = start + len(start_tag)
    value_end = content.find(end_tag, value_start)
    if value_end < 0:
        raise ValueError(f"Stata fixture has an incomplete timestamp tag: {path}")
    current_value = content[value_start:value_end]
    if len(current_value) != len(FIXED_STATA_TIMESTAMP):
        raise ValueError(
            f"Unexpected Stata timestamp width in {path.name}: "
            f"{len(current_value)} != {len(FIXED_STATA_TIMESTAMP)}"
        )
    path.write_bytes(content[:value_start] + FIXED_STATA_TIMESTAMP + content[value_end:])


def generate(output_dir: Path, mapping_path: Path) -> None:
    """Generate synthetic Stata and CSV files plus a trap manifest."""
    mapping = yaml.safe_load(mapping_path.read_text(encoding="utf-8"))
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "synthetic_only": True,
        "generation_method": "hand-authored deterministic values; no source data read",
        "traps": {},
        "cohorts": {},
    }

    for trap_id, description in TRAPS.items():
        manifest["traps"][trap_id] = {"description": description, "fixture_files": []}

    for cohort, cohort_waves in COHORT_WAVES.items():
        cohort_fields: dict[str, set[str]] = {}
        for variable in mapping.get("variables", {}).values():
            for file_name, column in _source_fields(variable, cohort):
                cohort_fields.setdefault(file_name, set()).add(column)

        if cohort == "ELSA":
            cohort_fields.setdefault("core", set()).update({"hh1hhidc"})
        if cohort == "SHARE":
            cohort_fields.setdefault("core", set()).update({"hhid7", "r7wtrespc"})
        if cohort == "KLoSA":
            cohort_fields.setdefault("harmonized", set()).update({"country"})
            cohort_fields.setdefault("raw_w1", set()).update({"pid", "ed", "w01wgt_c", "country"})
            cohort_fields.setdefault("eol", set()).update({"pid", "raxyear", "raxmonth"})

        cohort_report: dict[str, Any] = {"waves": cohort_waves, "files": {}}
        for file_name, columns in cohort_fields.items():
            frame = _frame_for_file(cohort, file_name, columns)
            stem = f"{cohort.lower()}_{file_name}"
            csv_path = output_dir / f"{stem}.csv"
            dta_path = output_dir / f"{stem}.dta"
            frame.to_csv(csv_path, index=False, na_rep="")
            # Every wave's diabetes column carries an undotted user-missing "d" (T03).
            # Declaring it keeps the columns numeric instead of writing them as text.
            missing_user_values = {
                column: ["d"] for column in frame.columns if column.lower().endswith("diabe")
            }
            pyreadstat.write_dta(
                frame,
                dta_path,
                missing_user_values=missing_user_values or None,
                column_labels=[f"Synthetic {column}" for column in frame.columns],
            )
            _fix_stata_timestamp(dta_path)
            cohort_report["files"][file_name] = {
                "csv": csv_path.name,
                "stata": dta_path.name,
                "column_count": len(frame.columns),
                "synthetic_rows": len(frame),
            }

        manifest["cohorts"][cohort] = cohort_report

    share_path = output_dir / "share_core.dta"
    share_frame, share_meta = pyreadstat.read_dta(str(share_path), user_missing=True)
    without_w7c = share_frame.drop(columns=["r7wtrespc"], errors="ignore")
    share_no_w7c = output_dir / "share_core_no_r7wtrespc.dta"
    # Reading with user_missing=True returns "d" as text, so declare it again on write (T03);
    # otherwise the diabetes columns are written as strings.
    no_w7c_missing_user_values = {
        column: ["d"] for column in without_w7c.columns if column.lower().endswith("diabe")
    }
    pyreadstat.write_dta(
        without_w7c,
        share_no_w7c,
        missing_user_values=no_w7c_missing_user_values or None,
        column_labels=[
            share_meta.column_names_to_labels.get(column) or f"Synthetic {column}"
            for column in without_w7c.columns
        ],
    )
    _fix_stata_timestamp(share_no_w7c)
    share_csv = output_dir / "share_core_no_r7wtrespc.csv"
    without_w7c.to_csv(share_csv, index=False, na_rep="")
    manifest["cohorts"]["SHARE"]["files"]["core_without_w7wtrespc"] = {
        "csv": share_csv.name,
        "stata": share_no_w7c.name,
        "column_count": len(without_w7c.columns),
        "synthetic_rows": len(without_w7c),
    }

    for trap_id, cohort, file_names in [
        (
            "T01",
            "HRS",
            [
                "hrs_core.dta",
                "elsa_core.dta",
                "share_core.dta",
                "charls_core.dta",
                "mhas_core.dta",
                "klosa_harmonized.dta",
            ],
        ),
        ("T02", "HRS", ["hrs_core.dta"]),
        ("T03", "HRS", ["hrs_core.dta"]),
        ("T04", "KLoSA", ["klosa_harmonized.dta", "klosa_raw_w1.dta"]),
        ("T05", "KLoSA", ["klosa_harmonized.dta", "klosa_raw_w1.dta"]),
        ("T06", "KLoSA", ["klosa_harmonized.dta"]),
        ("T07", "KLoSA", ["klosa_harmonized.dta", "klosa_raw_w1.dta"]),
        ("T08", "SHARE", ["share_core.dta", "share_core_no_r7wtrespc.dta"]),
        ("T09", "ELSA", ["elsa_core.dta"]),
        ("T10", "ELSA", ["elsa_core.dta"]),
        ("T11", "SHARE", []),
        ("T12", "KLoSA", ["klosa_harmonized.dta", "klosa_raw_w1.dta"]),
        ("T13", "all", []),
    ]:
        manifest["traps"][trap_id]["cohort"] = cohort
        manifest["traps"][trap_id]["fixture_files"] = file_names

    manifest_path = output_dir / "trap_manifest.json"
    manifest["traps"]["T11"]["wave_case"] = {
        "cohort": "SHARE",
        "configured_waves": list(range(1, 11)),
        "source_waves": COHORT_WAVES["SHARE"],
        "structural_unavailable_waves": [3],
        "undeclared_absent_waves": [10],
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    """Parse fixture generation options and write the deterministic fixture set."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mapping",
        type=Path,
        default=Path("src/aging_cohort_harmonizer/mappings/metadata_scan_targets.yaml"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("tests/fixtures/synthetic"),
    )
    arguments = parser.parse_args()
    generate(arguments.output.resolve(), arguments.mapping.resolve())
    print(f"Synthetic fixtures generated at {arguments.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
