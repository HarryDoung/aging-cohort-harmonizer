# aging-cohort-harmonizer

`aging-cohort-harmonizer` is a local Python tool for converting longitudinal aging-cohort source files into person-wave data with explicit outcome, missingness, coverage, and quality metadata. It supports HRS, ELSA, SHARE, CHARLS, MHAS, and KLoSA. MHAS permits AI assistance with public documentation and code when no microdata is shared with or processed by an AI tool. Keep MHAS files outside AI-indexed workspaces. Do not send person- or household-level records to an AI service. The current MHAS policy also permits non-identifying aggregate estimates to be discussed with AI, subject to disclosure requirements.

The project includes a codebook-gated `standard` mapping and two analysis-specific mappings, `B_v1` and `A1_v1`. A profile records an analysis's source choices and transformation rules. It does not establish that a variable is comparable across cohorts.

## Install

Python 3.10 or later is required.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Install the optional Parquet dependency for Parquet I/O.

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[parquet]"
```

## Configure local data paths

Copy `local_config.example.yaml` to the ignored `local_config.yaml`. Set file paths, source versions, and wave lists to match the files you are authorized to use. Select the profile in the local config or on the command line. The tool reads mapped columns and does not distribute source data.

## CLI

Run all configured cohorts:

```powershell
aging-cohort-harmonizer run local_config.yaml
```

Write the coverage matrix only:

```powershell
aging-cohort-harmonizer coverage local_config.yaml --profile B_v1
```

Write the quality report and return nonzero when it contains error-level findings:

```powershell
aging-cohort-harmonizer check local_config.yaml --profile A1_v1
```

Use `--output-dir PATH` to select an output folder. The run command writes person-wave CSV or Parquet data according to configured formats, plus `coverage_matrix.csv`, `quality_report.json`, and `run_metadata.json`. A complete `B_v1` run also writes `harmonized_person_level` and `harmonized_model_intervals` in the selected format for local model-input validation. These are person-level analysis files and must remain in the authorized local environment.

## Python

```python
from aging_cohort_harmonizer.config import load_config
from aging_cohort_harmonizer.mapping import harmonize

config = load_config("local_config.yaml", profile="B_v1")
result = harmonize(config)
```

## Development checks

```powershell
.\.venv\Scripts\python.exe -m pytest -q --cov=aging_cohort_harmonizer --cov-report=term-missing
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
```

Automated tests use hand-built synthetic data. Real-data reproduction status is in `validation/stage4_reproduction.md`.

For MHAS-specific AI boundaries and the user-run validation procedure, see [`validation/mhas_user_run_guide.md`](validation/mhas_user_run_guide.md).

## Coverage portal

The local, metadata-only coverage view is available at [`docs/portal/index.html`](docs/portal/index.html). Regenerate it from the repository root with `.venv\Scripts\python.exe -m tools.build_coverage_portal`. It is generated from mapping YAML and does not read cohort data or display validation statistics.

## Data and privacy

Do not commit restricted source files or row-level cohort data. Quality reports omit person identifiers and cell counts. Confirm each cohort's data-use, citation, and disclosure requirements with its data account holder before sharing results.

The public release boundary is the source package, reviewed mappings and schemas, metadata-only documentation, hand-built synthetic fixtures, tests, and aggregate reports that contain no restricted records. Local configuration files, source data, person-level or person-wave outputs, model-fit outputs, private audit logs, and MHAS isolation-runner materials remain outside the public release. The isolated runner files may remain in a private working copy for authorized local validation.

## License and citation

Licensed under GPL-3.0-or-later. See [LICENSE](LICENSE) and [CITATION.cff](CITATION.cff). The public repository is [github.com/HarryDoung/aging-cohort-harmonizer](https://github.com/HarryDoung/aging-cohort-harmonizer). The archived software release is [v0.1.0](https://github.com/HarryDoung/aging-cohort-harmonizer/releases/tag/v0.1.0).
