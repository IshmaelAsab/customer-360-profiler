# %% [markdown]
# # 08 ZIP trend and decline: which territories are shrinking, and which measure finds them
#
# ## Introduction and hypotheses
# Territory managers need a short, defensible watchlist of ZIP codes where the customer base is eroding. The reference
# (chapter 13, patterns 9, 10 and 12; techniques T26-T28) offers two kinds of measure: a long-run least-squares **slope**
# of yearly households, and **recent-decline diagnostics** (year-1/year-2 growth, a year-1 index against the seven-year
# average, and the number of consecutive most-recent years of decline). This notebook rebuilds both in pandas at the
# 2016-01-01 cutoff, proves the two slope formulas agree, shows how the row-based slope departs from the pivot slope when
# years are missing, reconciles every count with Power BI, and tests whether the two kinds of measure point at the same
# ZIPs.
#
# | ID | Hypothesis | Decision rule (written before the analysis) |
# |---|---|---|
# | H7 (Trend) | Recent-decline diagnostics identify different ZIPs than the long-run slope. | Among ZIPs with >= 20 households before the cutoff, Jaccard overlap of the bottom-decile slope list vs the top-decile decline list (ranked by `years_of_declining_sales` descending, then lowest `year1_index`). **Supported** if overlap < 50%; else **Rejected**. |
#
# ## Review
# * **Pattern 9**: ZIP x relative-year pivot of distinct households (`year1` = calendar year before the cutoff ...
#   `year7` = seven or more years before); slope from intermediate sums (n, Sx, Sxx, Sy, Sxy) and from the fully expanded
#   formula, with x = 1 for `year7` ... 7 for `year1`. Missing years count as zero.
# * **Pattern 10**: one row per ZIP-year with explicit x and y; years with no orders have **no row**, so the slope is fitted
#   only to the years present. The chapter's warning: the missing-year convention changes the trend.
# * **Pattern 12**: `year1_2_growth = year1 / year2`; `year1_index = year1 / (sum / 7)` (1 when there is no history);
#   `years_of_declining_sales` = consecutive most-recent years with year(k) < year(k+1), 0-6.
#
# ## Methodology
# * **Unit**: the ZIP (strict five-digit `ZipCode`), counting distinct known households (`HouseholdId <> 0`, the
#   reference's join to `Customers`) with orders before 2016-01-01. Relative year = `DATEDIFF(year, OrderDate, cutoff)` =
#   2016 - order year; 2009 orders are `year7` (no earlier data).
# * **Reconciliation (exact)**: relative-year household totals (27,288 / 39,793 / 26,085 / 18,682 / 24,326 / 17,082 /
#   7,077), Declining ZIPs = 5,754, ZIP Slope total = 3,850.5, Active ZIPs = 13,628.
# * **H7**: lists of equal size (10% of eligible ZIPs, rounded); Jaccard = |A n B| / |A u B|. Sensitivity: slope scaled by the
#   ZIP's mean yearly households (so big ZIPs do not dominate). Out-of-time check: change in households between
#   1 Jan-20 Sep 2015 and the same window in 2016 (after the cutoff, used only to evaluate the lists).
# * **Effect sizes**: Jaccard overlap; mean change in households; Mann-Whitney / Kruskal-Wallis with epsilon-squared and
#   Holm for the follow-up comparisons. No distributional assumption is needed for set overlap.

# %%
import numpy as np, pandas as pd, matplotlib.pyplot as plt
from scipy import stats as st
from IPython.display import Markdown, display
from c360lib import config, io, report, stats, viz
pd.set_option("display.width", 180); pd.set_option("display.max_columns", 30)
NB = "08"
reg = report.Register(NB)
orders = io.layer("orders")
results = []
CUT = config.CUTOFF
NUMYEARS = CUT.year - 2009                       # DATEDIFF(year, '2009-01-01', cutoff) = 7
strict = orders["ZipCode"].fillna("").str.fullmatch(r"\d{5}")
base = orders[strict & (orders["HouseholdId"] != 0) & (orders["OrderDate"] < CUT)].copy()
base["yearsago"] = CUT.year - base["OrderDate"].dt.year
print(f"valid-ZIP orders of known households before cutoff: {len(base):,}; numyears = {NUMYEARS}; yearsago range {base['yearsago'].min()}-{base['yearsago'].max()}")

# %% [markdown]
# ## Analysis
# ### 1. ZIP x relative-year pivot (pattern 9 block 1) and reconciliation with Power BI

