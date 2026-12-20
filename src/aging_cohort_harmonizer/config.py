"""Loading, validating, and merging harmonization configuration."""

from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from aging_cohort_harmonizer.errors import ConfigError

_ENVIRONMENT_VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")


def load_config(
    path: str | Path,
    schema_path: str | Path | None = None,
    mapping_path: str | Path | None = None,
    profile: str = "standard",
) -> dict[str, Any]:
    """Load a local YAML config, validate its schema, and resolve local paths.

    Parameters
    ----------
    path
        Path to the ignored local configuration YAML file.
    schema_path
        Optional JSON Schema path. The package schema is used by default.
    mapping_path
        Optional mapping YAML path. If provided, its selected profile is merged
        and returned under the ``mapping`` key with its name under ``profile``.
    profile
        Mapping profile to apply when ``mapping_path`` is provided.

    Returns
    -------
    dict[str, Any]
        Validated configuration with file and output paths resolved absolutely.

    Raises
    ------
    ConfigError
        If YAML parsing, schema validation, or environment path expansion fails.
    """
    config_path = Path(path).expanduser().resolve()
    try:
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ConfigError(f"Cannot read config file {config_path}: {error}") from error
    except yaml.YAMLError as error:
        raise ConfigError(f"Invalid YAML in {config_path}: {error}") from error

    if not isinstance(config, dict):
        raise ConfigError(f"Config root must be a mapping: {config_path}")

    schema_file = (
        Path(schema_path)
        if schema_path
        else Path(__file__).parent / "schemas" / "local_config.schema.json"
    )
    try:
        schema_text = schema_file.read_text(encoding="utf-8")
        schema = (
            yaml.safe_load(schema_text)
            if schema_file.suffix.lower() in {".yaml", ".yml"}
            else json.loads(schema_text)
        )
    except (OSError, yaml.YAMLError, ValueError) as error:
        raise ConfigError(f"Cannot load config schema {schema_file}: {error}") from error

    validation_errors = sorted(
        Draft202012Validator(schema).iter_errors(config),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )
    if validation_errors:
        error = validation_errors[0]
        path_parts = list(error.absolute_path)
        if error.validator == "required" and isinstance(error.instance, dict):
            missing = next(field for field in error.validator_value if field not in error.instance)
            path_parts.append(missing)
        field_path = ".".join(str(part) for part in path_parts) or "<root>"
        raise ConfigError(f"Invalid config field {field_path}: {error.message}")

    resolved = _resolve_config_paths(config, config_path.parent)
    configured_mapping_path = mapping_path or resolved.get("mapping_file")
    if configured_mapping_path is not None:
        mapping_file = Path(configured_mapping_path).expanduser().resolve()
        try:
            mapping_document = yaml.safe_load(mapping_file.read_text(encoding="utf-8"))
        except OSError as error:
            raise ConfigError(f"Cannot read mapping file {mapping_file}: {error}") from error
        except yaml.YAMLError as error:
            raise ConfigError(f"Invalid YAML in mapping file {mapping_file}: {error}") from error
        resolved["mapping"] = merge_profile(mapping_document, profile)
        resolved["profile"] = profile
    return resolved


def merge_profile(mapping: dict[str, Any], profile: str) -> dict[str, Any]:
    """Apply one profile overlay to a mapping using the documented merge rules.

    Parameters
    ----------
    mapping
        Mapping document containing standard definitions and optional profiles.
    profile
        Profile name such as ``standard``, ``B_v1``, or ``A1_v1``.

    Returns
    -------
    dict[str, Any]
        A merged copy. Lists replace prior lists, explicit nulls replace values,
        and ``trim`` is replaced as a profile-level scalar configuration.

    Raises
    ------
    ConfigError
        If the requested profile is absent or malformed.
    """
    if not isinstance(mapping, dict):
        raise ConfigError("Mapping root must be a mapping")

    profiles = mapping.get("profiles", {})
    if profiles is None:
        profiles = {}
    if not isinstance(profiles, dict):
        raise ConfigError("Mapping field profiles must be a mapping")
    if profile != "standard" and profile not in profiles:
        raise ConfigError(f"Mapping profile '{profile}' is not defined")

    _validate_mapping(mapping)
    base = {key: value for key, value in mapping.items() if key != "profiles"}
    overlay = profiles.get(profile, {})
    if not isinstance(overlay, dict):
        raise ConfigError(f"Mapping profile '{profile}' must be a mapping")
    merged = _deep_merge(base, overlay)
    _validate_mapping(merged)
    return merged


