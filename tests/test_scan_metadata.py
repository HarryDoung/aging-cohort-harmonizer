"""Tests for the local metadata scan utility using hand-built fixtures."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pyreadstat
import pytest
import yaml

from aging_cohort_harmonizer.missing import normalize_missing
from aging_cohort_harmonizer.reader import read_cohort
from tools.scan_metadata import _read_stata, _scan_column, _source_fields, scan


def test_source_fields_supports_multiple_static_sources() -> None:
    """Expand a list of scalar source columns into separate file references."""
    variable = {
        "cohorts": {
            "KLoSA": {"source": ["eol.raxyear", "eol.raxmonth"]},
        },
    }

    assert _source_fields(variable, "KLoSA", [1, 2]) == [
        ("eol", "raxyear"),
        ("eol", "raxmonth"),
    ]


def test_scan_column_reports_missing_and_range_codes() -> None:
    """Summarize missing-code kinds and distinct out-of-range values only."""
    frame = pd.DataFrame({"measure": [".a", ".r", "4"]})
    metadata = SimpleNamespace(
        missing_user_values={"measure": ["a", "r"]},
        column_names_to_labels={"measure": "Synthetic measure"},
        variable_value_labels={"measure": {}},
        column_names=["measure"],
    )

    result = _scan_column(frame, "measure", metadata, [0, 3])

    assert result["observed_extended_missing_codes"] == [".a", ".r"]
    assert result["has_other_out_of_range"] is True
    assert result["out_of_range_directions"] == ["above_valid_range"]
    assert result["frequencies_recorded"] is False
    assert _scan_column(frame, "absent", metadata, None) == {
        "source_column": "absent",
        "status": "column_not_found",
    }


def test_read_stata_uses_selected_columns_and_supports_zip(tmp_path) -> None:
    """Read only existing selected columns from plain and zipped Stata files."""
    stata_path = tmp_path / "synthetic.dta"
    pyreadstat.write_dta(
        pd.DataFrame({"measure": [1.0, np.nan], "unused": [5.0, 6.0]}),
        stata_path,
    )

    frame, metadata, available = _read_stata(stata_path, ["measure", "missing_column"], "stata")
    assert list(frame.columns) == ["measure"]
    assert available == {"measure", "unused"}
    assert metadata.column_names

    zip_path = tmp_path / "synthetic.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.write(stata_path, "nested/synthetic.dta")

    zipped_frame, _, zipped_available = _read_stata(zip_path, ["measure"], "stata_zip")
    assert list(zipped_frame.columns) == ["measure"]
    assert zipped_available == {"measure", "unused"}


SYNTHETIC_DIR = Path(__file__).parent / "fixtures" / "synthetic"


@pytest.mark.parametrize("fixture_path", sorted(SYNTHETIC_DIR.glob("*.dta")), ids=lambda p: p.name)
def test_read_stata_is_deterministic_across_repeated_reads(fixture_path: Path) -> None:
    """Check repeatability on synthetic inputs."""
    _, metadata = pyreadstat.read_dta(str(fixture_path), metadataonly=True)
    columns = list(metadata.column_names)

    first, _, _ = _read_stata(fixture_path, columns, "stata")
    second, _, _ = _read_stata(fixture_path, columns, "stata")

    assert list(first.columns) == columns
    pd.testing.assert_frame_equal(first, second, check_exact=True)


def test_read_stata_preserves_tagged_missing_values(monkeypatch: pytest.MonkeyPatch) -> None:
    """Require dictionary output and verify a tagged missing value survives."""
    fixture_path = SYNTHETIC_DIR / "extended_missing.dta"
    read_dta = pyreadstat.read_dta

    # The synthetic fixtures do not reproduce the inconsistent CHARLS reads.
    # Check the read options explicitly to catch a return to pandas output.
    def check_read_options(*args, **kwargs):
        if not kwargs.get("metadataonly"):
            assert kwargs.get("output_format") == "dict", "Stata data reads require dict output"
            assert kwargs.get("user_missing") is True
        return read_dta(*args, **kwargs)

    monkeypatch.setattr(pyreadstat, "read_dta", check_read_options)

    frame, metadata, _ = _read_stata(fixture_path, ["synthetic_id", "x"], "stata")

    assert metadata.missing_user_values["x"] == ["d"]
    assert frame["x"].iloc[1] == "d"
    assert frame["x"].iloc[0] == 1
    assert frame["x"].iloc[2] == 0
    assert frame["x"].notna().all()


@pytest.mark.parametrize(
    ("cohort_options", "expected_range"),
    [({}, [0, 1]), ({"valid_range": [0, 2]}, [0, 2]), ({"valid_range": None}, None)],
)
def test_T03_stata_extended_missing_fixture_through_reader_and_scanner(
    tmp_path, cohort_options, expected_range
) -> None:
    """T03: read a committed Stata .dta containing an actual user-missing value."""
    fixture_path = Path(__file__).parent / "fixtures" / "synthetic" / "extended_missing.dta"
    reader_result = read_cohort(
        "Demo",
        {
            "waves": [1],
            "files": {
                "core": {
                    "path": str(fixture_path),
                    "format": "stata",
                    "version": "hand-built synthetic",
                }
            },
        },
        {"variables": {"example": {"cohorts": {"Demo": {"source": "core.x"}}}}},
    )
    assert reader_result.data["x"].iloc[1] == ".d"
    assert reader_result.metadata["core"].missing_user_values["x"] == ["d"]
    normalized = normalize_missing(
        reader_result.data["x"],
        {"status": "reviewed", "codes": {".d": "dont_know"}},
        [0, 1],
        "example",
    )
    assert normalized.missing_reason.iloc[1] == "dont_know"

    config_path = tmp_path / "local_config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "cohorts": {
                    "Demo": {
                        "waves": [1],
                        "files": {
                            "core": {
                                "path": str(fixture_path),
                                "format": "stata",
                                "version": "hand-built synthetic",
                            }
                        },
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    mapping_path = tmp_path / "mapping.yaml"
    mapping_path.write_text(
        yaml.safe_dump(
            {
                "variables": {
                    "example": {
                        "valid_range": [0, 1],
                        "cohorts": {
                            "Demo": {
                                "source": "core.x",
                                **cohort_options,
                            }
                        },
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    output_path = tmp_path / "report.json"
    scan(config_path, mapping_path, output_path)
    scan_record = json.loads(output_path.read_text(encoding="utf-8"))["cohorts"]["Demo"][
        "variables"
    ]["example"][0]
    assert scan_record["observed_extended_missing_codes"] == [".d"]
    assert scan_record["declared_extended_missing_codes"] == [".d"]
    assert scan_record["valid_range"] == expected_range


def test_range_scan_lists_only_sentinel_patterns_and_hides_other_values() -> None:
    """Do not expose unusual outlier values, while retaining sentinel patterns."""
    frame = pd.DataFrame({"measure": [-9.0, 97.0, 123.456]})
    metadata = SimpleNamespace(
        missing_user_values={},
        column_names_to_labels={"measure": "Synthetic measure"},
        variable_value_labels={"measure": {}},
        column_names=["measure"],
    )

    result = _scan_column(frame, "measure", metadata, [0, 10])

    assert result["out_of_range_sentinel_codes"] == ["-9", "97"]
    assert result["sentinel_code_candidates"] == ["-9", "97"]
    assert result["has_other_out_of_range"] is True
    assert result["out_of_range_directions"] == ["above_valid_range", "below_valid_range"]
    assert "123.456" not in str(result)
    assert "-37" not in str(
        _scan_column(
            pd.DataFrame({"measure": [-37.0]}),
            "measure",
            metadata,
            [0, 100],
        )
    )


def test_scan_flags_sentinel_candidate_inside_valid_range() -> None:
    """Flag values such as age 99 for codebook review even inside the valid range."""
    metadata = SimpleNamespace(
        missing_user_values={},
        column_names_to_labels={"age": "Synthetic age"},
        variable_value_labels={"age": {}},
        column_names=["age"],
    )

    result = _scan_column(pd.DataFrame({"age": [99]}), "age", metadata, [0, 120])

    assert result["sentinel_code_candidates"] == ["99"]
    assert result["out_of_range_sentinel_codes"] == []
    assert result["has_other_out_of_range"] is False


def test_range_scan_excludes_declared_numeric_missing_codes() -> None:
    """Apply mapped numeric missing codes before checking the configured range."""
    frame = pd.DataFrame({"measure": [1, -4, -13, 97]})
    metadata = SimpleNamespace(column_names=["measure"])

    result = _scan_column(frame, "measure", metadata, [0, 1], {"-4": "dk", -13: "missing"})

    assert result["out_of_range_sentinel_codes"] == ["97"]
    assert result["out_of_range_directions"] == ["above_valid_range"]
    assert result["has_other_out_of_range"] is False
