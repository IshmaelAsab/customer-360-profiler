# %% [markdown]
# # 07 Geography and census: where households live, and whether it changes what they spend and whether they return
#
# ## Introduction and hypotheses
# A catalogue mailing list is bought and pruned by geography, so the board needs to know whether neighbourhood
# characteristics and distance carry real signal. This notebook builds the geographic part of the household signature
# (reference chapter 13, patterns 3 and 7; techniques T21-T25): ZIP validation, census enrichment, naive versus
# cutoff-aware ZIP penetration (the leakage gap), household-specific rolling penetration, and distance and bearing from the
# customer-base centroid.
#
# | ID | Hypothesis | Decision rule (written before the analysis) |
# |---|---|---|
# | H5 (Geography) | Households in more affluent, more educated neighbourhoods spend more per order. | Spearman rho between MedianHHInc / pctBachelorsormore and AOV; quintile comparison with Kruskal-Wallis. **Supported** if \|rho\| >= 0.10 and the top-bottom quintile AOV gap >= 10%; **Partly supported** if one holds; else **Rejected**. Author's operationalisation (stricter than the plain rule): because the statement says *affluent and educated*, a criterion holds only if it holds for both measures; the plain reading (either measure) is reported alongside. The AOV gap uses mean AOV; the median gap is reported as a sensitivity. |
# | H6 (Geography) | Distance from the customer-base centroid is associated with lower repeat rates. | Logistic regression of repeat on distance band with controls. **Supported** if the odds ratio per distance band <= 0.9 with a 95% CI excluding 1; **Partly supported** if the direction is right (OR < 1) but the CI includes 1; else **Rejected**. Primary (declared before fitting): out-of-time `target_buy` on `signature_2015` with controls log orders before cutoff, tenure and first channel group. Secondary: 2+ orders before the cutoff on `signature_2016` (controls tenure and first channel group). Distance band = quintile of distance *within each signature's own households* (Q1 nearest), scored 0-4. |
#
# ## Review
# * **Pattern 3 block 1**: the chapter's `ZipCode BETWEEN '00000' AND '99999'` test is too loose (string comparison lets
#   '1878' or '157-0' through); the strict five-digit pattern is used everywhere downstream.
# * **Pattern 3 block 2**: first valid ZIP before the cutoff, joined to the fixed census lookup (`ZipCensus`).
# * **Pattern 3 block 3**: a lifetime ZIP summary (households ever seen in the ZIP) versus a cutoff-aware one (households in
#   the 365 days before the cutoff); their difference is the *leakage gap*.
# * **Pattern 3 block 4**: when each household has its own analysis date (first order + 365 days), the neighbourhood
#   summary must be computed per household; done on a deterministic 2% sample (`HouseholdId % 50 = 0`).
# * **Pattern 7 block 1**: miles and bearing from the household centroid, using the flat-earth approximation
#   `69 * sqrt(dlat^2 + (dlon * cos(lat0))^2)`; the signature columns `miles_from_centroid` and `direction_degrees`.
#
# ## Methodology
# * **Unit**: the order for validation diagnostics (reconciled with Power BI: valid ZIP rate 98.68%, census match 97.92%,
#   13,628 active ZIPs); the ZIP for penetration; the household (`signature_2016`, `signature_2015`) for H5 and H6.
# * **Assumption gate**: AOV is heavily right-skewed, so rank methods (Spearman, Kruskal-Wallis with epsilon-squared) are
#   used; logistic regression is checked for events per parameter (>= 20), convergence, and linearity of the band score
#   (likelihood-ratio test of the categorical vs the linear band model).
# * **Effect sizes**: rho, epsilon-squared, quintile gap (%), odds ratios with 95% CI.
# * **Multiple testing**: Holm across the two Spearman tests (H5) and across the two logistic models (H6).

# %%
import numpy as np, pandas as pd, matplotlib.pyplot as plt
import statsmodels.formula.api as smf
from scipy import stats as st
from IPython.display import Markdown, display
from c360lib import config, io, report, stats, viz
pd.set_option("display.width", 180); pd.set_option("display.max_columns", 30)
NB = "07"
reg = report.Register(NB)
orders = io.layer("orders")
zc = io.layer("zipcensus")
sig = io.layer("signature_2016")
sig15 = io.layer("signature_2015")
results = []
CUT = config.CUTOFF
# MedianHHInc = 0 is a census placeholder, not an income: treat as missing
n_zero_inc = int((sig["MedianHHInc"] == 0).sum()); n_zero_zcta = int((zc["MedianHHInc"] == 0).sum())
for df_ in (sig, sig15, zc):
    df_.loc[df_["MedianHHInc"] == 0, "MedianHHInc"] = np.nan
print(f"MedianHHInc = 0 set to missing: {n_zero_inc:,} signature_2016 households, {n_zero_zcta:,} ZCTAs")
print(f"orders {len(orders):,}; ZCTAs in census {len(zc):,}; households 2016 {len(sig):,}; 2015 {len(sig15):,}")

