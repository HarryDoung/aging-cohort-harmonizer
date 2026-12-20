---
title: "aging-cohort-harmonizer: a configuration-driven Python package for reproducible harmonization across six longitudinal aging cohorts"
authors:
  - name: "Hai Dong"
    affiliation: "2"
  - name: "Wusong Huang"
    affiliation: "1"
  - name: "Shuhong Yao"
    affiliation: "1"
    corresponding: true
    email: "yshresearch@outlook.com"
  - name: "Qiwei Chen"
    affiliation: "3"
  - name: "Linxi Jin"
    affiliation: "4"
affiliations:
  - name: "Department of Geriatrics, The Third People's Hospital Affiliated to Fujian University of Traditional Chinese Medicine, Fuzhou, Fujian, China"
    index: 1
  - name: "School of Design and Creative Industries, Fujian Jiangxia University, Fuzhou, Fujian, China"
    index: 2
  - name: "Department of Endocrinology, The Third People's Hospital Affiliated to Fujian University of Traditional Chinese Medicine, Fuzhou, Fujian, China"
    index: 3
  - name: "The First Clinical Medical College, Fujian University of Traditional Chinese Medicine, Fuzhou, Fujian 350122, China"
    index: 4
date: 19 December 2026
bibliography: paper.bib
---

*Hai Dong and Wusong Huang contributed equally to this work and share first authorship. Shuhong Yao is the corresponding author.*

## Abstract

### Background

Longitudinal aging studies differ in source variables, wave structure, missing-value conventions, derived outcomes and survey-design fields. Published harmonized products support cross-study research, but analysts may also need an auditable local transformation that reproduces a specific analysis without redistributing restricted records. We developed a configuration-driven workflow for that use case.

### Results

aging-cohort-harmonizer is a Python package that reads authorized local Stata files, applies YAML mappings and analysis profiles, and emits person-wave, person-level and model-interval tables with coverage and quality metadata. The B_v1 profile was evaluated separately on MHAS and on HRS, ELSA, SHARE, CHARLS and KLoSA in isolated runs by an authorized data user who is an author. The six-cohort evidence showed no discrepancies in the assessed disease, demographic, behavior, death, interview-status, design-partition, risk-set, cohort-model, Taylor-weighted or pooled-model comparisons. The latest five-cohort run completed in one local process in 560.25 seconds with a peak working set of 2412.8 MiB. The KLoSA A1_v1 profile reproduced assessed latent-class inputs and outputs, all 100 classification-stability bootstrap replicates, selected mortality, disability and competing-risk analyses, baseline covariates, A1-specific ADL and IADL counts, and W1 design partitions. The frozen A1 baseline did not contain W1 interview year/month fields, so that comparison was not assessed. An external SHARE comparison assessed 11 fields against easySHARE 9.0.0 and the SHARE Wave 1 physical-health module, showing product-specific agreement and missingness patterns. Aggregate reports suppress identifiers and small cells. The results describe reproducibility for specified profiles and do not assume universal cross-cohort equivalence.

### Conclusions

The package provides a transparent local transformation and validation layer for researchers who need reproducible cohort-specific analysis inputs while keeping restricted records with the authorized data holder. It complements existing harmonized data products and coordination platforms by making mapping choices, missingness states, design keys and validation results inspectable. Independent external-product comparison remains limited to SHARE, standard-profile codebook review is not complete for every field, and the reported performance is a single-machine reference measurement. The software and aggregate validation reports are intended to support reproducible methods review, not to establish clinical equivalence among surveys.

## Keywords

Data harmonization; aging cohorts; longitudinal studies; reproducible research; data quality; Python software

## Background

Researchers who combine longitudinal aging cohorts must reconcile differences in source variables, wave schedules, missing values, derived outcomes, and survey designs. Gateway to Global Aging Data publishes harmonized files, codebooks, and creation programs for multiple aging surveys. RAND HRS provides an HRS-specific longitudinal data product. SHARE distributes Gateway Harmonized files and its own products, including easySHARE [@lee2021gateway; @gatewaydata2026; @randhrs2022v2; @borschsupan2013share; @easyshare900]. These products are important foundations for comparative research.

