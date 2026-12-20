# Hand-built synthetic fixtures

Run `py -3.12 tools/make_synthetic.py` from the repository root to regenerate
the cohort Stata files, their CSV counterparts, and `trap_manifest.json`.
Every value is a deterministic fictional constant defined by the generator.
The generator reads only the public mapping YAML to enumerate field names and
wave columns. It never reads cohort data or derives values from real distributions.

Each cohort core fixture has five authored rows so its identifiers, wave columns,
missing representations, and trap cases can be tested. KLoSA also has separate
harmonized, raw W1, and EOL files. SHARE has a second version without the W7
weight alternate. Stata header timestamps are normalized to a fixed value so
regeneration produces byte-identical `.dta` files. The row count is synthetic
fixture structure, not a study count.

See [`../TRAPS.md`](../TRAPS.md) for the T01–T13 fixture register and tests.
