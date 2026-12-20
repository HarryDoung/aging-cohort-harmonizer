import math
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(parents=True, exist_ok=True)

NAVY = "#19324d"
BLUE = "#2f6f9f"
TEAL = "#2a9d8f"
GOLD = "#e9c46a"
CORAL = "#e76f51"
INK = "#17202a"
MUTED = "#556575"
GRID = "#d8e1e8"
PANEL = "#f6f9fb"
WHITE = "#ffffff"


def svg_header(width, height, title, subtitle):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f"<style>text{{font-family:Arial,Helvetica,sans-serif;fill:{INK}}} .title{{font-size:30px;font-weight:700}} .subtitle{{font-size:16px;fill:{MUTED}}} .label{{font-size:17px;font-weight:600}} .small{{font-size:14px;fill:{MUTED}}} .tiny{{font-size:12px;fill:{MUTED}}}</style>",
        f'<rect width="{width}" height="{height}" fill="{WHITE}"/>',
        f'<text x="56" y="58" class="title">{escape(title)}</text>',
        f'<text x="56" y="88" class="subtitle">{escape(subtitle)}</text>',
    ]


def rounded_box(parts, x, y, w, h, fill, title, subtitle=None, stroke=GRID):
    parts.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
    )
    parts.append(f'<text x="{x + 18}" y="{y + 31}" class="label">{escape(title)}</text>')
    if subtitle:
        parts.append(f'<text x="{x + 18}" y="{y + 56}" class="small">{escape(subtitle)}</text>')


def workflow():
    W, H = 1800, 980
    p = svg_header(
        W,
        H,
        "Configuration-driven validation workflow",
        "Workflow from authorized cohort files through profiles, outputs and reproducibility checks",
    )
    p.append(
        f'<defs><marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="{MUTED}"/></marker></defs>'
    )
    p.append(
        f'<rect x="40" y="122" width="1720" height="790" rx="20" fill="{PANEL}" stroke="{GRID}"/>'
    )
    # Column headings
    for x, text in [
        (70, "Authorized source files"),
        (510, "Reviewed profiles"),
        (930, "Harmonized outputs"),
        (1350, "Validation evidence"),
    ]:
        p.append(f'<text x="{x}" y="162" class="label">{escape(text)}</text>')
    cohorts = ["HRS", "ELSA", "SHARE", "CHARLS", "MHAS", "KLoSA"]
    ys = [205, 295, 385, 475, 565, 655]
    for cohort, y in zip(cohorts, ys):
        rounded_box(
            p,
            70,
            y,
            250,
            62,
            WHITE,
            cohort,
            "local Stata inputs",
            stroke=BLUE if cohort != "MHAS" else CORAL,
        )
        p.append(
            f'<path d="M320 {y + 31} C390 {y + 31}, 420 {y + 31}, 485 {y + 31}" fill="none" stroke="{BLUE if cohort != "MHAS" else CORAL}" stroke-width="4" opacity="0.7" marker-end="url(#arrow)"/>'
        )
    profiles = [
        ("Standard", 220, TEAL, "reviewed mapping"),
        ("B_v1", 420, BLUE, "reproduction profile"),
        ("A1_v1", 620, GOLD, "KLoSA analysis profile"),
    ]
    for name, y, color, sub in profiles:
        rounded_box(p, 510, y, 285, 82, color, name, sub, stroke=color)
    # outputs
    outputs = [
        ("Person-wave table", 225, TEAL, "variables + coverage"),
        ("Person-level table", 420, BLUE, "entry covariates"),
        ("Model intervals", 615, GOLD, "risk sets + events"),
    ]
    for name, y, color, sub in outputs:
        rounded_box(p, 930, y, 285, 82, WHITE, name, sub, stroke=color)
        p.append(
            f'<path d="M795 {y + 41} C850 {y + 41}, 880 {y + 41}, 930 {y + 41}" fill="none" stroke="{color}" stroke-width="5" marker-end="url(#arrow)"/>'
        )
    evidence = [
        ("Data agreement", 210, TEAL, "variables, death, status"),
        ("Design partitions", 380, BLUE, "household, stratum, PSU"),
        ("Model reproduction", 550, GOLD, "risk sets, HR, pooling"),
        ("Disclosure-aware reports", 720, CORAL, "aggregate-only outputs"),
    ]
    for name, y, color, sub in evidence:
        rounded_box(p, 1350, y, 330, 82, color, name, sub, stroke=color)
        p.append(
            f'<path d="M1215 {y + 41} C1270 {y + 41}, 1300 {y + 41}, 1350 {y + 41}" fill="none" stroke="{color}" stroke-width="5" marker-end="url(#arrow)"/>'
        )
    p.append(
        '<text x="70" y="870" class="tiny">MHAS runs are controlled by an authorized data user in an isolated local environment. The diagram contains no participant-level records.</text>'
    )
    p.append("</svg>")
    (OUT / "figure1_workflow.svg").write_text("\n".join(p), encoding="utf-8")