The package addresses a narrower workflow. An analyst specifies authorized local files and a reviewed mapping, chooses an analysis profile, and receives a person-wave representation with source coverage and quality metadata. Profiles can encode existing analysis rules while keeping those rules distinct from the package's standard mapping. The package does not replace the source products or establish that similarly named measures are comparable across studies.

Existing software spans several purposes. Maelstrom Rmonize defines harmonization through user-prepared DataSchema and Data Processing Elements and supports validation and documentation. Opal is a data-management platform with harmonization, import, validation, and export workflows. DataSHIELD supports federated analysis while individual records remain at contributing data sites. Gateway, RAND HRS, and easySHARE are data products with associated metadata or programs rather than interchangeable implementations of this package's local Python workflow [@rmonize2025; @maelstromsoftware2026; @datashield2026; @randhrs2022v2; @easyshare900].

The contribution evaluated here is an analysis-profile workflow that can be tested on synthetic fixtures and compared with existing frozen analysis outputs. The current evidence covers B_v1 reproductions across six cohorts (HRS, ELSA, SHARE, CHARLS, MHAS and KLoSA) [@sonnega2014hrs; @steptoe2013elsa; @borschsupan2013share; @zhao2014charls; @wong2017mhas; @shin2019klosa], A1_v1 reproduction in KLoSA, and a SHARE reference comparison. It does not establish superiority over all existing tools or independent harmonization of every supported construct.

### Comparison with related products and software

Table 1 compares documented scope and workflow features. “Not the primary purpose” distinguishes complementary systems from local harmonization runners. The table is a feature comparison, not a benchmark or a claim that absent features are impossible to implement.

| Product or software | Primary role | User-authored harmonization specification | Analysis-specific profiles | Local or federated execution | Coverage and quality reporting | Reproduces existing analysis inputs |
|---|---|---|---|---|---|---|
| Gateway Harmonized files and programs | Cross-study harmonized data, codebooks, and creation programs | Published product definitions and programs | Analysis-specific changes can be made by users; profile behavior is not the product's primary interface | Local files and programs | Product codebooks and creation code | Not evaluated as a reusable profile runner [@gatewaydata2026] |
| RAND HRS | Longitudinal HRS data product | HRS-specific construction and derived variables | Not the primary purpose | Local data product | Product documentation | Provides inputs used in the B_v1 reproduction [@randhrs2022v2] |
| SHARE easySHARE | Beginner-oriented SHARE data product | Maintained SHARE-derived variables | Not the primary purpose | Local data product | Release documentation and labels | Used as a same-survey reference for 11 SHARE fields [@easyshare900] |
| Maelstrom Rmonize | Structured data harmonization in R | DataSchema and Data Processing Elements | User-specified target variables and processing elements | R processing of study inputs | Input preparation, validation, summaries, and documentation | Not evaluated on the B/A1 frozen analyses here [@rmonize2025] |
| Opal | Epidemiological data management and harmonization platform | Data dictionaries and processing algorithms | Platform supports user-managed processing | Managed repository, with Mica integration | Import and validation tools, descriptive statistics | Not evaluated on the B/A1 frozen analyses here [@maelstromsoftware2026] |
| DataSHIELD | Federated non-disclosive analysis | Uses harmonized data hosted at data sites | Analysis functions, not a common local file-mapping profile | Federated client/server analysis | Disclosure checks on returned outputs | Not evaluated on the B/A1 frozen analyses here [@datashield2026] |
| aging-cohort-harmonizer | Local, configuration-driven cohort transformations and analysis profiles | YAML mappings and local file configuration | Explicit standard, B_v1, and A1_v1 profiles | Local processing; source records remain with the authorized user | Coverage matrix, missingness reasons, and quality report | Evaluated against frozen B_v1 and A1_v1 outputs |

