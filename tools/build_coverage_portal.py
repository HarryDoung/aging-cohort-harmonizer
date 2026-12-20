"""Build a metadata-only static coverage portal from the reviewed mapping."""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
from typing import Any

import yaml

from aging_cohort_harmonizer.config import merge_profile


def _cohort_waves(mapping: dict[str, Any], cohort: str) -> list[int]:
    status = mapping.get("variables", {}).get("wave_interview_status", {})
    spec = status.get("cohorts", {}).get(cohort, {})
    waves = set(spec.get("waves", []))
    waves.update(spec.get("structural_unavailable_waves", []))
    if not waves:
        return []
    return sorted(int(wave) for wave in waves)


def _coverage_status(spec: dict[str, Any] | None, wave: int) -> tuple[str, str | None]:
    if spec is None:
        return "not_in_source", None
    unavailable = spec.get("structural_unavailable_waves", [])
    if wave in unavailable:
        return "structural_unavailable", None
    status = spec.get("status")
    if status == "not_in_source":
        return "not_in_source", None
    available_waves = spec.get("waves")
    if available_waves is not None and wave not in available_waves:
        return "not_in_source", None
    if spec.get("source") is None or status in {
        "pending_codebook_review",
        "not_mapped_in_current_code",
        "not_in_current_mapping",
    }:
        return "pending_review", None
    if (
        spec.get("missing") == "pending_codebook_review"
        or spec.get("valid_range") == "pending_codebook_review"
    ):
        return "pending_review", None
    source = spec.get("source_by_wave", {}).get(str(wave), spec.get("source"))
    return "mapped", source if isinstance(source, str) else None


def portal_data(mapping_document: dict[str, Any]) -> dict[str, Any]:
    """Return profile-specific coverage metadata without reading cohort data."""
    cohorts = list(
        dict.fromkeys(
            cohort
            for variable in mapping_document.get("variables", {}).values()
            for cohort in variable.get("cohorts", {})
        )
    )
    profiles = {}
    for profile in ["standard", *mapping_document.get("profiles", {}).keys()]:
        mapping = merge_profile(mapping_document, profile)
        waves_by_cohort = {cohort: _cohort_waves(mapping, cohort) for cohort in cohorts}
        variables = []
        for name, variable in mapping.get("variables", {}).items():
            cohort_rows = {}
            for cohort in cohorts:
                spec = variable.get("cohorts", {}).get(cohort)
                coverage = []
                for wave in waves_by_cohort[cohort]:
                    status, source = _coverage_status(spec, wave)
                    coverage.append({"wave": wave, "status": status, "source": source})
                cohort_rows[cohort] = coverage
            variables.append(
                {
                    "name": name,
                    "label": variable.get("label", name),
                    "type": variable.get("type", "unspecified"),
                    "gateway": variable.get("gateway"),
                    "comparability": variable.get("comparability", "pending"),
                    "cohorts": cohort_rows,
                }
            )
        profiles[profile] = variables
    return {"cohorts": cohorts, "profiles": profiles}


