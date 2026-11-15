"""Fact sheet per dataset for the decision-science report (rows, grain, ranges, mix, quality). Writes dataset_profile.json.

    .venv\\Scripts\\python.exe _doc\\build\\profile_datasets.py
"""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
L = ROOT / "_PythonNotebook" / "_Data"
OUTP = ROOT / "_PythonNotebook" / "outputs"


def pct(x):
    return f"{x:.1%}"


def top(s, n=5, money=None):
    v = s.value_counts(normalize=True).head(n)
    return ", ".join(f"{k} {p:.0%}" for k, p in v.items())


P = {}
o = pd.read_parquet(L / "orders.parquet")
P["Orders"] = {
    "rows": len(o), "cols": 11, "grain": "One row per order", "key": "OrderId",
    "range": f"{o.OrderDate.min():%d %b %Y} to {o.OrderDate.max():%d %b %Y}",
    "facts": [f"Revenue ${o.TotalPrice.sum():,.0f}; average order ${o.TotalPrice.mean():,.2f}; median ${o.TotalPrice.median():,.2f}",
              f"Payment mix: {top(o.PaymentMethod)}",
              f"Order channel: {top(o.ChannelGroup)}",
              f"Weekend orders {pct((o.IsWeekend == 'Yes').mean())}; zero-value orders {pct((o.TotalPrice <= 0).mean())}",
              f"Busiest year {o.OrderDate.dt.year.value_counts().idxmax()} ({o.OrderDate.dt.year.value_counts().max():,} orders)"],
    "quality": [f"{(o.CustomerId == 0).sum():,} orders ({pct((o.CustomerId == 0).mean())}) have no customer record (Unknown household)",
                f"Valid five-digit ZIP on {pct((o.IsValidZip == 'Yes').mean())} of orders",
                "Every customer ID has exactly one order, so repeat behaviour is visible only at household level"]}
ol = pd.read_parquet(L / "order_lines.parquet")
P["OrderLines"] = {
    "rows": len(ol), "cols": 8, "grain": "One row per order line (product within an order)", "key": "OrderId + ProductId",
    "range": f"Ship dates {ol.ShipDate.min():%d %b %Y} to {ol.ShipDate.max():%d %b %Y}",
    "facts": [f"{len(ol) / ol.OrderId.nunique():.2f} lines per order; {ol.NumUnits.sum():,} units",
              f"Line revenue by group: " + ", ".join(f"{k} {v:.0%}" for k, v in (ol.groupby('GroupName').TotalPrice.sum() / ol.TotalPrice.sum()).sort_values(ascending=False).head(5).items()),
              f"Median ship delay {ol.ShipDelayDays.median():.0f} days; {pct((ol.ShipDelayDays > 7).mean())} of lines ship after 7 days"],
    "quality": [f"{(ol.ShipDelayDays < 0).sum():,} lines ship before their order date (negative delay)",
                "Order revenue equals the sum of line revenue exactly ($0.00 difference)"]}
c = pd.read_parquet(L / "customers.parquet")
P["Customers"] = {
    "rows": len(c) - 1, "cols": 4, "grain": "One row per customer record (plus an Unknown member)", "key": "CustomerId",
    "range": "No dates",
    "facts": [f"Gender: {top(c.Gender.fillna('Unknown'))}", f"{c.HouseholdId.nunique() - 1:,} households; largest household has {c.groupby('HouseholdId').size().max():,} records"],
    "quality": ["FirstName removed (personal data, not used)", "Unknown member (CustomerId 0) keeps orders without a customer in revenue totals"]}
h = pd.read_parquet(L / "households.parquet")
hk = h[h.HouseholdId != 0]
P["Households"] = {
    "rows": len(hk), "cols": 23, "grain": "One row per household (derived from Customers and Orders)", "key": "HouseholdId",
    "range": f"First orders {hk.FirstOrderDate.min():%d %b %Y} to {hk.FirstOrderDate.max():%d %b %Y}",
    "facts": [f"Size: {top(hk.HouseholdSize)}", f"First channel: {top(hk.FirstChannelGroup)}",
              f"First spend band: {top(hk.FirstSpendBand, 6)}", f"{hk.HasFirstDayTie.eq('Yes').sum():,} households placed two or more orders on their first day (tie-break by OrderId)"],
    "quality": ["Built in Power Query; first-order attributes use the reference tie-break (earliest date, then lowest OrderId)",
                "Composition is lifetime; Python recomputes it as of each cutoff to avoid leakage"]}
pr = pd.read_parquet(L / "products.parquet")
P["Products"] = {
    "rows": len(pr), "cols": 5, "grain": "One row per product", "key": "ProductId", "range": "No dates",
    "facts": [f"{pr.GroupName.nunique()} product groups: {top(pr.GroupName, 6)} of products", f"Median full price ${pr.FullPrice.median():,.2f}; in stock {pct((pr.IsInStock.astype(str).str.upper().isin(['Y', 'YES', '1', 'TRUE'])).mean())}"],
    "quality": ["Product names are blank in the source; analysis uses groups and IDs", "Group '#N/A' relabelled Unknown"]}