# %%
YCOLS = [f"year{i}" for i in range(1, 8)]
base["ry"] = base["yearsago"].clip(upper=7)
piv = base.groupby(["ZipCode", "ry"])["HouseholdId"].nunique().unstack(fill_value=0).reindex(columns=range(1, 8), fill_value=0)
piv.columns = YCOLS
piv.insert(0, "cnt", base.groupby("ZipCode").size())
piv.insert(1, "numyears", NUMYEARS)
piv["hh_before_cutoff"] = base.groupby("ZipCode")["HouseholdId"].nunique()
piv = piv.rename_axis("zip").reset_index()
print(f"ZIPs with valid-ZIP orders before the cutoff: {len(piv):,}")

totals = base.groupby("ry")["HouseholdId"].nunique().reindex(range(1, 8))
PBI_YEARS = [27288, 39793, 26085, 18682, 24326, 17082, 7077]
rel = pd.DataFrame({"relative_year": [f"Year {i}" if i < 7 else "Year 7+" for i in range(1, 8)],
                    "calendar_year": [str(CUT.year - i) if i < 7 else f"<= {CUT.year - 7}" for i in range(1, 8)],
                    "python": totals.to_numpy(), "power_bi": PBI_YEARS})
rel["match"] = rel["python"] == rel["power_bi"]
rel["sort"] = range(1, 8)
display(rel)
assert rel["match"].all(), "relative-year totals do not reconcile"
x = np.arange(7, 0, -1)                          # year1 -> x = 7 ... year7 -> x = 1
tot_slope = (7 * (x * totals.to_numpy()).sum() - x.sum() * totals.sum()) / (7 * (x ** 2).sum() - x.sum() ** 2)
print(f"ZIP Slope on the totals = {tot_slope} (Power BI 3850.5) match={np.isclose(tot_slope, 3850.5)}")
assert np.isclose(tot_slope, 3850.5)
io.export_csv(rel, "08_relative_year_reconciliation")
results.append(report.results_rows("relative_year_households", rel, item="relative_year", value="python", item_sort="sort"))

# %%
fig, ax = plt.subplots(figsize=(8, 3.8), layout="constrained")
ax.bar(rel["calendar_year"], rel["python"], color=config.PALETTE[0])
for i, v in enumerate(rel["python"]):
    ax.text(i, v + 400, f"{v:,}", ha="center", fontsize=9, color=config.GREY)
ax.set_ylabel("Distinct households (valid ZIP)")
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
ax.set_xlabel("Calendar year (relative year 7+ on the left ... Year 1 = 2015 on the right)")
ax.invert_xaxis()
ax.set_ylim(0, rel["python"].max() * 1.12)
ax.set_title(f"Households peaked in 2014 and fell {1 - rel['python'][0] / rel['python'][1]:.0%} in 2015, yet the 7-year slope is +{tot_slope:,.0f}/yr")
viz.save(fig, "relative_year_households", NB); plt.show()

# %% [markdown]
# ### 2. Slope two ways from the pivot (pattern 9 block 2) and from regular rows (pattern 10)

# %%
Y = piv[YCOLS].to_numpy(float)
n_ = piv["numyears"].to_numpy(float)
Sx = n_ * (n_ + 1) / 2
Sxx = n_ * (n_ + 1) * (2 * n_ + 1) / 6
Sy = Y.sum(axis=1)
Sxy = (Y * np.array([7, 6, 5, 4, 3, 2, 1], float)).sum(axis=1)
den = n_ * Sxx - Sx * Sx
piv["slope_intermediate"] = np.where(den == 0, np.nan, (n_ * Sxy - Sx * Sy) / np.where(den == 0, 1, den))
y1, y2, y3, y4, y5, y6, y7 = (piv[c].to_numpy(float) for c in YCOLS)
nu = piv["numyears"].to_numpy(float)
piv["slope_expanded"] = ((nu * (1.0 * y7 + 2.0 * y6 + 3.0 * y5 + 4.0 * y4 + 5.0 * y3 + 6.0 * y2 + 7.0 * y1)
                          - (nu * (nu + 1) / 2.0) * (y7 + y6 + y5 + y4 + y3 + y2 + y1))
                         / (1.0 * nu * (nu * (nu + 1) * (2 * nu + 1) / 6.0) - (nu * (nu + 1) / 2.0) ** 2))
max_diff = np.nanmax(np.abs(piv["slope_intermediate"] - piv["slope_expanded"]))
print(f"max |slope_intermediate - slope_expanded| over {len(piv):,} ZIPs = {max_diff:.3e}")
assert max_diff < 1e-9
# cross-check against numpy least squares
chk = np.polyfit(np.arange(7, 0, -1), Y[:200].T, 1)[0]
print(f"max difference vs numpy.polyfit (first 200 ZIPs) = {np.max(np.abs(chk - piv['slope_intermediate'][:200])):.3e}")

