# Synthetic trap register

Fixtures are authored in `tools/make_synthetic.py`. Values are fixed fictional
examples chosen to exercise edge cases. The generator does not read source
datasets, observed distributions, frequencies, extrema, or row order.

| ID | Fixture condition | Regression test |
|---|---|---|
| T01 | Person IDs overlap across cohorts and SHARE household IDs overlap across countries. | `test_T01_cross_cohort_and_cross_country_key_collisions` |
| T02 | HRS stratum 1 contains one distinct PSU. | `test_T02_single_psu_stratum_is_present` |
| T03 | All 16 HRS `r{wave}diabe` columns contain system missing, declared user-missing `d`, and undeclared positive sentinel `97`. | `test_T03_hrs_diabetes_fixture_has_all_required_missing_cases` |
| T04 | KLoSA master and raw W1 both contain `country`, so joins require explicit prefixes. | `test_T04_klosa_join_fixture_keeps_overlapping_country_columns` |
| T05 | KLoSA `pid` values are strings with leading zeroes in the harmonized and raw W1 files. | `test_T05_klosa_pid_leading_zeroes_survive_stata_and_csv` |
| T06 | One KLoSA harmonized row has missing `raestrat`. | `test_T06_klosa_stratum_missing_value_is_present` |
| T07 | KLoSA ED 11 appears under strata 1 and 2 after joining by `pid`. | `test_T07_klosa_ed_crosses_strata` |
| T08 | SHARE W7 has paired fixture versions with and without `r7wtrespc`. | `test_T08_share_w7_weight_column_variants` |
| T09 | ELSA mapping uses `hh{wave}hhidc`; fixture omits the unmapped `hh{wave}hhid` family. | `test_T09_elsa_mapped_household_key_fixture` |
| T10 | ELSA weights include zero, a negative value, and system missing. The household key is missing on one row. | `test_T10_invalid_weight_and_missing_psu_values` |
| T11 | SHARE wave 3 is structural absence while wave 10 is deliberately undeclared in the trap manifest. | `test_T11_structural_and_undeclared_wave_case` |
| T12 | KLoSA `r1wtresp` and `raw_w1.w01wgt_c` differ for one PID. | `test_T12_klosa_weight_crosscheck_mismatch` |
| T13 | Codebook-dependent missing rules (unlabelled or ambiguous codes) stay pending; reviewed rules use explicit `codes` and the mapping records its review basis. | `test_T13_mapping_pending_status_is_present` |

These fixture tests assert that the trap inputs are present. Detection behavior is
tested with the corresponding package modules as those modules are implemented.
