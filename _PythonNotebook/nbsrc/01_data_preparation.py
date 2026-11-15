# %% [markdown]
# # 01 Data preparation: offline data to customer-signature layers
#
# ## Introduction and objectives
# Every analysis notebook reads the parquet layers built here, so all notebooks share one definition of the customer.
# Objectives: (1) rebuild the model tables from `_Data\raw` with the Power Query rules validated against DAX in Phase 2;
# (2) build household signatures at the default cutoff (2016-01-01) and at the two out-of-time cutoffs (2014, 2015);
# (3) build a deliberately naive (lifetime) signature used only to measure leakage; (4) reconcile counts and totals
# with the Power BI reference results; (5) publish a data dictionary.
#
# There are no hypotheses in this notebook; its success test is that every reconciliation check passes.
#
# ## Review
# Reference chapter 13: the driving table sets the grain (pattern 2); inputs must only use facts known before the cutoff,
# and targets come from a later window. The profile showed each CustomerId has exactly one order, so the household is the
# driving table.
#
# ## Methodology
# * Tables: `c360lib.io.model_tables()` calls the Phase 2 pipeline (row counts proven identical to the model).
# * Signatures: `c360lib.signatures.household_signature` (patterns 2-7 and 11) + `add_geography` + `weekend_scores`.
# * Targets: any order in [cutoff, cutoff + 365 days); for the 2016 cutoff only 264 days of data exist (to 2016-09-20).

# %%
import sys, json
import numpy as np, pandas as pd
from c360lib import config, io, signatures as sg
pd.set_option("display.width", 180); pd.set_option("display.max_columns", 30)
t = io.model_tables()
print({k: len(v) for k, v in t.items()})

# %% [markdown]
# ## Analysis
# ### 1. Enriched transaction layers

# %%
orders = sg.enrich_orders(t)
lines = sg.enrich_lines(t)
households = t["Households"]
io.save_layer(orders, "orders")
io.save_layer(lines, "order_lines")
io.save_layer(households, "households")
io.save_layer(t["Customers"], "customers")
io.save_layer(t["ZipCensus"], "zipcensus")
io.save_layer(t["Calendar"], "calendar")
io.save_layer(t["Campaigns"], "campaigns")
io.save_layer(t["Products"], "products")
subs = t["Subscribers"].copy()
for c in subs.select_dtypes("category").columns:
    subs[c] = subs[c].astype(str).replace({"nan": None})
io.save_layer(subs, "subscribers")
print(orders.shape, lines.shape, households.shape, subs.shape)

# %% [markdown]
# ### 2. Household signatures at three cutoffs, plus the naive (lifetime) version

# %%
sigs = {}
for name, cut in [("signature_2016", config.CUTOFF), ("signature_2015", config.TEST_CUTOFF), ("signature_2014", config.TRAIN_CUTOFF)]:
    s = sg.household_signature(orders, lines, households, cut)
    s = sg.weekend_scores(sg.add_geography(s, t["ZipCensus"]))
    io.save_layer(s, name)
    sigs[name] = s
    print(f"{name}: {len(s):,} households, {s.shape[1]} columns, target buy rate {s['target_buy'].mean():.2%} over {s['target_window_days'].iloc[0]} days")
from sklearn.metrics import roc_auc_score
# Leakage guard (added after notebook 12 found lifetime household composition leaking the target): no single
# signature input may predict next-year purchase almost perfectly on its own.
for name in ["signature_2014", "signature_2015"]:
    s = sigs[name]
    skip = {"HouseholdId", "target_buy", "target_orders", "target_revenue", "target_window_days"}
    aucs = {}
    for c in s.select_dtypes("number").columns:
        if c in skip or s[c].nunique() < 2:
            continue
        x = s[c].fillna(s[c].median())
        a = roc_auc_score(s["target_buy"], x)
        aucs[c] = max(a, 1 - a)
    for c in s.select_dtypes(exclude="number").columns:   # low-cardinality categorical inputs: AUC of the category's buy rate
        if c in skip or not (2 <= s[c].nunique() <= 50):
            continue
        rate = s.groupby(c, dropna=False)["target_buy"].transform("mean")
        a = roc_auc_score(s["target_buy"], rate)
        aucs[c] = max(a, 1 - a)
    top = sorted(aucs.items(), key=lambda kv: -kv[1])[:3]
    print(f"{name}: strongest single inputs {[(k, round(v, 3)) for k, v in top]} ({len(aucs)} inputs checked)")
    assert top[0][1] < 0.85, f"possible target leakage in {top[0][0]} (single-feature AUC {top[0][1]:.3f})"
assert not {"Members", "Males", "Females"} & set(sigs["signature_2016"].columns), "lifetime composition must not be in signatures"
naive = sg.weekend_scores(sg.add_geography(sg.household_signature(orders, lines, households, config.CUTOFF, naive=True), t["ZipCensus"]))
io.save_layer(naive, "signature_2016_naive")
print(f"signature_2016_naive: {len(naive):,} households")

# %% [markdown]
# ### 3. Reconciliation with the Power BI reference results (Phase 2 extract)

# %%
REF = config.VALIDATION / "reference"
def ref(grain, measure, key=None):
    r = pd.read_csv(REF / f"{grain}.csv", dtype=str, keep_default_na=False)
    r = r[r["measure"] == measure]
    if key is not None:
        r = r[r["key"].map(lambda k: key in json.loads(k).values())]
    return float(r["value"].iloc[0])

