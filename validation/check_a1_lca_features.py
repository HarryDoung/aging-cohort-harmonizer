"""Compare KLoSA A1_v1 LCA inputs with the frozen A1 baseline."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import yaml

from aging_cohort_harmonizer.config import load_config
from aging_cohort_harmonizer.pipeline import harmonize_cohort

if __package__:
    from .compare_a1_v1 import _canonical_pid, load_a1_baseline
    from .compare_b_risk_sets import compare_section
else:
    from compare_a1_v1 import _canonical_pid, load_a1_baseline
    from compare_b_risk_sets import compare_section


FEATURES = [
    "diabetes_treatment",
    "multimorbidity",
    "functional_limitation",
    "depressive_symptoms",
    "bmi_group",
    "low_grip",
    "diabetes_activity_limit",
]
COMORBIDITIES = [
    "a1_hypertension",
    "a1_heart_disease",
    "a1_stroke",
    "a1_lung_disease",
    "a1_arthritis",
    "a1_cancer",
    "a1_psychiatric_condition",
]
PROFILE_FIELDS = [
    "age",
    "female",
    "comorbidity_count",
    "adl_count",
    "iadl_count",
    "cesd10",
    "bmi",
    "grip_kg",
]


def build_lca_features(person_wave: pd.DataFrame) -> pd.DataFrame:
    """Apply the frozen A1 main-cohort and W1 feature rules to harmonized data."""
    if set(person_wave["cohort"]) != {"KLoSA"}:
        raise ValueError("A1 LCA candidate must contain KLoSA only")
    baseline = person_wave.loc[person_wave["wave"].eq(1)].copy()
    eligible = baseline["age"].ge(60) & baseline["diabetes_self_report"].eq(1)
    candidate = baseline.loc[eligible].copy()
    if not candidate["person_id"].astype("string").str.startswith("KLoSA|", na=False).all():
        raise ValueError("A1_v1 baseline contains an invalid KLoSA identifier")
    candidate["pid"] = (
        candidate["person_id"].str.removeprefix("KLoSA|").map(_canonical_pid).astype("string")
    )
    candidate["diabetes_treatment"] = candidate["a1_diabetes_treatment"]
    candidate["diabetes_activity_limit"] = candidate["a1_diabetes_activity_limit"]
    candidate["comorbidity_count"] = candidate[COMORBIDITIES].sum(
        axis=1, min_count=len(COMORBIDITIES)
    )
    count = candidate["comorbidity_count"]
    candidate["multimorbidity"] = count.ge(2).where(count.notna()).astype("Float64")
    for field in ("adl_count", "iadl_count", "cesd10", "grip_kg"):
        candidate[field] = candidate[f"a1_{field}"]
    adl, iadl = candidate["adl_count"], candidate["iadl_count"]
    candidate["functional_limitation"] = (
        (adl.gt(0) | iadl.gt(0)).where(adl.notna() & iadl.notna()).astype("Float64")
    )
    cesd = candidate["cesd10"]
    candidate["depressive_symptoms"] = cesd.ge(10).where(cesd.notna()).astype("Float64")
    candidate["bmi_group"] = pd.cut(
        candidate["bmi"], [-np.inf, 18.5, 25, np.inf], labels=[0, 1, 2], right=False
    ).astype("float64")
    grip, female = candidate["grip_kg"], candidate["female"]
    candidate["low_grip"] = (
        ((grip.lt(18) & female) | (grip.lt(28) & ~female))
        .where(grip.notna() & female.notna())
        .astype("Float64")
    )
    return candidate[["pid", *FEATURES, *PROFILE_FIELDS]]


@contextmanager
def _load_a1_model(script: Path, scratch: Path, inputs: dict[str, Path]):
    variables = {
        "A1_KLOSA_MAIN_FILE": str(inputs["harmonized"].resolve()),
        "A1_KLOSA_W1_FILE": str(inputs["raw_w1"].resolve()),
        "A1_KLOSA_EOL_FILE": str(inputs["eol"].resolve()),
    }
    previous = {name: os.environ.get(name) for name in variables}
    os.environ.update(variables)
    try:
        spec = importlib.util.spec_from_file_location("legacy_a1_analysis", script)
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load A1 model code from {script}")
        model = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(model)
        model.ROOT = scratch
        yield model
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _compare_lca_fit(candidate, reference, reference_dir, model, *, followup=None):
    if FEATURES != model.FEATURES:
        raise ValueError("A1 LCA feature list does not match the selected source script")
    criterion, models = model.run_lca(candidate)
    eligible = criterion.loc[criterion["min_assigned_class_share"].ge(0.05)]
    selected_k = int(
        (criterion if eligible.empty else eligible).sort_values("BIC").iloc[0]["classes"]
    )
    selected = models[selected_k]
    posterior = selected["posterior"]
    candidate = candidate.assign(class_id=posterior.argmax(axis=1) + 1)
    posterior_fields = [f"posterior_class_{k}" for k in range(1, selected_k + 1)]
    candidate[posterior_fields] = posterior
    frozen_posterior_fields = [name for name in reference if name.startswith("posterior_class_")]
    sections = [
        (
            "Primary class selection",
            ["- No discrepancies found"]
            if len(frozen_posterior_fields) == selected_k
            else ["- Selected class count differs"],
        ),
        (
            "Primary assignments and posterior probabilities",
            compare_section(reference, candidate, ["pid"], ["class_id", *posterior_fields])
            if set(frozen_posterior_fields) == set(posterior_fields)
            else ["- Not assessed: class counts differ"],
        ),
    ]
    probabilities = pd.DataFrame(
        (feature, category, class_id, probability)
        for feature, matrix in zip(FEATURES, selected["probabilities"], strict=True)
        for class_id, row in enumerate(matrix, start=1)
        for category, probability in enumerate(row)
    )
    probabilities.columns = ["feature", "category_code", "class_id", "conditional_probability"]
    grouped = candidate.groupby("class_id", observed=True)
    profile = grouped[FEATURES + PROFILE_FIELDS].agg(["count", "mean", "std"])
    profile.columns = [f"{field}_{statistic}" for field, statistic in profile.columns]
    profile.insert(0, "n", grouped.size())
    cc_criterion, complete = model.run_complete_case_lca_sensitivity(candidate, selected)
    frozen_complete = pd.read_csv(
        reference_dir / "a1_complete_case_cohort.csv", dtype={"pid": "string"}
    )
    frozen_complete["pid"] = frozen_complete["pid"].map(_canonical_pid).astype("string")
    sections.append(
        (
            "Complete-case assignments",
            compare_section(frozen_complete, complete, ["pid"], ["complete_case_class_id"]),
        )
    )
    aggregate_dir = reference_dir.parent / "04_output"
    for name, table, keys in (
        ("lca_model_selection", criterion, ["classes"]),
        ("class_profile", profile.reset_index(), ["class_id"]),
        ("lca_feature_probabilities", probabilities, ["feature", "category_code", "class_id"]),
        ("lca_complete_case_selection", cc_criterion, ["classes"]),
    ):
        frozen = pd.read_csv(aggregate_dir / f"{name}.csv")
        values = [name for name in table.columns if name not in keys]
        sections.append((name, compare_section(frozen, table, keys, values)))
    if followup is not None:
        if all(result == ["- No discrepancies found"] for _, result in sections):
            if __package__:
                from .check_a1_outcomes import compare_outcomes
            else:
                from check_a1_outcomes import compare_outcomes

            sections.extend(compare_outcomes(followup, candidate, selected, model, reference_dir))
        else:
            sections.append(("A1 outcomes", ["- Not assessed: LCA comparisons did not pass"]))
    return sections


def _source_commit(root: Path) -> str:
    stamp = root / "SOURCE_COMMIT.txt"
    if stamp.is_file():
        return "; ".join(stamp.read_text(encoding="utf-8").splitlines()[:2])
    try:
        commit = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "commit=unknown"
    return f"commit={commit}; dirty={bool(status)}"


def main() -> int:
    """Run a KLoSA-only harmonization and write a comparison summary."""
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("main-file", "w1-file", "eol-file", "reference-dir", "output"):
        parser.add_argument(f"--{argument}", type=Path, required=True)
    parser.add_argument("--model-script", type=Path, help="Also rerun the original A1 LCA fitter")
    parser.add_argument(
        "--check-outcomes", action="store_true", help="Also check bootstrap and W1 outcomes"
    )
    args = parser.parse_args()
    if args.output.suffix.lower() != ".md":
        parser.error("--output must be a Markdown (.md) path")
    if args.check_outcomes and not args.model_script:
        parser.error("--check-outcomes requires --model-script")
    template = yaml.safe_load((root / "local_config.example.yaml").read_text(encoding="utf-8"))
    cohort = template["cohorts"]["KLoSA"]
    sources = {"harmonized": args.main_file, "raw_w1": args.w1_file, "eol": args.eol_file}
    required = [*sources.values(), args.reference_dir / "a1_baseline_cohort.csv"]
    if args.model_script:
        required.extend(
            [
                args.model_script,
                args.model_script.parent / "cpi_deflator.py",
                args.model_script.parent.parent / "01_codebook/korea_cpi_annual.csv",
                args.reference_dir / "a1_complete_case_cohort.csv",
                *(
                    args.reference_dir.parent / "04_output" / f"{name}.csv"
                    for name in (
                        "lca_model_selection",
                        "class_profile",
                        "lca_feature_probabilities",
                        "lca_complete_case_selection",
                    )
                ),
            ]
        )
    if args.check_outcomes:
        required.extend(
            [
                args.reference_dir / "a1_disability_person_period.csv",
                *(
                    args.reference_dir.parent / "04_output" / f"{name}.csv"
                    for name in (
                        "outcome_models",
                        "mortality_time_varying_model",
                        "lca_bootstrap_stability",
                        "disability_competing_risk_cif",
                    )
                ),
            ]
        )
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        parser.error("Missing files:\n" + "\n".join(missing))
    for file, path in sources.items():
        cohort["files"][file].update(path=str(path.resolve()), format="stata")
    if not args.check_outcomes:
        cohort["waves"] = [1]
    config = {"schema_version": 1, "profiles": ["A1_v1"], "cohorts": {"KLoSA": cohort}}
    mapping_path = root / "src/aging_cohort_harmonizer/mappings/harmonization.yaml"
    mapping_bytes = mapping_path.read_bytes()
    mapping_version = (yaml.safe_load(mapping_bytes) or {}).get("mapping_version", "unknown")
    mapping_sha256 = hashlib.sha256(mapping_bytes).hexdigest()
    source_commit = _source_commit(root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.resolve().parent) as scratch:
        config_path = Path(scratch) / "local_config.yaml"
        config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
        loaded = load_config(config_path, mapping_path=mapping_path, profile="A1_v1")
        harmonized = harmonize_cohort(loaded, "KLoSA").data
    candidate = build_lca_features(harmonized)
    reference = load_a1_baseline(args.reference_dir)
    reference["pid"] = reference["pid"].map(_canonical_pid).astype("string")
    findings = compare_section(reference, candidate, ["pid"], FEATURES + PROFILE_FIELDS)
    reference_complete = reference.dropna(subset=FEATURES)
    candidate_complete = candidate.dropna(subset=FEATURES)
    complete_findings = compare_section(reference_complete, candidate_complete, ["pid"], FEATURES)
    report = [
        "# A1_v1 LCA Feature Comparison",
        "",
        "Positive discrepancy counts below 5 are suppressed. No identifiers or source values are included.",
        "",
        "## Provenance",
        f"- mapping_version: {mapping_version}",
        f"- mapping_sha256: {mapping_sha256}",
        f"- source: {source_commit}",
        "",
        "## Main analysis cohort and features",
        *findings,
        "",
        "## Complete-case sensitivity cohort and features",
        *complete_findings,
        "",
    ]
    if args.model_script:
        if findings == complete_findings == ["- No discrepancies found"]:
            with TemporaryDirectory(dir=args.output.resolve().parent) as scratch:
                scratch = Path(scratch)
                (scratch / "03_data_derived").mkdir()
                with _load_a1_model(args.model_script.resolve(), scratch, sources) as model:
                    for heading, result in _compare_lca_fit(
                        candidate,
                        reference,
                        args.reference_dir,
                        model,
                        followup=harmonized if args.check_outcomes else None,
                    ):
                        report.extend([f"## {heading}", *result, ""])
        else:
            report.extend(["## Model fit", "- Not assessed: input comparisons did not pass", ""])
    args.output.write_text("\n".join(report), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
