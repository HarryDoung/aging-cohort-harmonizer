# Stage 4 reproduction status

This document records checks performed in the local direction_D checkout. It contains no row-level records or unsuppressed small-cell counts.

## B_v1

- A previous all-six-cohort validation attempt let an AI-controlled tool execute a pipeline on MHAS files. Those comparisons, the design report, and the performance result were removed from the evidence record. A later AI-controlled comparison rerun and a wave-level decomposition were also discarded. The policy clarification permits AI to help write code from public documentation, but it does not permit AI tools to access, execute against, or analyze MHAS microdata.
- The account holder subsequently ran the MHAS-only B_v1 pipeline and frozen comparison in the isolated local environment, then supplied a disclosure-reviewed aggregate report. Entry diabetes, heart disease, stroke, pre-onset hypertension, sex, education, onset age, BMI, smoking, interval death events, and interview status each reported 100% agreement among assessable records, with no discrepancy rows. Denominators were not included in the shared summary. The account holder-reported result supersedes the earlier pre-reconciliation aggregate as the current variable-comparison evidence. The MHAS heart-attack fallback is supported by B's public code and synthetic tests.
- The account holder's five-cohort B_v1 report for HRS, ELSA, SHARE, CHARLS and KLoSA found 100% agreement for entry disease fields, pre-onset hypertension, sex, education, onset age, BMI, smoking, death events and interview status on assessable records. The model-input contract passed for both person and person-wave tables. The cohort-level complementary-log-log model comparison and Taylor aggregate comparison reported no discrepancies. The report explicitly says household, stratum and PSU variables were not assessed by that comparator.
- The account holder's five-cohort performance run completed in one local process in 560.25 seconds with a peak working set of 2412.8 MiB. This is a single-machine, single-process measurement and does not establish an 82-machine workload.
- The separate account-holder-run `b_design_partition_checks.md` for run `20261219_195325_102` reports passes for HRS, ELSA, SHARE, CHARLS and KLoSA. Household keys were compared value by value against the frozen B person table. Stratum and PSU assignments were compared as within-cohort partitions, using the frozen B Taylor rules at onset. The structural-wave check also passed. It requires empty design fields for any records with onset in a structurally unavailable wave, such as SHARE W3.
- The account holder's separate MHAS-only aggregate report, `b_mhas_design_partition_checks.md`, passes the household-key, stratum-partition, PSU-partition and structural-wave checks. Together the isolated reports verify these design checks within each of the six cohorts.
- The frozen B comparator checks `sex`, `education`, `onset_age`, `bmi_pre_onset`, and `smoking_pre_onset` at the frozen entry, onset, or covariate wave, and compares `iwstat` with harmonized interview status. The latest five-cohort report exercised these paths with no discrepancies. ADL event construction is assessed by the separate risk-set report, which found no discrepancies in all 12 risk-set sections.
- The frozen B output manifest was independently verified before the MHAS AI policy was reviewed in detail. File hashes alone do not establish source-code identity or model reproduction.
- B person-level sequence and model-interval tables passed the account-holder's model-input contract. The account holder's isolated five-cohort model comparison reports no discrepancies against the frozen `cohort_cloglog_estimates.csv` table. The corresponding Taylor comparison also reports no discrepancies against the frozen cohort Taylor table.
- A previous performance note reported 21.55 seconds and 311.3 MiB, but its process scope and relationship to the later-discarded AI-controlled run are not sufficiently documented. It is excluded from the evidence record. The hand-built synthetic sequence benchmark records the transform from 100 to 5,000 people. The current five-cohort measurement is retained as a single-process reference and is not a multi-machine speedup claim.
- The earlier Taylor report included 60 reference-only rows because the comparison did not filter the six-cohort reference table to the MHAS-only run. After the comparator fix, the account-holder reran the comparison and reported no discrepancies. The Taylor result applies to the configured MHAS cohort and the selected aggregate table version.
- The account holder's December 19 five-cohort report repeated all 12 risk-set comparisons across four specifications and three outcomes. Membership and modeled event showed no discrepancies within those risk sets. Review of B's source code established the two legacy labels: `DM+CVD at entry (order unknown)` when same-wave onset is at entry, and `DM+CVD same wave` otherwise. The latest isolated MHAS and five-cohort full-export reruns passed literal person and interval group-label checks, including agreement between each interval label and its person-table label.
- The account holder's December 19 report `b_v1_group_and_meta_20261219_213647_865.md` reproduced the six-cohort pooled estimates for the main complementary log-log and Taylor-weighted models. For both models, the saved cohort fit status, log HR, standard error and event count matched the frozen cohort inputs. Pooling those estimates with the frozen REML and modified Hartung–Knapp code matched the frozen meta-analysis tables. Numeric comparisons used an absolute tolerance of 1e-8.
- The latest isolated group-and-meta report checked full-export `group` labels separately for MHAS and the other five cohorts. Literal labels passed in both person and interval exports, and interval labels agreed with their corresponding person labels. The pooled REML and modified Hartung–Knapp comparisons passed for both the main and Taylor-weighted models.
- The December 19 SHARE comparison evaluated 11 B_v1 fields against the separately produced easySHARE 9.0.0 file and the raw SHARE W1 physical-health module. It used linked SHARE respondents and kept the source products, wave scope, observed-value agreement and one-sided missingness explicit. See [SHARE external reference comparison](share_gateway_validation.md). This comparison uses alternative products from the same survey.

