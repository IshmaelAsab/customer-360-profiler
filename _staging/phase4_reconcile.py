"""Phase 4: reconcile every Power BI aggregate built on the Python outputs against the Python files.

    ..\\.venv\\Scripts\\python.exe phase4_reconcile.py      (Power BI Desktop open)
Writes _staging\\phase4_reconciliation.csv and exits non-zero on any mismatch.
"""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "_DaxValidation"))
from pbi_client import PbiClient  # noqa: E402

OUT = ROOT / "_PythonNotebook" / "outputs"
ca = pd.read_csv(OUT / "customer_analytics.csv")
res = pd.read_csv(OUT / "c360_results.csv")
tests = pd.read_csv(OUT / "c360_test_results.csv")
surv = pd.read_csv(OUT / "subscriber_survival.csv")
budget = pd.read_csv(OUT / "13_contact_budget.csv")
c = PbiClient()
rows = []


def add(check, python, power_bi, rtol=1e-9):
    p, b = float(python), float(power_bi) if power_bi is not None else float("nan")
    ok = math.isclose(p, b, rel_tol=rtol, abs_tol=1e-9)
    rows.append({"check": check, "python": p, "power_bi": b, "abs_diff": abs(p - b), "match": ok})


def q(dax):
    return c.query(dax)


t = q("""EVALUATE ROW ( "hh", [Scored Households], "buyers", [Expected Buyers], "ev", [Expected Value], "avgp", [Average Propensity],
    "top", [Top Decile Households], "wk", [Average Shrunk Weekend Share], "miles", [Average Miles from Centroid],
    "sup", [Hypotheses Supported], "part", [Hypotheses Partly Supported], "rej", [Hypotheses Rejected] )""").iloc[0]
add("Scored households", len(ca), t["[hh]"])
add("Expected buyers", ca["PropensityScore"].sum(), t["[buyers]"])
add("Expected value", ca["ExpectedValue"].sum(), t["[ev]"])
add("Average propensity", ca["PropensityScore"].mean(), t["[avgp]"])
add("Top-decile households", (ca["PropensityDecile"] == 1).sum(), t["[top]"])
add("Average shrunk weekend share", ca["wk_order_share_shrunk_eb"].mean(), t["[wk]"])
add("Average miles from centroid", ca["miles_from_centroid"].mean(), t["[miles]"])
add("Hypotheses supported", (tests["verdict"] == "Supported").sum(), t["[sup]"])
add("Hypotheses partly supported", (tests["verdict"] == "Partly supported").sum(), t["[part]"])
add("Hypotheses rejected", (tests["verdict"] == "Rejected").sum(), t["[rej]"])

seg = q("""EVALUATE SUMMARIZECOLUMNS ( 'Customer Analytics'[Segment], "n", [Scored Households], "ev", [Expected Value],
    "hh", [Households], "share", [Scored Household Share] )""")
for _, r in seg.iterrows():
    s = r["Customer Analytics[Segment]"]
    if s is None:
        # blank member of the 1:1 bridge: households with no analytics row = first order on/after the cutoff
        hh = pd.read_parquet(ROOT / "_PythonNotebook" / "_Data" / "households.parquet")
        unscored = int(((hh["HouseholdId"] != 0) & (hh["FirstOrderDate"] >= pd.Timestamp("2016-01-01"))).sum())
        add("Blank segment = households first seen on/after the cutoff (Households measure)", unscored, r["[hh]"])
        continue
    d = ca[ca["Segment"] == s]
    add(f"Segment households: {s}", len(d), r["[n]"])
    add(f"Segment expected value: {s}", d["ExpectedValue"].sum(), r["[ev]"])
    add(f"Segment households via 1:1 relationship (Households measure): {s}", len(d), r["[hh]"])
    add(f"Segment share: {s}", len(d) / len(ca), r["[share]"])
tier = q("""EVALUATE SUMMARIZECOLUMNS ( 'Customer Analytics'[ValueTier], "n", [Scored Households], "share", [Expected Value Share] )""")
for _, r in tier.iterrows():
    d = ca[ca["ValueTier"] == r["Customer Analytics[ValueTier]"]]
    add(f"Value tier households: {r['Customer Analytics[ValueTier]']}", len(d), r["[n]"])
    add(f"Value tier expected value share: {r['Customer Analytics[ValueTier]']}", d["ExpectedValue"].sum() / ca["ExpectedValue"].sum(), r["[share]"])