The feature comparison does not imply that the systems are interchangeable. A fixed SHARE task-level run of the package route produced the 11-field comparison report in 402.179 seconds on the account holder's local machine. The equivalent product-route time and manual step count have not yet been recorded, so this is not a speed or efficiency claim. The reproduction results demonstrate compatibility with two existing analyses, not that an analyst needs fewer steps than with another tool.

Table 2 provides a qualitative comparison across the dimensions most relevant to this task. It is based on product and platform documentation and was not an empirical benchmark of the other systems.

| Dimension | aging-cohort-harmonizer | Related products and platforms | Evidence basis |
|---|---|---|---|
| Input form | Local Stata or configured tabular files | Gateway, RAND HRS and easySHARE provide maintained data products; Rmonize and Opal require user-prepared study inputs; DataSHIELD uses data hosted at contributing sites | Documentation review |
| User mapping | YAML source-to-target mappings with missing-value and wave rules | Gateway and cohort products publish product definitions; Rmonize uses DataSchema and processing elements; Opal uses dictionaries and algorithms | Documentation review |
| Analysis profiles | Explicit standard, B_v1 and A1_v1 profiles | Product-specific transformations or user-managed processing, with no common frozen-analysis profile interface | Documentation review |
| Survey design variables | Household keys, weights, strata and PSU partitions are explicit outputs and validation targets | Design-variable support is product- or platform-specific and was not assessed as a common cross-system feature | Documentation review |
| Multi-cohort scope | One configuration model covers six aging cohorts | Gateway spans multiple cohorts; RAND HRS and easySHARE are cohort-specific products; Rmonize and Opal can process user-selected studies; DataSHIELD is site-distributed | Documentation review |
| Execution and privacy | Local execution with source records retained by the authorized user | Gateway, RAND HRS and easySHARE are local data products; Opal is managed-repository software; DataSHIELD is federated | Documentation review |
| Reproduction of frozen analyses | Evaluated against B_v1 and A1_v1 frozen outputs | Not empirically evaluated for the same frozen analyses | Validation reports and documentation review |
| Access and licensing | GPL-3.0-or-later for the software; cohort access remains provider-controlled | Each product or platform has its own access and licensing terms | Project license and provider documentation |

The only direct task-level comparison in this study is the SHARE comparison, because SHARE provides both Gateway Harmonized SHARE and easySHARE references for the same survey, together with the raw Wave 1 diagnosis module. The other systems are included as documented related products or platforms rather than as unmeasured claims of superiority.

## Implementation

The package is implemented in Python and reads locally held Stata files through pyreadstat. A local YAML file lists source files, versions, formats, and waves. A separate mapping defines source variables, valid ranges, missing-value policy, and cohort-specific wave availability. Analysis profiles overlay the standard mapping.

The pipeline reads mapped columns, applies declared joins, normalizes configured missing values while retaining missingness reasons, derives person-wave variables, constructs prefixed identifiers and available design keys, checks data-quality rules, and writes output tables and coverage reports. CSV is the baseline output format. Parquet is available with its optional dependency. Raw data files and person-level outputs are excluded from the public repository.

Figure 1 summarizes the transformation and validation path. Cohort files remain local to the authorized analyst, while the mapping profile determines which harmonized fields and model-input tables are emitted. Validation products are aggregate reports rather than participant-level exports.

Quality checks include source-field availability, wave coverage, merge suffix detection, identifier uniqueness, survey design key construction, and declared outcome ranges. Pending codebook rules remain gated in the standard profile. Analysis profiles can preserve documented legacy behavior for reproduction without asserting cross-cohort comparability.

### Configuration validation and error handling