## A1_v1

- A previous A1 pipeline invocation let an AI-controlled tool execute on MHAS source files. Its outputs and partial comparison have been discarded and are not cited. Any replacement MHAS run must be executed by the account holder outside AI access.
- A KLoSA-only A1 run was performed after excluding the other cohorts. Baseline diabetes, hypertension, heart disease, stroke, age, sex, education group, BMI, weight, residence, partnership and income agreed at 100% on assessable records. The A1-specific ADL and IADL fields also agreed at 100% (n=892 each). The frozen A1 baseline lacks W1 interview year/month fields, so interview-date comparison remains not assessed.
- KLoSA A1 checks passed for W1 respondent eligibility, source/harmonized weight agreement using relative tolerance, A1 baseline weight linkage, stratum grouping, and at least two PSUs per stratum. The pipeline emits W1 respondent design keys and checks these constraints on synthetic data. The account holder's real-data comparison found equivalent stratum and PSU partitions against the frozen baseline.
- The account holder reproduced the original A1 aggregate LCA tables in a private code copy. The reproducible KLoSA checker run used the direction_D `A1_v1` mapping version 0.3.4, mapping SHA256 `e2a42210b6955de4e788dbd81780b346330d2c6692dfe4edcc90fe869499c527`, and source commit `d5c672f60d1c6005c1e9f9efafbafdc8cd1127f5` with `dirty=False`.
- The KLoSA-only `a1_v1_lca_reproduction_20261220_0.3.4.md` report found no discrepancies in the main and complete-case cohorts or their LCA features, the primary class count, main and complete-case assignments, primary posterior probabilities, class profiles, conditional probabilities, the two model-selection tables, disability risk intervals, mortality and disability models, time-varying mortality, disability cumulative incidence, or LCA bootstrap stability. Numeric comparisons used an absolute tolerance of 1e-8.
- The December 19 KLoSA-only `a1_v1_outcomes_reproduction.md` audit reran the LCA checks and used the A1_v1 v0.3.4 W1–W8 fields and the original A1 fitters. It reported no discrepancies in assessed disability risk intervals, the primary mortality Cox and discrete-time disability models, the time-varying mortality model, the competing-risk disability cumulative incidence and its confidence intervals, or all 100 LCA bootstrap replicates. Numeric comparisons used an absolute tolerance of 1e-8. The cumulative-incidence bootstrap required the frozen numeric PID sort order to reproduce its confidence intervals. This audit covers the W1 primary analysis and its time-varying mortality and competing-risk checks. Cost models and additional A1 sensitivity analyses were outside its scope.

## Local input and output boundary

Source data and generated person-level outputs remain local and are excluded from Git. Outputs from the prior AI-controlled MHAS runs were removed from `validation/output/`. A user-run MHAS validation may proceed outside AI access. Only aggregate results that meet MHAS disclosure rules may be shared with AI. This document contains no row-level records or sample counts.

