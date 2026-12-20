"""Run B's Taylor-linearized weighted sensitivity in the isolated environment.

The script uses candidate B_v1 tables and the design fields already emitted by
the harmonizer. It never opens survey source files. All detailed result tables
remain in the private output directory.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

try:
    from validation.check_model_input_contract import read_table
    from validation.compare_aggregate_tables import compare_tables, report_markdown
    from validation.run_b_models import prepare_model_inputs
except ModuleNotFoundError as error:
    if error.name != "validation":
        raise
    from check_model_input_contract import read_table
    from compare_aggregate_tables import compare_tables, report_markdown
    from run_b_models import prepare_model_inputs

MODEL_SCRIPT = Path(__file__).parent / "frozen_b_model" / "fit_models_meta.py"
TRIM_LOW = 0.01
TRIM_HIGH = 0.99


def build_taylor_design_data(person: pd.DataFrame) -> pd.DataFrame:
    """Map harmonized onset-wave weight and design keys to B sensitivity fields."""
    required = {
        "id",
        "cohort",
        "onset_wave",
        "weight_variable",
        "survey_weight",
        "stratum",
        "psu",
    }
    missing = sorted(required.difference(person.columns))
    if missing:
        raise ValueError(f"B person table lacks Taylor design inputs: {missing}")
    design = person[
        [
            "id",
            "cohort",
            "onset_wave",
            "weight_variable",
            "survey_weight",
            "stratum",
            "psu",
        ]
    ].copy()
    design = design.rename(columns={"stratum": "survey_stratum", "psu": "survey_psu"})
    design["survey_stratum"] = design["survey_stratum"].astype("string").fillna("")
    design["survey_psu"] = (
        design["survey_psu"].astype("string").replace({"<NA>": pd.NA, "nan": pd.NA})
    )
    design["survey_weight"] = pd.to_numeric(design["survey_weight"], errors="coerce")
    return design


def taylor_covariance(result, design_matrix: pd.DataFrame, data: pd.DataFrame) -> np.ndarray:
    """Return Taylor linearized covariance using B's PSU-score centering rule."""
    scores = result.model.score_obs(result.params)
    score_frame = pd.DataFrame(scores, columns=design_matrix.columns)
    score_frame["_stratum"] = data.survey_stratum.fillna("").astype(str).to_numpy()
    score_frame["_psu"] = data.survey_psu.astype(str).to_numpy()
    psu_scores = score_frame.groupby(["_stratum", "_psu"], sort=False)[
        list(design_matrix.columns)
    ].sum()
    grand_mean = psu_scores.mean(axis=0).to_numpy()
    meat = np.zeros((design_matrix.shape[1], design_matrix.shape[1]))
    for _, stratum_scores in psu_scores.groupby(level=0, sort=False):
        values = stratum_scores.to_numpy()
        number_psus = len(values)
        if number_psus >= 2:
            centered = values - values.mean(axis=0)
            meat += number_psus / (number_psus - 1) * centered.T @ centered
        else:
            centered = values[0] - grand_mean
            meat += np.outer(centered, centered)
    hessian = result.model.hessian(result.params)
    bread = np.linalg.pinv(-hessian)
    return bread @ meat @ bread