# pattern 10: one row per ZIP-year that has orders; x = numyears - yearsago
zy = base.groupby(["ZipCode", "yearsago"])["HouseholdId"].nunique().rename("y").reset_index()
zy["x"] = NUMYEARS - zy["yearsago"]
zy["xx"], zy["xy"] = zy["x"] ** 2, zy["x"] * zy["y"]
g = zy.groupby("ZipCode").agg(n=("x", "size"), Sx=("x", "sum"), Sxx=("xx", "sum"), Sxy=("xy", "sum"), Sy=("y", "sum"))
d2 = g["n"] * g["Sxx"] - g["Sx"] ** 2
g["slope_regular"] = np.where((g["n"] == 1) | (d2 == 0), 0.0, (g["n"] * g["Sxy"] - g["Sx"] * g["Sy"]) / d2.where(d2 != 0, 1))
piv = piv.merge(g[["n", "slope_regular"]].rename(columns={"n": "years_present"}), left_on="zip", right_index=True)
piv["slope_gap"] = piv["slope_regular"] - piv["slope_intermediate"]
full_years = piv["years_present"] == 7
print(f"ZIPs with all 7 years present: {full_years.sum():,} ({full_years.mean():.1%}); "
      f"max |gap| among them = {piv.loc[full_years, 'slope_gap'].abs().max():.2e}")
miss = piv[~full_years]
sign_flip = (np.sign(miss["slope_regular"]) != np.sign(miss["slope_intermediate"])).mean()
strict_flip = (np.sign(miss["slope_regular"]) * np.sign(miss["slope_intermediate"]) < 0).mean()
zero_reg = (miss["slope_regular"] == 0).mean()
print(f"ZIPs with missing years: {len(miss):,}; median |gap| = {miss['slope_gap'].abs().median():.3f}; "
      f"sign disagrees in {sign_flip:.1%} (opposite sign {strict_flip:.1%}, row slope 0 from a single year {zero_reg:.1%}); Spearman(pivot, regular) = {st.spearmanr(piv['slope_intermediate'], piv['slope_regular'])[0]:.3f}")
agree = piv.groupby("years_present").agg(zips=("zip", "size"), mean_abs_gap=("slope_gap", lambda s: s.abs().mean()),
                                         sign_disagree=("slope_gap", lambda s: float((np.sign(piv.loc[s.index, "slope_regular"]) != np.sign(piv.loc[s.index, "slope_intermediate"])).mean()))).reset_index()
display(agree.round(3))
display(piv.loc[piv["slope_gap"].abs().sort_values(ascending=False).index[:8], ["zip"] + YCOLS + ["slope_intermediate", "slope_regular", "slope_gap"]])
results.append(report.results_rows("slope_gap_by_years_present", agree, item="years_present", value="mean_abs_gap", n="zips"))

# %%
fig, ax = plt.subplots(figsize=(7.5, 4.2), layout="constrained")
ax.scatter(piv.loc[full_years, "slope_intermediate"], piv.loc[full_years, "slope_regular"], s=6, color=config.PALETTE[0], alpha=0.6, label="All 7 years present")
ax.scatter(miss["slope_intermediate"], miss["slope_regular"], s=6, color=config.PALETTE[1], alpha=0.4, label="1+ years missing")
lim = np.nanpercentile(np.abs(piv[["slope_intermediate", "slope_regular"]].to_numpy()), 99.8)
ax.plot([-lim, lim], [-lim, lim], color=config.GREY, lw=0.8, ls="--")
ax.set_xlim(-lim, lim); ax.set_ylim(-lim, lim)
ax.set_xlabel("Pivot slope (missing years = 0), households / year")
ax.set_ylabel("Row slope (missing years dropped)")
ax.legend(loc="upper left", markerscale=3)
ax.set_title(f"Slopes agree only when all 7 years exist; {strict_flip:.0%} of gappy ZIPs reverse sign")
viz.save(fig, "slope_pivot_vs_regular", NB); plt.show()

# %% [markdown]
# ### 3. Decline diagnostics (pattern 12) and reconciliation of Declining ZIPs

# %%
piv["year1_2_growth"] = piv["year1"] / piv["year2"].replace(0, np.nan)
tot7 = piv[YCOLS].sum(axis=1)
piv["year1_index"] = np.where(tot7 == 0, 1.0, piv["year1"] / (tot7 / 7.0))
def years_declining(r):
    """COALESCE chain of the reference SQL: first k where numyears < k+2 or year(k+1) >= year(k+2)."""
    for k in range(6):
        if r["numyears"] < k + 2 or r[YCOLS[k]] >= r[YCOLS[k + 1]]:
            return k
    return 6
