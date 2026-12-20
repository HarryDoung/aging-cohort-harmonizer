"""Tests for the disclosure-safe B design partition entry point."""

from pathlib import Path

from validation import check_b_design_partitions


def test_main_writes_design_results_without_row_values(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(
        check_b_design_partitions,
        "validate_b_design",
        lambda config, mapping, frozen, candidate: [
            "HRS: household_key=pass, stratum_partition=pass, psu_partition=pass"
        ],
    )
    output = tmp_path / "design.md"

    assert (
        check_b_design_partitions.main(
            [
                "--config",
                str(tmp_path / "config.yaml"),
                "--mapping",
                str(tmp_path / "mapping.yaml"),
                "--frozen-b-dir",
                str(tmp_path / "frozen"),
                "--candidate-person",
                str(tmp_path / "candidate.csv"),
                "--output",
                str(output),
            ]
        )
        == 0
    )
    report = output.read_text(encoding="utf-8")
    assert "HRS: household_key=pass" in report
    assert "row-level records" in report
