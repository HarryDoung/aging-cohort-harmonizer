"""Construct B_v1 person-level sequence and follow-up input tables."""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
import pandas as pd

from aging_cohort_harmonizer.errors import ConfigError, QualityError

_REQUIRED_COLUMNS = {
    "cohort",
    "person_id",
    "wave",
    "year",
    "wave_interview_status",
    "diabetes_self_report",
    "heart_disease",
    "stroke",
    "age",
    "sex",
    "education",
    "body_mass_index",
    "smoking",
    "hypertension",
    "adl_count",
    "death_wave",
    "death_followup_end_wave",
    "household_id",
    "survey_weight",
    "weight_variable",
    "stratum",
    "psu",
}

_PERSON_COLUMNS = [
    "cohort",
    "id",
    "group",
    "subgroup",
    "onset_wave",
    "onset_year",
    "onset_age",
    "first_disease",
    "entry_wave",
    "first_disease_onset_wave",
    "entry_dm",
    "entry_hd",
    "entry_st",
    "first_disease_history",
    "incident_eligible_original",
    "incident_eligible_common",
    "first_disease_prevalent_at_entry",
    "first_disease_duration_years",
    "first_report_gap_years",
    "sex",
    "education",
    "covariate_wave",
    "bmi_source_wave",
    "hypertension_pre_onset",
    "bmi_pre_onset",
    "smoking_pre_onset",
    "household_id",
    "country",
    "adl_at_onset",
    "death_wave",
    "adl_event_wave",
    "event_adl",
    "event_death",
    "last_wave_observed",
    "death_followup_end_wave",
    "dm_onset_wave",
    "hd_onset_wave",
    "st_onset_wave",
    "survey_weight",
    "weight_variable",
    "stratum",
    "psu",
    "singleton_psu",
]
_INTERVAL_COLUMNS = [
    "cohort",
    "id",
    "group",
    "interval",
    "wave",
    "year",
    "interval_years",
    "iwstat",
    "adl_available_wave",
    "adl_followup_valid",
    "adl_state",
    "event_adl",
    "event_death",
    "event_adl_or_death",
]


