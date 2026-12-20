"""The bundled mapping, including every profile block, must satisfy the schema."""

import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from aging_cohort_harmonizer.config import merge_profile
from aging_cohort_harmonizer.errors import ConfigError

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "aging_cohort_harmonizer"


def test_bundled_mapping_validates_against_schema():
    schema = json.loads((PACKAGE / "schemas" / "mapping.schema.json").read_text(encoding="utf-8"))
    mapping = yaml.safe_load(
        (PACKAGE / "mappings" / "harmonization.yaml").read_text(encoding="utf-8")
    )
    errors = [
        f"{list(error.path)}: {error.message}"
        for error in jsonschema.Draft202012Validator(schema).iter_errors(mapping)
    ]
    assert errors == []


def _mapping_with_covariate(covariate: dict) -> dict:
    return {
        "variables": {"age": {}},
        "profiles": {"legacy": {"legacy_person_covariates": {"age": covariate}}},
    }


def test_profile_covariate_without_mapping_variable_or_source_is_rejected():
    with pytest.raises(ConfigError, match="legacy_person_covariates"):
        merge_profile(_mapping_with_covariate({"transform": "numeric"}), "legacy")


def test_profile_covariate_with_source_only_is_accepted():
    merged = merge_profile(
        _mapping_with_covariate({"source": "r1agey", "transform": "numeric"}), "legacy"
    )
    assert merged["legacy_person_covariates"]["age"]["source"] == "r1agey"