A critical implementation issue for a configuration-driven tool is that a malformed or incomplete mapping should fail early and explicitly rather than silently emitting incorrect tables. The package addresses this with a JSON Schema (`mapping.schema.json`) that constrains the bundled mapping's variable entries and profile overrides, and a validation routine that checks every mapping against this schema both before and after a profile overlay is merged, so a profile cannot introduce a structurally invalid configuration that the base mapping would have rejected. Failures are raised through a small exception hierarchy rather than generic errors: a base `ConfigError` for malformed or inconsistent configuration, a `PendingReviewError` subclass specifically for variables still awaiting codebook review (so a profile cannot be run against fields the review process has not yet cleared), an `InputError` for missing or unreadable source files, and a `QualityError` for records that fail a declared quality rule. Separating these categories lets a caller distinguish a configuration problem that the analyst must fix from a data problem that the pipeline correctly detected, and lets the comparison tooling described below assert on the specific failure mode it expects in its own tests.

### Analysis profiles

Three profiles are provided. The `standard` profile is the package's general-purpose mapping and is not yet a complete analysis profile: eight variable-level entries remain gated behind `PendingReviewError` pending codebook review, so a pipeline run against `standard` for one of those fields fails explicitly rather than returning an unreviewed value. The `B_v1` and `A1_v1` profiles overlay the standard mapping with the specific rules needed to reproduce two existing frozen analyses, keeping that profile-specific logic out of the general-purpose mapping. For example, the legacy disease-onset "group" labelling used only by `B_v1` is gated behind an explicit profile check in the sequence-construction module, so the general-purpose standard profile does not inherit labelling conventions that only make sense for that one frozen analysis. This overlay mechanism lets the package support exact reproduction of a specific prior analysis and a general-purpose harmonization target from the same mapping file without the two use cases interfering with each other.

### Validation and reproduction tooling

A separate `validation/` package of scripts, distinct from the harmonization pipeline itself, re-derives each profile's outputs and compares them against the frozen reference tables for B_v1 and A1_v1. This includes cohort-level and aggregate comparisons (`compare_b_v1.py`, `compare_a1_v1.py`, `compare_aggregate_tables.py`), risk-set and design-partition checks (`compare_b_risk_sets.py`, `check_b_risk_set_invariants.py`, `check_b_design_partitions.py`, `validate_design_partitions.py`), label and metadata checks (`check_b_group_and_meta.py`), model-input contract checks (`check_model_input_contract.py`), pooled-model reproduction (`run_b_models.py`, `run_b_taylor.py`), and KLoSA latent-class feature reproduction (`check_a1_lca_features.py`, `compare_a1_lca.py`). A shared reporting module (`comparison_reporting.py`) enforces that every generated report is aggregate-only, suppressing positive counts below five and omitting identifiers and source values, so a report can be shared back from an isolated environment without itself becoming a disclosure risk. The KLoSA feature-reproduction report also records the mapping version, a SHA-256 hash of the mapping file, and the source commit (with a dirty-tree flag) that produced it, so a given report can be traced to the exact configuration and code revision that generated it rather than relying on an unlabelled file.

### Isolating restricted microdata from package execution

Because several of the six cohorts, and MHAS in particular, carry data-use terms that restrict who and what may process the microdata, the repository separates code preparation from data execution rather than assuming both happen in one trusted environment. PowerShell runners (for example `prepare_mhas_directionB_copy.ps1` and `run_mhas_direction_b_checkpointed.ps1`) copy only the code needed for a run into a code-only directory that excludes the source tree's version control metadata, virtual environments, and any local data directories, record the source commit and working-tree dirty status into a stamp file carried alongside the copy, and refuse to proceed if the code-only directory and the private data directory are nested inside one another. This lets the account holder run an MHAS-involving comparison with no AI tool access to the working directory, while still being able to trace which code revision produced a given isolated run from the stamp file alone.

### LLM-assisted development and review

OpenAI Codex was used to assist with manuscript drafting, language editing and layout preparation. No AI tool was used to access, process, analyze or interpret participant-level data. Authors performed the analyses, inspected the code changes, reviewed the aggregate validation reports and retained responsibility for mappings, interpretation, disclosure decisions and manuscript content. MHAS execution and disclosure review were performed by an authorized data user in an isolated local environment.

