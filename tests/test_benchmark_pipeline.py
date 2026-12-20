"""Synthetic tests for local benchmark scope selection."""

import pytest

from validation.benchmark_pipeline import select_cohorts


def test_select_cohorts_keeps_only_requested_cohort():
    config = {"cohorts": {"HRS": {"files": {}}, "ELSA": {"files": {}}}}

    selected = select_cohorts(config, "ELSA")

    assert selected["cohorts"] == {"ELSA": {"files": {}}}
    assert config["cohorts"].keys() == {"HRS", "ELSA"}


def test_select_cohorts_rejects_unknown_cohort():
    with pytest.raises(ValueError, match="Configured cohorts: ELSA, HRS"):
        select_cohorts({"cohorts": {"HRS": {}, "ELSA": {}}}, "SHARE")
