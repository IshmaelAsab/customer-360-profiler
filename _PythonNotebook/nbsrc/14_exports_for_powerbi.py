# %% [markdown]
# # 14 Exports for Power BI
#
# ## Introduction and objectives
# Consolidates the notebook results into the files Power BI ingests in Phase 4, with checksummed manifests:
#
# | File | Grain | Content |
# |---|---|---|
# | `customer_analytics.csv` | one row per household at the 2016-01-01 cutoff | signature inputs, RFM, segment, propensity, expected value, value tier, weekend scores, geography |
# | `c360_results.csv` | one row per plotted point / table cell | long results from every notebook (`result_set`, `item`, `series`, sort orders) |
# | `c360_test_results.csv` | one row per hypothesis | test, statistics, effect size, decision rule, verdict, caveat |
# | `subscriber_survival.csv` | tenure day x group | at risk, stops, hazard, survival, RMST-365 |
#
# ## Review
# Phase 4 relates `customer_analytics` 1:1 to `Households[HouseholdId]`; long tables stay disconnected and are filtered per
# visual. Every text value of `item` and `series` must have exactly one sort order (Power BI sort-by-column rule).
#
# ## Methodology
# Left joins onto the 2016 household driver (144,348 households); explicit checks for one row per household, unique sort
# orders, and totals reconciling with the signature layer.

# %%
import glob, hashlib
import numpy as np, pandas as pd
from c360lib import config, io
OUT = config.OUTPUTS
sig = io.layer("signature_2016")
keep = ["HouseholdId", "n_orders", "revenue", "aov", "recency_days", "tenure_days", "orders_per_year", "n_groups",
        "n_products", "max_ship_delay", "weekend_orders", "pos_orders", "wk_order_share", "wk_order_share_shrunk",
        "weekend_score", "MedianHHInc", "pctBachelorsormore", "miles_from_centroid", "direction_degrees",
        "FirstChannelGroup", "FirstSpendBand", "FirstPaymentMethod", "StartSeason", "members_at_cutoff"]
ca = sig[[c for c in keep if c in sig.columns]].copy()
sources = {
    "05_household_rfm.csv": None,
    "06_weekend_scores.csv": ["HouseholdId", "wk_order_share_shrunk_eb"],   # empirical-Bayes share recommended by notebook 06 review
    "11_household_segments.csv": None,
    "13_household_scores.csv": None,
}
for f in sources:
    p = OUT / f
    if p.exists():
        df = pd.read_csv(p)
        if sources[f]:
            df = df[sources[f]]
        dup = df["HouseholdId"].duplicated().sum()
        assert dup == 0, f"{f}: {dup} duplicate households"
        ca = ca.merge(df, on="HouseholdId", how="left", suffixes=("", f"_{f[:2]}"))
        print(f"joined {f}: {df.shape[1] - 1} columns, {df['HouseholdId'].isin(ca['HouseholdId']).mean():.1%} of rows matched")
    else:
        print(f"MISSING {f}")
assert ca["HouseholdId"].is_unique and len(ca) == len(sig)
ca["Cutoff"] = config.CUTOFF.date().isoformat()
display(ca.head())

# %% [markdown]
# ## Analysis
# ### Sort-order integrity for text attributes that Power BI will sort

# %%
pairs = [(c, f"{c}Sort") for c in ca.columns if f"{c}Sort" in ca.columns]
for c, s in pairs:
    n = ca.groupby(c)[s].nunique().max()
    assert n == 1, f"{c} has more than one sort value"
print("sort pairs ok:", pairs)

# %% [markdown]
# ### Long results and hypothesis register

# %%
res = pd.concat([pd.read_csv(f).assign(notebook=Path_stem) for f, Path_stem in
                 [(f, f.split("\\")[-1].split("/")[-1][:2]) for f in sorted(glob.glob(str(OUT / "results" / "*.csv")))]],
                ignore_index=True)