The repository includes hand-built Stata fixtures with missing-code, identifier, join, wave, and design edge cases. Automated tests use synthetic data only. CI runs the test and style checks on supported Python versions and operating systems. Real-data comparisons by an authorized data user are kept separate from CI.

## Results

Table 3 summarizes the evidence layers reviewed by an authorized data user for this software article. The results are reported at the aggregate level and retain product-specific limitations.

**Table 3. Summary of validation evidence.**

| Evidence layer | Scope | Result | Denominator status | Limitation |
|---|---|---|---|---|
| B_v1 data layer | Six cohorts | Assessed disease, demographic, behavior, death and interview-status comparisons passed | Cohort-specific denominators are in the private aggregate reports; MHAS counts are not reproduced here | Agreement is limited to configured variables and assessable records |
| B_v1 design layer | Six cohorts | Household keys, stratum partitions, PSU partitions and structural-wave checks passed | Partition statuses are aggregate-only | Design definitions remain cohort-specific |
| B_v1 model layer | Six cohorts | Twelve risk-set sections, cohort models, Taylor estimates and pooled models passed | Event and fit statuses are aggregate-only | Frozen model tables define the comparison scope |
| A1_v1 reproduction | KLoSA W1 and longitudinal outcomes | LCA, bootstrap, selected outcome models, baseline covariates, ADL/IADL and W1 design partitions passed | KLoSA baseline comparison reports assessable denominators | W1 interview month was unavailable in the frozen baseline |
| SHARE external reference | easySHARE 9.0.0 and raw W1 physical-health module | Eleven fields compared with product-specific concordance and missingness summaries | Linked-record denominator counts remain in the local report | Both products derive from the same survey |

The table is a summary of validation status rather than a pooled estimate of cross-cohort validity. Denominator-bearing reports were reviewed locally. MHAS denominator counts are retained in the private audit record because the disclosure review authorized aggregate agreement statuses without reproducing those counts in the manuscript.

### B_v1 reproduction

Authorized-user runs evaluated MHAS separately from HRS, ELSA, SHARE, CHARLS, and KLoSA. Across the six cohorts, the reports found no discrepancies in the 12 modeled risk-set comparisons, cohort-level cloglog estimates, Taylor-weighted estimates, or the recomputed REML and modified Hartung–Knapp pooled estimates. Household keys and within-cohort stratum and PSU partitions matched the frozen analysis rules. An earlier full-export comparison found same-wave `group` label differences. Review of B's source code established the two legacy labels according to whether same-wave onset was at entry. B_v1 sequence construction now follows that rule. The latest isolated full-export reruns passed literal person and interval `group` labels and verified that interval labels agree with their person-table labels.

The B_v1 comparison code now reports overall and cohort-specific denominators when the assessable, matched, and mismatched cells satisfy the disclosure threshold. The denominator-bearing results were generated in an isolated local environment and reviewed as aggregate reports under the applicable data-provider rules.

### A1_v1 reproduction

The KLoSA A1_v1 profile reproduced the assessed main and complete-case latent-class inputs, class selection, assignments, posterior probabilities, profiles, conditional probabilities, and model-selection results. The original A1 fitter reproduced all 100 class-stability bootstrap replicates. Assessed disability risk intervals, primary mortality Cox and discrete-time disability models, time-varying mortality results, and competing-risk disability incidence and confidence intervals matched the frozen outputs at an absolute tolerance of 1e-8. The baseline comparison also found 100% agreement for the mapped covariates, A1-specific ADL and IADL counts, and W1 design partitions. The frozen A1 baseline lacks W1 interview year/month fields, so interview-date comparison was not assessed. Medical-cost models and additional sensitivity analyses were outside this comparison.

### SHARE external reference comparison