piv["years_of_declining_sales"] = piv.apply(years_declining, axis=1)
# vectorised check of the same rule
Yv = piv[YCOLS].to_numpy()
falls = Yv[:, :-1] < Yv[:, 1:]
vec = np.where(falls.all(axis=1), 6, np.argmin(falls, axis=1))
assert (vec == piv["years_of_declining_sales"].to_numpy()).all()
# Power BI counts over all active ZIPs (ZIPs with orders only after the cutoff have all-zero years -> 0 years)
active = orders.loc[strict, "ZipCode"].nunique()
declining = int((piv["years_of_declining_sales"] >= 1).sum())
rec2 = pd.DataFrame([("Active ZIPs", active, 13628), ("Declining ZIPs (>= 1 year)", declining, 5754),
                     ("ZIP Slope (totals)", tot_slope, 3850.5)], columns=["check", "python", "power_bi"])
rec2["match"] = np.isclose(rec2["python"].astype(float), rec2["power_bi"].astype(float))
display(rec2)
assert rec2["match"].all()
dist = piv["years_of_declining_sales"].value_counts().reindex(range(7), fill_value=0).rename_axis("years").reset_index(name="zips")
dist["share"] = dist["zips"] / dist["zips"].sum()
display(dist.T)
print("Correlation of the three diagnostics and slope (Spearman, ZIPs with >= 20 households):")
big = piv[piv["hh_before_cutoff"] >= 20]
display(big[["slope_intermediate", "year1_2_growth", "year1_index", "years_of_declining_sales"]].corr(method="spearman").round(3))
results.append(report.results_rows("zips_by_years_declining", dist, item="years", value="zips"))

# %%
fig, ax = plt.subplots(figsize=(7.5, 3.8), layout="constrained")
AMBER = config.PALETTE[1]   # warning tier (Okabe-Ito orange); red reserved for 3+ years
cols = [config.GOOD if k == 0 else (AMBER if k < 3 else config.ALERT) for k in dist["years"]]
ax.bar(dist["years"].astype(str), dist["zips"], color=cols)
for i, (z_, s_) in enumerate(zip(dist["zips"], dist["share"])):
    ax.text(i, z_ + 100, f"{z_:,}\n{s_:.1%}", ha="center", fontsize=9, color=config.GREY)
ax.set_ylim(0, dist["zips"].max() * 1.2)
ax.set_xlabel("Consecutive most-recent years of falling households")
ax.set_ylabel("ZIP codes")
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
ax.set_title(f"{declining:,} of {len(piv):,} ZIPs lost households in 2015; only {int(dist.loc[dist['years'] >= 3, 'zips'].sum()):,} fell 3+ years running")
viz.save(fig, "decline_distribution", NB); plt.show()

# %% [markdown]
# ### 4. H7: does recent decline pick out different ZIPs from the long-run slope?

# %%
elig = piv[piv["hh_before_cutoff"] >= 20].copy()
k = int(round(0.1 * len(elig)))
slope_list = set(elig.sort_values(["slope_intermediate", "zip"]).head(k)["zip"])
decl_list = set(elig.sort_values(["years_of_declining_sales", "year1_index", "zip"], ascending=[False, True, True]).head(k)["zip"])
jac = len(slope_list & decl_list) / len(slope_list | decl_list)
elig["slope_rel"] = elig["slope_intermediate"] / (elig[YCOLS].sum(axis=1) / 7)
slope_rel_list = set(elig.sort_values(["slope_rel", "zip"]).head(k)["zip"])
jac_rel = len(slope_rel_list & decl_list) / len(slope_rel_list | decl_list)
print(f"eligible ZIPs (>= 20 households before cutoff): {len(elig):,}; list size k = {k}")
print(f"Jaccard(bottom-decile slope, top-decile decline) = {jac:.3f} ({len(slope_list & decl_list)} shared ZIPs)")
print(f"sensitivity - relative slope: Jaccard = {jac_rel:.3f}")
# null benchmark: two random lists of k from the eligible ZIPs
rng = np.random.default_rng(config.SEED)
zl = elig["zip"].to_numpy()
jr = []
for _ in range(2000):
    a_ = set(rng.choice(zl, k, replace=False)); b_ = set(rng.choice(zl, k, replace=False))
    jr.append(len(a_ & b_) / len(a_ | b_))