def render_portal(data: dict[str, Any]) -> str:
    """Render the coverage metadata as a self-contained static HTML page."""
    encoded = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    profiles = list(data["profiles"])
    options = "\n".join(
        f'<option value="{html.escape(profile)}">{html.escape(profile)}</option>'
        for profile in profiles
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="Metadata-only variable and wave coverage for aging-cohort harmonization profiles.">
  <title>Aging cohort harmonization coverage</title>
  <style>
    :root {{ color-scheme: light; font-family: Inter, "Segoe UI", sans-serif; color: #17252c; background: #f2f5f2; }}
    body {{ margin: 0; }}
    header {{ background: #153a35; color: #f5f5ec; padding: 2.4rem max(1.2rem, calc((100vw - 1200px) / 2)); }}
    header p {{ max-width: 760px; line-height: 1.6; color: #d5e2d9; }}
    main {{ max-width: 1200px; margin: 0 auto; padding: 1.5rem 1rem 4rem; }}
    .controls {{ display: flex; flex-wrap: wrap; align-items: center; gap: .75rem; margin: 1rem 0; }}
    select {{ font: inherit; padding: .55rem .7rem; border: 1px solid #9eada4; border-radius: .4rem; background: white; }}
    .legend {{ display: flex; flex-wrap: wrap; gap: .5rem; margin: 1rem 0; }}
    .tag {{ display: inline-block; border-radius: 999px; padding: .18rem .55rem; font-size: .78rem; white-space: nowrap; }}
    .mapped {{ background: #d4e9dc; color: #174b35; }}
    .pending_review {{ background: #f8e8be; color: #62430c; }}
    .structural_unavailable {{ background: #dce5ed; color: #32495e; }}
    .not_in_source {{ background: #e7e9e8; color: #59635e; }}
    .table-wrap {{ overflow-x: auto; background: white; border: 1px solid #d7dfd9; border-radius: .7rem; }}
    table {{ border-collapse: collapse; width: 100%; min-width: 900px; }}
    th, td {{ border-bottom: 1px solid #e6ebe7; text-align: left; vertical-align: top; padding: .7rem; }}
    th {{ background: #eaf0eb; position: sticky; top: 0; }}
    td:first-child {{ min-width: 230px; }}
    .variable {{ font-weight: 650; }}
    .sub {{ display: block; color: #61716a; font-size: .8rem; margin-top: .2rem; }}
    .wave-list {{ display: flex; flex-wrap: wrap; gap: .25rem; max-width: 330px; }}
    details {{ margin-top: .22rem; }}
    details summary {{ cursor: pointer; color: #34574a; font-size: .82rem; }}
    .source {{ display: block; overflow-wrap: anywhere; font-family: "IBM Plex Mono", Consolas, monospace; font-size: .75rem; }}
    .notice {{ border-left: 4px solid #c58a25; background: #fff8e9; padding: .8rem 1rem; line-height: 1.5; }}
    footer {{ color: #5b6d64; font-size: .85rem; margin-top: 1.5rem; }}
  </style>
</head>
<body>
  <header>
    <h1>Aging-cohort variable coverage</h1>
    <p>Review the configured variable definitions and wave availability by analysis profile. This page is generated from mapping metadata and contains no participant records or statistics.</p>
  </header>
  <main>
    <div class="notice">Mappings marked pending require codebook review. A mapped status records a configured source and does not establish cross-cohort measurement equivalence. MHAS data must not be processed using AI tools under its current terms.</div>
    <div class="controls"><label for="profile">Analysis profile</label><select id="profile">{options}</select></div>
    <div class="legend" aria-label="Coverage status legend">
      <span class="tag mapped">mapped</span><span class="tag pending_review">pending review</span>
      <span class="tag structural_unavailable">structurally unavailable</span><span class="tag not_in_source">not in source</span>
    </div>
    <div class="table-wrap"><table><thead><tr><th>Variable</th>{"".join(f"<th>{html.escape(c)}</th>" for c in data["cohorts"])}</tr></thead><tbody id="coverage"></tbody></table></div>
    <footer>Generated from the reviewed YAML mapping. Wave labels describe source/configuration coverage. No files or outputs derived from participant-level data are embedded.</footer>
  </main>
  <script>
    const portal = {encoded};
    const labels = {{mapped: 'mapped', pending_review: 'pending', structural_unavailable: 'structural', not_in_source: 'not in source'}};
    function render() {{
      const profile = document.getElementById('profile').value;
      const body = document.getElementById('coverage');
      body.replaceChildren();
      for (const variable of portal.profiles[profile]) {{
        const row = document.createElement('tr');
        const title = document.createElement('td');
        const label = document.createElement('span');
        label.className = 'variable';
        label.textContent = variable.label;
        const subtitle = document.createElement('span');
        subtitle.className = 'sub';
        subtitle.textContent = `${{variable.name}} · ${{variable.type}} · ${{variable.comparability}}`;
        title.append(label, subtitle);
        row.append(title);
        for (const cohort of portal.cohorts) {{
          const cell = document.createElement('td');
          const list = document.createElement('div');
          list.className = 'wave-list';
          for (const item of variable.cohorts[cohort]) {{
            const tag = document.createElement('span');
            tag.className = `tag ${{item.status}}`;
            tag.textContent = `W${{item.wave}} ${{labels[item.status]}}`;
            list.append(tag);
          }}
          cell.append(list);
          const sources = [...new Set(variable.cohorts[cohort].map((item) => item.source).filter(Boolean))];
          if (sources.length) {{
            const details = document.createElement('details');
            const summary = document.createElement('summary');
            summary.textContent = 'Source mapping';
            details.append(summary);
            for (const source of sources) {{
              const code = document.createElement('code');
              code.className = 'source';
              code.textContent = source;
              details.append(code);
            }}
            cell.append(details);
          }}
          row.append(cell);
        }}
        body.append(row);
      }}
    }}
    document.getElementById('profile').addEventListener('change', render);
    render();
  </script>
</body>
</html>
"""


def build_portal(mapping_path: Path, output_path: Path) -> None:
    """Build the static page from the checked-in mapping YAML."""
    mapping_document = yaml.safe_load(mapping_path.read_text(encoding="utf-8"))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_portal(portal_data(mapping_document)), encoding="utf-8")


def main() -> None:
    """Run the coverage portal generator from its command-line interface."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mapping",
        type=Path,
        default=Path("src/aging_cohort_harmonizer/mappings/harmonization.yaml"),
    )
    parser.add_argument("--output", type=Path, default=Path("docs/portal/index.html"))
    args = parser.parse_args()
    build_portal(args.mapping, args.output)


if __name__ == "__main__":
    main()
