# Changelog

## Unreleased

- Record disclosure-safe agreement denominators by cohort in B_v1 and A1_v1 validation reports. Rates and denominators are suppressed when a component cell is below five.
- Extend A1_v1 KLoSA follow-up mappings to all eight waves and reproduce the frozen W1 outcome models, competing-risk disability estimates, and class-stability bootstrap.
- Add an aggregate SHARE reference comparison against easySHARE 9.0.0 and the SHARE W1 diagnosis checklist.
- Keep B_v1 same-wave sequence labels semantically classified in validation reports. Frozen literal labels remain unchanged because their original label is not available in the reviewed aggregate evidence.

## 0.1.0 - Unreleased

- Add schema-validated local configuration loading and profile merging.
- Read Stata and zipped-Stata inputs with validated left joins.
- Normalize reviewed missing codes with per-row reasons and pending-state audits.
- Add deterministic, hand-built synthetic fixtures and T01–T13 trap coverage.
- Add wave/year and interview-date alignment, person and survey design keys, profile-selected weights, and outcome derivation.
- Add frequency-free quality and coverage reports, multi-cohort assembly, and run, coverage, and check CLI commands.
- B_v1 ADL applies the historical 0–6 integer rule across cohorts. KLoSA value 6 is flagged.
- B_v1 MHAS heart disease applies the historical heart-attack fallback through the profile mapping, with the alternate source retained for audit.
- B_v1 emits legacy age, sex, education, BMI and smoking covariates with wave-level coverage, and the frozen comparison checks them at their original analysis waves.
- B_v1 exports wave-specific interview status and compares it alongside frozen death-event intervals.
- A1_v1 emits the KLoSA baseline adjustment fields and compares available frozen baseline covariates.
- A1_v1 emits baseline interview dates and compares them against frozen KLoSA interview month fields.
- Add local validation scripts for aggregate-only B/A1 comparisons, survey-design partition checks, and single-process runtime/memory measurement.
- Real-data reproduction, unresolved codebook mappings, and publication review remain incomplete.