Eleven B_v1 fields, derived from Gateway Harmonized SHARE version G, were compared with easySHARE 9.0.0 (seven fields) and the SHARE Wave 1 physical-health diagnosis checklist (four fields) [@easyshare900; @sharew1900]. Sex, country, interview year, BMI, ADL, diabetes, and hypertension showed 100% agreement among jointly observed records in their specified comparison scope. Against the raw Wave 1 checklist, stroke agreement was 99.89% and heart-disease agreement was 99.75%; the latter compares the broader harmonized heart-problems item with the narrower raw heart-attack wording. Exact easySHARE age agreement was 8.25%, while 99.67% agreement was observed after taking the integer part of easySHARE age. Current-smoking agreement was 100% among jointly observed values, but the one-sided missingness rate was 65.55%, primarily because easySHARE did not record the comparison response for those records. These products share the underlying SHARE study, so this is a cross-product comparison rather than independent clinical validation. Aggregate outputs were reviewed under the applicable data-provider rules, with product-specific interpretation retained.

Figure 2 displays the same comparison as a concordance bubble plot. The enlarged smoking marker reflects one-sided missingness rather than disagreement among jointly observed values.

**Figure 1. Configuration-driven validation workflow.** Conceptual flow from local cohort files through reviewed analysis profiles, harmonized outputs and aggregate validation evidence. The figure contains no participant-level records.

**Figure 2. SHARE external-reference concordance.** Agreement among jointly observed linked records for the easySHARE and raw Wave 1 health-module comparisons. Bubble area represents one-sided missingness when it was reported. Exact age is shown after integerization because the product definitions differ in precision.

**Figure 3. Synthetic sequence scaling.** Sequence-table construction time for hand-authored synthetic inputs with 100, 1,000 and 5,000 persons. The timings exclude input reading, harmonization and model fitting.

## Discussion

The results show that explicit mapping profiles, retained coverage states, and quality checks can support reproduction of selected existing longitudinal analyses from locally held cohort files. The profile mechanism also makes study-specific assumptions visible. It does not by itself resolve the measurement differences among surveys.

The external reference assessment is currently SHARE-only and compares products derived from the same underlying survey. B_v1 and A1_v1 are analysis-specific profiles, not universal harmonization standards. Eight variable-level entries remain `pending_codebook_review` in the standard profile: `diabetes_self_report`, `diabetes_medication`, `heart_disease`, `stroke`, `hypertension`, `smoking`, `wave_interview_status` and `sex`. The validation evidence reported here therefore comes from the reviewed B_v1 and A1_v1 profiles. Cost outcomes and additional A1 sensitivities were not assessed.

The repository contains a draft coverage portal built from mapping metadata and a hand-built synthetic scaling check for B_v1 sequence construction. For 100, 1,000 and 5,000 synthetic persons, sequence-table construction took 0.442, 4.357 and 21.508 seconds, respectively. These timings cover sequence construction only and are not end-to-end pipeline measurements. Figure 3 shows the observed scaling. The isolated five-cohort run completed in one local process in 560.25 seconds with a peak working set of 2412.8 MiB. This is a single-machine reference measurement and does not claim multi-machine acceleration.

The local-execution model adopted here sits between the fully local, pre-computed data products in Table 1 and federated platforms such as DataSHIELD. Keeping source records on the authorized user's machine and treating profile outputs, not raw cohort fields, as the shareable unit avoids the operational overhead of standing up a federated analysis server, but it also means the tool provides no built-in disclosure control of its own: the aggregate-only, small-cell-suppressed reporting used throughout this study is implemented in the validation tooling around the package, not enforced by the harmonization pipeline itself, and a user who exports unaggregated person-level tables from a profile run is responsible for applying the same discipline. This is an explicit trade-off rather than an oversight, since building disclosure control into the package would require assumptions about each data provider's specific release rules that the package's local, single-user design is not positioned to encode. Researchers who need enforced disclosure control across multiple sites, rather than a single authorized user's local workflow, are likely better served by a federated platform such as DataSHIELD.