jac_null, jac_null_hi = float(np.mean(jr)), float(np.quantile(jr, 0.975))
print(f"random-list benchmark: mean Jaccard {jac_null:.3f} (97.5th pct {jac_null_hi:.3f}); observed is {jac / jac_null:.1f}x chance")
size_cmp = pd.DataFrame({"list": ["slope list", "decline list", "all eligible"],
                         "median_households": [elig.loc[elig["zip"].isin(slope_list), "hh_before_cutoff"].median(),
                                               elig.loc[elig["zip"].isin(decl_list), "hh_before_cutoff"].median(), elig["hh_before_cutoff"].median()]})
display(size_cmp)
cut_of = lambda s_: s_.sort_values(["years_of_declining_sales", "year1_index"], ascending=[False, True])
print("decline list: years_of_declining_sales distribution:", elig[elig["zip"].isin(decl_list)]["years_of_declining_sales"].value_counts().sort_index().to_dict())

# out-of-time evaluation: households Jan 1 - Sep 20, 2016 vs same window 2015 (after the cutoff; evaluation only)
w = orders[strict & (orders["HouseholdId"] != 0)]
def window(yr):
    m = (w["OrderDate"] >= f"{yr}-01-01") & (w["OrderDate"] <= f"{yr}-09-20")
    return w[m].groupby("ZipCode")["HouseholdId"].nunique()
elig = elig.merge(window(2015).rename("hh_2015ytd"), left_on="zip", right_index=True, how="left").merge(
    window(2016).rename("hh_2016ytd"), left_on="zip", right_index=True, how="left")
elig[["hh_2015ytd", "hh_2016ytd"]] = elig[["hh_2015ytd", "hh_2016ytd"]].fillna(0)
elig["change_2016"] = elig["hh_2016ytd"] - elig["hh_2015ytd"]
elig["group"] = np.select([elig["zip"].isin(slope_list & decl_list), elig["zip"].isin(slope_list), elig["zip"].isin(decl_list)],
                          ["Both lists", "Slope list only", "Decline list only"], "Neither")
fw = elig.groupby("group").agg(zips=("zip", "size"), hh_2015ytd=("hh_2015ytd", "sum"), hh_2016ytd=("hh_2016ytd", "sum"),
                               mean_change=("change_2016", "mean")).reindex(["Slope list only", "Both lists", "Decline list only", "Neither"]).reset_index()
fw["pct_change"] = fw["hh_2016ytd"] / fw["hh_2015ytd"] - 1
fw["sort"] = range(len(fw))
kw = stats.kruskal([elig.loc[elig["group"] == gname, "change_2016"].to_numpy() for gname in fw["group"] if (elig["group"] == gname).sum() > 0])
pairs = []
for gname in ["Slope list only", "Both lists", "Decline list only"]:
    a_ = elig.loc[elig["group"] == gname, "change_2016"]; b_ = elig.loc[elig["group"] == "Neither", "change_2016"]
    if len(a_):
        u = st.mannwhitneyu(a_, b_)
        pairs.append({"group": gname, "U": u.statistic, "p": u.pvalue, "rank_biserial": 1 - 2 * u.statistic / (len(a_) * len(b_))})
pairs = pd.DataFrame(pairs); pairs["p_holm"] = stats.holm(pairs["p"])
display(fw.round(3)); display(pairs.round(4))
print(f"Kruskal-Wallis across groups: H={kw['statistic']:.1f}, p={kw['p_value']:.3g}, epsilon2={kw['effect_size']:.4f}")
ytd15, ytd16 = window(2015), window(2016)
all15 = w[(w["OrderDate"] >= "2015-01-01") & (w["OrderDate"] <= "2015-09-20")]["HouseholdId"].nunique()
all16 = w[(w["OrderDate"] >= "2016-01-01") & (w["OrderDate"] <= "2016-09-20")]["HouseholdId"].nunique()
co_change = all16 / all15 - 1
print(f"Company-wide (all valid-ZIP households): Jan-Sep 2015 {all15:,} -> Jan-Sep 2016 {all16:,} ({co_change:+.1%})")
io.export_csv(fw, "08_h7_list_overlap")
results.append(report.results_rows("h7_forward_household_change", fw, item="group", value="pct_change", item_sort="sort", n="zips"))