# %% [markdown]
# ## Analysis
# ### 1. ZIP validation diagnostics (pattern 3 block 1) and reconciliation with Power BI

# %%
z = orders["ZipCode"].fillna("")
strict = z.str.fullmatch(r"\d{5}")
diag = pd.DataFrame([{
    "order_rows": len(orders),
    "between_valid": int(((z >= "00000") & (z <= "99999") & (z != "")).sum()),
    "like_valid": int(strict.sum()),
    "len5": int((z.str.len() == 5).sum()),
    "distinct_valid_zips": orders.loc[strict, "ZipCode"].nunique(),
}])
display(diag)
loose_only = orders.loc[(z >= "00000") & (z <= "99999") & ~strict, "ZipCode"]
print(f"BETWEEN accepts {len(loose_only):,} orders the strict rule rejects, e.g. {loose_only.value_counts().head(6).index.tolist()}")
valid_rate = strict.mean()
census_match = orders["ZipKey"].isin(zc["zcta5"]).sum() / strict.sum()
active = orders["ZipKey"].nunique()
st_codes = orders["State"].nunique(dropna=False)
dot = int((orders["State"] == ".").sum())
rec = pd.DataFrame([
    ("Valid ZIP Rate", valid_rate, 0.9867915826782669),
    ("Census Match Rate", census_match, 0.9791843893422393),
    ("Active ZIPs", active, 13628),
    ("Invalid ZIP Orders", int((~strict).sum()), 2549),
    ("Distinct state values (incl. blank)", st_codes, 92),
    ("Orders with state '.'", dot, 2),
], columns=["check", "python", "power_bi"])
rec["match"] = np.isclose(rec["python"].astype(float), rec["power_bi"].astype(float), rtol=1e-12)
display(rec)
assert rec["match"].all()
print(f"State: {orders['State'].nunique()} non-blank codes + blank ({orders['State'].isna().sum():,} orders); "
      f"US states+DC present: {orders['State'].isin(zc['Stab'].unique()).mean():.2%} of orders")
io.export_csv(pd.concat([diag.melt(var_name="check", value_name="python").assign(power_bi=np.nan, match=np.nan), rec]), "07_zip_validation")

# %% [markdown]
# ### 2. Census enrichment profile (pattern 3 block 2)
# Households are matched on their first valid ZIP; the comparison base is all US households in the census file
# (ZCTAs weighted by `TotHHs`).

# %%
cov = pd.Series({c: sig[c].notna().mean() for c in ["FirstZipKey", "MedianHHInc", "pctBachelorsormore", "pctPoor", "Latitude"]})
print("Household coverage of census fields:"); print(cov.map("{:.2%}".format).to_string())
hh = sig.merge(zc[["zcta5", "IncomeBand", "IncomeBandSort", "TotHHs"]], left_on="FirstZipKey", right_on="zcta5", how="left")
cust = hh[hh["IncomeBand"].notna() & (hh["IncomeBand"] != "Unknown")].groupby(["IncomeBandSort", "IncomeBand"]).size().rename("customers")
us = zc[zc["IncomeBand"].notna() & (zc["IncomeBand"] != "Unknown")].groupby(["IncomeBandSort", "IncomeBand"])["TotHHs"].sum().rename("us_households")
prof = pd.concat([cust, us], axis=1).fillna(0).reset_index()
prof["customer_share"] = prof["customers"] / prof["customers"].sum()
prof["us_share"] = prof["us_households"] / prof["us_households"].sum()
prof["index"] = prof["customer_share"] / prof["us_share"]
display(prof.round(3))
w = zc["TotHHs"].fillna(0)
def wmed(x, wt):
    o_ = np.argsort(x); cx = np.cumsum(wt[o_]); return x[o_][np.searchsorted(cx, cx[-1] / 2)]
m_us = zc.dropna(subset=["MedianHHInc"])
desc = pd.DataFrame({
    "customers_median": sig[["MedianHHInc", "pctBachelorsormore", "pctPoor", "pctOwnerOcc"]].median(),
    "us_households_median": [wmed(m_us[c].to_numpy(), m_us["TotHHs"].fillna(0).to_numpy()) if c in m_us else np.nan
                             for c in ["MedianHHInc", "pctBachelorsormore", "pctPoor", "pctOwnerOcc"]],
})
display(desc.round(3))
io.export_csv(prof, "07_census_income_profile")
results.append(report.results_rows("income_band_index", prof, item="IncomeBand", value="index", item_sort="IncomeBandSort", n="customers"))

# %%
fig, ax = plt.subplots(figsize=(8, 3.8), layout="constrained")
xx = np.arange(len(prof)); w_ = 0.4
ax.bar(xx - w_ / 2, prof["us_share"], w_, color=config.LIGHT, label="US households")
ax.bar(xx + w_ / 2, prof["customer_share"], w_, color=config.PALETTE[0], label="Customer households")
ax.set_xticks(xx, prof["IncomeBand"], fontsize=8)
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
ax.set_ylabel("Share of households")
ax.legend(loc="upper right")
top = prof.iloc[-1]
ax.set_title(f"Customers live in richer ZIPs: {top['customer_share']:.0%} in $100K+ ZIPs vs {top['us_share']:.0%} of US households")
viz.save(fig, "census_income_profile", NB); plt.show()

