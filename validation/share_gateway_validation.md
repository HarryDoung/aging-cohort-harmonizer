# SHARE external reference comparison

The B_v1 output from Gateway Harmonized SHARE G was compared with two separately produced products from the same survey. The sampling frame and interviews are shared. The exercise tests agreement between published encodings and questionnaire extracts, within SHARE.

| Reference | Scope | Fields |
|---|---|---|
| easySHARE 9.0.0 | Gateway respondents linked by mergeid and wave in W1, W2 and W4–W9 | Sex, country, interview year, age, current smoking, BMI, ADL |
| SHARE W1 physical-health module, release 9.0.0 | Linked W1 respondents with at least one selection on the diagnosis checklist, including the none option | Self-reported diabetes, hypertension, stroke, heart disease |

Variable and response labels were checked against the Stata metadata for the exact local products. Values outside the declared comparison domain were treated as missing. Agreement uses jointly observed records. Missingness disagreement uses all linked records. The BMI comparison uses the intersection of the configured B range and comparison range of 12–70 kg/m², with an absolute tolerance of 0.1 kg/m². Other fields are compared exactly. The age comparison was repeated after taking the integer part of the easySHARE age as a diagnostic.

The diagnosis comparison treats a selected target item as yes and an unselected target item as no within the answered checklist. The heart-attack checkbox has a narrower label than Gateway's heart-problems indicator. For stroke, the observed aggregate difference alone does not identify a cause. Exact ADL agreement on linked observations does not establish item-level equivalence or applicability to other cohorts. Jointly observed smoking agrees at the published precision of the local comparison, while one-sided missingness is substantial. The diagnostic reports its direction and the share coded as current nonsmokers by B_v1.

The HRS Gateway D creation script reads a RAND HRS input. That dependency precludes treating the two files as fully independent for common fields carried over directly. The SHARE analysis does not test MHAS or other cohorts. It also does not establish validity against medical records.

The comparison is run by an account-holder-only local procedure using the existing five-cohort B_v1 export and the two authorized local SHARE inputs. The procedure writes a single Markdown report to a private output directory. Its wrapper is intentionally kept outside the public source tree. Percentages suppress positive small cells and their complements. The report is for local review and any sharing remains subject to the account holder's disclosure checks.

Product documentation is distributed with the two SHARE releases. [SHARE data products](https://share-eric.eu/data/data-set) · [Gateway harmonized data](https://g2aging.org/harmonized-data/get-data)
