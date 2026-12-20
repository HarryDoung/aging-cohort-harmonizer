# Data-use and release confirmation checklist

Before public release, confirm with each data account holder the citation, acknowledgement, redistribution and summary-disclosure requirements that apply to this package's mappings and reports.

| Cohort | Citation and attribution | Derived metadata permission | Account-holder confirmation |
|---|---|---|---|
| HRS | Pending confirmation | Pending confirmation | Pending |
| ELSA | Pending confirmation | Pending confirmation | Pending |
| SHARE | Confirm DOI and required citation wording | Pending confirmation | Pending |
| CHARLS | Pending confirmation | Pending confirmation | Pending |
| MHAS | Pending confirmation | Pending confirmation | Pending |
| KLoSA | Pending confirmation | Pending confirmation | Pending |

The repository excludes source files and row-level outputs. The CLI's local harmonized data contains person identifiers and is not a public artifact. Quality reports currently omit counts, but package-generated real-data summaries have not had a small-cell disclosure review. Account-holder authorization and output review are required before sharing real-data-derived content.

### MHAS AI policy clarification

Reviewed 2026-12-15 against the [MHAS AI and LLM Use Policy](https://mhasweb.org/home/AI-llm-use-policy.html), last updated October 2026. The policy distinguishes AI work on public-facing documentation and code from AI access to individual-level data.

- Permitted uses include asking AI to write analysis code from public documentation when no MHAS microdata are uploaded, shared with, indexed by, or processed by the AI tool. Public codebooks, questionnaires, and study-level metadata may be used with AI.
- The policy permits aggregate group or population estimates to be shared with AI when they contain no individual-level records and cannot identify participants. Account-holder disclosure rules still apply.
- Prohibited uses include giving AI tools person-level or household-level MHAS data, or using the tools to manage, process, or analyze those microdata. This includes public-use, imputed, constructed, ancillary, Gateway Harmonized, restricted, and sensitive products.
- The policy classifies ordinary cloud or enterprise AI as unavailable for microdata use. An air-gapped Type 3 system may be considered case by case after contacting MHAS. It is not automatic approval.
- AI editor features that index or upload local MHAS files must be disabled, and the files must be outside directories accessible to those features.

Therefore, the author may run the package locally on MHAS files outside the AI tool's access, indexing, execution, or analysis. The user may share only provider-permitted, non-identifying aggregate results with AI after applying the applicable disclosure rules. The earlier AI-controlled all-cohort run remains discarded because an AI tool executed the processing against those files. The official policy permits AI code assistance based on public materials when no microdata is shared with or processed by the AI.

Gateway's current download page states that users of Gateway Harmonized datasets must comply with both the originating study's and Gateway's citation and acknowledgement requirements. The Gateway FAQ also requests notifying its team of written analyses using Gateway Harmonized data. SHARE citation language is release-specific and requires citing each used wave dataset and DOI. HRS public-use products require product-specific citations and sending research products to HRS. CHARLS requires its prescribed acknowledgement and prohibits publishing original microdata. These requirements must be reconciled against the specific releases and account-holder agreements used before publication.

### Processing incident and evidence disposition

On 2026-12-15, an AI-controlled local run read MHAS microdata while producing a comparison and a wave-level breakdown. No row-level records were shared in the conversation, but the run itself is outside the project's MHAS processing boundary. The AI-controlled comparison rerun, wave breakdown, and any performance result derived from that execution are discarded and must not be cited. The account-holder-run initial aggregate report of 1,628 heart-disease mismatches and 92.9% overall agreement is retained as the pre-reconciliation result. The fallback rule itself was derived from B's public code and tested on synthetic records.

The replacement workflow is code-only review plus synthetic testing in the AI workspace. The registered account holder must run the MHAS pipeline and comparison in an isolated terminal that the AI tool cannot access, then apply the account holder's disclosure review before sharing any aggregate result. The repository records this event so the discarded outputs cannot be mistaken for authorized evidence.