# %%
fig, ax = plt.subplots(figsize=(8, 3.8), layout="constrained")
fw2 = fw.dropna(subset=["pct_change"])
fwi_ = fw.set_index("group")["pct_change"]
bc = [config.PALETTE[1], config.PALETTE[3], config.PALETTE[0], config.LIGHT][:len(fw2)]
ax.bar(fw2["group"] + "\n" + fw2["zips"].map("{:,} ZIPs".format), fw2["pct_change"], color=bc)
ax.axhline(0, color=config.GREY, lw=0.8)
for i, v in enumerate(fw2["pct_change"]):
    ax.text(i, v + (0.01 if v >= 0 else -0.01), f"{v:+.1%}", ha="center", va="bottom" if v >= 0 else "top", fontsize=9, color=config.GREY)
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
lo_, hi_ = fw2["pct_change"].min(), fw2["pct_change"].max()
ax.set_ylim(min(lo_ * 1.7, -0.05), max(hi_ * 1.2, 0.05))
ax.set_ylabel("Households, Jan-Sep 2016 vs 2015")
ax.set_title(f"Decline-list ZIPs rebounded ({fwi_['Decline list only']:+.1%}) while unflagged ZIPs fell ({fwi_['Neither']:+.1%})", fontsize=11)
viz.save(fig, "h7_lists_forward_change", NB); plt.show()

# %% [markdown]
# ### 5. Territory watchlist: declining ZIPs ranked, with 2015 revenue in flagged ZIPs
# `revenue_last_year` = revenue in the last full year before the cutoff (2015, `year1`) from known households in the ZIP.
# It is the revenue base exposed in flagged ZIPs, not an expected loss.
# Rank = `years_of_declining_sales` descending, then lowest `year1_index` (the reference ordering).

# %%
rev = base[base["yearsago"] == 1].groupby("ZipCode")["TotalPrice"].sum().rename("revenue_last_year")
wl = piv[piv["years_of_declining_sales"] >= 1].merge(rev, left_on="zip", right_index=True, how="left").fillna({"revenue_last_year": 0})
wl = wl.sort_values(["years_of_declining_sales", "year1_index", "zip"], ascending=[False, True, True]).reset_index(drop=True)
wl["rank"] = np.arange(1, len(wl) + 1)
wl["slope"] = wl["slope_intermediate"]
wl["alert"] = np.where(wl["years_of_declining_sales"] >= 3, "red (3+ years)", "amber (1-2 years)")
wl["min_volume_ok"] = (wl["hh_before_cutoff"] >= 20).astype(int)
wl["priority"] = np.select([(wl["min_volume_ok"] == 1) & (wl["years_of_declining_sales"] >= 2), wl["min_volume_ok"] == 1],
                           ["A: 2+ years, >= 20 households", "B: 1 year, >= 20 households"], "C: < 20 households")
wl["revenue_rank_in_priority"] = wl.groupby("priority")["revenue_last_year"].rank(ascending=False, method="first").astype(int)
cols_out = ["zip"] + YCOLS + ["slope", "year1_2_growth", "year1_index", "years_of_declining_sales", "revenue_last_year", "rank",
                              "hh_before_cutoff", "min_volume_ok", "alert", "priority", "revenue_rank_in_priority"]
watch = wl[cols_out]
io.export_csv(watch, "08_zip_watchlist")
risk_all = watch["revenue_last_year"].sum()
risk_red = watch.loc[watch["years_of_declining_sales"] >= 3, "revenue_last_year"].sum()
risk_red_vol = watch.loc[(watch["years_of_declining_sales"] >= 3) & (watch["min_volume_ok"] == 1), "revenue_last_year"].sum()
rev2015 = base.loc[base["yearsago"] == 1, "TotalPrice"].sum()
print(f"watchlist: {len(watch):,} ZIPs; 2015 revenue in flagged ZIPs ${risk_all:,.0f} ({risk_all / rev2015:.1%} of 2015 valid-ZIP revenue)")
print(f"red (3+ years): {(watch['years_of_declining_sales'] >= 3).sum():,} ZIPs, ${risk_red:,.0f}; of which >= 20 households: "
      f"{((watch['years_of_declining_sales'] >= 3) & (watch['min_volume_ok'] == 1)).sum():,} ZIPs, ${risk_red_vol:,.0f}")
pri = watch.groupby("priority").agg(zips=("zip", "size"), revenue_last_year=("revenue_last_year", "sum")).reset_index()
display(pri)
risk_a = pri.set_index("priority").loc["A: 2+ years, >= 20 households"]
display(watch.head(15).round(3))
top_rev = watch[watch["priority"].str.startswith("A")].nlargest(15, "revenue_last_year")
display(top_rev[["zip", "year1", "year2", "year1_index", "years_of_declining_sales", "revenue_last_year", "rank"]])
risk_tbl = watch.groupby("years_of_declining_sales").agg(zips=("zip", "size"), revenue_last_year=("revenue_last_year", "sum")).reset_index()
results.append(report.results_rows("watchlist_revenue_at_risk", risk_tbl, item="years_of_declining_sales", value="revenue_last_year", n="zips"))