def bubble():
    W, H = 1800, 1120
    p = svg_header(
        W,
        H,
        "SHARE external-reference concordance",
        "Agreement among jointly observed linked records; bubble area encodes one-sided missingness when reported",
    )
    left, right, top, bottom = 300, 1600, 210, 900
    x0, x1 = 99.5, 100.05
    rows = [
        ("easySHARE · sex", 100.00, 0.00, BLUE),
        ("easySHARE · country", 100.00, 0.00, BLUE),
        ("easySHARE · interview year", 100.00, 0.00, BLUE),
        ("easySHARE · age (integerized)", 99.67, None, BLUE),
        ("easySHARE · smoking", 100.00, 65.55, BLUE),
        ("easySHARE · BMI", 100.00, 0.27, BLUE),
        ("easySHARE · ADL count", 100.00, 0.00, BLUE),
        ("raw W1 · diabetes", 100.00, 0.00, TEAL),
        ("raw W1 · hypertension", 100.00, 0.00, TEAL),
        ("raw W1 · stroke", 99.89, 0.00, TEAL),
        ("raw W1 · heart disease", 99.75, 0.00, TEAL),
    ]
    chart_h = bottom - top
    step = chart_h / (len(rows) - 1)
    # grid and x labels
    for tick in [99.5, 99.6, 99.7, 99.8, 99.9, 100.0]:
        x = left + (tick - x0) / (x1 - x0) * (right - left)
        p.append(
            f'<line x1="{x:.1f}" y1="{top - 20}" x2="{x:.1f}" y2="{bottom + 20}" stroke="{GRID}" stroke-width="1"/>'
        )
        p.append(
            f'<text x="{x:.1f}" y="{bottom + 55}" class="small" text-anchor="middle">{tick:.1f}%</text>'
        )
    p.append(
        f'<line x1="{left}" y1="{bottom + 20}" x2="{right}" y2="{bottom + 20}" stroke="{INK}" stroke-width="2"/>'
    )
    p.append(
        f'<text x="{(left + right) / 2}" y="{bottom + 92}" class="label" text-anchor="middle">Agreement among jointly observed records</text>'
    )
    for i, (label, agreement, missing, color) in enumerate(rows):
        y = top + i * step
        x = left + (agreement - x0) / (x1 - x0) * (right - left)
        radius = 10 if missing is None else 10 + math.sqrt(missing) * 2.8
        p.append(
            f'<text x="{left - 22}" y="{y + 6:.1f}" class="small" text-anchor="end">{escape(label)}</text>'
        )
        p.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1"/>'
        )
        p.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" fill="{color}" fill-opacity="0.82" stroke="{WHITE}" stroke-width="2"/>'
        )
        p.append(
            f'<text x="{min(x + radius + 10, right - 5):.1f}" y="{y + 5:.1f}" class="tiny">{agreement:.2f}%</text>'
        )
    # legend
    p.append(
        f'<circle cx="420" cy="1010" r="13" fill="{BLUE}" fill-opacity="0.82"/><text x="445" y="1016" class="small">easySHARE 9.0.0</text>'
    )
    p.append(
        f'<circle cx="700" cy="1010" r="13" fill="{TEAL}" fill-opacity="0.82"/><text x="725" y="1016" class="small">SHARE W1 physical-health module</text>'
    )
    p.append(
        f'<circle cx="1120" cy="1010" r="10" fill="{MUTED}" fill-opacity="0.5"/><text x="1145" y="1016" class="small">small or unreported one-sided missingness</text>'
    )
    p.append(
        f'<circle cx="1450" cy="1010" r="24" fill="{MUTED}" fill-opacity="0.5"/><text x="1490" y="1016" class="small">larger one-sided missingness</text>'
    )
    p.append("</svg>")
    (OUT / "figure2_share_concordance_bubble.svg").write_text("\n".join(p), encoding="utf-8")


def scaling():
    W, H = 1600, 980
    p = svg_header(
        W,
        H,
        "Synthetic sequence scaling",
        "Sequence-table construction time for hand-authored synthetic person-wave inputs",
    )
    left, right, top, bottom = 220, 1450, 210, 780
    rows = [(100, 0.442), (1000, 4.357), (5000, 21.508)]
    x_max, y_max = 5000, 24
    for tick in [0, 1000, 2000, 3000, 4000, 5000]:
        x = left + tick / x_max * (right - left)
        p.append(
            f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{bottom}" stroke="{GRID}" stroke-width="1"/>'
        )
        p.append(
            f'<text x="{x:.1f}" y="{bottom + 48}" class="small" text-anchor="middle">{tick:,}</text>'
        )
    for tick in [0, 6, 12, 18, 24]:
        y = bottom - tick / y_max * (bottom - top)
        p.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1"/>'
        )
        p.append(
            f'<text x="{left - 20}" y="{y + 5:.1f}" class="small" text-anchor="end">{tick}</text>'
        )
    p.append(
        f'<line x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}" stroke="{INK}" stroke-width="2"/>'
    )
    p.append(
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{bottom}" stroke="{INK}" stroke-width="2"/>'
    )
    points = []
    for persons, seconds in rows:
        x = left + persons / x_max * (right - left)
        y = bottom - seconds / y_max * (bottom - top)
        points.append(f"{x:.1f},{y:.1f}")
        p.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="10" fill="{BLUE}"/>')
        p.append(f'<text x="{x + 16:.1f}" y="{y - 12:.1f}" class="small">{seconds:.3f} s</text>')
    p.append(
        f'<polyline points="{" ".join(points)}" fill="none" stroke="{BLUE}" stroke-width="5"/>'
    )
    p.append(
        f'<text x="{(left + right) / 2:.1f}" y="{bottom + 92}" class="label" text-anchor="middle">Synthetic persons</text>'
    )
    p.append(
        f'<text x="70" y="{(top + bottom) / 2:.1f}" class="label" transform="rotate(-90 70 {(top + bottom) / 2:.1f})" text-anchor="middle">Seconds</text>'
    )
    p.append(
        '<text x="220" y="870" class="tiny">Timings cover sequence-table construction only. They do not include input reading, harmonization or model fitting.</text>'
    )
    p.append("</svg>")
    (OUT / "figure3_synthetic_scaling.svg").write_text("\n".join(p), encoding="utf-8")


if __name__ == "__main__":
    workflow()
    bubble()
    scaling()
    print("Wrote three manuscript figures")