The two-table comparison design reflects a similar trade-off between evidence strength and evaluation cost. Only SHARE offered two independent reference products, Gateway Harmonized SHARE and easySHARE, against the same raw Wave 1 module, which made a direct task-level comparison possible without installing and configuring the reference tool itself. Maelstrom Rmonize, Opal and DataSHIELD were not installed or run against this package's task, so their row in the documentation-based comparison table reports documented scope rather than measured behavior; a reader should not infer from the SHARE result that similar agreement or disagreement would be found against those platforms. Extending the empirical comparison to additional platforms, and completing codebook review for the eight pending standard-profile variables so that the general-purpose mapping reaches the same review status as B_v1 and A1_v1, are both identified here as specific, bounded next steps rather than open-ended future work.

## Conclusions

aging-cohort-harmonizer provides a local, configuration-driven workflow for transforming and auditing longitudinal aging-cohort data. Its assessed B_v1 and A1_v1 reproductions provide evidence for selected analysis-specific transformations, while the SHARE comparison identifies measurement and missingness differences that remain visible to users. Broader cross-cohort validity, comprehensive product comparisons, and public-release approvals remain necessary before treating the standard mapping as complete.

## Availability and requirements

- Project name: aging-cohort-harmonizer
- Project home page: https://github.com/HarryDoung/aging-cohort-harmonizer
- Archived version: GitHub Release v0.1.0, https://github.com/HarryDoung/aging-cohort-harmonizer/releases/tag/v0.1.0
- Operating systems: Windows and Ubuntu are targeted by CI
- Programming language: Python 3.10 or later
- Other requirements: pandas, NumPy, pyreadstat, PyYAML, and jsonschema. Parquet output requires the optional pyarrow dependency.
- License: GPL-3.0-or-later
- Restrictions: cohort source data must be obtained and used under the relevant provider's conditions. The package does not redistribute cohort data.

## Declarations

### Ethics approval and consent to participate

This study was a secondary analysis of fully de-identified data from the HRS, ELSA, SHARE, CHARLS, MHAS and KLoSA cohorts. The data are made available to registered or approved users under the data-use terms of the respective providers. The Ethics Committee of The Third People's Hospital Affiliated to Fujian University of Traditional Chinese Medicine determined that ethical approval was not required for this study because it involved no new human participants and no access to identifiable personal information. The requirement for informed consent for this secondary analysis was therefore waived. All original cohort studies obtained ethical approval and written informed consent from their respective institutional review boards in accordance with the Declaration of Helsinki.

### Consent for publication

Not applicable. This manuscript contains no participant-level information.

### Availability of data and materials

The synthetic fixtures and package code will be included in the archived software release. Cohort microdata and person-level derived outputs are not included. Access to HRS, ELSA, SHARE, CHARLS, MHAS, and KLoSA files is governed by their respective providers. Aggregate results were reviewed under the applicable provider disclosure rules.

### Competing interests

The authors declare that they have no competing interests.

### Funding

Not applicable. No funding or grant support was received for this work.

### Authors' contributions

HD and WH contributed equally to conceptualization, clinical interpretation, validation and writing—review and editing. HD additionally contributed to methodology, software, formal analysis, visualization, project administration and writing—original draft. SY contributed to clinical supervision, clinical interpretation, validation and writing—review and editing. QC contributed to statistical methodology, formal analysis, validation and writing—review and editing. LJ contributed to validation, reproducibility auditing, classification and outcome-model review, and writing—review and editing. All authors read and approved the final manuscript. LLM tools are not authors and do not meet authorship criteria.

### Acknowledgements