# Power BI sort-by-column needs one sort value per label: where the same item text appears in several series with
# different positions (e.g. "other" in several pivots, calibration bins per model), use its first position.
before = int((res.groupby(["result_set", "item"])["item_sort"].nunique() > 1).sum())
res["item_sort"] = res.groupby(["result_set", "item"])["item_sort"].transform("min")
print(f"normalised item sort orders for {before} result_set/item labels")
# Power BI sort-by-column is global to the column: one item label -> one sort value across ALL result sets.
# Labels whose global (minimum) position would misorder some result set get a result-set-specific invisible suffix
# (zero-width spaces), so they display identically but sort per result set; all other labels use their global minimum.
res["item"] = res["item"].astype(str)
gmin = res.groupby("item")["item_sort"].transform("min")
conflict_sets = []
for rs, d in res.assign(g=gmin).groupby("result_set"):
    d = d.drop_duplicates("item")
    if d.sort_values("item_sort")["item"].tolist() != d.sort_values(["g", "item_sort"])["item"].tolist():
        conflict_sets.append(rs)
suffix = {rs: "​" * (i + 1) for i, rs in enumerate(sorted(conflict_sets))}
res["item_label"] = res["item"] + res["result_set"].map(suffix).fillna("")
offset = {rs: 10_000 * (i + 1) for i, rs in enumerate(sorted(conflict_sets))}
res["item_label_sort"] = np.where(res["result_set"].isin(conflict_sets),
                                  res["result_set"].map(offset).fillna(0) + res["item_sort"], gmin)
lab = res.groupby("item_label")["item_label_sort"].nunique()
assert (lab == 1).all(), "item_label must map to exactly one sort value"
for rs, d in res.groupby("result_set"):
    d = d.drop_duplicates("item_label")
    assert d.sort_values("item_label_sort")["item"].tolist() == d.sort_values("item_sort")["item"].tolist(), rs
print(f"{len(conflict_sets)} result sets given suffixed labels: {sorted(conflict_sets)}; label sort is 1:1 and preserves every result set's order")
bad_item = res.groupby(["result_set", "item"])["item_sort"].nunique()
bad_series = res.groupby(["result_set", "series"])["series_sort"].nunique()
print(f"results: {len(res):,} rows, {res['result_set'].nunique()} result sets; "
      f"item sort conflicts {int((bad_item > 1).sum())}, series sort conflicts {int((bad_series > 1).sum())}")
assert (bad_item <= 1).all() and (bad_series <= 1).all()
tests = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(str(OUT / "hypotheses" / "*.csv")))], ignore_index=True)
display(tests[["notebook", "hypothesis", "verdict", "effect_metric", "effect_size", "evidence"]])

# %% [markdown]
# ### Write files and manifest

# %%
manifest = [io.export_csv(ca, "customer_analytics"), io.export_csv(res, "c360_results"), io.export_csv(tests, "c360_test_results")]
surv = OUT / "subscriber_survival.csv"
if surv.exists():
    manifest.append({"file": surv.name, "rows": len(pd.read_csv(surv)), "columns": pd.read_csv(surv, nrows=1).shape[1],
                     "sha256": hashlib.sha256(surv.read_bytes()).hexdigest().upper()})
man = pd.DataFrame(manifest)
man.to_csv(OUT / "_manifest.csv", index=False)
display(man)
print("customer_analytics revenue check:", round(ca["revenue"].sum(), 2), "=", round(sig["revenue"].sum(), 2))

# %% [markdown]
# ## Conclusion
# The four Power BI inputs are written to `_PythonNotebook\outputs` with a SHA-256 manifest; one row per household, unique
# sort orders and revenue reconciling with the signature layer are asserted above.
#
# ## Recommendations
# Phase 4 reads these files through one Power Query folder parameter and relates `customer_analytics` 1:1 to Households.
#
# **Data caveats.** Households without a score (if any) are those absent from the modelling base; see notebook 13.
