"""Compare SHARE B_v1 outputs with easySHARE and the W1 raw health module."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pyreadstat

KEYS = ["mergeid", "wave"]
SHARE_WAVES = {1, 2, 4, 5, 6, 7, 8, 9}
MIN_CELL = 5


@dataclass(frozen=True)
class Comparison:
    """Pair of fields and the numerical rule used for comparison."""

    candidate: str
    reference: str
    lower: float
    upper: float
    tolerance: float = 0
    interpretation: str = "Same target"


EASY = (
    Comparison("sex", "female", 0, 1),
    Comparison("country", "country", 1, 99),
    Comparison("year", "int_year", 1980, 2035, interpretation="Gateway year with B fallback"),
    Comparison(
        "age", "age", 0, 120, interpretation="Age at interview, possible rounding differences"
    ),
    Comparison("smoking", "smoking", 0, 1, interpretation="Current smoking, routing may differ"),
    Comparison("body_mass_index", "bmi", 12, 70, 0.1, "Shared BMI range, 0.1 kg/m² tolerance"),
    Comparison(
        "adl_count", "adla", 0, 6, interpretation="ADL item sets and missing-item rules may differ"
    ),
)
HEALTH = (
    Comparison("diabetes_self_report", "ph006d5", 0, 1),
    Comparison("hypertension", "ph006d2", 0, 1),
    Comparison("stroke", "ph006d4", 0, 1),
    Comparison(
        "heart_disease",
        "ph006d1",
        0,
        1,
        interpretation="Gateway heart problems vs raw heart attack wording",
    ),
)


def _align(reference: pd.DataFrame, candidate: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    tables = []
    for frame in (reference, candidate):
        frame = frame.copy()
        frame["mergeid"] = frame["mergeid"].astype("string").str.strip()
        frame["wave"] = pd.to_numeric(frame["wave"], errors="raise")
        if frame[KEYS].isna().any().any() or frame["mergeid"].eq("").any():
            raise ValueError("Missing person-wave key")
        if frame.duplicated(KEYS).any():
            raise ValueError("Duplicate person-wave key")
        tables.append(frame.set_index(KEYS))
    common = tables[0].index.intersection(tables[1].index)
    if common.empty:
        raise ValueError("No compatible SHARE person-wave keys")
    return tables[0].loc[common], tables[1].loc[common]


def _valid(values: pd.Series, rule: Comparison) -> pd.Series:
    values = pd.to_numeric(values, errors="coerce")
    return values.where(values.between(rule.lower, rule.upper))


def _rate(numerator: int, denominator: int) -> str:
    if denominator < MIN_CELL or 0 < min(numerator, denominator - numerator) < MIN_CELL:
        return "suppressed"
    return f"{100 * numerator / denominator:.2f}%"


def compare(
    reference: pd.DataFrame,
    candidate: pd.DataFrame,
    fields: tuple[Comparison, ...],
) -> list[str]:
    """Return agreement and missingness on linked rows, with small cells suppressed."""
    reference, candidate = _align(reference, candidate)
    lines = [
        "| B_v1 field | Reference field | Agreement among jointly observed | One side missing among linked rows | Definition note |",
        "|---|---|---:|---:|---|",
    ]
    for field in fields:
        old = _valid(reference[field.reference], field)
        new = _valid(candidate[field.candidate], field)
        observed = old.notna() & new.notna()
        matches = np.isclose(
            old[observed].to_numpy(dtype=float),
            new[observed].to_numpy(dtype=float),
            rtol=0,
            atol=field.tolerance,
        )
        missing = old.isna().ne(new.isna())
        lines.append(
            f"| {field.candidate} | {field.reference} | {_rate(matches.sum(), observed.sum())} "
            f"| {_rate(missing.sum(), len(missing))} | {field.interpretation} |"
        )
    return lines


def read_share_candidate(path: Path) -> pd.DataFrame:
    """Select SHARE respondents and only fields used in the checks."""
    columns = sorted(
        {
            "cohort",
            "person_id",
            "wave",
            "wave_interview_status",
            *(field.candidate for field in (*EASY, *HEALTH)),
        }
    )
    chunks = []
    for frame in pd.read_csv(
        path, usecols=columns, dtype={"person_id": "string"}, chunksize=250000
    ):
        if frame["cohort"].eq("MHAS").any():
            raise ValueError("The candidate input must be the non-MHAS export")
        share = frame.loc[
            frame["cohort"].eq("SHARE")
            & frame["wave"].isin(SHARE_WAVES)
            & frame["wave_interview_status"].eq(1)
        ].copy()
        if not share["person_id"].str.startswith("SHARE|", na=False).all():
            raise ValueError("Invalid SHARE person identifier prefix")
        share["mergeid"] = share["person_id"].str.removeprefix("SHARE|")
        chunks.append(share.drop(columns=["cohort", "person_id", "wave_interview_status"]))
    return pd.concat(chunks, ignore_index=True)


def explain_easyshare_differences(reference: pd.DataFrame, candidate: pd.DataFrame) -> list[str]:
    """Check age precision and the direction of current-smoking missingness."""
    reference, candidate = _align(reference, candidate)
    age_rule = next(item for item in EASY if item.candidate == "age")
    ref_age = _valid(reference["age"], age_rule)
    new_age = _valid(candidate["age"], age_rule)
    observed = ref_age.notna() & new_age.notna()
    age_equal = np.floor(ref_age[observed]).eq(new_age[observed])
    within_year = ref_age[observed].sub(new_age[observed]).abs().le(1)
    ref_missing = ~reference["smoking"].isin([0, 1]) & candidate["smoking"].isin([0, 1])
    new_missing = reference["smoking"].isin([0, 1]) & ~candidate["smoking"].isin([0, 1])
    nonsmokers = candidate.loc[ref_missing, "smoking"].eq(0)
    return [
        f"- Age agreement after taking the integer part of easySHARE age: {_rate(age_equal.sum(), observed.sum())}.",
        f"- Age within one year: {_rate(within_year.sum(), observed.sum())}.",
        f"- Smoking missing only in easySHARE: {_rate(ref_missing.sum(), len(reference))}.",
        f"- Smoking missing only in B_v1: {_rate(new_missing.sum(), len(reference))}.",
        f"- Among records missing smoking only in easySHARE, B_v1 records not currently smoking: {_rate(nonsmokers.sum(), ref_missing.sum())}.",
    ]


def main() -> int:
    """Write an aggregate-only reference comparison."""
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("candidate", "easyshare", "raw-w1-health", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".md":
        parser.error("--output must be a Markdown file")
    candidate = read_share_candidate(args.candidate)
    easy, _ = pyreadstat.read_dta(
        args.easyshare, usecols=[*KEYS, *(field.reference for field in EASY)]
    )
    # A non-selected checkbox means no for the item only when the checklist
    # contains a selection. Include options outside the four target diagnoses.
    _, metadata = pyreadstat.read_dta(args.raw_w1_health, metadataonly=True)
    options = [name for name in metadata.column_names if name.startswith("ph006d")]
    if not {"ph006dno", *(field.reference for field in HEALTH)}.issubset(options):
        raise ValueError("The W1 raw module lacks expected diagnosis checklist columns")
    checklist, _ = pyreadstat.read_dta(args.raw_w1_health, usecols=["mergeid", *options])
    answered = checklist.drop(columns="mergeid").eq(1).any(axis=1)
    health = checklist.loc[answered].assign(wave=1)
    easy = easy.loc[easy["wave"].isin(SHARE_WAVES)]
    lines = [
        "# SHARE reference comparison",
        "",
        "Candidate: B_v1 on Gateway Harmonized SHARE G. References: easySHARE 9.0.0 and SHARE W1 PH 9.0.0.",
        "Products share the underlying SHARE survey. Agreement is among linked respondents in common waves 1, 2 and 4–9.",
        "Agreement uses jointly observed values. One-sided missingness uses linked records. No identifiers or cell counts are reported.",
        "",
        "## easySHARE",
        "",
        *compare(easy, candidate, EASY),
        "",
        *explain_easyshare_differences(easy, candidate),
        "",
        "## Raw W1 diagnosis checklist",
        "",
        "Restricted to interviews with a valid checklist response. A targeted box coded 0 means not selected, 1 means selected.",
        "",
        *compare(health, candidate.loc[candidate["wave"].eq(1)], HEALTH),
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
