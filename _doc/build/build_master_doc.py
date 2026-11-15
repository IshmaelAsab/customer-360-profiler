"""Builds the master documentation (.docx) for the Customer 360 Profiler. Phase 6.

Run from the project root (Power BI Desktop not needed; reads the saved TMDL, notebook outputs and page screenshots):
    .venv\\Scripts\\python.exe _doc\\build\\tmdl_parse.py
    .venv\\Scripts\\python.exe _doc\\build\\build_master_figures.py
    .venv\\Scripts\\python.exe _doc\\build\\build_master_doc.py
    powershell -File _doc\\build\\word_finalise.ps1 -Docx _doc\\Customer360_Master_Documentation.docx -Pdf <same name>.pdf
Page screenshots come from: powerbi-report-author preview PBIReport.Report --host desktop --screenshot _doc\\build\\screens --all-pages --scale 2
"""
import csv
import json
import sys
from pathlib import Path

import pandas as pd
from PIL import Image

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "_staging"))
from docstyle import *  # noqa: E402,F401,F403
from docstyle import _field  # noqa: E402
from docx.shared import Pt, Cm  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
import build_plan_doc as plan  # noqa: E402
from build_report import GLOSSARY, GLOSSARY2  # noqa: E402

VERSION, DATE = "1.0", "15 November 2026"
OUT = ROOT / "_doc" / "Customer360_Master_Documentation.docx"
FIG, SCR, IMG = HERE / "figures", HERE / "screens", ROOT / "_PythonNotebook" / "images"
OUTP = ROOT / "_PythonNotebook" / "outputs"
MODEL = json.loads((HERE / "model_dictionary.json").read_text(encoding="utf-8"))
TABLES = {t["name"]: t for t in MODEL["tables"]}
MEASURES = [m for t in MODEL["tables"] for m in t["measures"]]
COLUMNS = [c for t in MODEL["tables"] for c in t["columns"]]
TESTS = pd.read_csv(OUTP / "c360_test_results.csv")
RAW = list(csv.DictReader(open(ROOT / "_Data" / "raw" / "_manifest.csv", encoding="utf-8")))
OUTMAN = list(csv.DictReader(open(OUTP / "_manifest.csv", encoding="utf-8")))
DD = pd.read_csv(ROOT / "_PythonNotebook" / "_Data" / "data_dictionary.csv").fillna("")
SCORE = pd.read_csv(ROOT / "_DaxValidation" / "results" / "scorecard.csv")
RECON = pd.read_csv(ROOT / "_staging" / "phase4_reconciliation.csv")


# ---------------------------------------------------------------- helpers
def tcap(doc, text):
    p = doc.add_paragraph(style="Caption")
    p.paragraph_format.keep_with_next = True
    p.add_run("Table ")
    _field(p, "SEQ Table \\* ARABIC", "1")
    p.add_run(". " + text)


def ctable(doc, caption, header, rows, widths, size=8.5, **kw):
    tcap(doc, caption)
    return table(doc, header, rows, widths, size=size, **kw)


def mono_cells(t, col_idx, size=6.5):
    for r in t.rows[1:]:
        for p in r.cells[col_idx].paragraphs:
            for run in p.runs:
                run.font.name = "Consolas"
                run.font.size = Pt(size)


def crop(name):
    """Crop the Desktop filter-pane strip from a page screenshot and return the cropped path."""
    src = SCR / f"{name}.png"
    dst = SCR / "cropped" / f"{name}.png"
    dst.parent.mkdir(exist_ok=True)
    im = Image.open(src)
    w, h = im.size
    im.crop((0, 0, int(w * 0.947), h)).save(dst)
    return dst


def screenshot(doc, name, caption, width=17.0):
    figure(doc, crop(name), width, caption)


def shorten(txt, n=600):
    txt = str(txt)
    return txt if len(txt) <= n else txt[:n].rstrip() + " ..."