# %% [markdown]
# ### 3. Naive (lifetime) versus cutoff-aware ZIP penetration and the leakage gap (pattern 3 block 3)
# Exactly as the reference: `hh_all_time` counts every household ever seen in the ZIP (including after the cutoff);
# `hh_last_365d` counts households with orders where `DATEDIFF(day, OrderDate, cutoff) BETWEEN 0 AND 365`. The gap is
# decomposed into (a) older pre-cutoff history and (b) households seen only *after* the cutoff, the part that is true
# leakage. Penetration = households per 1,000 census households.

# %%
v = orders[strict & (orders["HouseholdId"] != 0)][["ZipKey", "HouseholdId", "OrderDate"]]
dd = (CUT - v["OrderDate"]).dt.days
naive = v.groupby("ZipKey")["HouseholdId"].nunique().rename("hh_all_time")
aware = v[dd.between(0, 365)].groupby("ZipKey")["HouseholdId"].nunique().rename("hh_last_365d")
before = v[v["OrderDate"] < CUT].groupby("ZipKey")["HouseholdId"].nunique().rename("hh_before_cutoff")
pen = pd.concat([naive, aware, before], axis=1).fillna(0).astype(int).rename_axis("zip").reset_index()
pen["leakage_gap"] = pen["hh_all_time"] - pen["hh_last_365d"]
pen["recent_share"] = pen["hh_last_365d"] / pen["hh_all_time"].replace(0, np.nan)
pen["hh_after_cutoff_only"] = pen["hh_all_time"] - pen["hh_before_cutoff"]
pen = pen.merge(zc[["zcta5", "TotHHs", "MedianHHInc", "pctBachelorsormore", "Stab"]], left_on="zip", right_on="zcta5", how="left").drop(columns="zcta5")
pen["pen_naive_per_1000"] = 1000 * pen["hh_all_time"] / pen["TotHHs"].replace(0, np.nan)
pen["pen_aware_per_1000"] = 1000 * pen["hh_last_365d"] / pen["TotHHs"].replace(0, np.nan)
pen = pen.sort_values(["leakage_gap", "zip"], ascending=[False, True]).reset_index(drop=True)
print(f"ZIPs: {len(pen):,}; with a household in the last 365 days: {(pen['hh_last_365d'] > 0).sum():,}")
on_cut = int((v["OrderDate"] == CUT).sum())
print(f"Note: BETWEEN 0 AND 365 includes the cutoff day itself ({on_cut} orders on {CUT.date()}) - a one-day leak inherited from the reference.")
tot = pen[["hh_all_time", "hh_last_365d", "hh_before_cutoff", "hh_after_cutoff_only"]].sum()
print(tot.to_string())
both = pen.dropna(subset=["pen_naive_per_1000", "pen_aware_per_1000"])
rho_pen = st.spearmanr(both["pen_naive_per_1000"], both["pen_aware_per_1000"])[0]
top_naive = set(both.nlargest(int(len(both) * 0.1), "pen_naive_per_1000")["zip"])
top_aware = set(both.nlargest(int(len(both) * 0.1), "pen_aware_per_1000")["zip"])
ovl = len(top_naive & top_aware) / len(top_naive)
print(f"Spearman naive vs cutoff-aware penetration = {rho_pen:.3f}; top-decile overlap = {ovl:.1%}")
display(pen.head(8))
io.export_csv(pen, "07_zip_penetration")

# %%
comp = pd.DataFrame({
    "part": ["Last 365 days before cutoff\n(cutoff-aware)", "Older history\nbefore cutoff", "Seen only after cutoff\n(leaked future)"],
    "household_zip_pairs": [tot["hh_last_365d"], tot["hh_before_cutoff"] - tot["hh_last_365d"], tot["hh_after_cutoff_only"]],
})
comp["share"] = comp["household_zip_pairs"] / tot["hh_all_time"]
comp["sort"] = range(3)
display(comp)
results.append(report.results_rows("zip_penetration_leakage", comp, item="part", value="share", item_sort="sort", n="household_zip_pairs"))
fig, ax = plt.subplots(figsize=(8, 3.4), layout="constrained")
colors = [config.PALETTE[0], config.LIGHT, config.ALERT]
ax.barh(comp["part"][::-1], comp["share"][::-1], color=colors[::-1])
for i, (s_, n_) in enumerate(zip(comp["share"][::-1], comp["household_zip_pairs"][::-1])):
    ax.text(s_ + 0.01, i, f"{s_:.1%} ({n_:,.0f})", va="center", fontsize=9, color=config.GREY)