## Remaining validation

The technical Stage 4 checks are complete. The isolated B_v1 reruns passed data-level, design, risk-set, cohort-model, Taylor-weighted, pooled-model and literal group-label checks for all six cohorts. The KLoSA A1_v1 rerun passed the assessed baseline, ADL/IADL and design comparisons. SHARE remains an external same-survey product comparison with definition-specific limitations. Publication preparation remains open, including author metadata, release review and final documentation.

The timestamped isolated launcher remains available for audit reproduction, but no further MHAS run is required unless the mapping, source-data version or review scope changes.

The standard profile is not a completed analysis profile. Eight variable-level mapping entries remain `pending_codebook_review`: `diabetes_self_report`, `diabetes_medication`, `heart_disease`, `stroke`, `hypertension`, `smoking`, `wave_interview_status` and `sex`. The validation evidence reported here comes from the reviewed B_v1 and A1_v1 profiles.

## Aggregate model-result comparison tool

`validation/compare_aggregate_tables.py` now compares already-aggregated CSV tables without reading person-level data. It aligns rows by declared analysis keys, compares common numeric or text fields, and writes a report plus a disclosure-conscious details table. Values and analysis keys are omitted from the report. This supports code and synthetic testing now, while any real MHAS-inclusive run remains account-holder controlled.

`validation/check_model_input_contract.py` checks the B_v1 person-level and interval exports. `validation/run_b_models.py` stages those files into the legacy input layout and invokes the frozen B model script copy. The runner can compare cohort-level and random-effects estimates with frozen aggregate tables, writing disclosure-conscious reports without comparison keys or estimate values.

Example B model-table comparisons in the isolated validation environment:

```powershell
& .\.venv\Scripts\python.exe validation\compare_aggregate_tables.py `
  --reference C:\mhas_private\frozen_b\models\cohort_cloglog_estimates.csv `
  --candidate C:\mhas_private\new_b\models\cohort_cloglog_estimates.csv `
  --keys specification outcome cohort baseline_setting `
  --output C:\mhas_private\logs\b_cohort_model_comparison.md

& .\.venv\Scripts\python.exe validation\compare_aggregate_tables.py `
  --reference C:\mhas_private\frozen_b\models\random_effects_meta.csv `
  --candidate C:\mhas_private\new_b\models\random_effects_meta.csv `
  --keys specification outcome `
  --output C:\mhas_private\logs\b_meta_model_comparison.md
```

For A1, use the same tool with `classes` for LCA model selection, `class_id` for class profiles, or `outcome term` for outcome models. Keep the source tables and generated reports in the isolated environment until account-holder disclosure review.
## Latest isolated validation status

The account holder's isolated B_v1 rerun passed the full-export group-label checks, cohort-level model-input checks, and both pooled model comparisons. MHAS and the five non-MHAS cohorts were run separately. The earlier `stage4_pending.md` note about unavailable scipy/statsmodels is superseded by that isolated run.

The A1_v1 baseline comparison passed the mapped baseline covariates and KLoSA W1 design partition check. ADL and IADL are compared through the A1-specific output fields `a1_adl_count` and `a1_iadl_count` against the frozen `adl_count` and `iadl_count` fields. The frozen A1 baseline lacks W1 interview year/month fields, so interview-date comparison remains `not_assessed`.

The SHARE external reference comparison passed the reported sex, country, year, BMI, ADL, diabetes, and hypertension checks. Stroke and heart disease were highly concordant, with the definitions retained in the report. Age is reported using integerized and one-year-tolerance agreement because the raw exact-age comparison is definition-sensitive. Smoking one-sided missingness is retained as a routing difference.

The isolated five-cohort B_v1 performance run completed in one local process in 560.25 seconds with a peak working set of 2412.8 MiB for HRS, ELSA, SHARE, CHARLS, and KLoSA. MHAS performance remains represented by its separately generated account-holder-local report. These timings are single-machine reference measurements, not a multi-machine speedup claim.