def _load_frozen_model_helpers(output_dir: Path, work_dir: Path):
    os.environ["CMM_DERIVED_DIR"] = str(work_dir / "derived")
    os.environ["CMM_MODEL_OUT_DIR"] = str(output_dir)
    model_directory = str(MODEL_SCRIPT.parent)
    if model_directory not in sys.path:
        sys.path.insert(0, model_directory)
    specification = importlib.util.spec_from_file_location("frozen_b_model_helpers", MODEL_SCRIPT)
    if specification is None or specification.loader is None:
        raise ImportError(f"Cannot load frozen B model helpers from {MODEL_SCRIPT}")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def fit_taylor_models(
    person: pd.DataFrame,
    intervals: pd.DataFrame,
    output_dir: Path,
    work_dir: Path,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fit B's raw/trimmed weighted models and return local result tables."""
    import statsmodels.api as sm
    from scipy.stats import t

    output_dir.mkdir(parents=True, exist_ok=True)
    helpers = _load_frozen_model_helpers(output_dir, work_dir)
    design_data = build_taylor_design_data(person)
    enriched_person = person.drop(
        columns=["survey_weight", "weight_variable", "stratum", "psu"], errors="ignore"
    ).merge(
        design_data,
        on=["id", "cohort", "onset_wave"],
        how="left",
        validate="one_to_one",
    )

    estimates: list[dict[str, object]] = []
    cohorts = sorted(enriched_person.cohort.dropna().astype(str).unique())
    for specification in ("incident_core", "all_history_core"):
        for outcome in helpers.OUTCOMES:
            risk = helpers.risk_set(enriched_person, intervals, outcome, specification)
            for cohort in cohorts:
                raw = risk.loc[risk.cohort.eq(cohort)].copy()
                valid_mask = (
                    raw.survey_weight.notna() & raw.survey_weight.gt(0) & raw.survey_psu.notna()
                )
                valid = raw.loc[valid_mask].copy()
                if valid.empty:
                    for version in ("raw", "trimmed"):
                        estimates.append(
                            {
                                "specification": specification,
                                "outcome": outcome,
                                "cohort": cohort,
                                "weight_version": version,
                                "status": "no_valid_design_rows",
                            }
                        )
                    continue

                valid["weight_raw"] = valid.survey_weight
                limits = (
                    valid[["id", "onset_wave", "weight_raw"]]
                    .drop_duplicates("id")
                    .groupby("onset_wave")
                    .weight_raw.quantile([TRIM_LOW, TRIM_HIGH])
                    .unstack()
                )
                limits.columns = ["lower", "upper"]
                valid = valid.join(limits, on="onset_wave")
                valid["weight_trimmed"] = valid.weight_raw.clip(valid.lower, valid.upper)
                person_weights = valid.drop_duplicates("id")
                raw_mean = person_weights.weight_raw.mean()
                trimmed_mean = person_weights.weight_trimmed.mean()
                valid["weight_raw"] /= raw_mean
                valid["weight_trimmed"] /= trimmed_mean

                design = helpers.design(valid, outcome, specification, "collapse_2plus")
                screen = helpers.estimability(valid, outcome, design)
                for version, weight_column in (
                    ("raw", "weight_raw"),
                    ("trimmed", "weight_trimmed"),
                ):
                    base = {
                        "specification": specification,
                        "outcome": outcome,
                        "cohort": cohort,
                        "weight_version": version,
                        "n_people": valid.id.nunique(),
                        "intervals": len(valid),
                        "events": int(valid[outcome].sum()),
                        "n_psu": valid.survey_psu.nunique(),
                        "n_strata": valid.survey_stratum.nunique(),
                    }
                    if not screen["estimable"]:
                        estimates.append(
                            {**base, "status": "not_estimable", "reason": screen["reason"]}
                        )
                        continue
                    try:
                        model = sm.GLM(
                            valid[outcome].to_numpy(float),
                            design,
                            family=sm.families.Binomial(link=sm.families.links.CLogLog()),
                            offset=np.log(valid.interval_years.to_numpy(float)),
                            var_weights=valid[weight_column].to_numpy(float),
                        )
                        fitted = model.fit(maxiter=200)
                        if not fitted.converged or not np.isfinite(fitted.params).all():
                            raise ValueError("Weighted model did not converge")
                        covariance = taylor_covariance(fitted, design, valid)
                        coefficient_index = list(design.columns).index("exposure")
                        beta = float(fitted.params["exposure"])
                        se = float(
                            np.sqrt(max(0.0, covariance[coefficient_index, coefficient_index]))
                        )
                        design_units = valid[["survey_stratum", "survey_psu"]].drop_duplicates()
                        degrees = len(design_units) - design_units.survey_stratum.nunique()
                        if degrees < 1 or not np.isfinite(se) or se <= 0 or abs(beta) > 10:
                            raise ValueError("Taylor design or exposure variance is not estimable")
                        critical = float(t.ppf(0.975, degrees))
                        estimates.append(
                            {
                                **base,
                                "beta": beta,
                                "se": se,
                                "hr": float(np.exp(beta)),
                                "ci_low": float(np.exp(beta - critical * se)),
                                "ci_high": float(np.exp(beta + critical * se)),
                                "design_df": degrees,
                                "ci_method": "Taylor design df t",
                                "status": "ok",
                            }
                        )
                    except (ValueError, np.linalg.LinAlgError) as error:
                        estimates.append({**base, "status": "fit_failed", "reason": str(error)})

    estimate_frame = pd.DataFrame(estimates)
    estimate_frame.to_csv(output_dir / "survey_weight_cohort_estimates.csv", index=False)
    successful = estimate_frame.loc[estimate_frame.status.eq("ok")]
    meta_rows = []
    for (specification, outcome, version), group in successful.groupby(
        ["specification", "outcome", "weight_version"]
    ):
        meta_rows.append(
            {
                "specification": specification,
                "outcome": outcome,
                "weight_version": version,
                **helpers.random_effects(group),
            }
        )
    meta_frame = pd.DataFrame(meta_rows)
    meta_frame.to_csv(output_dir / "survey_weight_meta.csv", index=False)
    return estimate_frame, meta_frame


def compare_taylor_estimates(
    reference_path: Path,
    candidate_path: Path,
    report_path: Path,
    *,
    meta: bool = False,
    cohorts: set[str] | None = None,
) -> None:
    """Write an aggregate-only comparison for B Taylor sensitivity estimates."""
    reference = pd.read_csv(reference_path, low_memory=False)
    candidate = pd.read_csv(candidate_path, low_memory=False)
    if cohorts and not meta:
        reference = reference[reference["cohort"].isin(cohorts)].copy()
        candidate = candidate[candidate["cohort"].isin(cohorts)].copy()
    if meta:
        keys = ["specification", "outcome", "weight_version"]
        values = ["status", "hr", "ci_low", "ci_high", "tau2", "I2_percent"]
    else:
        keys = ["specification", "outcome", "cohort", "weight_version"]
        values = ["status", "beta", "se", "hr", "ci_low", "ci_high", "design_df", "events"]
    missing_reference = sorted(set(keys + values).difference(reference.columns))
    missing_candidate = sorted(set(keys + values).difference(candidate.columns))
    if missing_reference or missing_candidate:
        raise ValueError(
            f"Taylor comparison columns missing: reference={missing_reference}, candidate={missing_candidate}"
        )
    issues = compare_tables(reference, candidate, keys=keys, values=values, tolerance=1e-8)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        report_markdown(reference_path, candidate_path, issues, threshold=5),
        encoding="utf-8",
    )