# %%
fig, ax = plt.subplots(figsize=(8, 4.6), layout="constrained")
t = top_rev.iloc[::-1]
cc = [config.ALERT if v >= 3 else config.PALETTE[1] for v in t["years_of_declining_sales"]]
ax.barh(t["zip"] + "  (" + t["years_of_declining_sales"].astype(str) + "y)", t["revenue_last_year"], color=cc)
for i, (v, g_) in enumerate(zip(t["revenue_last_year"], t["year1_2_growth"])):
    ax.text(v, i, f"  ${v:,.0f}  ({g_ - 1:+.0%} hh)", va="center", fontsize=8, color=config.GREY)
ax.set_xlim(0, t["revenue_last_year"].max() * 1.35)
ax.set_xlabel("2015 revenue in the ZIP ($)")
ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
ax.set_title(f"Tier A watchlist (2+ years down, >= 20 households): top 15 hold ${t['revenue_last_year'].sum():,.0f}")
viz.save(fig, "watchlist_top_revenue", NB); plt.show()

# %% [markdown]
# ## Conclusion

# %%
v7 = "Supported" if jac < 0.5 else "Rejected"
reg.record("H7", "Recent-decline diagnostics identify different ZIPs than the long-run slope.",
           "Among ZIPs with >= 20 households before cutoff, Jaccard overlap of bottom-decile slope list vs top-decile decline list "
           "(years_of_declining_sales desc, then lowest year1_index). Supported if overlap < 50%; else Rejected.",
           "Jaccard set overlap (+ out-of-time household change by list, Kruskal-Wallis / Mann-Whitney with Holm)", v7,
           statistic=jac, effect_size=jac, effect_metric="Jaccard overlap", p_value=kw["p_value"],
           evidence=f"{len(elig):,} eligible ZIPs, k={k} per list, shared={len(slope_list & decl_list)}, Jaccard={jac:.3f}; relative-slope sensitivity Jaccard={jac_rel:.3f}; random-list benchmark {jac_null:.3f}; "
                    + "; ".join(f"{r.group} 2016 change {r.pct_change:+.1%}" for r in fw.itertuples() if pd.notna(r.pct_change)),
           caveat="2016 evaluation window covers Jan-Sep only; random-list Jaccard benchmark about " + f"{jac_null:.3f}" + "; decline list selected on a low 2015 count, so part of its 2016 rebound is mechanical; raw slope can favour large ZIPs (relative-slope sensitivity run); decline-list ZIPs rebounded in 2016 while slope-only ZIPs were flat, so neither list is a validated predictor of further decline.")
