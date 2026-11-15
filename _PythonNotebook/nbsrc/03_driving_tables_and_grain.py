# %% [markdown]
# # 03 Driving tables and grain: who is the customer?
#
# ## Introduction and hypotheses
# Reference pattern 2 asks what changes when the signature is driven from subscribers rather than from derived household
# histories, and which columns are valid at start time versus as of a cutoff. For this business the decision is the
# customer unit itself: the board's repeat, value and retention KPIs depend on it.
#
# | ID | Hypothesis | Decision rule |
# |---|---|---|
# | G1 | Customer IDs cannot carry repeat behaviour; households can | Supported if every CustomerId has exactly one order and >= 10% of households have 2+ orders |
# | G2 | As-of-cutoff columns add material information over start-time columns for subscribers | Supported if >= 20% of the start-time driver's subscribers have stopped before the cutoff (information unavailable at start) |
#
# ## Review
# The driving table defines both the population and the grain; the household driver must be built (it is not a source
# table). Start-time columns are safe for prediction at start; as-of-cutoff columns (tenure, stop) are valid for profiling
# or for models whose prediction date is the cutoff.
#
# ## Methodology
# * Retail: compare customer, household and order grains; build the household driver at the 2016-01-01 cutoff (pattern 2,
#   block 3) and profile composition and days since first order. Active / new / returning households by year (T03),
#   reconciled to Power BI.
# * Subscribers: deterministic 2% sample (every 50th row, mirroring the reference's SubscriberId % 50 = 0) at cutoff
#   2005-01-01: start-time driver (block 1) vs as-of-cutoff driver (block 2).

# %%
import json
import numpy as np, pandas as pd, matplotlib.pyplot as plt
from c360lib import config, io, viz, report
reg = report.Register("03")
orders, hh, cust = io.layer("orders"), io.layer("households"), io.layer("customers")
REF = config.VALIDATION / "reference"

# %% [markdown]
# ## Analysis
# ### 1. Grain comparison (G1)

# %%
known = orders[orders["HouseholdId"] != 0]
per_customer = known.groupby("CustomerId").size()
per_hh = known.groupby("HouseholdId").size()
grain = pd.DataFrame({
    "unit": ["Customer ID", "Household"],
    "entities": [per_customer.size, per_hh.size],
    "max_orders": [per_customer.max(), per_hh.max()],
    "share_with_2plus_orders": [(per_customer >= 2).mean(), (per_hh >= 2).mean()],
})
display(grain)
g1 = (per_customer.max() == 1) and ((per_hh >= 2).mean() >= 0.10)
reg.record("G1", "Customer IDs cannot carry repeat behaviour; households can",
           "Supported if every CustomerId has exactly one order and >= 10% of households have 2+ orders",
           "descriptive", "Supported" if g1 else "Rejected", effect_size=float((per_hh >= 2).mean()),
           effect_metric="household repeat share", evidence=f"max orders per customer = {per_customer.max()}; households with 2+ orders = {(per_hh >= 2).mean():.2%}")

# %%
sizes = hh[hh["HouseholdId"] != 0]["Members"].clip(upper=6).value_counts().sort_index()
fig, ax = plt.subplots(figsize=(7, 3.8))
ax.bar([str(i) if i < 6 else "6+" for i in sizes.index], sizes.values, color=config.PALETTE[0])
for i, v in enumerate(sizes.values):
    ax.text(i, v, f"{v:,}", ha="center", va="bottom", fontsize=9)
ax.set_title("86% of households are a single customer record (one order)")
ax.set_xlabel("Customer records (= orders) per household"); ax.set_ylabel("Households")
ax.set_ylim(0, sizes.max() * 1.12)
viz.save(fig, "household_size", "03"); plt.show()

# %% [markdown]
# ### 2. Household driving table at the cutoff (pattern 2, block 3) and active / new / returning by year (T03)

# %%
cut = config.CUTOFF
first = known.groupby("HouseholdId")["OrderDate"].min()
driver = hh[hh["HouseholdId"].isin(first[first < cut].index)][["HouseholdId", "Members", "Males", "Females", "FirstOrderDate"]].copy()
driver["days_since_first_order"] = (cut - driver["FirstOrderDate"]).dt.days
print(f"household driver at {cut.date()}: {len(driver):,} households")
display(driver.describe().T[["mean", "50%", "max"]])
known = known.assign(Year=known["OrderDate"].dt.year)
yr = known.groupby("Year").agg(households=("HouseholdId", "nunique"))
yr["new"] = known[known["HouseholdOrderSeq"] == 1].groupby("Year")["HouseholdId"].nunique()
yr["returning"] = yr["households"] - yr["new"]
ref = pd.read_csv(REF / "year.csv", dtype=str, keep_default_na=False)
def ref_year(measure):
    r = ref[ref["measure"] == measure].copy()
    r["Year"] = r["key"].map(lambda k: json.loads(k)["Calendar[Year]"])
    r = r[r["Year"].notna() & (r["value"] != "")]
    return r.set_index(r["Year"].astype(int))["value"].astype(float)