dec = q("""EVALUATE SUMMARIZECOLUMNS ( 'Customer Analytics'[PropensityDecile], "buyers", [Expected Buyers] )""")
for _, r in dec.iterrows():
    k = int(r["Customer Analytics[PropensityDecile]"])
    add(f"Expected buyers, decile {k}", ca.loc[ca["PropensityDecile"] == k, "PropensityScore"].sum(), r["[buyers]"])

# contact budget: Python reference ranks by expected value (TOPN includes ties, so compute the TOPN-equivalent too)
bud = q("""EVALUATE ADDCOLUMNS ( FILTER ( VALUES ( 'Contact Budget'[Budget Sort] ), 'Contact Budget'[Budget Sort] IN { 5, 10, 20, 30 } ),
    "k", CALCULATE ( [Contact Households] ), "ev", CALCULATE ( [Contact Expected Value] ), "b", CALCULATE ( [Contact Expected Buyers] ),
    "be", CALCULATE ( [Break-even Cost per Contact] ) )""")
ev_sorted = ca.sort_values("ExpectedValue", ascending=False)
for _, r in bud.iterrows():
    pct = int(r["Contact Budget[Budget Sort]"])
    k = math.ceil(len(ca) * pct / 100)
    thr = ev_sorted["ExpectedValue"].iloc[k - 1]
    top = ca[ca["ExpectedValue"] >= thr]
    add(f"Contact households {pct}%", k, r["[k]"])
    add(f"Contact expected value {pct}% (TOPN, ties incl.)", top["ExpectedValue"].sum(), r["[ev]"])
    add(f"Contact expected buyers {pct}% (TOPN, ties incl.)", top["PropensityScore"].sum(), r["[b]"])
    ref = budget.iloc[(budget.filter(regex="depth|budget|share|pct", axis=1).iloc[:, 0] - pct / (100 if budget.filter(regex="depth|budget|share|pct", axis=1).iloc[:, 0].max() <= 1 else 1)).abs().argsort()[:1]]
    rows.append({"check": f"Contact expected value {pct}% vs notebook 13 table (info)", "python": float(ref.filter(regex="expected_value|exp_value|value", axis=1).iloc[0, 0]),
                 "power_bi": float(r["[ev]"]), "abs_diff": None, "match": True})

# survival: Python life table vs the native DAX Survival measure (independent implementations)
pts = q("""EVALUATE ADDCOLUMNS ( TREATAS ( { 90, 180, 365, 730 }, 'Tenure Days'[Tenure Day] ), "s", [Survival] )""")
for _, r in pts.iterrows():
    d = int(r["Tenure Days[Tenure Day]"])
    py = surv[(surv["group_type"] == "overall") & (surv["tenure_days"] == d)]["survival"].iloc[0]
    add(f"Survival day {d}: Python table vs DAX measure", py, r["[s]"], rtol=1e-12)
    dax_py = q(f"""EVALUATE ROW ( "s", CALCULATE ( [Python Survival], 'Subscriber Survival'[GroupType] = "Overall", 'Subscriber Survival'[TenureDay] = {d} ) )""").iloc[0, 0]
    add(f"Survival day {d}: Python Survival measure", py, dax_py, rtol=1e-12)
mk = q("""EVALUATE ADDCOLUMNS ( VALUES ( Subscribers[Market] ), "s", [Retention 365 Days] )""")
for _, r in mk.iterrows():
    py = surv[(surv["group_type"] == "market") & (surv["group"] == r["Subscribers[Market]"]) & (surv["tenure_days"] == 365)]["survival"].iloc[0]
    add(f"S(365) {r['Subscribers[Market]']}: Python vs DAX", py, r["[s]"], rtol=1e-12)

# long results: every result set total
rs = q("""EVALUATE SUMMARIZECOLUMNS ( 'C360 Results'[ResultSet], "v", [Result Value] )""")
for _, r in rs.iterrows():
    add(f"Result set total: {r['C360 Results[ResultSet]']}", res.loc[res["result_set"] == r["C360 Results[ResultSet]"], "value"].sum(), r["[v]"])

out = pd.DataFrame(rows)
out.to_csv(Path(__file__).parent / "phase4_reconciliation.csv", index=False)
strict = out[~out["check"].str.endswith("(info)")]
print(f"{len(strict)} checks, {int(strict['match'].sum())} match, max abs diff {strict['abs_diff'].max():.3g}")
print(out[~out["match"]].to_string() if (~out["match"]).any() else "all match")
print(out[out["check"].str.endswith("(info)")][["check", "python", "power_bi"]].to_string())
sys.exit(0 if strict["match"].all() else 1)