ax.set_xlim(0, comp["share"].max() * 1.3)
ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
ax.set_xlabel("Share of lifetime ZIP household counts")
ax.set_title(f"Only {comp['share'].iloc[0]:.0%} of lifetime ZIP counts fall in the cutoff-aware year;\n"
             f"{comp['share'].iloc[2]:.0%} is future leakage")
viz.save(fig, "penetration_leakage", NB); plt.show()

# %% [markdown]
# ### 4. Household-specific rolling penetration on a deterministic 2% sample (pattern 3 block 4)
# Each sampled household's cutoff = its first order + 365 days; its ZIP = most recent valid ZIP before that date; the
# feature = distinct households with a valid-ZIP order in the same ZIP in the 365 days before that household's cutoff
# (the household itself included, as in the reference).

# %%
known = orders[orders["HouseholdId"] != 0]
drv = known.groupby("HouseholdId")["OrderDate"].min().rename("first_orderdate").reset_index()
YEAR = np.timedelta64(365, "D")
drv["CutoffDate"] = drv["first_orderdate"].to_numpy() + YEAR
drv = drv[drv["HouseholdId"] % 50 == 0]
hz = known[strict.loc[known.index]].merge(drv, on="HouseholdId")
hz = hz[hz["OrderDate"] < hz["CutoffDate"]].sort_values(["HouseholdId", "OrderDate", "OrderId"], ascending=[True, False, False])
hz = hz.drop_duplicates("HouseholdId")[["HouseholdId", "CutoffDate", "ZipKey"]]
zho = v.drop_duplicates(["ZipKey", "HouseholdId", "OrderDate"])
jj = hz.merge(zho, on="ZipKey", how="left", suffixes=("", "_o"))
od, cd = jj["OrderDate"].to_numpy(), jj["CutoffDate"].to_numpy()
jj = jj[(od >= cd - YEAR) & (od < cd)]
loc = jj.groupby(["HouseholdId", "ZipKey", "CutoffDate"])["HouseholdId_o"].nunique().rename("numhh_same_zip_prior_year").reset_index()
loc = hz.merge(loc, on=["HouseholdId", "ZipKey", "CutoffDate"], how="left").fillna({"numhh_same_zip_prior_year": 0})
loc = loc.sort_values(["numhh_same_zip_prior_year", "HouseholdId"], ascending=[False, True])
first = orders[orders["IsFirstHouseholdOrder"] == "Yes"][["HouseholdId", "RepeatWithin12M"]]
loc = loc.merge(first, on="HouseholdId", how="left")
loc["band"] = pd.cut(loc["numhh_same_zip_prior_year"], [0, 1, 3, 10, 1e9], labels=["1 (self only)", "2-3", "4-10", "11+"])
print(f"sampled households: {len(drv):,} ({len(drv) / known['HouseholdId'].nunique():.2%}); with a valid ZIP before their cutoff: {len(loc):,}")
print(loc["numhh_same_zip_prior_year"].describe().round(2).to_string())
obs = loc[loc["RepeatWithin12M"].isin(["Yes", "No"])]
lb = obs.groupby("band", observed=True).agg(households=("HouseholdId", "size"), repeat_rate=("RepeatWithin12M", lambda s_: s_.eq("Yes").mean())).reset_index()
lb["band_sort"] = range(len(lb))
chi_loc = stats.chi_square(pd.crosstab(obs["band"], obs["RepeatWithin12M"]))
display(lb.round(4))
print(f"band vs repeat: chi2={chi_loc['statistic']:.1f}, p={chi_loc['p_value']:.3g}, V={chi_loc['effect_size']:.3f}, gate ok={chi_loc['assumption_ok']}")
io.export_csv(loc, "07_local_penetration_sample")
results.append(report.results_rows("local_penetration_repeat", lb, item="band", value="repeat_rate", item_sort="band_sort", n="households"))

# %%
fig, ax = plt.subplots(figsize=(7.5, 3.6), layout="constrained")
ax.bar(lb["band"].astype(str), lb["repeat_rate"], color=config.PALETTE[0])
for i, (r_, n_) in enumerate(zip(lb["repeat_rate"], lb["households"])):
    ax.text(i, r_ + 0.003, f"{r_:.1%}\nn={n_:,}", ha="center", va="bottom", fontsize=9, color=config.GREY)
ax.set_ylim(0, lb["repeat_rate"].max() * 1.35)
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
ax.set_xlabel("Households in the same ZIP in the year before the household's own cutoff")
ax.set_ylabel("Repeat within 12 months")
ax.set_title(f"2% sample: local penetration barely moves repeat (Cramer's V = {chi_loc['effect_size']:.3f})")
viz.save(fig, "local_penetration", NB); plt.show()

# %% [markdown]
# ### 5. H5: neighbourhood affluence and education versus average order value

