"""Cohort by wave by variable coverage reports."""

from __future__ import annotations

from collections.abc import Iterable

import pandas as pd

from aging_cohort_harmonizer.errors import InputError

_COLUMNS = [
    "cohort",
    "wave",
    "variable",
    "status",
    "source_column",
    "structural_unavailable_waves",
]


def coverage_matrix(reports: Iterable[pd.DataFrame]) -> pd.DataFrame:
    """Combine cohort coverage records in the stable public column order.

    Parameters
    ----------
    reports
        Cohort coverage tables returned by the pipeline.

    Returns
    -------
    pandas.DataFrame
        Deduplicated cohort-wave-variable coverage records.

    Raises
    ------
    InputError
        If any input table is missing a required coverage field.
    """
    frames = list(reports)
    if not frames:
        return pd.DataFrame(columns=_COLUMNS)
    for frame in frames:
        missing = set(_COLUMNS).difference(frame.columns)
        if missing:
            raise InputError(f"Coverage input is missing required columns {sorted(missing)}")
    return (
        pd.concat([frame[_COLUMNS] for frame in frames], ignore_index=True)
        .drop_duplicates(subset=["cohort", "wave", "variable"], keep="last", ignore_index=True)
        .sort_values(["cohort", "wave", "variable"], kind="stable", ignore_index=True)
    )