# ---------------------------------------------------------------- content: report walkthrough
PAGES = [
    ("Summary", "Executive summary", "How healthy is the customer base, and where should we act first?",
     "Read the headline sentence, then the KPI tier. The top row shows the revenue trend, any measure chosen in the Trend measure slicer "
     "(a field parameter) and the repeat-household rate by year. The bottom row points to the evidence pages: expected next-year value by "
     "segment, revenue by order channel and four counts that lead to the ZIP watchlist, the targeting page and the evidence register.",
     "$13.7M of revenue from 156,258 households; 14.1% of households ordered more than once and revenue per household is $85.73. Revenue "
     "peaked in 2014 ($3.1M) and 2016 is a part year (orders to 20 September). PARTNER is the largest order channel ($6.1M). "
     "2.39M subscribers are active and 71.3% of new subscribers survive their first year. Ten hypotheses are supported and four partly supported.",
     "Growth depends on turning one-order households into repeat households: only one in seven repeats. The highest expected next-year value "
     "sits with recent buyers of free and low-price items, so retention effort should start there."),
    ("Customers", "Customer base and households", "Who are our customers, and at what grain should we manage them?",
     "KPIs size the base; the bar charts show household composition and recorded gender; the column chart splits households each year "
     "into new and returning; the table gives yearly counts including orders with no customer record.",
     "156,258 households hold 189,559 customer records (1.21 per household); 14.1% have more than one member. 27K households ordered in the "
     "12 months before the cutoff and the average household last ordered 958 days before it. Most households each year are new, which "
     "confirms that customer IDs are single-order identities and the household is the right unit.",
     "Manage, count and target households, not customer IDs. The base is wide and shallow: acquisition volume is high, retention is weak."),
    ("Acquisition", "Acquisition and first impressions", "Which first orders create valuable, repeat households?",
     "Each chart compares the 12-month repeat rate of households by a feature of their first order: channel, spend band, payment method and "
     "offer. The line chart shows new households by first channel over time. Use the first-order-year and first-channel slicers to compare cohorts.",
     "First orders average $70.27 and 9.3% of households order again within 12 months. Repeat rises steadily with first-order spend, from 5.1% "
     "for $0 orders to 14.2% for orders over $200. OTHER channel starts repeat most (11.4%) and INSERT/EMAIL least (6.2%). Free-shipping first "
     "orders repeat at 13.8% against 8.3% with no offer.",
     "Spend band is the strongest early signal (H2 supported); channel differences are real but small (H1 partly supported). Prioritise "
     "onboarding for $50+ first orders and design second-order offers for the weakest channels."),
    ("Value", "Value and behaviour", "Which households are worth most, and how do they buy?",
     "The heat map gives the next-year buy rate for each recency and frequency quintile at the cutoff. The Pareto curve shows how much revenue "
     "the top share of households holds. Revenue tier, relative year and large-order trend complete the picture.",
     "The top 20% of households generate 75% of revenue; the median household spent $27 against an average of $86. Recent, frequent "
     "households buy again at many times the rate of lapsed one-order households. Top-tier households average $305 of revenue.",
     "Value is concentrated: protecting the top fifth matters more than chasing the median. The RFM grid gives a simple, transparent "
     "contact rule that the propensity model then refines."),
    ("Products", "Product and basket affinity", "What do households buy together, and does breadth drive value?",
     "Line revenue by product group, next-year value and buy rate by breadth of product groups bought, the ship-delay distribution and the "
     "share of orders shipped late by year.",
     "Orders carry 1.48 lines on average and 22.4% of households buy from two or more product groups. Households buying from three or more "
     "groups are worth $188 against $72 for one group. ARTWORK carries $9.1M of line revenue. The share of orders with a line shipped after "
     "7 days fell from 62% in 2009 to 16.5% in 2016.",
     "Breadth goes with value (H12 supported, association not cause): cross-sell after the first order is worth testing. Shipping speed has "
     "improved steadily and is no longer a main risk."),
    ("Timing", "Timing and shopping rhythm", "When do households buy, and are weekend shoppers different?",
     "Orders by weekday, the monthly seasonality index (1.00 = average month), the variance removed by shrinking thin weekend histories and "
     "order value inside and outside national-holiday windows.",
     "21.6% of orders and 22.3% of revenue fall at the weekend; Monday is the busiest day and Saturday the quietest. December runs at 2.16 "
     "times an average month and November at 1.64. Shrinkage removes about 97% of the noise in one-order weekend shares.",
     "Time campaigns for the November-December peak and early-week contact. Never rank households on raw weekend shares from one or two "
     "orders; use the shrunk score (H4 supported)."),
    ("Geography", "Geography and neighbourhood", "Where are our households, and what are their neighbourhoods like?",
     "Households by state, a ZIP penetration table (households per 10,000 residents), order value by neighbourhood income band, repeat odds "
     "by distance from the customer centroid and the cutoff-aware view of ZIP penetration. Right-click a ZIP to open its profile.",
     "13,628 ZIPs are active; 98.7% of orders carry a valid ZIP and 97.9% match the census. New York leads with 42K households; ZIP 10021 "
     "reaches 449 households per 10,000 residents. Order value rises with neighbourhood income, but weakly. Distance makes little difference "
     "to repeat.",
     "Geography describes the base well but predicts little (H5 and H6 partly supported). Use it to plan local marketing in dense ZIPs, not "
     "to decide whom to contact."),
    ("ZIP trend", "ZIP trend and decline watchlist", "Which territories are declining now, before revenue falls?",
     "The watchlist lists ZIPs with three or more consecutive years of falling households (red), with long-run slope and year-on-year growth. "
     "Charts show the relative-year trend, how many ZIPs have each run of decline, revenue at risk and what happened next to ZIPs on each list.",
     "5,754 of 13,628 active ZIPs had fewer households in the year before the cutoff than the year before. Runs of three or more years are rare. "
     "ZIPs flagged by both the slope and the decline lists grew 120% the next year: most flags reverse.",
     "Decline flags largely reflect regression to the mean (H7 supported: the two methods find different ZIPs). Act only on ZIPs still "
     "declining at the next refresh; do not move sales effort on a single year."),
    ("Survival", "Subscriber lifecycle and survival", "How long do subscribers stay, and why do they stop?",
     "Kaplan-Meier survival curves by market, channel and rate plan on a tenure axis (from the Python life tables), stops by tenure band and "
     "by stop type. Market and channel slicers filter the KPIs and bars.",
     "5.07M subscribers, 2.39M active; 52.8% have stopped and 69.9% of stops are voluntary. 71.3% of starts survive their first year. "
     "Smallville retains best and Store is the strongest channel; the curves drop sharply at the one-year anniversary.",
     "Retention risk is concentrated at day 365 (the contract anniversary). A save programme timed 30-45 days before the anniversary is "
     "the clearest lever (H9 supported)."),
    ("Cohorts", "Start cohorts and seasonality", "Does the month a subscriber starts change how long they stay?",
     "Survival for the January, May and August 2005 start cohorts, restricted mean survival to day 365 and 365-day survival by group, starts "
     "by month and customer repeat by season of first order.",
     "The May 2005 cohort keeps subscribers 299 days of the first year against 314-316 days for January and August, a gap of 16.6 days "
     "(H8 supported). 10.6% of in-scope subscribers stop within 90 days.",
     "Start month changes first-year retention: May starters need stronger onboarding. Seasonality is added back deliberately as a "
     "start-cohort feature, not as a calendar effect."),
    ("Segments", "Segments and signatures", "What distinct household types exist, and what is each worth?",
     "Households, expected value per household and 2016 buy rate by behavioural segment, segment mix by first channel and a profile table of "
     "segment averages at the cutoff.",
     "144,348 households are scored; together they are expected to produce 4,866 buyers and $454,622 of revenue next year (upper bound). "
     "The High value tier holds 47% of it. Recent buyers of free items are worth most per household ($6.79).",
     "Segments are useful labels but not sharply separated (H10 partly supported). Use them for messaging; use propensity and expected "
     "value for selection."),
    ("Targeting", "Propensity and targeting", "Whom should we contact next year, and what is it worth?",
     "Choose a contact budget (share of households). The KPI card shows households contacted, expected buyers and value captured and the "
     "break-even cost per contact. Gains and lift curves come from the out-of-time test; the tables list deciles, model metrics and the "
     "highest-value households (drill through to Household 360).",
     "The leakage-safe model reaches AUC 0.721 out of time with top-decile lift 3.72 (H11 supported). At a 10% budget, 14,435 households "
     "are expected to yield about 2K buyers and $213K; contact pays while it costs less than $14.76 per household.",
     "Contact the top 10-20% by propensity times expected value, with randomised hold-outs. The 2015 back-test over-promised value by 11-21%, "
     "so discount expected value in business cases."),
    ("Governance", "Signature governance and data quality", "Can we trust the signature?",
     "Model accuracy with naive versus cutoff-aware inputs, the share of each input that leaks from after the cutoff, further data-quality "
     "counts, the hypothesis register and the Python versus Power BI survival reconciliation.",
     "177,486 orders fall before the cutoff; 2,177 households (1.5%) would leak future data into a naive signature. Naive inputs push model AUC "
     "to 1.00 against 0.71 cutoff-aware (H3 supported). Order and line revenue reconcile exactly ($0.00); 3,424 orders have no customer record.",
     "The signature is fit for modelling and reporting provided every feature is computed as of the cutoff. The leakage guard in notebook 01 "
     "must stay in the build."),
    ("Glossary", "Glossary and methods", "What do the terms and methods mean?",
     "Definitions of every term used in the report, the data sources and how to move around the report.",
     "Twenty-three terms, six data sources and three navigation notes.", "Shared vocabulary for the board and analysts."),
    ("Household 360", "Household 360 (drill-through)", "What does this household look like?",
     "Reached by right-clicking a household in any table (for example on the Targeting or ZIP profile page) and choosing Drill through. Shows "
     "order history, first order and segment, product groups, payment methods and neighbourhood. The Back button returns to the source page.",
     "Shown unfiltered here; when drilled, the headline, KPIs and visuals describe the one household (tested with household 18404459: two "
     "orders, $8,068 since 21 Nov 2015, segment 2015 buyers, freebies).", "Individual account review before contact."),
    ("ZIP profile", "ZIP profile (drill-through)", "What is happening in this ZIP?",
     "Reached by right-clicking a ZIP on the Geography or ZIP trend page. Shows the relative-year household trend, census profile, the "
     "households in the ZIP (drill through again to Household 360) and revenue by year.",
     "Shown unfiltered here; tested with ZIP 10021 (New York): 1,914 households, 448.8 per 10,000 residents, one year of decline.",
     "Local intervention decisions."),
]