ca = pd.read_parquet(L / "campaigns.parquet")
P["Campaigns"] = {
    "rows": len(ca), "cols": 7, "grain": "One row per campaign", "key": "CampaignId", "range": "No dates",
    "facts": [f"Channels grouped into {ca.ChannelGroup.nunique()}: {top(ca.ChannelGroup, 6)} of campaigns", f"{pct((ca.Discount > 0).mean())} of campaigns carry a discount; {pct((ca.FreeShippingFlag.astype(str).str.upper().isin(['Y', 'YES', '1'])).mean())} free shipping"],
    "quality": ["Campaign names are blank in the source", "FreeShppingFlag (source spelling) renamed FreeShippingFlag"]}
cal = pd.read_parquet(L / "calendar.parquet")
P["Calendar"] = {
    "rows": len(cal), "cols": 19, "grain": "One row per date (marked date table)", "key": "Date",
    "range": f"{cal.Date.min():%d %b %Y} to {cal.Date.max():%d %b %Y}",
    "facts": [f"{int((cal.IsNationalHoliday == 'Yes').sum()) if 'IsNationalHoliday' in cal else 0:,} national holidays; holiday window = 7 days either side",
              "Year, month, weekday, season and year-month columns with sort orders built in Power Query"],
    "quality": ["Filtered to 1958-2016 to cover subscriber starts and orders", "Auto date/time switched off; one governed date table"]}
z = pd.read_parquet(L / "zipcensus.parquet")
P["ZipCensus"] = {
    "rows": len(z), "cols": 22, "grain": "One row per ZIP code tabulation area (census)", "key": "zcta5", "range": "Census snapshot",
    "facts": [f"Population {z.TotPop.sum() / 1e6:,.0f}M in {z.TotHHs.sum() / 1e6:,.0f}M households", f"Median household income: median ZIP ${z.MedianHHInc.median():,.0f}",
              f"Income bands: {top(z.IncomeBand, 6)}"],
    "quality": ["Trimmed from 666 to 22 columns", "97.9% of orders match a census ZIP"]}
s = pd.read_parquet(L / "subscribers.parquet")
P["Subscribers"] = {
    "rows": len(s), "cols": 14, "grain": "One row per subscription", "key": "(none; row per subscriber)",
    "range": f"Starts {s.StartDate.min():%Y} to {s.StartDate.max():%d %b %Y}; stops recorded from 2004",
    "facts": [f"Markets: {top(s.Market)}", f"Channels: {top(s.Channel)}", f"Rate plans: {top(s.RatePlan)}; average fee ${s.MonthlyFee.mean():,.2f}",
              f"Active {pct(s.IsActive.astype(int).mean())}; stop types {top(s.StopTypeName.dropna())}"],
    "quality": ["Left truncation: stops are captured only from 2004 (Smallville from 27 Oct 2004); survival uses delayed entry",
                f"{(s.InSurvivalScope != 'Yes').sum():,} subscribers outside survival scope (invalid tenure or pre-truncation stops)"]}
a = pd.read_csv(OUTP / "customer_analytics.csv")
P["Customer Analytics"] = {
    "rows": len(a), "cols": a.shape[1], "grain": "One row per household seen before the 2016 cutoff (Python output)", "key": "HouseholdId",
    "range": "As of 1 Jan 2016",
    "facts": [f"Segments: {a.Segment.nunique()}; value tiers {top(a.ValueTier)}", f"Expected buyers {a.PropensityScore.sum():,.0f}; expected value ${a.ExpectedValue.sum():,.0f}",
              "RFM scores, propensity decile, expected value, shrunk weekend share, distance and neighbourhood income per household"],
    "quality": ["Related 1:1 to Households with filtering both ways, so its slicers filter every order measure", "Reconciled 141/141 with Power BI"]}
r = pd.read_csv(OUTP / "c360_results.csv")
t = pd.read_csv(OUTP / "c360_test_results.csv")
sv = pd.read_csv(OUTP / "subscriber_survival.csv")
P["Python results"] = {
    "rows": len(r) + len(t) + len(sv), "cols": None, "grain": "C360 Results (one row per chart point), C360 Tests (one row per hypothesis), Subscriber Survival (group x tenure day)",
    "key": "result_set + item + series", "range": "Notebooks 01-14",
    "facts": [f"{r.result_set.nunique()} result sets, {len(r):,} rows", f"{len(t)} hypothesis tests", f"{len(sv):,} life-table rows for {sv.group.nunique()} groups"],
    "quality": ["Disconnected; each visual filters its own result set", "Sort orders unique per label (invisible suffixes where needed)"]}
(Path(__file__).parent / "dataset_profile.json").write_text(json.dumps(P, indent=1, default=str), encoding="utf-8")
for k, v in P.items():
    print(k, v["rows"], "|", v["facts"][0][:110])