# %%
h5rows, qtabs = [], []
for var, label in [("MedianHHInc", "Median household income"), ("pctBachelorsormore", "Bachelor's degree or more")]:
    d = sig.dropna(subset=[var])
    sp = stats.spearman(d[var], d["aov"])
    q = pd.qcut(d[var], 5, labels=[f"Q{i}" for i in range(1, 6)])
    groups = [d.loc[q == k, "aov"].to_numpy() for k in q.cat.categories]
    kw = stats.kruskal(groups)
    qt = d.groupby(q, observed=True).agg(households=("aov", "size"), mean_aov=("aov", "mean"), median_aov=("aov", "median"),
                                        lo=(var, "min"), hi=(var, "max")).reset_index().rename(columns={var: "quintile"})
    qt["measure"] = label; qt["q_sort"] = range(5)
    gap_mean = qt["mean_aov"].iloc[-1] / qt["mean_aov"].iloc[0] - 1
    gap_med = qt["median_aov"].iloc[-1] / qt["median_aov"].iloc[0] - 1
    a5, a1 = d.loc[q == "Q5", "aov"].to_numpy(), d.loc[q == "Q1", "aov"].to_numpy()
    rng_ = np.random.default_rng(config.SEED)
    gb = [rng_.choice(a5, len(a5)).mean() / rng_.choice(a1, len(a1)).mean() - 1 for _ in range(1000)]
    gap_lo, gap_hi = np.quantile(gb, [0.025, 0.975])
    h5rows.append({"measure": label, "n": len(d), "rho": sp["statistic"], "p": sp["p_value"], "kw_H": kw["statistic"],
                   "kw_p": kw["p_value"], "epsilon2": kw["effect_size"], "gap_mean": gap_mean, "gap_lo": gap_lo, "gap_hi": gap_hi, "gap_median": gap_med})
    qtabs.append(qt)
h5 = pd.DataFrame(h5rows); h5["p_holm"] = stats.holm(h5["p"])
qtab = pd.concat(qtabs, ignore_index=True)
display(h5.round(4)); display(qtab.round(2))
io.export_csv(qtab, "07_aov_by_census_quintile")
results.append(report.results_rows("aov_by_census_quintile", qtab, item="quintile", value="mean_aov", series="measure", item_sort="q_sort", n="households"))

# %%
fig, ax = plt.subplots(figsize=(8, 3.8), layout="constrained")
for (lab, g), c in zip(qtab.groupby("measure", sort=False), [config.PALETTE[0], config.PALETTE[1]]):
    ax.plot(g["quintile"].astype(str), g["mean_aov"], marker="o", color=c, label=lab)
viz.label_lines(ax, fmt="${:.0f}")
ax.set_xlim(-0.3, 5.6)
ax.set_ylabel("Mean AOV before cutoff ($)")
ax.set_xlabel("Neighbourhood quintile (Q1 = lowest)")
ax.set_title(f"Mean AOV rises {h5['gap_mean'].min():.0%}-{h5['gap_mean'].max():.0%} from bottom to top quintile, but rho is only {h5['rho'].max():.2f}")
viz.save(fig, "aov_by_census_quintile", NB); plt.show()

# %% [markdown]
# ### 6. H6: distance from the centroid versus repeat buying
# Distance band = quintile of `miles_from_centroid` cut within each signature's own households (so each model has five
# equal-sized bands), scored 0-4 (Q1 nearest). Controls: first channel group, tenure (years), and for the out-of-time model log(1 + orders before cutoff).

# %%
lat0, lon0 = sig["Latitude"].mean(), sig["Longitude"].mean()
print(f"Centroid of household first ZIPs: lat {lat0:.3f}, lon {lon0:.3f} (near Cincinnati, Ohio)")
def prep(df, outcome):
    d = df.dropna(subset=["miles_from_centroid"]).copy()
    e = np.quantile(d["miles_from_centroid"], [0, .2, .4, .6, .8, 1]); e[0], e[-1] = -np.inf, np.inf
    d["band"] = pd.cut(d["miles_from_centroid"], e, labels=False).astype(int)
    d.attrs["edges"] = e
    d["y"] = outcome(d).astype(int)
    d["tenure_years"] = d["tenure_days"] / 365.25
    d["log_orders"] = np.log1p(d["n_orders"])
    d["chan"] = d["FirstChannelGroup"].fillna("OTHER")
    return d
