# MHAS validation outside AI access

This workflow is for the registered MHAS user to run without an AI tool accessing the data, source directory, process, or outputs. It follows the MHAS AI and LLM Use Policy, last updated October 2026.

## Permitted AI assistance

AI may help write or review code using public MHAS documentation, codebooks, questionnaires, and study-level metadata. AI may review aggregate estimates only when they contain no individual-level records and cannot identify participants. Apply the account holder's disclosure rules before sharing any aggregate result.

## Keep data out of AI access

1. Place MHAS input files, local configs containing MHAS paths, person-level outputs, and temporary files outside directories AI coding tools can read or index.
2. Disable IDE or editor AI features that index or upload local files. Keep MHAS files outside every configured workspace and search root for those tools.
3. Run the local pipeline and comparison commands directly in a terminal while the AI tool has no access to the MHAS directories or process. Do not paste terminal output containing source paths, records, identifiers, or unsuppressed statistics into an AI conversation.
4. Keep harmonized person-wave files and comparison intermediates local. The comparison scripts write aggregate summaries and suppress mismatch cells smaller than five as a project-side preliminary rule. The account holder must apply any stricter or complementary suppression requirement before sharing.
5. Share only an approved aggregate report after checking it contains no row or household records and no result that could identify a participant. Do not share the person-level CSV/Parquet or detail tables from any earlier run.

## Run after isolating the data

Prepare a local config from `local_config.example.yaml` in the isolated environment. Set only the authorized MHAS source path and the exact source version. Keep that config in the data-only location.

Install the package from a code-only copy or an environment that cannot expose MHAS data to an AI tool. Run the B profile locally and write all files to a data-only output directory.

```powershell
aging-cohort-harmonizer run C:\mhas_private\local_config.yaml --profile B_v1 --output-dir C:\mhas_private\out_mhas_b_v1
```

The frozen B comparison script is in `validation/compare_b_v1.py`. Copy the reviewed script into the isolated environment before the run, then run it there against the local frozen B directory and the local harmonized output. Use a local report path. Do not run this command through an AI tool or an AI-integrated terminal.

For a complete MHAS-inclusive check, run the comparison in the same isolated environment:

```powershell
.venv\Scripts\python.exe validation\compare_b_v1.py `
  --frozen-dir C:\mhas_private\frozen_b `
  --harmonized C:\mhas_private\out_mhas_b_v1\harmonized_person_wave.csv `
  --output C:\mhas_private\reports\b_v1_comparison_report.md
```

The report and companion tables must remain in the data-only directory until the account holder completes disclosure review. The AI workspace must not receive the command output, report, or any intermediate file during this run.

For code-only checks on files that already contain only approved non-MHAS cohorts, the comparator accepts a repeatable filter option. This option is applied after input files are loaded. It does not protect MHAS rows in a mixed input file, so never give a mixed MHAS/non-MHAS file to an AI-accessible process:

```powershell
.venv\Scripts\python.exe validation\compare_b_v1.py `
  --frozen-dir C:\five_cohort_frozen_b `
  --harmonized C:\five_cohort_output\harmonized_person_wave.csv `
  --exclude-cohort MHAS `
  --output C:\five_cohort_reports\b_v1_comparison_report.md
```

Before sharing any result, record the source release, code commit, profile, output path, excluded cohorts, and disclosure decision in the local audit log. Share only the approved aggregate summary after applying the account holder's suppression rules.

The script's report and companion tables are not automatically cleared for release. Confirm the applicable MHAS disclosure requirements, including complementary suppression, with the data account holder. Share only an approved aggregate summary with AI if further code or methods review is needed.

## Current policy boundary

The official policy allows public-facing documentation, codebook, questionnaire, study-level metadata, and safe aggregate group or population estimates to be used with AI. It prohibits AI access to, management of, processing of, or analysis of individual- or household-level MHAS microdata. Ordinary cloud and enterprise AI are not accepted for microdata. An isolated Type 3 system requires prior case-by-case review by MHAS.

Official policy: <https://mhasweb.org/home/AI-llm-use-policy.html>
