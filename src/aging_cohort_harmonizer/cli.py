"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from aging_cohort_harmonizer.config import load_config
from aging_cohort_harmonizer.errors import ConfigError, InputError, QualityError
from aging_cohort_harmonizer.mapping import harmonize


def main(argv: Sequence[str] | None = None) -> int:
    """Run the run, coverage or check command and return its process status."""
    parser = argparse.ArgumentParser(prog="aging-cohort-harmonizer")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "coverage", "check"):
        command = commands.add_parser(name)
        command.add_argument("config", type=Path)
        command.add_argument("--profile")
        command.add_argument("--mapping", type=Path)
        command.add_argument("--output-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.profile:
            selected_profile = args.profile
        else:
            config_without_mapping = load_config(args.config)
            selected_profile = config_without_mapping.get("profiles", ["standard"])[0]
        cfg = load_config(
            args.config,
            mapping_path=args.mapping,
            profile=selected_profile,
        )
        result = harmonize(cfg)
        output_dir = args.output_dir or Path(cfg.get("output", {}).get("directory", "out"))
        if args.command == "coverage":
            output_dir.mkdir(parents=True, exist_ok=True)
            result.coverage.to_csv(output_dir / "coverage_matrix.csv", index=False)
            return 0
        if args.command == "check":
            output_dir.mkdir(parents=True, exist_ok=True)
            result.quality.to_json(output_dir / "quality_report.json", orient="records", indent=2)
            return 1 if result.quality["severity"].eq("error").any() else 0
        _write_run(result, output_dir, cfg.get("output", {}).get("formats", ["parquet"]))
        return 1 if result.quality["severity"].eq("error").any() else 0
    except (ConfigError, InputError, QualityError, OSError, ValueError) as error:
        print(f"aging-cohort-harmonizer: {error}", file=sys.stderr)
        return 2


def _write_run(result, output_dir: Path, formats: Sequence[str]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for file_format in formats:
        if file_format == "csv":
            result.data.to_csv(output_dir / "harmonized_person_wave.csv", index=False)
            if result.person is not None:
                result.person.to_csv(output_dir / "harmonized_person_level.csv", index=False)
            if result.model_intervals is not None:
                result.model_intervals.to_csv(
                    output_dir / "harmonized_model_intervals.csv", index=False
                )
        elif file_format == "parquet":
            try:
                result.data.to_parquet(output_dir / "harmonized_person_wave.parquet", index=False)
                if result.person is not None:
                    result.person.to_parquet(
                        output_dir / "harmonized_person_level.parquet", index=False
                    )
                if result.model_intervals is not None:
                    result.model_intervals.to_parquet(
                        output_dir / "harmonized_model_intervals.parquet", index=False
                    )
            except ImportError as error:
                raise ConfigError(
                    "Parquet output requires the optional pyarrow dependency; "
                    "install aging-cohort-harmonizer[parquet] or request CSV output."
                ) from error
        else:
            raise ConfigError(f"Unsupported run output format {file_format!r}")
    result.coverage.to_csv(output_dir / "coverage_matrix.csv", index=False)
    result.quality.to_json(output_dir / "quality_report.json", orient="records", indent=2)
    (output_dir / "run_metadata.json").write_text(
        json.dumps(result.metadata, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    raise SystemExit(main())