yr["pbi_households"] = ref_year("Households")
yr["pbi_new"] = ref_year("New Households")
yr["match"] = (yr["households"] == yr["pbi_households"]) & (yr["new"] == yr["pbi_new"])
display(yr)
assert yr["match"].all()

# %%
fig, ax = plt.subplots(figsize=(8, 4))
x = yr.index.astype(str)
ax.bar(x, yr["new"], color=config.PALETTE[0], label="New")
ax.bar(x, yr["returning"], bottom=yr["new"], color=config.PALETTE[1], label="Returning")
for i, (n, r) in enumerate(zip(yr["new"], yr["returning"])):
    ax.text(i, n + r, f"{r / (n + r):.0%} ret.", ha="center", va="bottom", fontsize=8)
ax.set_title("Growth is acquisition-led: returning households never exceed 16% of a year")
ax.set_ylabel("Active households"); ax.legend(loc="upper left")
ax.set_ylim(0, (yr["new"] + yr["returning"]).max() * 1.12)
viz.save(fig, "new_vs_returning", "03"); plt.show()

# %% [markdown]
# ### 3. Subscriber drivers: start time vs as of cutoff (pattern 2, blocks 1-2; G2)

# %%
subs = io.layer("subscribers")
sample = subs.iloc[::50].copy()
scut = pd.Timestamp("2005-01-01")
start_driver = sample[sample["StartDate"] < scut][["RatePlan", "MonthlyFee", "Market", "Channel", "StartDate"]].copy()
start_driver["days_ago_start"] = (scut - start_driver["StartDate"]).dt.days
asof = start_driver.join(sample[["StopDate", "StopTypeName"]])
stopped = asof["StopDate"].notna() & (asof["StopDate"] < scut)
asof["tenure_at_cutoff"] = np.where(stopped, (asof["StopDate"] - asof["StartDate"]).dt.days, asof["days_ago_start"])
asof["stopped_before_cutoff"] = stopped.astype(int)
share_stopped = asof["stopped_before_cutoff"].mean()
cmp = pd.DataFrame({"driver": ["start-time (block 1)", "as-of-cutoff (block 2)"],
                    "rows": [len(start_driver), len(asof)],
                    "columns": [start_driver.shape[1], asof.shape[1]],
                    "known_at": ["start date", "cutoff 2005-01-01"]})
display(cmp)
print(f"stopped before cutoff: {share_stopped:.1%}; stop types: {asof.loc[stopped, 'StopTypeName'].value_counts(normalize=True).round(3).to_dict()}")
reg.record("G2", "As-of-cutoff columns add material information over start-time columns for subscribers",
           "Supported if >= 20% of the start-time driver's subscribers have stopped before the cutoff",
           "descriptive", "Supported" if share_stopped >= 0.20 else "Rejected", effect_size=float(share_stopped),
           effect_metric="share stopped before cutoff", evidence=f"{share_stopped:.1%} of {len(asof):,} sampled subscribers",
           caveat="Stops are only recorded from 2004-01-01, so 'stopped before cutoff' covers 2004 only")

# %%
fig, ax = plt.subplots(figsize=(8, 4))
for i, (m, d) in enumerate(asof.groupby("Market")):
    ax.hist(d["tenure_at_cutoff"] / 365.25, bins=40, histtype="step", linewidth=1.6, label=m, color=config.PALETTE[i])
ax.set_title("As-of-cutoff tenure (2005-01-01) differs by market: information absent at start")
ax.set_xlabel("Tenure at cutoff (years)"); ax.set_ylabel("Sampled subscribers"); ax.legend()
viz.save(fig, "subscriber_tenure_at_cutoff", "03"); plt.show()

# %%
reg_df = reg.save()
display(reg_df[["hypothesis", "verdict", "evidence"]])
rows = report.results_rows("households_by_year", yr.reset_index().assign(series="Households"), item="Year", value="households", series="series")
rows = pd.concat([rows, report.results_rows("new_households_by_year", yr.reset_index().assign(series="New"), item="Year", value="new", series="series")])
rows.to_csv(config.OUTPUTS / "results" / "03.csv", index=False)

# %% [markdown]
# ## Conclusion
# * **G1 Supported.** Every customer ID has exactly one order, while 14.1% of households ordered more than once: the
#   household is the only grain that carries repeat behaviour. All signatures use the household driving table.
# * **G2** (see register above): a large share of subscribers in the start-time driver stopped before the cutoff, so
#   as-of-cutoff columns carry information that does not exist at start; they are valid for profiling and for models
#   scored at the cutoff, never for start-time prediction.
# * New / returning households reconcile exactly with Power BI for every year.
#
# ## Recommendations
# * Manage KPIs at household level (owner: CRM lead). Repeat, retention and value targets set on customer IDs would
#   always read as zero repeat.
# * Report growth as new vs returning households: growth has been acquisition-led, so retention is the untapped lever.
#
# **Data caveats.** The subscriber sample is every 50th source row (no SubscriberId in the model), mirroring the
# reference's 2% sample. Household 0 (orders with no customer record) is excluded.