def main() -> int:
    """Run the account-holder-only Taylor sensitivity model."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--person", type=Path, required=True)
    parser.add_argument("--intervals", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--reference-estimates", type=Path)
    parser.add_argument("--reference-meta", type=Path)
    parser.add_argument("--comparison-report", type=Path)
    parser.add_argument("--meta-comparison-report", type=Path)
    args = parser.parse_args()
    person_path = args.person.resolve()
    intervals_path = args.intervals.resolve()
    work_dir = args.work_dir.resolve()
    output_dir = args.output_dir.resolve()
    prepare_model_inputs(person_path, intervals_path, work_dir)
    person = read_table(person_path)
    intervals = read_table(intervals_path)
    fit_taylor_models(person, intervals, output_dir, work_dir)
    if args.reference_estimates:
        if not args.comparison_report:
            parser.error("--comparison-report is required with --reference-estimates")
        compare_taylor_estimates(
            args.reference_estimates.resolve(),
            output_dir / "survey_weight_cohort_estimates.csv",
            args.comparison_report.resolve(),
            cohorts=set(person["cohort"].dropna().astype(str)),
        )
    elif args.comparison_report:
        parser.error("--reference-estimates is required with --comparison-report")
    if args.reference_meta:
        if not args.meta_comparison_report:
            parser.error("--meta-comparison-report is required with --reference-meta")
        compare_taylor_estimates(
            args.reference_meta.resolve(),
            output_dir / "survey_weight_meta.csv",
            args.meta_comparison_report.resolve(),
            meta=True,
        )
    elif args.meta_comparison_report:
        parser.error("--reference-meta is required with --meta-comparison-report")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
