"""Reproduce the original A1 W1 outcome models from harmonized KLoSA inputs."""

from pathlib import Path

import pandas as pd

if __package__:
    from .compare_a1_v1 import _canonical_pid
    from .compare_b_risk_sets import compare_section
else:
    from compare_a1_v1 import _canonical_pid
    from compare_b_risk_sets import compare_section


ADJUSTERS = ["age", "female", "education_group", "rural", "partnered", "income_log2"]


def build_survival_inputs(person_wave: pd.DataFrame, assigned: pd.DataFrame) -> pd.DataFrame:
    """Adapt A1_v1 dates, ADL counts and baseline covariates to the frozen fitter."""
    if set(person_wave["cohort"]) != {"KLoSA"}:
        raise ValueError("A1 outcome validation requires KLoSA-only inputs")
    followup = person_wave.copy()
    followup["pid"] = (
        followup["person_id"].str.removeprefix("KLoSA|").map(_canonical_pid).astype("string")
    )
    baseline = followup.loc[
        followup["wave"].eq(1),
        [
            "pid",
            *ADJUSTERS,
            "a1_adl_count",
            "a1_iadl_count",
            "baseline_date",
            "death_date",
            "death_event",
        ],
    ].rename(columns={"a1_adl_count": "adl_count", "a1_iadl_count": "iadl_count"})
    survival = assigned[["pid", "class_id"]].merge(
        baseline, on="pid", how="left", validate="one_to_one", indicator=True
    )
    if not survival.pop("_merge").eq("both").all():
        raise ValueError("A1 assignments could not all be linked to the baseline covariates")
    followup = followup.loc[followup["pid"].isin(survival["pid"])]
    wide = followup.pivot(
        index="pid", columns="wave", values=["interview_date", "a1_adl_count", "a1_iadl_count"]
    )
    dates = wide["interview_date"].apply(pd.to_datetime)
    wide_columns = {}
    for wave in dates:
        wide_columns[f"r{wave}iwy"] = dates[wave].dt.year
        wide_columns[f"r{wave}iwm"] = dates[wave].dt.month
        for field, suffix in (("a1_adl_count", "adlwb"), ("a1_iadl_count", "iadlb")):
            wide_columns[f"r{wave}{suffix}"] = pd.to_numeric(wide[field][wave], errors="raise")
    survival = survival.merge(
        pd.DataFrame(wide_columns, index=wide.index),
        on="pid",
        how="left",
        validate="one_to_one",
    )
    # Use numpy-backed numeric columns for the original statsmodels formulas.
    survival[ADJUSTERS + ["adl_count", "iadl_count"]] = survival[
        ADJUSTERS + ["adl_count", "iadl_count"]
    ].astype(float)
    survival["death_event"] = survival["death_event"].astype(int)
    survival["last_interview_date"] = survival["pid"].map(dates.max(axis=1))
    survival["death_end_date"] = survival["death_date"].where(
        survival["death_event"].eq(1), survival["last_interview_date"]
    )
    survival["death_time_years"] = (
        survival["death_end_date"] - survival["baseline_date"]
    ).dt.days / 365.25
    return survival


def _compare_table(reference: pd.DataFrame, candidate: pd.DataFrame, keys: list[str]) -> list[str]:
    if reference.empty or candidate.empty:
        return ["- Not assessed: at least one table is empty"]
    if set(reference.columns) != set(candidate.columns):
        return ["- Comparison schema differs"]
    return compare_section(
        reference, candidate, keys, [col for col in reference if col not in keys]
    )


def _cif_inputs(survival: pd.DataFrame) -> pd.DataFrame:
    """Restore KLoSA E.2's numeric PID sort for the seeded person bootstrap."""
    pid = pd.to_numeric(survival["pid"], errors="raise")
    if pid.isna().any() or not pid.is_unique:
        raise ValueError("A1 CIF requires unique numeric KLoSA E.2 identifiers")
    return survival.assign(pid=pid)


def compare_outcomes(person_wave, assigned, selected, model, reference_dir: Path):
    """Compare bootstrap replicates, disability risk intervals and outcome estimates."""
    survival = build_survival_inputs(person_wave, assigned)
    frozen_output = reference_dir.parent / "04_output"
    print("Fitting the original A1 mortality and disability models.", flush=True)
    cox = model.fit_cox(survival, "death_time_years", "death_event", "all_cause_death")
    periods = model.build_disability_periods(survival)
    disability = model.fit_discrete_time_disability(periods)
    mortality = model.fit_time_varying_mortality(model.build_death_periods(survival))
    frozen_periods = pd.read_csv(
        reference_dir / "a1_disability_person_period.csv", dtype={"pid": "string"}
    )
    frozen_periods["pid"] = frozen_periods["pid"].map(_canonical_pid).astype("string")
    period_keys = ["pid", "interval"]
    period_fields = [
        "baseline_date",
        "death_date",
        "period_end_date",
        "terminal_death",
        "interval_years",
        "event",
        "class_id",
        *ADJUSTERS,
    ]
    for field in ("baseline_date", "death_date", "period_end_date"):
        frozen_periods[field] = pd.to_datetime(frozen_periods[field], errors="raise")
    sections = [
        (
            "Disability risk intervals",
            compare_section(frozen_periods, periods, period_keys, period_fields),
        ),
    ]
    print("Recomputing disability cumulative incidence and LCA bootstrap stability.", flush=True)
    for heading, filename, estimates, keys in (
        (
            "Primary mortality and disability models",
            "outcome_models",
            pd.concat([cox, disability], ignore_index=True),
            ["outcome", "term"],
        ),
        (
            "Time-varying mortality model",
            "mortality_time_varying_model",
            mortality,
            ["outcome", "term"],
        ),
        (
            "Disability cumulative incidence",
            "disability_competing_risk_cif",
            model.competing_risk_disability_cif(_cif_inputs(survival)),
            ["class_id", "horizon_years"],
        ),
        (
            "LCA bootstrap stability",
            "lca_bootstrap_stability",
            model.bootstrap_class_stability(assigned, selected, n_bootstrap=model.BOOTSTRAPS),
            ["replicate"],
        ),
    ):
        reference = pd.read_csv(frozen_output / f"{filename}.csv")
        sections.append((heading, _compare_table(reference, estimates, keys)))
    return sections
