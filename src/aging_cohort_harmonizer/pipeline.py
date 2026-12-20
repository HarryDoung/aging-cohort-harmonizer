"""Connect the cohort reader and configured outcome rules to person-wave data."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from aging_cohort_harmonizer.config import resolve_allow_negative
from aging_cohort_harmonizer.errors import ConfigError, InputError, PendingReviewError, QualityError
from aging_cohort_harmonizer.ids_design import build_person_id
from aging_cohort_harmonizer.outcomes import (
    OutcomeColumn,
    apply_binary,
    apply_count_range,
    death_followup_end_wave,
    derive_any_limitation,
    derive_death_wave,
    event_after_baseline_mask,
    make_death_date,
    post_death_response_mask,
    require_reviewed,
    resolve_death_date,
    structural_unavailable,
)
from aging_cohort_harmonizer.quality import check
from aging_cohort_harmonizer.reader import read_cohort
from aging_cohort_harmonizer.sequence import build_b_sequence_tables
from aging_cohort_harmonizer.survey_design import select_cluster_key, select_survey_design
from aging_cohort_harmonizer.wave import (
    check_status_waves,
    construct_interview_date,
    observed_status_waves,
    resolve_survey_year,
    wave_column,
)

_COUNTS = {"adl_count": "adl_any_limitation", "iadl_count": "iadl_any_limitation"}
_COVERAGE_COLUMNS = [
    "cohort",
    "wave",
    "variable",
    "status",
    "source_column",
    "structural_unavailable_waves",
]


@dataclass(frozen=True)
class HarmonizedCohort:
    """Person-wave outcomes, source coverage and quality report for one cohort."""

    data: pd.DataFrame
    coverage: pd.DataFrame
    profile: str
    quality: pd.DataFrame
    person: pd.DataFrame | None = None
    model_intervals: pd.DataFrame | None = None


def harmonize_cohort(
    cfg: dict[str, Any], cohort: str, *, outcomes: Sequence[str] | None = None
) -> HarmonizedCohort:
    """Read and derive configured outcomes for a cohort.

    Parameters
    ----------
    cfg
        Local configuration with a merged mapping, as returned by load_config.
    cohort
        Cohort key in the local configuration.
    outcomes
        Names of explicitly requested binary, ADL/IADL or death outcomes.
        When omitted, derive all supported outcomes for the cohort and record
        pending rules in coverage. An explicit request for a pending rule fails.

    Returns
    -------
    HarmonizedCohort
        One row per person and wave, plus one coverage record per requested
        outcome and wave, and a frequency-free quality report.

    Raises
    ------
    ConfigError, InputError, QualityError
        If configuration is unresolved, a required source is missing, or the
        source data violate a configured quality rule.
    """
    local = cfg.get("cohorts", {}).get(cohort)
    if local is None:
        raise ConfigError(f"cohorts.{cohort} is not configured")
    mapping = cfg.get("mapping")
    if mapping is None:
        raise ConfigError(
            "A merged mapping is required. Set mapping_file or pass it to load_config."
        )
    profile = cfg.get("profile", "standard")
    variables = mapping["variables"]
    status_spec = _cohort_spec(variables.get("wave_interview_status", {}), cohort)
    join = local.get("join", {})
    master = join.get("master") or next(iter(local["files"]))
    waves = local.get("waves") or []
    if not waves:
        raise ConfigError(f"cohorts.{cohort}.waves must contain at least one wave")
    # B's SHARE extract has a status-only wave outside the standard local list.
    death_waves = _cohort_spec(variables.get("death", {}), cohort).get("waves", [])
    waves = sorted(set(waves).union(death_waves))

    legacy_covariates = (
        mapping.get("legacy_person_covariates", {})
        if profile == "B_v1" or (profile == "A1_v1" and cohort == "KLoSA")
        else {}
    )
    legacy_mapping_names = {
        options.get("mapping_variable") for options in legacy_covariates.values()
    }
    available = {
        name: variable
        for name, variable in variables.items()
        if (variable.get("type") == "binary" or name in _COUNTS)
        and name not in legacy_mapping_names
        and _cohort_spec(variable, cohort)
    }
    if outcomes is None:
        selected = [*available, "death"]
    else:
        selected = list(dict.fromkeys(outcomes))
        invalid = [name for name in selected if name != "death" and name not in available]
        if invalid:
            raise ConfigError(f"{cohort}: outcome(s) not configured: {invalid}")
        dependencies = [
            _cohort_spec(available[name], cohort).get("combine_with")
            for name in selected
            if name != "death"
        ]
        selected.extend(
            dependency
            for dependency in dependencies
            if dependency in available and dependency not in selected
        )

    coverage: list[dict[str, Any]] = []
    read_specs = {"source_person_id": variables.get("source_person_id", {})}
    if profile == "B_v1" and outcomes is None:
        design_sources, design_candidates = _b_v1_design_sources(mapping, cohort, waves, master)
        read_specs["b_v1_design_fields"] = {
            "cohorts": {
                cohort: {
                    "source": design_sources,
                    "waves": [waves[0]],
                }
            }
        }
        optional_sources = [*design_candidates, *_b_v1_year_sources(mapping, cohort, waves, master)]
    else:
        optional_sources = []
    legacy_covariates = legacy_covariates if outcomes is None else {}
    covariate_specs = {}
    for output_name, options in legacy_covariates.items():
        mapping_name = options.get("mapping_variable")
        if mapping_name:
            variable = variables.get(mapping_name)
            spec = _cohort_spec(variable or {}, cohort)
            if options.get("waves") is not None:
                spec = {**spec, "waves": options["waves"]}
        else:
            source_field = options.get("source")
            if not isinstance(source_field, str):
                raise ConfigError(
                    f"legacy_person_covariates.{output_name} requires mapping_variable or source"
                )
            spec = {"source": source_field, "waves": options.get("waves", waves)}
        if not spec or not isinstance(spec.get("source"), str):
            raise ConfigError(
                f"legacy_person_covariates.{output_name} requires a mapped source for {cohort}"
            )
        covariate_specs[output_name] = (options, spec)
        read_name = mapping_name or f"legacy_{output_name}"
        read_specs[read_name] = {"cohorts": {cohort: spec}}
        for wave in waves:
            if wave in spec.get("structural_unavailable_waves", []):
                status = "structural_unavailable"
            elif wave in spec.get("waves", waves):
                status = "mapped"
            else:
                status = "not_in_source"
            field = None
            if status == "mapped":
                field = (
                    wave_column(spec["source"], wave)
                    if "{wave}" in spec["source"]
                    else spec["source"]
                )
            coverage.append(_coverage(cohort, wave, output_name, status, field))
    include_a1_design = profile == "A1_v1" and cohort == "KLoSA" and outcomes is None
    a1_interview_spec = mapping.get("interview_date", {}).get(cohort) if include_a1_design else None
    if a1_interview_spec is not None:
        date_sources = []
        for wave in waves:
            date_sources.extend(
                f"{master}.{wave_column(a1_interview_spec[key], wave)}" for key in ("year", "month")
            )
        read_specs["a1_interview_date"] = {
            "cohorts": {cohort: {"source": date_sources, "waves": waves}}
        }
    if include_a1_design:
        read_specs["design_fields"] = {
            "cohorts": {
                cohort: {
                    "source": [
                        "harmonized.raestrat",
                        "raw_w1.ed",
                        "harmonized.r1iwstat",
                        "raw_w1.w01wgt_c",
                    ]
                }
            }
        }
    wave_outcomes: dict[int, list[tuple[str, dict[str, Any], str, str | None]]] = {
        wave: [] for wave in waves
    }
    death_spec: dict[str, Any] = {}
    death_structural = False
    if "death" in selected:
        death_spec, death_reads, death_status_type = _prepare_death(
            variables.get("death"),
            status_spec,
            mapping,
            cohort,
            profile,
            outcomes is not None,
            master,
        )
        read_specs.update(death_reads)
        death_structural = death_status_type == "structural"

    for name in selected:
        if name == "death":
            continue
        variable = available[name]
        spec = _cohort_spec(variable, cohort)
        planned = set(spec.get("waves", waves))
        structural = spec.get("structural_unavailable_waves", [])
        try:
            require_reviewed(variable, cohort, profile, variable_name=name)
        except PendingReviewError:
            if outcomes is not None and any(wave not in structural for wave in waves):
                raise
            pending = True
        else:
            pending = False
        mapped_waves = []
        for wave in waves:
            source = None
            if wave in structural:
                status = "structural_unavailable"
            elif spec.get("status") == "not_in_source":
                status = "not_in_source"
            elif (
                pending
                or wave not in planned
                or spec.get("status") == "not_mapped_in_current_code"
                or spec.get("source") is None
            ):
                status = "pending_review"
            else:
                source = spec.get("source_by_wave", {}).get(str(wave), spec.get("source"))
                if not isinstance(source, str):
                    raise ConfigError(f"variables.{name}.cohorts.{cohort} needs one source")
                status = "mapped"
                source = wave_column(source, wave)
                mapped_waves.append(wave)
            wave_outcomes[wave].append((name, spec, status, source))
            coverage.append(_coverage(cohort, wave, name, status, source, structural))

        if mapped_waves:
            read_specs[name] = {"cohorts": {cohort: {**spec, "waves": mapped_waves}}}

    source = read_cohort(
        cohort,
        {**local, "waves": waves},
        {"variables": read_specs, "optional_sources": optional_sources},
    )
    if profile == "B_v1" and "death_codes" in death_spec:
        file, separator, template = death_spec["source"].partition(".")
        if not separator:
            file, template = "core", file
        observed = observed_status_waves(
            (name.lower() for name in source.source_columns[file]), template.lower()
        )
        check_status_waves(mapping, cohort, observed)
    frame = source.data.rename(columns=str.lower)
    person = build_person_id(frame, mapping, cohort)
    if person.duplicated().any():
        raise QualityError(f"{cohort}: duplicate person identifier")
    prefixes = join.get("column_prefixes", {})

    def source_values(field: str) -> pd.Series:
        file, separator, column = field.partition(".")
        if not separator:
            column, file = file, "core"
        if file != master:
            column = prefixes.get(file, f"{file}.") + column
        column = column.lower()
        if column not in frame:
            raise InputError(f"{cohort}: required outcome source {field!r} was not read")
        return frame[column]

    def covariate_values(output_name: str, wave: int) -> pd.Series:
        options, spec = covariate_specs[output_name]
        if wave in spec.get("structural_unavailable_waves", []) or wave not in spec.get(
            "waves", waves
        ):
            return pd.Series(pd.NA, index=frame.index, dtype="Float64")
        source_field = spec["source"]
        if "{wave}" in source_field:
            source_field = wave_column(source_field, wave)
        values = source_values(source_field)
        transform = options["transform"]
        if transform == "numeric":
            return pd.to_numeric(values, errors="coerce").astype("Float64")
        if transform == "sex_1_2_to_0_1":
            numeric = pd.to_numeric(values, errors="coerce")
            return numeric.map({1: 0, 2: 1}).astype("Float64")
        if transform == "sex_2_is_female":
            numeric = pd.to_numeric(values, errors="coerce")
            result = pd.Series(pd.NA, index=values.index, dtype="boolean")
            valid = numeric.notna()
            result.loc[valid] = numeric.loc[valid].eq(2)
            return result
        if transform == "education_legacy_3level":
            numeric = pd.to_numeric(values, errors="coerce")
            recode = {1: 1, 2: 2, 3: 2, 4: 3, 5: 3} if cohort == "HRS" else {1: 1, 2: 2, 3: 3}
            return numeric.map(recode).astype("Float64")
        if transform == "education_klosa_3level":
            numeric = pd.to_numeric(values, errors="coerce")
            return numeric.map({1: 0, 2: 0, 3: 1, 4: 1, 5: 2, 6: 2, 7: 2, 8: 2, 9: 2}).astype(
                "Float64"
            )
        if transform == "bounded_numeric":
            numeric = pd.to_numeric(values, errors="coerce")
            valid_range = options.get("valid_range")
            if not isinstance(valid_range, list) or len(valid_range) != 2:
                raise ConfigError(
                    f"legacy_person_covariates.{output_name}.valid_range needs two bounds"
                )
            lower, upper = valid_range
            return numeric.where(numeric.between(lower, upper)).astype("Float64")
        if transform == "binary_01":
            numeric = pd.to_numeric(values, errors="coerce")
            return numeric.where(numeric.isin([0, 1])).astype("Float64")
        if transform == "klosa_partnered":
            numeric = pd.to_numeric(values, errors="coerce")
            return numeric.map({1: 1, 3: 1, 4: 0, 5: 0, 7: 0, 8: 0}).astype("Float64")
        if transform == "log2_nonnegative":
            numeric = pd.to_numeric(values, errors="coerce").where(lambda series: series.ge(0))
            return np.log2(1 + numeric).astype("Float64")
        raise ConfigError(f"legacy_person_covariates.{output_name}.transform is unsupported")

    a1_design = None
    if include_a1_design:
        a1_design = select_survey_design(frame, mapping, cohort, analysis_wave=1)
        respondent = pd.to_numeric(frame["r1iwstat"], errors="coerce").eq(1).fillna(False)
        required_fields = pd.DataFrame(
            {
                "ed": frame["raw_w1.ed"],
                "stratum": a1_design.stratum,
                "weight": a1_design.survey_weight,
            },
            index=frame.index,
        )
        if required_fields.loc[respondent].isna().any().any():
            raise QualityError("A1_v1 KLoSA: W1 respondent design fields cannot be missing")
        if not a1_design.survey_weight.loc[respondent].gt(0).all():
            raise QualityError("A1_v1 KLoSA: W1 respondent weights must be positive")
        if not np.allclose(
            a1_design.survey_weight.loc[respondent].astype(float),
            pd.to_numeric(frame.loc[respondent, "raw_w1.w01wgt_c"], errors="coerce"),
            rtol=1e-6,
        ):
            raise QualityError("A1_v1 KLoSA: harmonized and raw W1 weights do not match")
        psu_counts = (
            pd.DataFrame(
                {"stratum": a1_design.stratum.loc[respondent], "psu": a1_design.psu.loc[respondent]}
            )
            .dropna()
            .drop_duplicates()
            .groupby("stratum")["psu"]
            .nunique()
        )
        if psu_counts.empty or psu_counts.lt(2).any():
            raise QualityError("A1_v1 KLoSA: every W1 stratum needs at least two PSUs")
        a1_design = a1_design.__class__(
            a1_design.survey_weight,
            a1_design.weight_variable,
            a1_design.stratum,
            a1_design.psu,
            a1_design.eligible & respondent,
            a1_design.singleton_psu,
        )

    mortality, status_wide = _mortality(frame, mapping, cohort, death_spec, source_values)
    weighted_waves = _b_v1_weight_waves(mapping, cohort, waves)
    blocks = []
    for wave in waves:
        columns: dict[str, Any] = {"cohort": cohort, "person_id": person, "wave": wave}
        if profile == "B_v1" and outcomes is None:
            year_result = resolve_survey_year(frame, mapping, cohort, wave)
            columns["year"] = year_result.values
            country_spec = _cohort_spec(variables.get("country", {}), cohort)
            if country_spec.get("source"):
                columns["country"] = source_values(country_spec["source"])
            key_frame = frame.assign(entry_wave=wave, onset_wave=wave)
            columns["household_id"] = select_cluster_key(key_frame, mapping, cohort)
            if wave in weighted_waves:
                design = select_survey_design(key_frame, mapping, cohort)
                columns["survey_weight"] = design.survey_weight
                columns["weight_variable"] = design.weight_variable
                columns["stratum"] = design.stratum
                columns["psu"] = design.psu
                columns["singleton_psu"] = design.singleton_psu
        for output_name in covariate_specs:
            columns[output_name] = covariate_values(output_name, wave)
        if a1_design is not None:
            columns["stratum"] = a1_design.stratum
            columns["psu"] = a1_design.psu
            columns["survey_eligible"] = a1_design.eligible
        if a1_interview_spec is not None:
            date_result = construct_interview_date(frame, mapping, cohort, wave)
            columns["interview_date"] = date_result.values
            columns["interview_date__missing_reason"] = date_result.missing_reason
            if wave == 1:
                columns["baseline_date"] = construct_interview_date(
                    frame, mapping, cohort, wave, baseline=True
                ).values
            coverage.append(
                _coverage(
                    cohort,
                    wave,
                    "interview_date",
                    "mapped",
                    [
                        wave_column(a1_interview_spec["year"], wave),
                        wave_column(a1_interview_spec["month"], wave),
                    ],
                )
            )
        for name, spec, status, field in wave_outcomes[wave]:
            if status == "pending_review":
                continue
            if status == "mapped":
                assert field is not None
                result = _derive_outcome(name, available[name], spec, source_values(field))
            else:
                result = structural_unavailable(frame.index, status)
            legacy_history = spec.get("legacy_binary_rule") == "compare_one_on_response"
            columns[name] = result.value.astype("Float64" if legacy_history else "Int64")
            columns[f"{name}__missing_reason"] = result.missing_reason
            columns[f"{name}__warning"] = result.warning_mask
            if name in _COUNTS:
                columns[_COUNTS[name]] = derive_any_limitation(result.value)
        heart_spec = _cohort_spec(available.get("heart_disease", {}), cohort)
        alternate_name = heart_spec.get("combine_with")
        if alternate_name and "heart_disease" in columns and alternate_name in columns:
            if heart_spec.get("combine_rule") != "positive_if_any_one_else_primary":
                raise ConfigError(
                    f"variables.heart_disease.cohorts.{cohort}.combine_rule is unsupported"
                )
            primary = columns["heart_disease"]
            alternate = columns[alternate_name]
            positive = primary.eq(1).fillna(False) | alternate.eq(1).fillna(False)
            columns["heart_disease"] = primary.mask(positive, 1).astype("Int64")
            columns["heart_disease__missing_reason"] = columns[
                "heart_disease__missing_reason"
            ].mask(positive, pd.NA)
            columns["heart_disease__warning"] = (
                columns["heart_disease__warning"]
                | columns[f"{alternate_name}__warning"]
                | primary.isna()
                | alternate.isna()
            ).astype("boolean")
        if "death" in selected:
            columns.update(mortality)
            if wave in status_wide:
                columns["wave_interview_status"] = status_wide[wave]
                coverage.append(
                    _coverage(
                        cohort,
                        wave,
                        "wave_interview_status",
                        "mapped",
                        wave_column(death_spec["source"], wave),
                    )
                )
            if wave in status_wide:
                long_status = pd.DataFrame({"wave": wave, "status": status_wide[wave]})
                columns["post_death_response"] = post_death_response_mask(
                    long_status, mortality["death_wave"], death_spec.get("respondent_codes", [1])
                )
            elif "death_wave" in mortality:
                columns["post_death_response"] = pd.Series(
                    pd.NA, index=frame.index, dtype="boolean"
                )
            if wave in status_wide:
                death_status, death_source = "mapped", wave_column(death_spec["source"], wave)
            elif "death_date" in mortality:
                death_status, death_source = "mapped", death_spec["source"]
            elif death_structural:
                death_status, death_source = "structural_unavailable", None
            else:
                death_status, death_source = "pending_review", None
            coverage.append(_coverage(cohort, wave, "death", death_status, death_source))
        blocks.append(pd.DataFrame(columns, index=frame.index))
    data = pd.concat(blocks, ignore_index=True)
    coverage_table = pd.DataFrame(coverage, columns=_COVERAGE_COLUMNS)
    person_table = model_intervals = None
    if profile == "B_v1" and outcomes is None:
        person_table, model_intervals = build_b_sequence_tables(data)
    return HarmonizedCohort(
        data,
        coverage_table,
        profile,
        check(data, cfg, coverage_table),
        person_table,
        model_intervals,
    )


def _b_v1_weight_waves(mapping: dict[str, Any], cohort: str, waves: list[int]) -> list[int]:
    """Return waves with survey weights, excluding status-only waves."""
    weight = _cohort_spec(mapping["variables"].get("person_weight", {}), cohort)
    unavailable = set(weight.get("structural_unavailable_waves", []))
    return [wave for wave in waves if wave not in unavailable]


def _b_v1_design_sources(
    mapping: dict[str, Any], cohort: str, waves: list[int], master: str
) -> tuple[list[str], list[str]]:
    """Return required source columns and candidates resolved by the survey selectors."""
    fields: set[str] = set()
    candidates: set[str] = set()

    def source_column(template: str, wave: int) -> str:
        name = wave_column(template.replace("{entry_wave}", "{wave}"), wave)
        return name if "." in name else f"{master}.{name}"

    weighted_waves = _b_v1_weight_waves(mapping, cohort, waves)
    weight = (mapping.get("weight") or {}).get(cohort, {})
    overrides = weight.get("wave_overrides", {})
    for wave in weighted_waves:
        override = overrides.get(str(wave), overrides.get(wave))
        if override is None:
            if weight.get("source"):
                fields.add(source_column(weight["source"], wave))
        elif override.get("when_present"):
            candidates.add(source_column(override["source"], wave))
            candidates.add(source_column(weight["source"], wave))
        else:
            fields.add(source_column(override["source"], wave))

    country = _cohort_spec(mapping["variables"].get("country", {}), cohort)
    if country.get("source"):
        fields.add(source_column(country["source"], waves[0]))

    profile_design = (mapping.get("design") or {}).get(cohort, {})
    profile_cluster = (mapping.get("cluster_key") or {}).get(cohort, {})
    for section, source_waves in ((profile_design, weighted_waves), (profile_cluster, waves)):
        for key in ("stratum", "psu", "key", "default"):
            expression = section.get(key)
            if not isinstance(expression, str):
                continue
            terms = (
                expression[7:-1].split(",") if expression.startswith("concat(") else [expression]
            )
            for term in terms:
                term = term.strip().strip("'\"")
                if term in {"cohort", "wave", "entry_wave", "selected_household_id", "|", ":"}:
                    continue
                fields.update(source_column(term, wave) for wave in source_waves)
        for candidate in section.get("household_candidates", []):
            candidates.update(source_column(candidate, wave) for wave in source_waves)

    if not fields:
        raise ConfigError(f"B_v1 design sources are not configured for {cohort}")
    return sorted(fields), sorted(candidates - fields)


def _b_v1_year_sources(
    mapping: dict[str, Any], cohort: str, waves: list[int], master: str
) -> list[str]:
    """Return optional reported-year columns for the B fallback rule."""
    year_spec = ((mapping.get("survey_year") or {}).get("cohorts") or {}).get(cohort, {})
    return sorted(
        {
            f"{master}.{wave_column(candidate, wave)}"
            for candidate in year_spec.get("candidates") or []
            for wave in waves
        }
    )


def _cohort_spec(variable, cohort):
    return variable.get("cohorts", {}).get(cohort, {})


def _coverage(cohort, wave, name, status, source, structural=()):
    return {
        "cohort": cohort,
        "wave": wave,
        "variable": name,
        "status": status,
        "source_column": ", ".join(source) if isinstance(source, list) else source,
        "structural_unavailable_waves": tuple(structural),
    }


def _derive_outcome(name, variable, spec, values) -> OutcomeColumn:
    options = {
        "missing": spec.get("missing", variable.get("missing")),
        "variable_name": name,
        "allow_negative": resolve_allow_negative(variable, spec),
        "legacy_missing": spec.get("legacy_missing"),
    }
    if name in _COUNTS:
        return apply_count_range(
            values,
            None,
            spec.get("valid_range", variable.get("valid_range")),
            warn_values=spec.get("warn_values", ()),
            **options,
        )
    return apply_binary(values, legacy_binary_rule=spec.get("legacy_binary_rule"), **options)


def _prepare_death(variable, status_spec, mapping, cohort, profile, explicit, master):
    """Return death spec, read specs, and status type for coverage reporting."""
    try:
        if variable is None and profile == "standard":
            raise PendingReviewError(
                f"{profile}: variables.death.cohorts.{cohort} awaits a reviewed mortality rule"
            )
        variable = variable if variable is not None else {}
        spec = _cohort_spec(variable, cohort)
        if not spec and profile == "A1_v1":
            if explicit:
                raise PendingReviewError(
                    f"{profile}: variables.death.cohorts.{cohort} is outside the configured mortality scope"
                )
            return {}, {}, "structural"
        uses_date = "date_constructor" in spec
        require_reviewed(
            variable, cohort, profile, variable_name="death", require_death_codes=not uses_date
        )
    except PendingReviewError:
        if explicit:
            raise
        return {}, {}, "pending"

    read_specs = {}
    if uses_date:
        if spec["date_constructor"] != "to_datetime_coerce":
            raise ConfigError(f"variables.death.cohorts.{cohort}.date_constructor is unsupported")
        date_sources = spec.get("source")
        if (
            not isinstance(date_sources, list)
            or len(date_sources) != 4
            or not all(isinstance(field, str) for field in date_sources)
        ):
            raise ConfigError(
                f"variables.death.cohorts.{cohort}.source requires EOL and core year/month pairs"
            )
        if spec.get("event_after_baseline"):
            interview = mapping.get("interview_date", {}).get(cohort)
            if not interview:
                raise ConfigError(f"interview_date.{cohort} is required for baseline mortality")
            baseline_sources = [wave_column(interview[key], 1) for key in ("year", "month")]
            read_specs["mortality_baseline"] = {
                "cohorts": {cohort: {"source": [f"{master}.{field}" for field in baseline_sources]}}
            }
    else:
        if not isinstance(spec.get("source"), str):
            raise ConfigError(f"variables.death.cohorts.{cohort}.source requires one status column")
        spec = {**spec, "waves": spec.get("waves", status_spec.get("waves", []))}
        if not spec["waves"]:
            raise ConfigError(f"variables.death.cohorts.{cohort}.waves is not configured")
    read_specs["death"] = {"cohorts": {cohort: spec}}
    return spec, read_specs, None


def _mortality(
    frame: pd.DataFrame,
    mapping: dict[str, Any],
    cohort: str,
    spec: dict[str, Any],
    source_values: Callable[[str], pd.Series],
) -> tuple[dict[str, Any], pd.DataFrame]:
    if not spec:
        return {}, pd.DataFrame(index=frame.index)
    if "date_constructor" in spec:
        eol_year, eol_month, core_year, core_month = map(source_values, spec["source"])
        day = spec.get("day", 15)
        eol = make_death_date(eol_year, eol_month, day=day)
        core = make_death_date(core_year, core_month, day=day)
        result = resolve_death_date(core.value, eol.value, spec["date_precedence"])
        values = {"death_date": result.date, "death_date_source": result.date_source}
        if spec.get("retain_date_conflict"):
            values["death_date_conflict"] = result.date_conflict
        if spec.get("event_after_baseline"):
            baseline = construct_interview_date(frame, mapping, cohort, 1, baseline=True)
            values["death_event"] = event_after_baseline_mask(result.date, baseline.values)
        return values, pd.DataFrame(index=frame.index)

    waves = spec["waves"]
    status = pd.DataFrame(
        {wave: source_values(wave_column(spec["source"], wave)) for wave in waves}
    )
    return {
        "death_wave": derive_death_wave(status, waves, spec["death_codes"]),
        "death_followup_end_wave": death_followup_end_wave(spec, waves),
    }, status