def build_b_sequence_tables(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build B-compatible person-level and person-interval tables.

    The input must be one row per person and configured wave and include the
    mapped B_v1 fields. The implementation mirrors the cohort screening and
    interval construction in ``build_cmm_sequence_analysis.py``. It performs
    no model fitting and emits data only for ordered, age-eligible sequences.

    Parameters
    ----------
    frame
        Combined B_v1 harmonized person-wave table.

    Returns
    -------
    tuple[pandas.DataFrame, pandas.DataFrame]
        B model person table and post-onset interval table.

    Raises
    ------
    ConfigError
        If the input is missing fields required by the B_v1 mapping.
    QualityError
        If person-wave keys are duplicated or wave/year values are invalid.
    """
    missing = sorted(_REQUIRED_COLUMNS.difference(frame.columns))
    if missing:
        raise ConfigError(f"B_v1 sequence input is missing columns: {missing}")
    if frame.duplicated(["cohort", "person_id", "wave"]).any():
        raise QualityError("B_v1 sequence input has duplicate cohort-person-wave keys")

    person_rows: list[dict[str, object]] = []
    interval_rows: list[dict[str, object]] = []
    for (cohort, person_id), records in frame.groupby(
        ["cohort", "person_id"], sort=False, dropna=False
    ):
        rows = records.sort_values("wave", kind="stable")
        waves = pd.to_numeric(rows["wave"], errors="coerce").to_numpy(float)
        years = pd.to_numeric(rows["year"], errors="coerce").to_numpy(float)
        status = pd.to_numeric(rows["wave_interview_status"], errors="coerce").to_numpy(float)
        if (
            not np.isfinite(waves).all()
            or not np.equal(waves, np.floor(waves)).all()
            or not np.isfinite(years).all()
        ):
            raise QualityError(f"{cohort}: B_v1 sequence waves and years must be valid numbers")
        if len(set(waves.tolist())) != len(waves):
            raise QualityError(f"{cohort}: B_v1 sequence waves must be unique per person")

        responded = status == 1
        diabetes = _numeric(rows, "diabetes_self_report")
        heart = _numeric(rows, "heart_disease")
        stroke = _numeric(rows, "stroke")
        adl = _numeric(rows, "adl_count")
        diabetes_first = _first_true((diabetes == 1) & responded)
        heart_first = _first_true((heart == 1) & responded)
        stroke_first = _first_true((stroke == 1) & responded)
        cvd_first = min(heart_first, stroke_first)
        if not responded.any() or not np.isfinite(diabetes_first) or not np.isfinite(cvd_first):
            continue

        entry_index = int(np.flatnonzero(responded)[0])
        onset_index = int(max(diabetes_first, cvd_first))
        first_index = int(min(diabetes_first, cvd_first))
        same_wave = diabetes_first == cvd_first
        first_is_diabetes = diabetes_first < cvd_first
        group = (
            "DM->CVD"
            if first_is_diabetes
            else "CVD->DM"
            if diabetes_first > cvd_first
            else "DM+CVD at entry (order unknown)"
            if onset_index == entry_index
            else "DM+CVD same wave"
        )
        onset_age = _number_at(rows, "age", onset_index)
        if not np.isfinite(onset_age) or onset_age < 50:
            continue

        first_status = (
            diabetes[entry_index]
            if first_is_diabetes
            else 0
            if heart[entry_index] == 0 and stroke[entry_index] == 0
            else np.nan
        )
        disease_history = (
            "unordered"
            if same_wave
            else "prevalent_at_entry"
            if first_index == entry_index
            else "incident"
            if first_status == 0
            else "entry_status_unknown"
        )
        common_entry_values = [diabetes[entry_index], heart[entry_index], stroke[entry_index]]
        incident_common = disease_history == "incident" and all(
            value == 0 for value in common_entry_values
        )

        prior_indices = np.flatnonzero(responded & (np.arange(len(rows)) < onset_index))
        covariate_index = int(prior_indices[-1]) if len(prior_indices) else -1
        bmi_index = covariate_index
        bmi = _numeric(rows, "body_mass_index")
        if cohort == "ELSA":
            earlier_bmi = np.flatnonzero(
                responded & (np.arange(len(rows)) < onset_index) & np.isfinite(bmi)
            )
            bmi_index = int(earlier_bmi[-1]) if len(earlier_bmi) else -1

        onset_wave = int(waves[onset_index])
        entry_wave = int(waves[entry_index])
        first_wave = int(waves[first_index])
        person_key = str(person_id)
        if "|" in person_key:
            prefix, raw_id = person_key.split("|", 1)
            if prefix != cohort:
                raise QualityError(f"{cohort}: person_id has a mismatched cohort prefix")
        else:
            raw_id = person_key
        first_disease = "DM" if first_is_diabetes else "HD" if heart_first < stroke_first else "ST"
        duration = years[onset_index] - years[first_index]
        first_duration = duration if disease_history == "incident" else np.nan
        death_wave = _first_numeric(rows["death_wave"])
        death_followup_end = _first_numeric(rows["death_followup_end_wave"])
        event_death = np.isfinite(death_wave) and death_wave > onset_wave
        adl_onset = adl[onset_index]

        # B only searches for incident ADL after a zero ADL count at onset.
        adl_event_index = -1
        death_index = next(
            (
                index
                for index, wave in enumerate(waves)
                if np.isfinite(death_wave) and wave == death_wave
            ),
            len(waves),
        )
        if adl_onset == 0:
            event_candidates = np.flatnonzero(
                responded
                & (adl >= 1)
                & (np.arange(len(rows)) > onset_index)
                & (np.arange(len(rows)) < death_index)
            )
            if len(event_candidates):
                adl_event_index = int(event_candidates[0])

        person_row = {
            "cohort": cohort,
            "id": raw_id,
            "group": group,
            "subgroup": _subgroup(diabetes_first, heart_first, stroke_first),
            "onset_wave": onset_wave,
            "onset_year": years[onset_index],
            "onset_age": onset_age,
            "first_disease": first_disease,
            "entry_wave": entry_wave,
            "first_disease_onset_wave": first_wave,
            "entry_dm": common_entry_values[0],
            "entry_hd": common_entry_values[1],
            "entry_st": common_entry_values[2],
            "first_disease_history": disease_history,
            "incident_eligible_original": int(disease_history == "incident"),
            "incident_eligible_common": int(incident_common),
            "first_disease_prevalent_at_entry": {
                "incident": 0,
                "prevalent_at_entry": 1,
            }.get(disease_history),
            "first_disease_duration_years": first_duration,
            "first_report_gap_years": duration,
            "sex": _number_at(rows, "sex", entry_index),
            "education": _number_at(rows, "education", entry_index),
            "covariate_wave": int(waves[covariate_index]) if covariate_index >= 0 else np.nan,
            "bmi_source_wave": int(waves[bmi_index])
            if bmi_index >= 0 and np.isfinite(bmi[bmi_index])
            else np.nan,
            "hypertension_pre_onset": _number_at(rows, "hypertension", covariate_index)
            if covariate_index >= 0
            else np.nan,
            "bmi_pre_onset": _number_at(rows, "body_mass_index", bmi_index)
            if bmi_index >= 0
            else np.nan,
            "smoking_pre_onset": _number_at(rows, "smoking", covariate_index)
            if covariate_index >= 0
            else np.nan,
            "household_id": _raw_at(rows, "household_id", entry_index),
            "country": _number_at(rows, "country", entry_index) if "country" in rows else np.nan,
            "adl_at_onset": adl_onset,
            "death_wave": death_wave,
            "adl_event_wave": int(waves[adl_event_index]) if adl_event_index >= 0 else np.nan,
            "event_adl": int(adl_event_index >= 0),
            "event_death": int(event_death),
            "last_wave_observed": int(waves[np.flatnonzero(responded)[-1]]),
            "death_followup_end_wave": death_followup_end,
            "dm_onset_wave": int(waves[int(diabetes_first)]),
            "hd_onset_wave": int(waves[int(heart_first)]) if np.isfinite(heart_first) else np.nan,
            "st_onset_wave": int(waves[int(stroke_first)]) if np.isfinite(stroke_first) else np.nan,
        }
        person_row.update(_design_at(rows, onset_index))
        person_rows.append(person_row)

        previous_year = years[onset_index]
        adl_censored = False
        for index in range(onset_index + 1, len(rows)):
            if index > death_index:
                break
            is_death_row = index == death_index
            structurally_absent = (
                _reason_at(rows, "adl_count__missing_reason", index) == "structural_unavailable"
            )
            if (
                not is_death_row
                and not structurally_absent
                and status[index] != 10
                and (not responded[index] or not np.isfinite(adl[index]))
            ):
                adl_censored = True
            if not (responded[index] or is_death_row):
                continue
            death_event = bool(is_death_row)
            adl_event = index == adl_event_index
            interval_row = {
                "cohort": cohort,
                "id": raw_id,
                "group": group,
                "interval": index - onset_index,
                "wave": int(waves[index]),
                "year": years[index],
                "interval_years": years[index] - previous_year,
                "iwstat": status[index],
                "adl_available_wave": not structurally_absent,
                "adl_followup_valid": not adl_censored,
                "adl_state": adl[index] if responded[index] else np.nan,
                "event_adl": int(adl_event),
                "event_death": int(death_event),
                "event_adl_or_death": int(adl_event or death_event),
            }
            interval_rows.append(interval_row)
            if death_event:
                break
            previous_year = years[index]

    return (
        pd.DataFrame(person_rows, columns=_PERSON_COLUMNS),
        pd.DataFrame(interval_rows, columns=_INTERVAL_COLUMNS),
    )


def _numeric(frame: pd.DataFrame, column: str) -> np.ndarray:
    return pd.to_numeric(frame[column], errors="coerce").to_numpy(float)


def _number_at(frame: pd.DataFrame, column: str, index: int) -> float:
    return float(pd.to_numeric(pd.Series([frame.iloc[index][column]]), errors="coerce").iloc[0])


def _raw_at(frame: pd.DataFrame, column: str, index: int) -> object:
    if index < 0:
        return pd.NA
    value = frame.iloc[index][column]
    return value if pd.notna(value) else pd.NA


def _first_true(values: Iterable[bool]) -> float:
    matches = np.flatnonzero(np.asarray(list(values), dtype=bool))
    return float(matches[0]) if len(matches) else np.inf


def _first_numeric(values: pd.Series) -> float:
    numbers = pd.to_numeric(values, errors="coerce").dropna()
    return float(numbers.iloc[0]) if not numbers.empty else np.nan


def _reason_at(frame: pd.DataFrame, column: str, index: int) -> str | None:
    if column not in frame:
        return None
    value = frame.iloc[index][column]
    return str(value) if pd.notna(value) else None


def _design_at(frame: pd.DataFrame, index: int) -> dict[str, object]:
    fields = ("survey_weight", "weight_variable", "stratum", "psu", "singleton_psu")
    return {field: frame.iloc[index][field] for field in fields if field in frame}


def _subgroup(diabetes: float, heart: float, stroke: float) -> str:
    if diabetes < heart and diabetes < stroke:
        if heart < stroke:
            return "DM->HD"
        if stroke < heart:
            return "DM->ST"
        return "DM->HD+ST same wave"
    if heart < diabetes and heart < stroke:
        return "HD->DM"
    if stroke < diabetes and stroke < heart:
        return "ST->DM"
    if heart == stroke and heart < diabetes:
        return "HD+ST same wave->DM"
    return "Other/ambiguous"