The authors acknowledge the teams that designed, collected and maintain the cohort resources used in this study. The Health and Retirement Study (HRS) is sponsored by the National Institute on Aging (grant number NIA U01AG009740) and is conducted by the University of Michigan. The English Longitudinal Study of Ageing (ELSA) is supported by the National Institute on Aging under Award Number R01AG017644 and by the NIHR Policy Research Programme (HEI 198_1074_03). The Survey of Health, Ageing and Retirement in Europe (SHARE) data used in this paper are from release 9.0.0, Waves 1–9, and are cited with the applicable SHARE wave DOIs: 10.6103/SHARE.w1.900, 10.6103/SHARE.w2.900, 10.6103/SHARE.w3.900, 10.6103/SHARE.w4.900, 10.6103/SHARE.w5.900, 10.6103/SHARE.w6.900, 10.6103/SHARE.w7.900, 10.6103/SHARE.w8.900 and 10.6103/SHARE.w9.900. The authors acknowledge the CHARLS team and the National School of Development at Peking University for the China Health and Retirement Longitudinal Study, the MHAS study team for the Mexican Health and Aging Study, and the Korea Employment Information Service for conducting and providing the Korean Longitudinal Study of Ageing (KLoSA). Gateway to Global Aging Data is acknowledged for the harmonized files and documentation used in the analysis. All datasets were accessed and used under the applicable provider terms.

### Authors' information

Shuhong Yao is the corresponding author. Hai Dong and Wusong Huang share first authorship. The authors' institutional affiliations are listed on the title page.

## List of abbreviations

A1, KLoSA analysis profile; ADL, activities of daily living; CVD, cardiovascular disease; ELSA, English Longitudinal Study of Ageing; HRS, Health and Retirement Study; IADL, instrumental activities of daily living; KLoSA, Korean Longitudinal Study of Ageing; LCA, latent class analysis; MHAS, Mexican Health and Aging Study; PSU, primary sampling unit; SHARE, Survey of Health, Ageing and Retirement in Europe.

## References

### Research and cohort profiles

- Lee J, Phillips D, Wilkens J, Gateway to Global Aging Data Team. Gateway to Global Aging Data: Resources for Cross-National Comparisons of Family, Social Environment, and Healthy Aging. *The Journals of Gerontology: Series B*. 2021;76(Suppl 1):S5-S16. doi:10.1093/geronb/gbab050.
- Sonnega A, Faul JD, Ofstedal MB, Langa KM, Phillips JW, Weir DR. Cohort Profile: the Health and Retirement Study (HRS). *International Journal of Epidemiology*. 2014;43(2):576-585. doi:10.1093/ije/dyu067.
- Steptoe A, Breeze E, Banks J, Nazroo J. Cohort profile: the English Longitudinal Study of Ageing. *International Journal of Epidemiology*. 2013;42(6):1640-1648. doi:10.1093/ije/dys168.
- Börsch-Supan A, Brandt M, Hunkler C, et al. Data Resource Profile: the Survey of Health, Ageing and Retirement in Europe (SHARE). *International Journal of Epidemiology*. 2013;42(4):992-1001. doi:10.1093/ije/dyt088.
- Zhao Y, Hu Y, Smith JP, Strauss J, Yang G. Cohort Profile: the China Health and Retirement Longitudinal Study (CHARLS). *International Journal of Epidemiology*. 2014;43(1):61-68. doi:10.1093/ije/dys203.
- Wong R, Michaels-Obregon A, Palloni A. Cohort Profile: the Mexican Health and Aging Study (MHAS). *International Journal of Epidemiology*. 2017;46(2):e2. doi:10.1093/ije/dyu263.
- Shin C. Korean Longitudinal Study of Ageing. In: Gu D, Dupre ME, editors. *Encyclopedia of Gerontology and Population Aging*. Springer; 2019. doi:10.1007/978-3-319-69892-2_342-1.

### Data products and software

- Maelstrom Research. Rmonize: Tools for Data Harmonization. CRAN. 2025. https://cran.r-project.org/package=Rmonize. Accessed 20 December 2026.
- OBiBa. Opal: data management and harmonization platform. https://www.obiba.org/pages/products/opal/. Accessed 20 December 2026.
- DataSHIELD Research Project. DataSHIELD: privacy-preserving federated analysis. https://datashield.org/about/. Accessed 20 December 2026.
