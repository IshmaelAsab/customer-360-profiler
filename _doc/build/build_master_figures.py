"""Figures for the master documentation: semantic-model diagram drawn from the parsed TMDL relationships.

    .venv\\Scripts\\python.exe _doc\\build\\build_master_figures.py
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

HERE = Path(__file__).parent
FIG = HERE / "figures"
FIG.mkdir(exist_ok=True)
m = json.loads((HERE / "model_dictionary.json").read_text(encoding="utf-8"))
RED, DARK, TEAL, GREY, LIGHT = "#E60000", "#4A4D4E", "#007C92", "#AFAFAF", "#F2F2F2"

POS = {  # x, y (centre), kind
    "Calendar": (5.0, 8.6, "dim"), "Orders": (5.0, 5.6, "fact"), "OrderLines": (1.6, 3.2, "fact"),
    "Products": (1.6, 0.9, "dim"), "Campaigns": (1.6, 6.6, "dim"), "ZipCensus": (5.0, 2.4, "dim"),
    "Customers": (9.0, 5.6, "dim"), "Households": (13.0, 5.6, "dim"), "Customer Analytics": (13.0, 8.6, "py"),
    "Subscribers": (9.0, 8.6, "fact"),
}
DISCONNECTED = [("Cutoff Date", "helper"), ("Relative Year", "helper"), ("Tenure Days", "helper"), ("KPI Selector", "helper"),
                ("Contact Budget", "helper"), ("C360 Results", "py"), ("C360 Tests", "py"), ("Subscriber Survival", "py"),
                ("_Measures", "helper")]
FILL = {"fact": RED, "dim": DARK, "py": TEAL, "helper": GREY}
rows = {t["name"]: t for t in m["tables"]}


def box(ax, x, y, name, kind, w=2.5, h=0.95):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc=FILL[kind], ec="white", lw=1.5, zorder=3))
    t = rows.get(name, {})
    sub = f"{len(t.get('columns', []))} columns" + (f", {len(t['measures'])} measures" if t.get("measures") else "")
    ax.text(x, y + 0.13, name, ha="center", va="center", color="white", fontsize=9.5, fontweight="bold", zorder=4)
    ax.text(x, y - 0.22, sub, ha="center", va="center", color="white", fontsize=7, zorder=4)


fig, ax = plt.subplots(figsize=(14.5, 8.4))
seen = {}
ax.set_xlim(-0.2, 19.6)
ax.set_ylim(-0.2, 9.6)
ax.axis("off")
for r in m["relationships"]:
    a = r["from"].split(".")[0].strip("'")
    b = r["to"].split(".")[0].strip("'")
    if a not in POS or b not in POS:
        continue
    (x1, y1, _), (x2, y2, _) = POS[a], POS[b]
    k = tuple(sorted((a, b)))
    off = 0.18 * seen.get(k, 0)
    seen[k] = seen.get(k, 0) + 1
    y1, y2 = y1 + off, y2 + off
    style = "-" if r["active"] else (0, (4, 3))
    col = TEAL if r["crossFilter"] == "bothDirections" else DARK
    ax.plot([x1, x2], [y1, y2], color=col, lw=1.6, ls=style, zorder=1)
    f = 0.5 if r["active"] or abs(y1 - y2) < 0.5 else 0.3
    mx, my = x1 + (x2 - x1) * f, y1 + (y2 - y1) * f
    card = ("1" if r["fromCardinality"] == "one" else "*") + " : 1"
    lab = r["from"].split(".")[-1]
    ax.text(mx, my + (0.12 if abs(y1 - y2) > 0.5 else 0.08 + off * 2.2), f"{lab}  {card}" + ("  (inactive)" if not r["active"] else "") + ("  both ways" if r["crossFilter"] == "bothDirections" else ""),
            ha="center", va="bottom", fontsize=6.8, color=DARK, zorder=5,
            bbox=dict(fc="white", ec="none", pad=0.6, alpha=0.9))
for name, (x, y, kind) in POS.items():
    box(ax, x, y, name, kind)
ax.add_patch(FancyBboxPatch((15.9, 0.3), 3.4, 9.0, boxstyle="round,pad=0.02,rounding_size=0.15", fc=LIGHT, ec="#DDDDDD", zorder=0))
ax.text(17.6, 8.95, "Disconnected tables", ha="center", fontsize=9.5, fontweight="bold", color=DARK)
for i, (name, kind) in enumerate(DISCONNECTED):
    box(ax, 17.6, 8.1 - i * 0.9, name, kind, w=3.0, h=0.75)
leg = [("Fact table", RED), ("Dimension", DARK), ("Python output", TEAL), ("Helper / parameter", GREY)]
for i, (lab, c) in enumerate(leg):
    ax.add_patch(FancyBboxPatch((0.0 + i * 2.6, -0.15), 0.35, 0.3, boxstyle="square,pad=0", fc=c, ec="none"))
    ax.text(0.5 + i * 2.6, 0.0, lab, va="center", fontsize=8, color=DARK)
ax.text(19.3, -0.0, "Solid = active, dashed = inactive (USERELATIONSHIP); teal line = filters both ways", ha="right", va="center", fontsize=7.5, color=DARK)
fig.tight_layout()
fig.savefig(FIG / "model_diagram.png", dpi=180)
print("written", FIG / "model_diagram.png")