models = {
    "primary: target_buy 2015 (out-of-time)": (prep(sig15, lambda d: d["target_buy"]), "y ~ band + log_orders + tenure_years + C(chan)"),
    "secondary: 2+ orders before 2016": (prep(sig, lambda d: d["n_orders"] >= 2), "y ~ band + tenure_years + C(chan)"),
}
h6rows, bandrows = [], []
for name, (d, f) in models.items():
    m1 = smf.logit(f, d).fit(disp=0)
    mc = smf.logit(f.replace("band", "C(band)"), d).fit(disp=0)
    lr = 2 * (mc.llf - m1.llf); lr_p = st.chi2.sf(lr, mc.df_model - m1.df_model)
    epp = d["y"].sum() / (m1.df_model + 1)
    orr, (lo, hi) = np.exp(m1.params["band"]), np.exp(m1.conf_int().loc["band"])
    h6rows.append({"model": name, "n": len(d), "events": int(d["y"].sum()), "event_rate": d["y"].mean(), "events_per_param": epp,
                   "converged": m1.mle_retvals["converged"], "or_per_band": orr, "ci_lo": lo, "ci_hi": hi, "p": m1.pvalues["band"],
                   "linearity_lr": lr, "linearity_p": lr_p})
    ci_c = np.exp(mc.conf_int())
    for b in range(5):
        key = f"C(band)[T.{b}]"
        e = d.attrs["edges"]
        bandrows.append({"model": name, "band": b, "quintile": f"Q{b + 1}", "miles": f"{e[b] if b else 0:,.0f}-{e[b + 1]:,.0f} mi" if b < 4 else f"{e[4]:,.0f}+ mi",
                         "or": np.exp(mc.params[key]) if b else 1.0, "lo": ci_c.loc[key, 0] if b else 1.0, "hi": ci_c.loc[key, 1] if b else 1.0,
                         "n": int((d["band"] == b).sum()), "rate": d.loc[d["band"] == b, "y"].mean()})
h6 = pd.DataFrame(h6rows); h6["p_holm"] = stats.holm(h6["p"])
bands = pd.DataFrame(bandrows)
display(h6.round(4)); display(bands.round(4))
io.export_csv(h6, "07_distance_logit"); io.export_csv(bands, "07_distance_band_odds")
results.append(report.results_rows("distance_band_odds_ratio", bands, item="quintile", value="or", series="model", item_sort="band", lower="lo", upper="hi", n="n"))

# %%
fig, ax = plt.subplots(figsize=(8.5, 3.9), layout="constrained")
for (name, g), c, off in zip(bands.groupby("model", sort=False), [config.PALETTE[0], config.PALETTE[1]], [-0.1, 0.1]):
    xs = g["band"] + off
    ax.errorbar(xs, g["or"], yerr=[g["or"] - g["lo"], g["hi"] - g["or"]], fmt="o", color=c, capsize=3, label=name)
ax.axhline(1, color=config.GREY, lw=0.8, ls="--")
ax.set_xticks(range(5), ["Q1 nearest", "Q2", "Q3", "Q4", "Q5 farthest"], fontsize=9)
ax.set_ylabel("Odds ratio vs nearest band (95% CI)")
ax.set_xlabel("Distance quintile within each signature (mile ranges in the table above)")
ax.legend(loc="upper right", fontsize=8)
p0 = h6.iloc[0]
ax.set_title(f"Small distance penalty: out-of-time OR per band {p0['or_per_band']:.4f} (95% CI {p0['ci_lo']:.4f}-{p0['ci_hi']:.4f})", fontsize=11)
viz.save(fig, "distance_odds_ratios", NB); plt.show()

# %% [markdown]
# ### 7. Bearing from the centroid (pattern 7): where the base sits

# %%
dirs = sig.dropna(subset=["direction_degrees"]).copy()
dirs["compass"] = pd.cut((dirs["direction_degrees"] + 22.5) % 360, np.arange(0, 361, 45), labels=["E", "NE", "N", "NW", "W", "SW", "S", "SE"], right=False)
comp8 = dirs.groupby("compass", observed=True).agg(households=("HouseholdId", "size"), median_miles=("miles_from_centroid", "median"),
                                                 aov=("aov", "mean"), target_buy=("target_buy", "mean")).reset_index()
comp8["share"] = comp8["households"] / comp8["households"].sum()
comp8["sort"] = range(len(comp8))
display(comp8.round(3))
io.export_csv(comp8, "07_bearing_profile")
results.append(report.results_rows("bearing_share", comp8, item="compass", value="share", item_sort="sort", n="households"))

# %% [markdown]
# ## Conclusion

# %%
inc, edu = h5.iloc[0], h5.iloc[1]
c_rho = (abs(inc["rho"]) >= 0.10) and (abs(edu["rho"]) >= 0.10)
c_gap = (inc["gap_mean"] >= 0.10) and (edu["gap_mean"] >= 0.10)
v5 = "Supported" if (c_rho and c_gap) else ("Partly supported" if (c_rho or c_gap) else "Rejected")
def h5_verdict(rho_ok, gap_ok):
    return "Supported" if (rho_ok and gap_ok) else ("Partly supported" if (rho_ok or gap_ok) else "Rejected")
