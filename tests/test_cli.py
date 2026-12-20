"""Command line tests use synthetic local Stata files only."""

import json
from pathlib import Path

import pandas as pd
import pyreadstat
import yaml

from aging_cohort_harmonizer.cli import main

_MAPPING = (
    Path(__file__).resolve().parents[1] / "src/aging_cohort_harmonizer/mappings/harmonization.yaml"
)


def _local_config(tmp_path, *, output_formats):
    source = tmp_path / "source.dta"
    pyreadstat.write_dta(
        pd.DataFrame(
            {
                "hhidpn": ["001"],
                "hhid": ["h1"],
                "raestrat": [1],
                "raehsamp": [1],
                "ragender": [1],
                "raeduc": [2],
                "r1iwstat": [1],
                "r1diabe": [1],
                "r1hearte": [0],
                "r1stroke": [0],
                "r1hibpe": [0],
            }
        ),
        source,
    )
    config = {
        "schema_version": 1,
        "mapping_file": str(_MAPPING),
        "output": {"directory": str(tmp_path / "out"), "formats": output_formats},
        "cohorts": {
            "HRS": {
                "files": {"core": {"path": source.name, "format": "stata", "version": "synthetic"}},
                "waves": [1],
            }
        },
        "profiles": ["standard"],
    }
    path = tmp_path / "local_config.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return path


def test_cli_run_writes_requested_outputs_and_metadata(tmp_path):
    path = _local_config(tmp_path, output_formats=["csv"])
    assert main(["run", str(path)]) == 0
    output = tmp_path / "out"
    harmonized = pd.read_csv(output / "harmonized_person_wave.csv", dtype={"person_id": str})
    assert harmonized["person_id"].tolist() == ["HRS|001"]
    assert (output / "coverage_matrix.csv").is_file()
    report = json.loads((output / "quality_report.json").read_text(encoding="utf-8"))
    assert any(row["rule_id"] == "pending_review" for row in report)
    metadata = json.loads((output / "run_metadata.json").read_text(encoding="utf-8"))
    assert metadata["profile"] == "standard"
    assert "C:\\\\" not in json.dumps(metadata)


def test_cli_explicit_mapping_overrides_missing_configured_mapping(tmp_path):
    path = _local_config(tmp_path, output_formats=["csv"])
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["mapping_file"] = str(tmp_path / "missing_mapping.yaml")
    path.write_text(yaml.safe_dump(document), encoding="utf-8")

    assert main(["run", str(path), "--profile", "standard", "--mapping", str(_MAPPING)]) == 0
    assert (tmp_path / "out" / "harmonized_person_wave.csv").is_file()


def test_cli_coverage_and_check_write_their_reports(tmp_path):
    path = _local_config(tmp_path, output_formats=["csv"])
    assert main(["coverage", str(path)]) == 0
    assert (tmp_path / "out" / "coverage_matrix.csv").is_file()
    assert main(["check", str(path)]) == 0
    assert (tmp_path / "out" / "quality_report.json").is_file()


def test_cli_returns_nonzero_for_error_findings(tmp_path):
    path = _local_config(tmp_path, output_formats=["csv"])
    source_path = tmp_path / "source.dta"
    pyreadstat.write_dta(
        pd.DataFrame(
            {
                "hhidpn": ["001"],
                "hhid": ["h1"],
                "raestrat": [1],
                "raehsamp": [1],
                "ragender": [1],
                "raeduc": [2],
                **{f"r{wave}iwstat": [5 if wave == 1 else 1] for wave in range(1, 17)},
                **{f"r{wave}agey_b": [65] for wave in range(1, 17)},
                **{f"r{wave}bmi": [25] for wave in range(1, 17)},
                **{f"r{wave}smoken": [0] for wave in range(1, 17)},
                **{f"r{wave}diabe": [1] for wave in range(1, 17)},
                **{f"r{wave}hearte": [0] for wave in range(1, 17)},
                **{f"r{wave}stroke": [0] for wave in range(1, 17)},
                **{f"r{wave}hibpe": [0] for wave in range(1, 17)},
                **{f"r{wave}wtresp": [1.0] for wave in range(1, 17)},
                **{f"r{wave}wtcrnh": [1.0] for wave in range(1, 17)},
                **{f"r{wave}adl5a": [0] for wave in range(2, 17)},
            }
        ),
        source_path,
    )
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["cohorts"]["HRS"]["waves"] = list(range(1, 17))
    document["profiles"] = ["B_v1"]
    path.write_text(yaml.safe_dump(document), encoding="utf-8")
    assert main(["check", str(path)]) == 1