hyp = reg.save(); display(hyp[["hypothesis", "verdict", "evidence"]])
pd.DataFrame([r for df_ in results for r in df_.to_dict("records")]).to_csv(config.OUTPUTS / "results" / f"{NB}.csv", index=False)
fwi = fw.set_index("group")
display(Markdown(f"""
**H7 (Trend): {v7}.** Among {len(elig):,} ZIPs with at least 20 households before the cutoff, the bottom-decile slope list and
the top-decile decline list ({k} ZIPs each) share {len(slope_list & decl_list)} ZIPs: Jaccard overlap {jac:.3f}, far below the 0.5
threshold. Scaling the slope by ZIP size raises the overlap only to {jac_rel:.3f}. The two measures answer different questions:
the slope list holds ZIPs whose seven-year trajectory is down, the decline list holds ZIPs that have fallen in the most
recent one or two years. Size does not separate them (median households before the cutoff:
{size_cmp['median_households'].iloc[0]:.0f} on the slope list, {size_cmp['median_households'].iloc[1]:.0f} on the decline list, {size_cmp['median_households'].iloc[2]:.0f} across all eligible ZIPs). Two random lists of the same size would overlap by Jaccard {jac_null:.3f} on
average (97.5th percentile {jac_null_hi:.3f}), so the observed {jac:.3f} is {jac / jac_null:.1f}x chance: the lists are different but not
independent.

**What happened next (out-of-time, Jan-Sep 2016 vs Jan-Sep 2015).** Neither list predicts further decline. Households changed
by {fwi.loc['Slope list only', 'pct_change']:+.1%} in slope-only ZIPs, {fwi.loc['Both lists', 'pct_change']:+.1%} in ZIPs on both lists,
{fwi.loc['Decline list only', 'pct_change']:+.1%} in decline-only ZIPs and {fwi.loc['Neither', 'pct_change']:+.1%} in the other eligible ZIPs, against
{co_change:+.1%} company-wide (Kruskal-Wallis epsilon-squared {kw['effect_size']:.4f}). Decline-list ZIPs *rebounded* while unflagged
ZIPs fell; slope-only ZIPs held roughly flat. Part of the rebound is mechanical: the decline list is selected on a low 2015
count (low `year1_index`), so its Jan-Sep 2015 base is low by construction and regression to the mean pushes it back up.
The decline that matters is company-wide rather than territorial.

**Reconciliation (exact).** Relative-year households {', '.join(f'{v:,}' for v in rel['python'])} match Power BI;
Declining ZIPs = {declining:,}; ZIP Slope on the totals = {tot_slope:,.1f}; Active ZIPs = {active:,}. The intermediate-sum and
expanded slope formulas agree to {max_diff:.1e}. The row-based slope equals the pivot slope only for the {full_years.sum():,}
ZIPs with all seven years present; for the {len(miss):,} ZIPs with gaps the row slope has the opposite sign in {strict_flip:.0%} and collapses to 0 (single year present) in {zero_reg:.0%}, so
the pivot (missing = 0) convention is the one to use for territory trends.

**Watchlist.** {len(watch):,} ZIPs have at least one most-recent year of decline; 2015 revenue in these flagged ZIPs is ${risk_all:,.0f}
({risk_all / rev2015:.1%} of valid-ZIP revenue); {(watch['years_of_declining_sales'] >= 3).sum():,} ZIPs have declined for 3+ consecutive
years (${risk_red:,.0f}), of which {((watch['years_of_declining_sales'] >= 3) & (watch['min_volume_ok'] == 1)).sum():,} have enough volume (>= 20
households) to act on (${risk_red_vol:,.0f}). The broad "1+ year" flag mostly reflects the company-wide 2015 fall; the actionable
tier A (2+ years of decline and >= 20 households) holds {int(risk_a['zips']):,} ZIPs and ${risk_a['revenue_last_year']:,.0f} of 2015 revenue.
These figures are revenue in flagged ZIPs, not expected loss: {(top_rev['year1_index'] > 1).sum()} of the top 15 tier A ZIPs by revenue are still above
their own seven-year average (`year1_index` > 1).
"""))

# %% [markdown]
# ## Recommendations

# %%
gappy = 1 - full_years.mean()
display(Markdown(f"""
| Decision | Owner | Value at stake |
|---|---|---|
| Treat the household decline as a **company-wide acquisition problem**, not a territorial one: households fell {1 - rel['python'][0] / rel['python'][1]:.0%} from 2014 to 2015 and a further {-co_change:.0%} in Jan-Sep 2016, and ZIP-level decline flags did not predict which areas fell further. | Leadership / acquisition | 2015 valid-ZIP revenue base ${rev2015:,.0f}. |
| Adopt `outputs\\08_zip_watchlist.csv` as a **monitoring** list, sorted by `priority` then `revenue_rank_in_priority`; act (local win-back, list rental) only on tier A ZIPs still declining at the next quarterly refresh. Do not fund ZIP-level win-back on a single year's flag. | Territory / regional sales | 2015 revenue in tier A ZIPs ${risk_a['revenue_last_year']:,.0f} ({int(risk_a['zips'])} ZIPs); avoids spend on ZIPs that rebounded in 2016. |
| Report both measures but do not substitute one for the other: the slope (long-run trajectory) and the decline diagnostics (recent momentum) overlap by Jaccard {jac:.3f} ({jac / jac_null:.1f}x the random benchmark of {jac_null:.3f}). | Analytics | Correct framing of territory reviews. |
| Compute ZIP trends with the pivot convention (missing year = 0); the row-based formula silently drops empty years, reverses the trend sign in {strict_flip:.0%} of gappy ZIPs and returns 0 for {zero_reg:.0%}. | Analytics | Correct trend sign for the {gappy:.0%} of ZIPs that have at least one empty year. |
"""))

# %% [markdown]
#
# **Data caveats.** Relative years follow the reference's `DATEDIFF(year, ...)`, i.e. calendar years, so `year1` is 2015 and
# `year7` is 2009 (which holds only Oct-Dec). Household counts are by ZIP of each order, so a household that moved counts in
# both ZIPs. Many ZIPs have very few households; a single household changes their diagnostics, which is why the watchlist
# flags `min_volume_ok` (>= 20 households). The 2016 evaluation window ends 2016-09-20.
