# Frozen B model script provenance

The model files preserve the original cohort-specific cloglog models, risk-set construction, household-clustered covariance, and REML meta-analysis for isolated validation. `fit_models_meta.py` has isolated-run guards that preserve empty or insufficient-cohort meta tables as schema-complete tables, including the leave-one-cohort-out table, so a single-cohort run reports pending rather than crashing.

| File | Source file | SHA-256 |
| --- | --- | --- |
| `fit_models_meta.py` | `analysis/cmm_sequence/scripts/fit_models_meta.py` with isolated-run empty-meta guards | `58E8ADABF785E3E9C5D817E90DDD19B2E38B57CBD8BA80C4A9EC04A15FF39985` |
| `common.py` | `analysis/cmm_sequence/scripts/common.py` | `164336ADD0916E34B5258E481F0095C032B2B02836DA4F6DFBEA8DB447BE8237` |

The runner stages candidate person and interval inputs in the legacy directory layout and supplies `CMM_DERIVED_DIR` and `CMM_MODEL_OUT_DIR`. All generated group counts, diagnostics, and model estimates must remain in the account holder's private environment. The scripts do not contain cohort data.