v5_plain = h5_verdict((abs(h5["rho"]) >= 0.10).any(), (h5["gap_mean"] >= 0.10).any())
v5_median = h5_verdict(c_rho, (inc["gap_median"] >= 0.10) and (edu["gap_median"] >= 0.10))
print(f"H5: author's reading (both measures) {v5}; plain reading (either measure) {v5_plain}; median-gap sensitivity {v5_median}")
reg.record("H5", "Households in more affluent, more educated neighbourhoods spend more per order.",
           "Supported if |rho| >= 0.10 and top-bottom quintile mean-AOV gap >= 10% (each criterion must hold for both MedianHHInc and pctBachelorsormore); Partly if one criterion holds; else Rejected.",
           "Spearman rho (Holm over 2) + Kruskal-Wallis across quintiles (epsilon-squared)", v5,
           statistic=float(max(inc["rho"], edu["rho"])), p_value=float(max(inc["p"], edu["p"])), p_holm=float(h5["p_holm"].max()),
           effect_size=float(max(inc["rho"], edu["rho"])), effect_metric="Spearman rho (max of two)",
           evidence=f"income rho={inc['rho']:.3f}, mean-AOV gap Q5/Q1={inc['gap_mean']:.1%} (median {inc['gap_median']:.1%}), eps2={inc['epsilon2']:.4f}; "
                    f"education rho={edu['rho']:.3f}, gap={edu['gap_mean']:.1%} (median {edu['gap_median']:.1%}), eps2={edu['epsilon2']:.4f}; mean-gap 95% bootstrap CI income {inc['gap_lo']:.1%}-{inc['gap_hi']:.1%}, education {edu['gap_lo']:.1%}-{edu['gap_hi']:.1%}; plain-reading verdict {v5_plain}; median-gap verdict {v5_median}",
           caveat="'Both measures must pass' is the author's reading; the plain reading gives the same verdict. The verdict depends on mean vs median AOV (median gap gives Rejected). Census attributes describe the ZIP, not the household (ecological).")
p, s2 = h6.iloc[0], h6.iloc[1]
bp_ = bands[bands["model"] == h6["model"].iloc[0]].set_index("band")
near, far = bp_.loc[0], bp_.loc[4]
band_txt = ", ".join(f"{r['quintile']} ({r['miles']}) {r['or']:.3f} ({r['lo']:.3f}-{r['hi']:.3f})" for _, r in bp_.iloc[1:].iterrows())
if p["or_per_band"] <= 0.9 and p["ci_hi"] < 1:
    v6 = "Supported"
elif p["or_per_band"] < 1 and p["ci_hi"] >= 1:      # rule: direction right but CI includes 1
    v6 = "Partly supported"
elif p["or_per_band"] < 1:                           # gap not covered by the rule: 0.9 < OR < 1 with CI excluding 1
    v6 = "Partly supported"                          # stated fallback: right direction, effect below the 0.9 threshold
else:
    v6 = "Rejected"
print(f"H6 primary OR per band {p['or_per_band']:.4f} (95% CI {p['ci_lo']:.4f}-{p['ci_hi']:.4f}) -> {v6}")
reg.record("H6", "Distance from the customer-base centroid is associated with lower repeat rates.",
           "Supported if OR per distance band <= 0.9 with 95% CI excluding 1; Partly if direction right (OR < 1) but CI includes 1; else Rejected. "
           "Fallback (gap not covered by the rule, stated before use): 0.9 < OR < 1 with CI excluding 1 is Partly. Primary: target_buy on signature_2015 with controls.",
           "Logistic regression (distance quintile score 0-4; controls log orders, tenure, first channel group); Holm over 2 models", v6,
           statistic=float(p["or_per_band"]), p_value=float(p["p"]), p_holm=float(h6["p_holm"].iloc[0]), effect_size=float(p["or_per_band"]),
           effect_metric="odds ratio per distance band",
           evidence=f"primary OR={p['or_per_band']:.4f} (95% CI {p['ci_lo']:.4f}-{p['ci_hi']:.4f}, n={p['n']:,}, events={p['events']:,}); "
                    f"farthest quintile OR {far['or']:.3f} ({far['lo']:.3f}-{far['hi']:.3f}), buy rate {far['rate']:.2%} vs {near['rate']:.2%} nearest; "
                    f"secondary (2+ orders) OR={s2['or_per_band']:.4f} ({s2['ci_lo']:.4f}-{s2['ci_hi']:.4f}); linearity LR p primary={p['linearity_p']:.3g}",
           caveat="Distance from a centroid near Cincinnati mixes the dense North-East (500-1,000 miles) with the West Coast; the relation is not monotone.")