o_known = orders[orders["HouseholdId"] != 0]
checks = [
    ("Orders", len(orders), ref("total", "Orders")),
    ("Revenue", round(orders["TotalPrice"].sum(), 2), ref("total", "Revenue")),
    ("Households", o_known["HouseholdId"].nunique(), ref("total", "Households")),
    ("Customers", orders.loc[orders["CustomerId"] != 0, "CustomerId"].nunique(), ref("total", "Customers")),
    ("Order lines", len(lines), ref("total", "Order Lines")),
    ("Subscribers", len(subs), ref("total", "Subscribers")),
]
for label, cut in [("2016-01-01", config.CUTOFF), ("2015-01-01", config.TEST_CUTOFF), ("2014-01-01", config.TRAIN_CUTOFF)]:
    s = sigs[{"2016-01-01": "signature_2016", "2015-01-01": "signature_2015", "2014-01-01": "signature_2014"}[label]]
    checks.append((f"Households before cutoff {label}", len(s), ref("cutoff", "Households Before Cutoff", label)))
    checks.append((f"Average recency days {label}", round(s["recency_days"].mean(), 9), round(ref("cutoff", "Average Recency Days", label), 9)))
    checks.append((f"Orders before cutoff {label}", int(s["n_orders"].sum()) + int(((orders["HouseholdId"] == 0) & (orders["OrderDate"] < cut)).sum()), ref("cutoff", "Orders Before Cutoff", label)))
rec = pd.DataFrame(checks, columns=["check", "python", "power_bi"])
rec["match"] = np.isclose(rec["python"].astype(float), rec["power_bi"].astype(float), rtol=1e-9, atol=1e-6)
display(rec)
assert rec["match"].all(), "reconciliation failed"

# %% [markdown]
# ### 4. Data dictionary

# %%
roles = {"HouseholdId": "id", "cutoff": "cutoff", "is_naive": "flag", "target_buy": "target", "target_orders": "target",
         "target_revenue": "target", "target_window_days": "target"}
desc = {
    "n_orders": "Orders before the cutoff", "revenue": "Revenue before the cutoff ($)", "units": "Units before the cutoff",
    "first_order_date": "First order date", "last_order_date": "Last order date before the cutoff", "aov": "Revenue / orders",
    "recency_days": "Days from last order to cutoff", "tenure_days": "Days from first order to cutoff",
    "orders_per_year": "Orders per year of tenure", "max_order_value": "Largest order ($)", "n_orders_gt200": "Orders over $200",
    "n_groups": "Distinct product groups bought", "n_products": "Distinct products bought", "max_products_per_order": "Most distinct products on one order",
    "mean_ship_delay": "Mean days order to shipment (shipped before cutoff)", "max_ship_delay": "Longest ship delay",
    "n_orders_ship_gt7": "Orders with a line shipped > 7 days", "pos_orders": "Orders with value > 0 and units > 0",
    "weekend_orders": "Weekend orders (value > 0)", "wk_order_share": "Weekend order share (raw)",
    "wk_order_share_shrunk": "Weekend order share shrunk to the prior (k = 5)", "weekend_score": "Compound weekend odds score (pattern 11)",
    "holiday_window_orders": "Orders within 7 days of a national holiday", "discounted_orders": "Orders on discounted campaigns",
    "miles_from_centroid": "Miles from the household centroid (first ZIP)", "direction_degrees": "Bearing from the centroid (degrees)",
    "target_buy": "1 if the household ordered in the 365 days from the cutoff", "target_revenue": "Revenue in the target window ($)",
}
def prefix_desc(c):
    for p, d in [("pt_", "Orders by payment type"), ("ca_", "Orders by campaign channel"), ("yr_", "Orders by relative year before cutoff"),
                 ("line_", "Order lines by product group"), ("orders_with_", "Orders containing the product group"), ("dw_", "Orders by weekday")]:
        if c.startswith(p):
            return d
    return ""
rows = []
for layer in ["signature_2016", "orders", "order_lines", "households", "subscribers"]:
    df = io.layer(layer)
    for c in df.columns:
        rows.append({"layer": layer, "column": c, "dtype": str(df[c].dtype),
                     "role": roles.get(c, "input" if layer.startswith("signature") else "attribute"),
                     "non_null": int(df[c].notna().sum()), "description": desc.get(c, prefix_desc(c))})
dd = pd.DataFrame(rows)
dd.to_csv(config.DATA / "data_dictionary.csv", index=False)
print(f"{len(dd)} dictionary rows"); display(dd[dd["layer"] == "signature_2016"].head(15))

# %% [markdown]
# ## Conclusion
# All layers are written to `_PythonNotebook\_Data` and every reconciliation check above matches Power BI (orders, revenue,
# households, customers, lines, subscribers, and the cutoff-dependent households, recency and orders at three cutoffs).
#
# **Data caveats.** The 2016 target window holds only 264 days of data, so propensity models train on 2014 and test on 2015.
# 3,424 orders with no customer record are excluded from household signatures. One household has 746 customer records.
#
# ## Recommendations
# Use `signature_2016` for profiling and scoring, `signature_2014` / `signature_2015` for out-of-time modelling, and
# `signature_2016_naive` only to quantify leakage.