NB_FIGS = [
    ("04_repeat_value_by_spend_band", "H2: repeat rate and follow-on value rise with first-order spend band (notebook 04)."),
    ("04_repeat_by_first_channel", "H1: 12-month repeat rate by first channel with 95% intervals (notebook 04)."),
    ("05_rfm_buy_rate_grid", "Next-year buy rate by recency and frequency quintile at the 2016 cutoff (notebook 05)."),
    ("05_value_repeat_by_groups", "H12: revenue per household and buy rate by number of product groups bought (notebook 05)."),
    ("06_shrinkage_variance", "H4: variance of raw versus shrunk weekend shares by number of orders (notebook 06)."),
    ("07_aov_by_census_quintile", "H5: average order value by neighbourhood income and education quintile (notebook 07)."),
    ("07_distance_odds_ratios", "H6: odds of buying again by distance band from the customer centroid (notebook 07)."),
    ("08_h7_lists_forward_change", "H7: next-year household change for ZIPs on the slope list, decline list, both or neither (notebook 08)."),
    ("09_h8_cohort_first_year", "H8: first-year survival of the January, May and August 2005 start cohorts (notebook 09)."),
    ("09_daily_hazard_anniversary", "Daily stop hazard around the one-year anniversary (notebook 09)."),
    ("10_cox_hazard_ratios", "H9: Cox hazard ratios for market, channel and rate plan (notebook 10)."),
    ("10_retention_value_at_stake", "Retention value at stake by tenure window, channel and plan (notebook 10)."),
    ("11_segment_value_and_buy_rate", "H10: value and buy rate by behavioural segment (notebook 11)."),
    ("12_roc_naive_vs_cutoff", "H3: ROC curves for naive (lifetime) versus cutoff-aware inputs (notebook 12)."),
    ("13_cumulative_gains", "H11: cumulative gains of the out-of-time propensity models (notebook 13)."),
    ("13_decile_lift", "H11: lift by propensity decile, out-of-time test (notebook 13)."),
]


