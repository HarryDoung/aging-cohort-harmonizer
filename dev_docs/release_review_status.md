# Compliance and release review status

This file records project-side controls. It does not establish permission to redistribute any source-specific metadata or analysis result.

- Source data and person-level harmonized outputs remain local and are excluded from Git.
- Synthetic fixtures are hand-authored and are not sampled from participant records.
- The quality report records rules and context, not counts or person identifiers.
- The CLI harmonized data output includes cohort-prefixed person identifiers. It is intended for authorized local analysis and must not be published.
- Small-cell review has not been run on package-generated real-data outputs. Do not publish derived summaries until each data account holder's disclosure rules are checked and the required suppression is applied.
- SHARE citation and DOI wording, account-holder output permissions, and the other cohort-specific terms require confirmation by the relevant account holders.
- GitHub publication and Zenodo DOI registration are not complete. No external repository or DOI is configured.
- The project remains in validation and is not ready for submission to the original target journals. The direct related-software comparison, full analysis replications, account-holder review, and release archive remain outstanding.
- The MHAS AI policy permits AI assistance with public documentation and code when no microdata is shared with or processed by AI. It permits safe aggregate estimates that do not contain person-level records or allow re-identification. AI must not access, index, manage, process, or analyze MHAS microdata. See `dev_docs/compliance_review.md` for the policy distinctions. The earlier AI-controlled data run remains excluded from evidence.

## Remaining stage 4 work

| Item | Status | Evidence or blocker |
|---|---|---|
| B_v1 disease variables, demographics and frozen death interval flags | Partially verified | The account holder's five-cohort isolated report shows 100% agreement for assessed disease, demographic, behavior, death-event and interview-status variables. The revised report will disclose cohort-specific denominators, subject to the cell-suppression rule. ADL events have no discrepancies in the separate 12-section risk-set report. |
| B_v1 household keys and design partitions | Verified within all six cohorts | The account holder's five-cohort and separate MHAS-only reports both pass the household-key, stratum-partition, PSU-partition and structural-wave checks. Stratum and PSU equivalence was assessed within each cohort. |
| B_v1 risk-set eligibility, ADL, hazard ratios and Taylor sensitivity | Verified for assessed outputs | The separate MHAS and five-cohort reports each found no discrepancies across the 12 risk-set sections. The six-cohort audit matched the frozen cohort inputs and pooled REML estimates for both the main and Taylor-weighted models. |
| B_v1 full-export sequence labels | Source rule implemented, rerun pending | B's source code defines separate legacy labels for same-wave onset at entry and after entry. B_v1 now mirrors that rule in synthetic tests. The account holder must rerun the isolated full-export comparison to verify literal equality. |
| A1_v1 baseline outcomes, covariates and survey design | Partially verified | KLoSA health-variable agreement and design checks pass. Baseline covariate, date and design-key derivation/comparison are implemented and synthetically tested, but need a real-data rerun; ADL/IADL remain incomplete. |
| A1 latent classes, bootstrap and W1 outcome models | Verified for assessed outputs | The original A1 fitters, applied to KLoSA inputs generated with `A1_v1`, reproduced the LCA tables and assignments, all 100 LCA bootstrap replicates, disability risk intervals, the primary mortality and disability models, time-varying mortality estimates, and the competing-risk disability cumulative incidence and confidence intervals. |
| Gateway external reference agreement | SHARE assessed | Eleven variables were compared against easySHARE 9.0.0 and the raw SHARE W1 health module. Age precision, smoking missingness and diagnosis wording limit comparisons. The other cohorts lack independent quantitative evidence in this check. |
| Per-cohort and synthetic-scaling performance | Partially completed | The hand-built synthetic sequence benchmark now covers 100, 1,000 and 5,000 people. Current-code end-to-end timing and memory by cohort remain to be run by the account holder, with hardware and software details recorded. Multi-machine acceleration is outside the paper's planned performance claim. |
| MHAS real-data validation | User-run outside AI data access | AI may help author code from public materials. The user can run that code in an environment inaccessible to AI and share only aggregate results meeting MHAS disclosure rules. The earlier AI-controlled data run remains discarded. |

## Remaining release work

- Confirm exact product versions, citations, acknowledgements, output permissions, and disclosure thresholds with each data account holder.
- Confirm the author's legal name, affiliation, and preferred citation metadata before finalizing the paper and `CITATION.cff`.
- Complete the related-work review and substantiate novelty and research impact before choosing or submitting to a journal.
- The paper now contains cited study-profile references for the six named cohorts. Add exact product/version citations for any datasets used, and cite software dependencies actually retained in the final package.
- `paper/journal_fit.md` records a provisional BMC Medical Research Methodology target from the original plan. The software-article criteria call for broad utility, direct related-software comparison, anonymous reviewer access, an archived release, and a structured manuscript; these are not met yet.
- `validation/mhas_user_run_guide.md` describes how the registered user can complete MHAS validation while keeping the AI tool outside the data, process, and output directories.
- Configure an approved public remote and prepare a reviewed clean publication history. The current Git history contains a personal email and local absolute paths, and no remote is configured.
- Complete the repository-wide public-content and small-cell review after validation is finished. The local real-data outputs are ignored and are not publication-ready artifacts.
- Add dependency and cohort-data references to the manuscript, and record exact AI tools/models and human review responsibilities in the disclosure.
- Obtain account-holder and author review before creating a public release, Zenodo DOI, or submission package.

## Stage 5 portal draft

- `docs/portal/index.html` is generated from the checked-in mapping only. It presents profile-specific variable/wave coverage and source templates, and it does not read cohort files or contain validation statistics.
- Regenerate with `.venv\Scripts\python.exe -m tools.build_coverage_portal`. The local static page is ready for review; public hosting remains subject to the release checks above.