def _resolve_config_paths(value: Any, base_directory: Path, key: str | None = None) -> Any:
    """Resolve configured path fields without rewriting other string values."""
    if isinstance(value, dict):
        return {
            child_key: _resolve_config_paths(child, base_directory, child_key)
            for child_key, child in value.items()
        }
    if isinstance(value, list):
        return [_resolve_config_paths(item, base_directory, key) for item in value]
    if key not in {"path", "directory", "mapping_file"} or not isinstance(value, str):
        return value

    expanded = os.path.expandvars(value)
    unresolved = _ENVIRONMENT_VARIABLE.search(expanded)
    if unresolved:
        variable = unresolved.group(1) or unresolved.group(2)
        raise ConfigError(f"Unresolved environment variable '{variable}' in path field '{key}'")
    candidate = Path(os.path.expanduser(expanded))
    if not candidate.is_absolute():
        candidate = base_directory / candidate
    return str(candidate.resolve())


def _deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge dictionaries while replacing lists and scalar values."""
    result = copy.deepcopy(base)
    for key, value in overlay.items():
        if key == "trim":
            result[key] = copy.deepcopy(value)
        elif isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _validate_mapping(mapping: dict[str, Any]) -> None:
    """Validate mapping variables and profile overrides against the package schema."""
    schema_path = Path(__file__).parent / "schemas" / "mapping.schema.json"
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ConfigError(f"Cannot load mapping schema {schema_path}: {error}") from error
    errors = sorted(
        Draft202012Validator(schema).iter_errors(mapping),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )
    if errors:
        error = errors[0]
        field_path = ".".join(str(part) for part in error.absolute_path) or "<root>"
        raise ConfigError(f"Invalid mapping field {field_path}: {error.message}")
    _validate_negative_range_permissions(mapping)


def _validate_negative_range_permissions(mapping: dict[str, Any]) -> None:
    """Require explicit permission for mappings whose valid range includes negatives."""
    for variable_name, variable in mapping["variables"].items():
        cohorts = variable.get("cohorts", {})
        if not cohorts:
            _require_negative_permission(
                variable.get("valid_range"),
                resolve_allow_negative(variable),
                f"variables.{variable_name}",
            )
        for cohort_name, cohort_spec in cohorts.items():
            _require_negative_permission(
                cohort_spec.get("valid_range", variable.get("valid_range")),
                resolve_allow_negative(variable, cohort_spec),
                f"variables.{variable_name}.cohorts.{cohort_name}",
            )


def resolve_allow_negative(
    variable_spec: dict[str, Any],
    cohort_spec: dict[str, Any] | None = None,
) -> bool:
    """Resolve negative-value permission with cohort-level override precedence.

    Parameters
    ----------
    variable_spec
        Mapping entry for one harmonized variable.
    cohort_spec
        Optional mapping entry for one cohort. If it defines ``allow_negative``,
        that value takes precedence over the variable-level default.

    Returns
    -------
    bool
        The effective negative-value permission for the variable and cohort.
    """
    variable_default = variable_spec.get("allow_negative", False)
    if cohort_spec is None:
        return variable_default
    return cohort_spec.get("allow_negative", variable_default)


def _require_negative_permission(
    valid_range: Any,
    allow_negative: bool,
    field_path: str,
) -> None:
    """Reject a negative valid-range lower bound without explicit permission."""
    if (
        isinstance(valid_range, (list, tuple))
        and len(valid_range) == 2
        and isinstance(valid_range[0], (int, float))
        and not isinstance(valid_range[0], bool)
        and valid_range[0] < 0
        and not allow_negative
    ):
        raise ConfigError(
            f"Invalid mapping field {field_path}.allow_negative: "
            "must be true when valid_range includes negative values"
        )
