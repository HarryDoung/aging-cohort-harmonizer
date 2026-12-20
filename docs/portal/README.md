# Coverage portal

`index.html` is a static, metadata-only view generated from the reviewed mapping YAML. It contains variable labels, source templates, profile-specific coverage status, and wave labels. It does not read cohort files or embed validation statistics.

Regenerate it from the repository root with:

```powershell
.venv\Scripts\python.exe -m tools.build_coverage_portal
```

The page is a local review artifact. Publication still requires the account-holder, disclosure, citation, and repository-history checks recorded in `dev_docs/release_review_status.md`.