hyp = reg.save(); display(hyp[["hypothesis", "verdict", "evidence"]])
pd.DataFrame([r for df_ in results for r in df_.to_dict("records")]).to_csv(config.OUTPUTS / "results" / f"{NB}.csv", index=False)
display(Markdown(f"""
**H5 (Geography): {v5}.** Mean AOV rises from the bottom to the top quintile by {inc['gap_mean']:.1%} for median household
income (95% bootstrap CI {inc['gap_lo']:.1%}-{inc['gap_hi']:.1%}) and {edu['gap_mean']:.1%} for the share with a bachelor's degree
({edu['gap_lo']:.1%}-{edu['gap_hi']:.1%}), so the gap criterion holds, but the rank correlations are weak
(rho = {inc['rho']:.3f} and {edu['rho']:.3f}, both below 0.10) and the median AOV moves only {inc['gap_median']:.1%} / {edu['gap_median']:.1%}:
the gap is made by a minority of large orders in affluent, educated ZIPs, not by a general shift (Kruskal-Wallis
epsilon-squared {inc['epsilon2']:.4f} / {edu['epsilon2']:.4f}). Requiring each criterion to hold for *both* measures is this
notebook's own reading of the rule; the plain reading (either measure) gives the same verdict ({v5_plain}). The verdict does
depend on using the mean: with the median gap ({inc['gap_median']:.1%} / {edu['gap_median']:.1%}) it would be {v5_median}.

**H6 (Geography): {v6}.** In the primary out-of-time model (n = {p['n']:,}, {p['events']:,} buyers in 2015) the odds ratio per
distance quintile is {p['or_per_band']:.4f} (95% CI {p['ci_lo']:.4f}-{p['ci_hi']:.4f}, which includes 1); the secondary 2+ order
model gives {s2['or_per_band']:.4f} ({s2['ci_lo']:.4f}-{s2['ci_hi']:.4f}). Neither meets the <= 0.9 threshold. Against the nearest
quintile the primary band odds ratios are: {band_txt}. So there is a small penalty: about {1 - far['or']:.0%} lower odds in
the farthest fifth (buy rate {far['rate']:.2%} vs {near['rate']:.2%}), well short of the 0.9-per-band threshold.

**Lookups and leakage.** ZIP validation reconciles exactly with Power BI (valid ZIP rate {valid_rate:.2%}, census match
{census_match:.2%}, {active:,} active ZIPs, {st_codes} distinct state values with {dot} orders coded '.'). The chapter's BETWEEN
test would admit {len(loose_only):,} malformed codes. Of all lifetime household-ZIP counts only {comp['share'].iloc[0]:.1%} fall in the
cutoff-aware 365-day window and {comp['share'].iloc[2]:.1%} come from households first seen after it; naive and cutoff-aware
penetration agree only moderately (Spearman {rho_pen:.3f}; top-decile overlap {ovl:.0%}), so lifetime ZIP summaries must not be
used as model inputs. Customers are concentrated in high-income ZIPs (top income band index {prof['index'].iloc[-1]:.2f}).
"""))

# %% [markdown]
# ## Recommendations

# %%
eq5 = qtab[(qtab["measure"] == "Bachelor's degree or more") & (qtab["quintile"] == "Q5")].iloc[0]
q5_hh = sig.dropna(subset=["pctBachelorsormore"])
q5_hh = q5_hh[q5_hh["pctBachelorsormore"] >= eq5["lo"]]
upsell_ub = (eq5["mean_aov"] - sig["aov"].mean()) * q5_hh["n_orders"].sum()
no_match = 1 - sig["MedianHHInc"].notna().mean()
display(Markdown(f"""
| Decision | Owner | Value at stake |
|---|---|---|
| Do not exclude or down-weight prospects by distance from the core base: distance carries only a small repeat penalty (about {1 - far['or']:.0%} lower odds in the farthest fifth; buy rate {far['rate']:.1%} vs {near['rate']:.1%}), weaker than the 0.9-per-band threshold. | Acquisition / list rental | Avoids an exclusion rule that would remove households with nearly the same repeat odds. |
| Use census education and income as *upsell* signals (premium bundles and catalogue versions) in top-quintile ZIPs, not as a general targeting score: they lift mean AOV ({edu['gap_mean']:.0%} Q5 vs Q1 for education) but barely shift the typical order (median {edu['gap_median']:.0%}). | Merchandising / CRM | Upper bound: (Q5 mean AOV ${eq5['mean_aov']:.2f} - overall ${sig['aov'].mean():.2f}) x {q5_hh['n_orders'].sum():,.0f} pre-cutoff Q5 orders = ${upsell_ub:,.0f}; this is the existing gap, not an incremental gain. |
| Build ZIP penetration features only from the cutoff-aware window (`07_zip_penetration.csv`, column `pen_aware_per_1000`); ban lifetime ZIP counts from any predictive model ({comp['share'].iloc[2]:.1%} of lifetime counts are future leakage). | Analytics | Prevents leakage that would overstate model lift. |
| Expansion screening: prioritise high-education ZIPs with low cutoff-aware penetration as look-alike prospect areas. | Acquisition | Ranked inputs in `07_zip_penetration.csv`. |

**Data caveats.** Census values describe the ZIP, not the household (ecological inference); {no_match:.1%} of signature households
have no usable median income (no census match, or the placeholder value 0 for {n_zero_inc:,} households, set to missing). The US
comparison base counts all census households, including ZIPs with no customers. The centroid is the mean of household
first-ZIP coordinates (flat-earth miles), which places it in Ohio between the North-East concentration and the West Coast, so
distance is not proximity to any store or warehouse. The local-penetration feature is computed on a 2% sample and its repeat
comparison is descriptive (the window overlaps the household's own first year). The cutoff-aware window inherits the
reference's inclusion of the cutoff day itself ({on_cut} orders).
"""))