def build():
    doc = new_document()
    cover(doc, "Customer 360 Profiler", "Master documentation: semantic model, Python analytics and leadership report",
          [("Document", "Master documentation (end-to-end reference for business and technical readers)"),
           ("Version", f"{VERSION}  (Phase 6, for review)"), ("Date", DATE),
           ("Audience", "Senior management (Executive summary, Chapters 1, 4 and 6); analysts and BI developers (Chapters 2, 3, 5, 7 and the appendices)"),
           ("Scope", "Household customer signatures built from offline extracts; Power BI semantic model and DAX; DAX validation in Python; "
                     "14 analytics notebooks; integrated 16-page leadership report"),
           ("Companion files", "Customer360_Solution_Plan_v0.7.docx (living plan and delivery log); this document as .pdf")])
    header_footer(doc, "Customer 360 Profiler", "Master documentation")

    h(doc, "Contents", 1)
    toc(doc, "1-2")
    h(doc, "List of figures", 2)
    p = doc.add_paragraph()
    _field(p, 'TOC \\h \\z \\c "Figure"', "Update fields to build the list of figures.")
    h(doc, "List of tables", 2)
    p = doc.add_paragraph()
    _field(p, 'TOC \\h \\z \\c "Table"', "Update fields to build the list of tables.")

    # ================= Executive summary
    h(doc, "Executive summary", 1)
    callout(doc, "What the solution answers",
            ["Which households should we invest in, retain or win back, through which channel and offer, and where in geography and "
             "in the customer life cycle is value at risk?",
             "Every number below is reproduced in both Power BI and Python: 82,647 of 82,647 DAX reference cells and 141 of 141 "
             "integration checks reconcile."])
    ctable(doc, "Headline facts at the 1 January 2016 signature cutoff (orders to 20 September 2016).", ["Area", "Fact"], [
        ["Base", "$13.7M revenue from 192,983 orders and 156,258 households; every customer ID has exactly one order, so the household is the customer unit."],
        ["Repeat", "14.1% of households ordered more than once; 9.3% order again within 12 months of their first order."],
        ["Concentration", "The top 20% of households generate 75% of revenue; median household spend $27 against an average of $86."],
        ["Acquisition", "Repeat rises from 5.1% ($0 first order) to 14.2% ($200+); channel gaps are small (5.3 points)."],
        ["Subscribers", "5.07M subscribers, 2.39M active; 71.3% survive the first year; risk peaks at the one-year anniversary."],
        ["Prediction", "Out-of-time propensity model: AUC 0.721, top-decile lift 3.72; 4,866 expected buyers and $454,622 expected revenue next year (upper bound)."],
        ["Trust", "Naive lifetime inputs inflate model accuracy from 0.71 to 1.00; the signature is built strictly as of the cutoff with an automatic leakage guard."],
    ], [3.2, 13.8])
    h(doc, "Decisions the evidence supports", 2)
    ctable(doc, "Recommended decisions (full playbook in Chapter 6).", ["Area", "Decision", "Evidence"], [
        ["Subscriber retention", "Anniversary save desk 30-45 days before day 365; first-30-day onboarding for Mail, Chain and Top-plan starts", "Day-365 hazard 15.7 times day 360; Top plan hazard ratio 2.14 in year one"],
        ["Household targeting", "Contact the top 10-20% by propensity x expected value, with hold-outs", "Lift 3.72; break-even $14.76 per contact at 10%"],
        ["Acquisition", "Onboard $50+ first orders; second-order plans for WEB and INSERT/EMAIL starts", "Repeat 5.1% to 14.2% by spend band"],
        ["Cross-sell", "Broaden product-group mix after the first order", "3+ groups: 2.6 times revenue, 5.3 times buy rate"],
        ["Territory", "Act only on ZIPs still declining at the next refresh", "Most decline flags reverse the following year"],
        ["Governance", "Keep cutoff-aware features and the leakage guard in every model", "AUC inflation 0.288 from naive inputs"],
    ], [3.0, 7.6, 6.4], size=8)
    ctable(doc, "Hypothesis outcomes.", ["Verdict", "Count", "Hypotheses"], [
        ["Supported", str((TESTS["verdict"] == "Supported").sum()), ", ".join(TESTS.loc[TESTS["verdict"] == "Supported", "hypothesis"])],
        ["Partly supported", str((TESTS["verdict"] == "Partly supported").sum()), ", ".join(TESTS.loc[TESTS["verdict"] == "Partly supported", "hypothesis"])],
        ["Rejected", str((TESTS["verdict"] == "Rejected").sum()), "-"],
    ], [3.5, 2.0, 11.5])

    # ================= 1 Executive overview
    h(doc, "1  Executive overview", 1)
    h(doc, "1.1  Business problem", 2)
    para(doc, "Customer data was scattered across order, line, product, campaign, census and subscription records, with no single view of a "
              "customer and no record of what was known about a customer at a given date. Customer IDs turned out to be single-order "
              "identities, so repeat behaviour was invisible until orders were grouped by household; lifetime summaries mixed future facts "
              "into past profiles; and no measures, segments or scores told managers whom to target or where value was at risk.")
    h(doc, "1.2  Goal and objectives", 2)
    para(doc, "Goal: a governed, validated Customer 360 layer that answers who our customers are, how they behave, what they are worth and "
              "where to act, with every number reproducible in both Power BI and Python.")
    ctable(doc, "Objectives and how they were met.", ["#", "Objective", "Result"], [
        ["O1", "Household and subscriber signatures that respect a cutoff date", "Signatures at 2014, 2015 and 2016 cutoffs; leakage guard fails the build if any input predicts the target with AUC > 0.85"],
        ["O2", "Governed KPI layer in the semantic model", "146 measures in 14 numbered folders, each with description and format; 0 errors"],
        ["O3", "Every DAX measure proven in Python", "82,647 / 82,647 reference cells over 40 grains for the 108 core measures (tolerance 1e-9)"],
        ["O4", "Reference code patterns applied to this data", "All 12 patterns in 34 techniques across 14 notebooks, run top to bottom with zero errors"],
        ["O5", "12 business hypotheses tested with written decision rules", "Plus two grain checks: 10 supported, 4 partly supported, 0 rejected"],
        ["O6", "Segments, scores and value tiers back in Power BI", "Customer Analytics related 1:1 to Households; 141 / 141 reconciliation checks"],
        ["O7", "Board-level report", "16 pages (13 analysis, glossary, 2 drill-through), validated with 0 errors"],
    ], [1.0, 6.5, 9.5])
    h(doc, "1.3  Hypotheses", 2)
    ctable(doc, "Hypotheses and decision rules, written before the analysis.", ["ID", "Pillar", "Hypothesis", "Test and decision rule"],
           plan.HYPOTHESES, [1.0, 2.2, 5.6, 8.2], size=7.5)
    h(doc, "1.4  Deliverables", 2)
    ctable(doc, "Deliverables and where they live.", ["Deliverable", "Location", "Content"], [
        ["Semantic model", "PBIReport.SemanticModel", "19 tables, 11 relationships, 146 measures, 6 shared expressions; reads _Data\\raw and _PythonNotebook\\outputs"],
        ["Leadership report", "PBIReport.Report", "16 pages generated by _staging\\build_report.py; CorporateRed theme"],
        ["DAX validation", "_DaxValidation", "Reference extracts, Python pipeline and DAX engine, cell-level reconciliation, scorecard"],
        ["Analytics notebooks", "_PythonNotebook", "c360lib shared library, notebooks 01-14, parquet layers, outputs, images, reviews"],
        ["Offline data", "_Data\\raw", "Nine tab-separated extracts with a SHA-256 manifest"],
        ["Documentation", "_doc", "Living plan (v0.7), this master document (.docx and .pdf); generators in _doc\\build"],
    ], [3.2, 4.0, 9.8])

    # ================= 2 Literature and methodology
    h(doc, "2  Literature and methodology review", 1)
    h(doc, "2.1  Reference method: customer signatures", 2)
    para(doc, "The method follows the reference chapter on building customer signatures for further analysis. A signature is one row per "
              "customer that summarises behaviour up to a cutoff date. Its rules shaped every design choice: the driving table sets the grain; "
              "inputs use only facts known before the cutoff; targets come from a later window; and pivots, summaries and derived scores turn "
              "transactions into stable, comparable columns. Each of the chapter's 12 code patterns was applied to this data.")
    ctable(doc, "Reference code patterns and how they apply to this data.", ["Pattern", "Reference technique", "Applicability here", "Pillar"],
           plan.PATTERNS, [1.2, 6.0, 7.2, 2.6], size=7.5)
    h(doc, "2.2  Analytical pillars", 2)
    ctable(doc, "Eight analytical pillars.", ["Pillar", "Business question", "Patterns"], plan.PILLARS, [4.5, 10.0, 2.5], size=8)
    h(doc, "2.3  Technique appraisal", 2)
    para(doc, "Thirty-four techniques extend the patterns. Each is tagged with the tool that implements it; 'Both' means Power BI and Python "
              "compute it independently and the results reconcile.")
    rows = [[r[0], r[1], r[2], r[3], r[5]] for r in plan.TECHNIQUES]
    ctable(doc, "Techniques catalogue.", ["ID", "Pillar", "Technique", "Purpose", "Tool"], rows, [1.0, 1.2, 4.6, 8.4, 1.8], size=7.5)
    h(doc, "2.4  Statistical standards", 2)
    bullets(doc, [
        ("Decision rules first.", "Every hypothesis has a written rule; verdicts are Supported, Partly supported or Rejected."),
        ("Effect size over p-value.", "With up to 5 million rows almost everything is significant; Cramer's V, epsilon-squared, odds and hazard ratios, AUC and lift decide."),
        ("Multiple testing.", "Holm adjustment for follow-up tests within a notebook."),
        ("Assumption gates.", "Proportional hazards checked (time-split and stratified Cox where it fails); delayed entry for left-truncated subscribers; bootstrap intervals for skewed values."),
        ("Out-of-time validation.", "Models train at the 2014 cutoff and are tested at 2015; the 2016 target window holds only 264 days, so it is used for scoring only."),
        ("Leakage control.", "Inputs computed as of the cutoff; any single input with AUC above 0.85 fails the build."),
        ("Independent cross-checks.", "Headline statistics by two routes (notebook 02) and against Power BI (notebook 01, Phase 4)."),
    ])

    # ================= 3 Architecture and data model
    h(doc, "3  Architecture and data model", 1)
    h(doc, "3.1  Solution architecture", 2)
    figure(doc, FIG / "architecture.png", 16.0, "Solution architecture: offline extracts feed both the semantic model and the Python layers; Python outputs return to the model.")
    h(doc, "3.2  Source data", 2)
    rows = [[r["table"], r["file"], f"{int(r['rows']):,}", r["columns"], f"{int(r['bytes']) / 1e6:,.1f}", r["sha256"][:16] + "..."] for r in RAW]
    ctable(doc, "Offline source extracts in _Data\\raw (manifest).", ["Table", "File", "Rows", "Columns", "MB", "SHA-256 (first 16)"],
           rows, [2.6, 3.4, 2.2, 1.6, 1.6, 5.6], size=8)
    para(doc, "ZipCounty.tsv is kept on disk only. Orders to 20 September 2016; subscribers 1958-2006 with stops recorded from 2004 "
              "(left truncation). No database connection is used: the DataFolder parameter points Power Query at these files.", size=9)
    h(doc, "3.3  Semantic model", 2)
    figure(doc, FIG / "model_diagram.png", 17.0, "Semantic model: tables, relationships and disconnected helper and result tables (drawn from the saved TMDL).")
    kinds = {"m": "Power Query", "calculated": "DAX calculated table"}
    rows = [[t["name"], shorten(t["description"], 260), str(len(t["columns"])), str(len(t["measures"]) or "-"), kinds.get(t.get("partitionKind"), t.get("partitionKind", ""))]
            for t in MODEL["tables"]]
    ctable(doc, "Model tables.", ["Table", "Description", "Columns", "Measures", "Source"], rows, [3.0, 9.6, 1.4, 1.4, 1.6], size=7.5)
    h(doc, "3.4  Relationships", 2)
    rows = [[r["from"].replace("'", ""), r["to"].replace("'", ""), f"{'one' if r['fromCardinality'] == 'one' else 'many'} to one",
             "Both" if r["crossFilter"] == "bothDirections" else "Single", "Yes" if r["active"] else "No (USERELATIONSHIP)"] for r in MODEL["relationships"]]
    ctable(doc, "Relationships.", ["From", "To", "Cardinality", "Filter", "Active"], rows, [4.8, 4.2, 2.4, 1.6, 4.0], size=8)
    h(doc, "3.5  Lineage and parameters", 2)
    para(doc, "Every source table is read by Power Query from one folder parameter. Typing uses the en-US culture; empty fields and the NUL "
              "character that the extract tool writes for SQL empty strings become null. Sort-order columns are built in Power Query, never in "
              "DAX. Python outputs are read through a second folder parameter.")
    rows = [[e["name"], "Parameter" if e["parameter"] else "Function / list", shorten(e["description"], 300)] for e in MODEL["expressions"]]
    ctable(doc, "Shared expressions and parameters.", ["Name", "Kind", "Purpose"], rows, [3.0, 2.6, 11.4], size=8)
    h(doc, "3.6  Measure organisation", 2)
    folders = {}
    for m in MEASURES:
        folders.setdefault(m["folder"], []).append(m["name"])
    rows = [[f, str(len(v)), shorten(", ".join(v), 420)] for f, v in sorted(folders.items())]
    ctable(doc, "Measures by display folder (full dictionary with DAX in Appendix A).", ["Folder", "Measures", "Members"], rows, [3.2, 1.6, 12.2], size=7.5)

    # ================= 4 Report walkthrough
    h(doc, "4  Report walkthrough", 1)
    para(doc, "The report has 16 pages at 1280 x 720. Every analysis page follows one standard: a red header with the title and the business "
              "question; page tabs; slicers and a computed headline sentence; one row of KPIs; four to six visuals; and a footer naming the "
              "methods and the data as-of date. Signature cutoff slicers default to 1 January 2016 and the contact budget to 10%. Screenshots "
              "below are the saved report with no slicer selections.")
    for i, (name, title, question, how, insight, board) in enumerate(PAGES):
        hd = h(doc, f"4.{i + 1}  {title}", 2)
        if i:
            hd.paragraph_format.page_break_before = True   # one report page per document page
        para(doc, question, bold_lead="Question.", italic=False)
        screenshot(doc, name, f"Report page: {title}.")
        para(doc, how, bold_lead="How to read it.", size=9)
        para(doc, insight, bold_lead="What it shows.", size=9)
        para(doc, board, bold_lead="Board interpretation.", size=9)

    # ================= 5 Python analytics
    h(doc, "5  Python analytics and hypotheses", 1)
    h(doc, "5.1  Notebooks", 2)
    para(doc, "Fourteen notebooks share one library (c360lib: config, io, signatures, stats, survival, viz, report). Each follows the same "
              "structure: introduction and hypotheses with decision rules, review, methodology, analysis, conclusion with the hypothesis "
              "register, recommendations and data caveats. run_notebooks.py executes them in fresh processes on the project kernel and stops on "
              "the first failure.")
    ctable(doc, "Notebook inventory.", ["Notebook", "Content", "Techniques", "Output"], plan.NOTEBOOKS, [3.6, 8.4, 2.0, 3.0], size=7.5)
    h(doc, "5.2  Validation and reconciliation", 2)
    sc = SCORE
    ctable(doc, "Validation results.", ["Check", "Scope", "Result"], [
        ["DAX validation (Phase 2)", f"{len(sc)} measures, {int(sc['cells'].sum()):,} cells over 40 grains", f"{int(sc['passed'].sum()):,} passed ({sc['passed'].sum() / sc['cells'].sum():.0%}); tolerance 1e-9"],
        ["Notebook 01 reconciliation", "Orders, revenue, households, customers, lines, subscribers; cutoff-dependent counts at three cutoffs", "All checks match Power BI"],
        ["Notebook 02 cross-checks", "Headline statistics computed by two independent routes", "20 / 20 agree"],
        ["Phase 4 integration", f"{len(RECON[~RECON['check'].str.endswith('(info)')])} checks on totals, segments, tiers, deciles, contact budget, result sets, survival",
         f"{int(RECON.loc[~RECON['check'].str.endswith('(info)'), 'match'].sum())} match; max difference 1.9e-9"],
        ["Report", "PBIR schema and field references", "0 errors; every page reviewed in Power BI Desktop"],
    ], [3.8, 7.6, 5.6], size=8)
    para(doc, "Measures added after Phase 2 (24 in Phase 4, 14 in Phase 5) are covered by the Phase 4 reconciliation or are presentation "
              "measures (page headlines and formatted copies of Result Value) that only combine validated measures.", size=9)
    h(doc, "5.3  Hypothesis results", 2)
    ctable(doc, "Hypothesis verdicts and key evidence.", ["ID", "Hypothesis", "Verdict", "Key evidence"], plan.PHASE3_VERDICTS,
           [1.0, 5.2, 2.4, 8.4], size=7.5)
    h(doc, "5.4  Key figures", 2)
    for f, cap in NB_FIGS:
        p = IMG / f"{f}.png"
        if p.exists():
            figure(doc, p, 14.5, cap)
    h(doc, "5.5  Caveats", 2)
    bullets(doc, [
        ("Association, not cause.", "Spend band, product breadth and segment findings are observational; test them with randomised hold-outs."),
        ("Short 2016 window.", "Only 264 days follow the 2016 cutoff, so models train on 2014 and test on 2015."),
        ("Masked names.", "Product and campaign names are blank in the source; groups, channels and IDs are used instead."),
        ("Left truncation.", "Subscriber stops are recorded only from 2004; survival uses delayed entry."),
        ("Expected value is an upper bound.", "The 2015 back-test over-promised value by 11-21%."),
        ("Unknown customers.", "3,424 orders have no customer record; they count in revenue but not in household analytics."),
    ])

    # ================= 6 Recommendations and playbook
    h(doc, "6  Recommendations and playbook", 1)
    h(doc, "6.1  Recommendations", 2)
    ctable(doc, "Recommendations with evidence, owner and report page.", ["#", "Recommendation", "Evidence", "Owner", "Page"], [
        ["R1", "Anniversary save desk 30-45 days before day 365", "Day-365 hazard 15.7 times day 360; 71.3% first-year survival", "Subscriber retention", "Survival"],
        ["R2", "First-30-day onboarding for Mail, Chain and Top-plan starts; treat Top-plan churn as a billing issue", "Top plan hazard ratio 2.14 in year one; involuntary stops match voluntary by day 365", "Subscriber operations", "Survival, Cohorts"],
        ["R3", "Strengthen onboarding for May starts", "RMST-365 gap 16.6 days", "Subscriber marketing", "Cohorts"],
        ["R4", "Contact the top 10-20% of households by propensity x expected value", "Lift 3.72; break-even $14.76 at 10%", "CRM", "Targeting"],
        ["R5", "Onboard $50+ first orders; second-order plan for weak channels", "Repeat 5.1% to 14.2% by spend band", "Acquisition", "Acquisition"],
        ["R6", "Cross-sell a second product group after the first order", "3+ groups 2.6 times revenue (association)", "Merchandising", "Products"],
        ["R7", "Time campaigns for November-December and early-week contact", "Seasonality index 2.16 in December; Monday peak", "Marketing", "Timing"],
        ["R8", "Act only on ZIPs still declining at the next refresh", "Most flags reverse; H7", "Sales", "ZIP trend"],
        ["R9", "Keep cutoff-aware features and the leakage guard", "AUC inflation 0.288", "Analytics", "Governance"],
    ], [0.8, 6.0, 5.0, 2.8, 2.4], size=7.5)
    h(doc, "6.2  Action plan", 2)
    ctable(doc, "Action plan by horizon.", ["Horizon", "Actions", "Success measure"], [
        ["0-3 months", "Launch the anniversary save pilot with randomised hold-outs (R1); first targeted campaign at a 10% budget with a 10% hold-out (R4); "
                       "onboarding message for $50+ first orders (R5)", "Pilot lift in 365-day survival; incremental buyers versus hold-out; 12-month repeat of $50+ starts"],
        ["3-6 months", "Onboarding for Mail, Chain, Top-plan and May starts (R2, R3); cross-sell test after first order (R6); seasonal calendar (R7)",
         "Early-stop rate (90 days); second-group purchase rate; November-December revenue"],
        ["6-12 months", "Refresh the signature at the next cutoff; re-score; review the ZIP watchlist (R8); recalibrate expected value against realised revenue",
         "Out-of-time AUC >= 0.70; value forecast error within 10%"],
    ], [2.4, 9.0, 5.6], size=8)

    # ================= 7 Operations and maintenance
    h(doc, "7  Operations and maintenance", 1)
    h(doc, "7.1  Refresh procedure", 2)
    ctable(doc, "End-to-end refresh, in order.", ["Step", "Action", "Tool / file", "Check"], [
        ["1", "Re-extract the source tables to _Data\\raw (only when new data exists)", "_Data\\run_extract.cmd", "Row counts plausible"],
        ["2", "Rebuild the manifest", "_Data\\build_manifest.py", "SHA-256 recorded for all nine files"],
        ["3", "Refresh the model (all tables, or only changed tables)", "Power BI Desktop Refresh, or _staging\\refresh_tables.py", "INFO.PARTITIONS refresh times"],
        ["4", "Re-run the DAX validation", "_DaxValidation: extract_reference.py, then 00_dax_validation.ipynb", "100% cells pass"],
        ["5", "Re-run the notebooks (changing config.CUTOFF if the cutoff moves)", "_PythonNotebook\\run_notebooks.py", "Zero errors; leakage guard passes"],
        ["6", "Refresh the Python tables and reconcile", "_staging\\refresh_tables.py, _staging\\phase4_reconcile.py", "All checks match"],
        ["7", "Rebuild and validate the report if pages change", "_staging\\build_report.py; powerbi-report-author validate", "0 errors"],
        ["8", "Regenerate the documentation", "_doc\\build\\tmdl_parse.py, build_master_doc.py, word_finalise.ps1", "Fields updated; PDF exported"],
    ], [1.0, 6.4, 5.6, 4.0], size=8)
    para(doc, "A full refresh of Subscribers (5.07M rows) takes about 40 minutes; refresh only the tables that changed. The data is static "
              "today, so refresh is event-driven rather than scheduled.", size=9)
    h(doc, "7.2  Change management", 2)
    bullets(doc, [
        ("Back up first.", "Copy the model and report definitions to _backup\\<change>_before_<yyyymmdd> before any change."),
        ("Model changes.", "Make them live through the modelling connection while Desktop is open, then save (Ctrl+S) and confirm the TMDL files on disk. "
         "New measures go to _Measures in the right numbered folder with a description and format string; sort columns in Power Query."),
        ("Report changes.", "Edit _staging\\build_report.py, never the page files by hand; run it (it checks every field against the saved TMDL), validate, "
         "then apply the external changes in Desktop and review every changed page."),
        ("Approval.", "Changes to model logic (DAX, relationships, Power Query) need sign-off and a re-run of the DAX validation."),
        ("Version control.", "Commit per phase; exclude _Data\\raw, _backup, .venv and caches."),
    ])
    h(doc, "7.3  Reconciliation controls", 2)
    ctable(doc, "Standing controls.", ["Control", "Where", "Expected"], [
        ["Order revenue equals line revenue", "Governance page, Order-Line Reconciliation Difference", "$0.00"],
        ["Unknown-customer orders", "Governance page", "3,424 (documented exception)"],
        ["Leakage gap households", "Governance page", "Reported, never used as inputs"],
        ["DAX vs Python cells", "_DaxValidation\\results\\scorecard.csv", "100% pass"],
        ["Python outputs vs model", "_staging\\phase4_reconciliation.csv", "All strict checks match"],
        ["Single-feature leakage guard", "Notebook 01", "No input with AUC > 0.85"],
    ], [5.4, 7.0, 4.6], size=8)
    h(doc, "7.4  Known limitations", 2)
    bullets(doc, [
        "Survival curves on the report come from the Python life tables, so market and channel slicers filter subscriber KPIs and bars but not the curves.",
        "Bar charts with seven or more categories scroll inside their tile.",
        "State codes include non-state values present in the source (91 codes).",
        "Expected value is an upper bound; use it to rank, and discount it in business cases.",
        "Hour-of-day techniques are illustrative only: order dates have no time component.",
    ])

    # ================= Appendices (landscape)
    landscape_section(doc)
    h(doc, "Appendix A  Measure dictionary", 1)
    para(doc, f"All {len(MEASURES)} measures, parsed from the saved TMDL, ordered by display folder.", size=9)
    rows = [[m["folder"], m["name"], m["format"] or "-", m["description"], m["expression"]] for m in sorted(MEASURES, key=lambda x: (x["folder"], x["name"]))]
    t = ctable(doc, "Measure dictionary with DAX.", ["Folder", "Measure", "Format", "Description", "DAX"], rows, [2.3, 3.6, 1.8, 7.4, 10.9], size=7)
    mono_cells(t, 4)
    h(doc, "Appendix B  Column dictionary", 1)
    rows = [[c["table"], c["name"], "DAX" if c["calculated"] else (c["dataType"] or "-"), "Yes" if c["hidden"] else "", c["sortBy"], c["description"]]
            for c in COLUMNS if c["table"] != "_Measures"]
    ctable(doc, "Column dictionary (calculated columns marked DAX; expressions in the TMDL).", ["Table", "Column", "Type", "Hidden", "Sort by", "Description"],
           rows, [3.2, 4.0, 1.7, 1.3, 3.0, 12.8], size=7)
    h(doc, "Appendix C  Lineage: partitions and shared expressions", 1)
    rows = []
    for tname, t in TABLES.items():
        for p in t["partitions"]:
            rows.append([tname, "Power Query (M)" if t.get("partitionKind") == "m" else "DAX", shorten(p["source"] or p["expression"], 900)])
    t = ctable(doc, "Table partitions (source query, truncated after 900 characters).", ["Table", "Kind", "Source"], rows, [3.4, 2.6, 20.0], size=7)
    mono_cells(t, 2)
    rows = [[e["name"], e["expression"]] for e in MODEL["expressions"]]
    t = ctable(doc, "Shared expressions.", ["Name", "Expression"], rows, [3.4, 22.6], size=7)
    mono_cells(t, 1)
    h(doc, "Appendix D  Hypothesis register", 1)
    rows = [[r.hypothesis, r.statement, r.decision_rule, r.test, f"{r.effect_metric}: {r.effect_size:.3g}", r.verdict, r.evidence, r.caveat]
            for r in TESTS.itertuples()]
    ctable(doc, "Full hypothesis register (from c360_test_results.csv).", ["ID", "Statement", "Decision rule", "Test", "Effect", "Verdict", "Evidence", "Caveat"],
           rows, [1.0, 3.2, 4.0, 2.6, 2.4, 1.8, 6.0, 5.0], size=6.5)
    h(doc, "Appendix E  Python data dictionary", 1)
    para(doc, "Written by notebook 01. Descriptions are blank where the column name is self-explanatory or follows a documented prefix "
              "(pt_ payment type, ca_ campaign channel, yr_ relative year, line_ / orders_with_ product group, dw_ weekday).", size=9)
    rows = [[r.layer, r.column, r.dtype, r.role, f"{int(r.non_null):,}" if r.non_null != "" else "", r.description] for r in DD.itertuples()]
    ctable(doc, "Python layers data dictionary (_PythonNotebook\\_Data\\data_dictionary.csv).", ["Layer", "Column", "Type", "Role", "Non-null", "Description"],
           rows, [3.4, 5.0, 2.2, 1.8, 2.2, 11.4], size=7)
    h(doc, "Appendix F  Manifests", 1)
    rows = [[r["file"], f"{int(r['rows']):,}", r["columns"], r["sha256"]] for r in OUTMAN]
    ctable(doc, "Python outputs read by Power BI (_PythonNotebook\\outputs\\_manifest.csv).", ["File", "Rows", "Columns", "SHA-256"], rows, [5.0, 2.4, 2.0, 16.6], size=7.5)
    rows = [[r["table"], r["file"], f"{int(r['rows']):,}", r["sha256"]] for r in RAW]
    ctable(doc, "Offline extracts (_Data\\raw\\_manifest.csv).", ["Table", "File", "Rows", "SHA-256"], rows, [3.0, 4.0, 2.4, 16.6], size=7.5)
    ref = pd.read_csv(ROOT / "_DaxValidation" / "reference" / "_manifest.csv")
    rows = [[r.grain, f"{r.rows:,}", str(r.measures), f"{r.cells:,}"] for r in ref.itertuples()]
    ctable(doc, "DAX reference extracts (_DaxValidation\\reference\\_manifest.csv).", ["Grain", "Rows", "Measures", "Cells"], rows, [8.0, 3.0, 3.0, 3.0], size=7.5)
    h(doc, "Appendix G  Glossary", 1)
    ctable(doc, "Glossary.", ["Term", "Definition"], [[a, b[0].upper() + b[1:]] for a, b in GLOSSARY + GLOSSARY2], [5.0, 21.0], size=8)

    drop_spacers_before_breaks(doc)
    doc.save(OUT)
    print("written", OUT)


def drop_spacers_before_breaks(doc):
    """Remove empty spacer paragraphs directly before a heading that starts a new page (they can spill onto a blank page)."""
    from docx.oxml.ns import qn as _qn
    paras = doc.paragraphs
    for p, nxt in zip(paras, paras[1:]):
        starts_page = nxt.style.name == "Heading 1" or nxt.paragraph_format.page_break_before
        if (starts_page and not p.text.strip() and p._p.getnext() is nxt._p and p._p.pPr is not None
                and p._p.pPr.find(_qn("w:sectPr")) is None and not p._p.findall(".//" + _qn("w:drawing"))):
            p._p.getparent().remove(p._p)


if __name__ == "__main__":
    build()
