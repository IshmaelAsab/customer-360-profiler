"""Figures for the living plan document: solution architecture, target star schema, phase roadmap."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

OUT = Path(__file__).parent / "figures"
OUT.mkdir(exist_ok=True)
RED, DARK, INK, LIGHT, TEAL, AQUA, MID = "#E60000", "#4A4D4E", "#25282B", "#F2F2F2", "#007C92", "#00B0CA", "#BEBEBE"
plt.rcParams["font.family"] = "Arial"


def box(ax, x, y, w, h, title, lines=(), fc=LIGHT, ec=DARK, tc=INK, title_fc=None):
    fit = 0.75 + len(lines) * 0.27
    if fit < h:
        y, h = y + h - fit, fit
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc=fc, ec=ec, lw=1.2))
    if title_fc:
        ax.add_patch(FancyBboxPatch((x, y + h - 0.42), w, 0.42, boxstyle="round,pad=0.02,rounding_size=0.08", fc=title_fc, ec=title_fc))
        ax.text(x + w / 2, y + h - 0.21, title, ha="center", va="center", fontsize=9.5, weight="bold", color="white")
        top = y + h - 0.62
    else:
        ax.text(x + w / 2, y + h - 0.25, title, ha="center", va="center", fontsize=9.5, weight="bold", color=tc)
        top = y + h - 0.55
    for i, ln in enumerate(lines):
        ax.text(x + 0.12, top - i * 0.27, ln, ha="left", va="center", fontsize=7.8, color=INK)


def arrow(ax, x1, y1, x2, y2, text=None, color=DARK):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="-|>", color=color, lw=1.4))
    if text:
        ax.text((x1 + x2) / 2 + 0.12, (y1 + y2) / 2 + 0.05, text, ha="left", fontsize=7.3, color=color, style="italic",
                bbox=dict(fc="white", ec="none", pad=0.5))


def architecture():
    fig, ax = plt.subplots(figsize=(11, 4.4))
    ax.set_xlim(0, 15); ax.set_ylim(0.2, 5.6); ax.axis("off")
    box(ax, 0.2, 1.5, 2.9, 2.91, "Offline data", [r"_Data\raw\*.tsv", "Orders 192,983", "OrderLines 286,017", "Customers 189,559", "Subscribers 5,068,035", "ZipCensus 32,989", "Calendar, Campaigns,", "Products"], title_fc=DARK)
    box(ax, 4.0, 3.6, 3.6, 1.83, "Semantic model (TMDL)", ["Star schema, household grain", "Cutoff-date parameter", "_Measures in 13 folders", "Calendar + time guards"], title_fc=RED)
    box(ax, 4.0, 0.4, 3.6, 2.1, "Python notebooks", ["01 data preparation (parquet)", "02 method cross-checks", "03-13 technique notebooks", "14 exports for Power BI", "Signatures at cutoff date"], title_fc=TEAL)
    box(ax, 8.6, 3.6, 3.0, 1.83, "DAX validation", ["dax_engine.py", "Reference DAX results", "Reconcile at 1e-9", "Scorecard + logs"], title_fc=DARK)
    box(ax, 8.6, 0.4, 3.0, 2.1, "Analytics outputs", ["customer_analytics.csv", "c360_results.csv (long)", "c360_test_results.csv", r"images\NN_*.png", "manifests (SHA-256)"], title_fc=TEAL)
    box(ax, 12.3, 1.9, 2.5, 2.1, "Leadership report", ["Executive pages", "Drill-through", "Glossary", "Decision cards", "Corporate red theme"], title_fc=RED)
    arrow(ax, 3.1, 3.6, 4.0, 4.5, ""); ax.text(3.05, 4.25, "Power Query", ha="right", fontsize=7.3, color=DARK, style="italic")
    arrow(ax, 3.1, 2.3, 4.0, 1.45, ""); ax.text(3.05, 1.6, "pandas", ha="right", fontsize=7.3, color=DARK, style="italic")
    arrow(ax, 7.6, 4.5, 8.6, 4.5, "DAX")
    arrow(ax, 5.8, 2.5, 5.8, 3.6, "reconcile")
    arrow(ax, 7.6, 1.45, 8.6, 1.45, "export")
    arrow(ax, 10.1, 2.5, 10.1, 3.6, "")
    arrow(ax, 11.6, 1.45, 12.3, 2.4, "")
    arrow(ax, 11.6, 4.5, 12.3, 3.5, "")
    fig.tight_layout()
    fig.savefig(OUT / "architecture.png", dpi=200)
    plt.close(fig)


def star_schema():
    fig, ax = plt.subplots(figsize=(11, 5.6))
    ax.set_xlim(0, 15); ax.set_ylim(0.6, 8.5); ax.axis("off")
    H = 1.6
    box(ax, 0.3, 6.4, 3.6, H, "Customers", ["CustomerId (PK)", "HouseholdId, Gender", "+ Unknown member (0)"], title_fc=DARK)
    box(ax, 5.6, 6.4, 3.8, H, "Calendar", ["Date (PK), Year, Month", "DOW, holidays", "Mark as date table"], title_fc=DARK)
    box(ax, 11.0, 6.4, 3.6, H, "Campaigns", ["CampaignId (PK)", "Channel, Discount", "FreeShippingFlag"], title_fc=DARK)
    box(ax, 0.3, 3.7, 3.6, H, "Households (new)", ["HouseholdId (PK)", "Members, first/last order", "Signature attributes"], title_fc=DARK)
    box(ax, 5.6, 3.7, 3.8, H, "Orders (fact)", ["OrderId, CustomerId, CampaignId", "OrderDate, ZipCode, PaymentType", "TotalPrice, NumUnits"], fc="#FFFFFF", ec=RED, title_fc=RED)
    box(ax, 11.0, 3.7, 3.6, H, "ZipCensus (trimmed)", ["zcta5 (PK)", "~25 neighbourhood fields", "Latitude, Longitude"], title_fc=DARK)
    box(ax, 0.3, 0.8, 3.6, H, "Subscribers (separate fact)", ["StartDate, StopDate, Tenure", "Market, Channel, RatePlan", "Survival helper tables"], fc="#FFFFFF", ec=TEAL, title_fc=TEAL)
    box(ax, 5.6, 0.8, 3.8, H, "OrderLines (fact)", ["OrderId, ProductId", "ShipDate, BillDate", "UnitPrice, NumUnits, TotalPrice"], fc="#FFFFFF", ec=RED, title_fc=RED)
    box(ax, 11.0, 0.8, 3.6, H, "Products", ["ProductId (PK)", "GroupName, FullPrice", "IsInStock"], title_fc=DARK)
    kw = dict(color=DARK)
    arrow(ax, 3.9, 6.6, 5.6, 4.9, "1:*", **kw)
    arrow(ax, 2.1, 5.3, 2.1, 6.4, "1:*", **kw)
    arrow(ax, 7.5, 6.4, 7.5, 5.3, "1:*", **kw)
    arrow(ax, 11.0, 6.6, 9.4, 4.9, "1:*", **kw)
    arrow(ax, 11.0, 4.5, 9.4, 4.5, "1:*", **kw)
    arrow(ax, 7.5, 3.7, 7.5, 2.4, "1:*", **kw)
    arrow(ax, 11.0, 1.6, 9.4, 1.6, "1:*", **kw)
    ax.text(2.1, 2.65, "Calendar 1:* StartDate (active), StopDate (inactive)", ha="center", fontsize=7, color=TEAL, style="italic")
    ax.text(7.5, 8.3, "Single-direction filters; ShipDate via USERELATIONSHIP; Customer Analytics 1:1 to Households added in Phase 4", ha="center", fontsize=7.5, color=DARK, style="italic")
    fig.tight_layout()
    fig.savefig(OUT / "star_schema.png", dpi=200)
    plt.close(fig)


def roadmap():
    phases = [
        ("Step 1-2  Review and plan", 0, 1, DARK),
        ("Phase 1  Model foundations (TMDL, DAX)", 1, 2, RED),
        ("Phase 2  DAX validation in Python", 2.6, 1.6, RED),
        ("Phase 3  Python analytics notebooks", 3, 3.4, TEAL),
        ("Phase 4  Integrate Python outputs", 6.4, 1.2, TEAL),
        ("Phase 5  Leadership report", 7.6, 2.2, RED),
        ("Phase 6  Master documentation", 9.8, 1.4, DARK),
        ("Phase 7  Decision-science report", 11.2, 1.2, DARK),
    ]
    fig, ax = plt.subplots(figsize=(10, 3.6))
    for i, (lbl, s, d, c) in enumerate(phases):
        y = len(phases) - i
        ax.barh(y, d, left=s, color=c, height=0.62)
        ax.text(s + d + 0.12, y, lbl, va="center", fontsize=8.5, color=INK)
    ax.set_xlim(0, 17); ax.set_yticks([]); ax.set_xlabel("Relative effort (sequence, not calendar dates)", fontsize=8.5, color=DARK)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(axis="x", labelsize=8, colors=DARK)
    ax.text(0, len(phases) + 0.9, "Each phase is gated: report, approval, then the next phase", fontsize=8.5, color=RED, weight="bold")
    fig.tight_layout()
    fig.savefig(OUT / "roadmap.png", dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    architecture(); star_schema(); roadmap()
    print("figures written to", OUT)
