# %% [markdown]
# # 04 Initial transaction: does the first order predict whether a household comes back?
#
# ## Introduction and hypotheses
# The household is the customer unit (each CustomerId has exactly one order; a repeat household has 2+ orders; the
# lifetime repeat rate is 14.06%). This notebook asks what the **first order** tells us about a household's future:
# channel, spend band, campaign offer and payment method. The outcome is the leakage-free acquisition label
# `RepeatWithin12M` on each household's first order: "Yes" if a second order arrives within 365 days, "No" if not,
# "Not observable" if fewer than 365 days of data follow the first order (those households are excluded from tests).
#
# | ID | Area | Hypothesis | Test | Decision rule (written before the analysis) |
# |---|---|---|---|---|
# | H1 | Acquisition | The channel of a household's first order is associated with whether it orders again. | Chi-square, first channel group x repeat within 12 months (observable households); Holm-corrected pairwise tests vs the largest channel | **Supported** if p_holm < 0.05 and Cramer's V >= 0.05 and the best-worst repeat-rate gap >= 3 pp; **Partly supported** if significant but V < 0.05 or gap 1-3 pp; else **Rejected** |
# | H2 | Acquisition | Households with a higher first-order spend band repeat more and are worth more. | Cochran-Armitage trend test on repeat within 12 months across ordered spend bands; 12-month value per household by band | **Supported** if trend p < 0.05 and top vs bottom band repeat ratio >= 1.3; **Partly supported** if only one of the two holds; else **Rejected** |
#
# ## Review
# Reference pattern 4 (initial transaction): attributes of the first purchase are known at acquisition, so they can steer
# acquisition spend before any behaviour is observed. Pattern 5 pivots (channel, payment, offer) are applied to the first
# order only. Practical relevance: marketing decides which channels and offers to fund; a channel that brings
# one-and-done households is worth less than its first-order revenue suggests.
#
# ## Methodology
# * **Unit:** household (156,258 known households; HouseholdId 0, the orders without a customer record, is excluded).
# * **First order:** `HouseholdOrderSeq = 1`, ordered by OrderDate then OrderId. When a household places several orders on
#   its first day (a first-day tie) the deterministic rule is **earliest OrderId**; section 1 verifies it.
# * **Outcome:** `RepeatWithin12M` (observable households only). 12-month value = revenue of all household orders dated
#   within 365 days of the first order (same window as the label); follow-on value excludes the first order.
# * **Assumption gate:** chi-square requires >= 80% of expected counts >= 5 and none < 1 (`stats.chi_square`).
#   Cochran-Armitage requires ordered groups and independent households (one row per household).
# * **Effect sizes:** Cramer's V, Cohen's h, rate ratios and percentage-point gaps; n is large, so verdicts rest on effect
#   size thresholds, not on p-values alone.
# * **Multiple testing:** Holm within each family (the H1/H2 primary tests; the pairwise channel comparisons; the offer and
#   payment tests).

# %%
import numpy as np, pandas as pd
import matplotlib.pyplot as plt
from scipy import stats as st
from statsmodels.stats.proportion import proportion_confint, proportions_ztest
from statsmodels.stats.contingency_tables import StratifiedTable
from c360lib import config, io, stats, viz, report
pd.set_option("display.width", 180); pd.set_option("display.max_columns", 30)
rng = np.random.default_rng(config.SEED)

orders = io.layer("orders")
hh = io.layer("households")
known = orders[orders["HouseholdId"] != 0].copy()
first = known[known["IsFirstHouseholdOrder"] == "Yes"].copy()
print(f"known-household orders {len(known):,}; first orders {len(first):,}; households {first['HouseholdId'].nunique():,}")
print(first["RepeatWithin12M"].value_counts())
LAST = orders["OrderDate"].max()

# %% [markdown]
# ## Analysis
# ### 1. First-order features and the same-day tie-break

# %%
ties = hh[hh["HasFirstDayTie"] == "Yes"]
print(f"households with a first-day tie: {len(ties):,}")
display(ties["FirstDayOrders"].value_counts().sort_index().rename("households").to_frame())
# all orders on each tied household's first day
fd = known.merge(hh[["HouseholdId", "FirstOrderDate", "FirstOrderId"]], on="HouseholdId")
fd = fd[fd["OrderDate"] == fd["FirstOrderDate"]]
tie_orders = fd[fd["HouseholdId"].isin(ties["HouseholdId"])].sort_values(["HouseholdId", "OrderId"])
rule = tie_orders.groupby("HouseholdId")["OrderId"].min()
check = pd.DataFrame({"rule_min_orderid": rule, "FirstOrderId": ties.set_index("HouseholdId")["FirstOrderId"].astype("int64")})
seq1 = first.set_index("HouseholdId")["OrderId"]
print("FirstOrderId = earliest OrderId on the first day for every tied household:", bool((check["rule_min_orderid"] == check["FirstOrderId"]).all()))
print("HouseholdOrderSeq = 1 is that same order:", bool((seq1.reindex(check.index) == check["FirstOrderId"]).all()))
print("first-day order counts agree:", bool((tie_orders.groupby("HouseholdId").size().reindex(ties["HouseholdId"].to_numpy()).to_numpy() == ties["FirstDayOrders"].to_numpy()).all()))
example = tie_orders[tie_orders["HouseholdId"].isin(tie_orders["HouseholdId"].drop_duplicates().head(3))]
display(example[["HouseholdId", "OrderId", "OrderDate", "ChannelGroup", "TotalPrice", "PaymentMethod", "HouseholdOrderSeq"]])
# the tied households are counted as 12-month repeaters because their second order is on day 0
tie_lab = first[first["HouseholdId"].isin(ties["HouseholdId"])]["RepeatWithin12M"].value_counts()
print("RepeatWithin12M of tied households:", tie_lab.to_dict())

# %% [markdown]
# The tie rule is deterministic and consistent across `Households[FirstOrderId]`, `HouseholdOrderSeq` and the first-day
# order counts. Note: under the validated definition a second order on the **same day** counts as a repeat, so every
# observable tied household is a 12-month repeater. A sensitivity check below removes this same-day effect
# ("strict repeat": a second order on a later day within 365 days).

# %%
obs = first[first["RepeatWithin12M"] != "Not observable"].copy()
obs["repeat"] = (obs["RepeatWithin12M"] == "Yes").astype(int)
# 12-month value (same window as the label: OrderDate <= first date + 365 days)
k2 = known.merge(obs[["HouseholdId", "OrderDate"]].rename(columns={"OrderDate": "FirstDate"}), on="HouseholdId")
k2 = k2[(k2["OrderDate"] - k2["FirstDate"]).dt.days <= 365]
val12 = k2.groupby("HouseholdId")["TotalPrice"].sum()
obs["value_12m"] = obs["HouseholdId"].map(val12)
obs["followon_12m"] = obs["value_12m"] - obs["TotalPrice"]
later = k2[(k2["OrderDate"] > k2["FirstDate"])].groupby("HouseholdId").size()
obs["repeat_strict"] = obs["HouseholdId"].map(later).fillna(0).gt(0).astype(int)
obs = obs.merge(hh[["HouseholdId", "FirstChannelGroup", "FirstSpendBand", "FirstSpendBandSort", "FirstPaymentMethod", "StartSeason", "HasFirstDayTie"]], on="HouseholdId")
obs["Offer"] = np.select([obs["FreeShippingFlag"] == "Yes", obs["Discount"].fillna(0) > 0], ["Free shipping", "Discount"], "No offer")
n_obs = len(obs)
base_rate = obs["repeat"].mean()
print(f"observable households {n_obs:,}; 12-month repeat rate {base_rate:.2%}; strict (later-day) rate {obs['repeat_strict'].mean():.2%}")
print(f"first-order window: {obs['OrderDate'].min().date()} to {obs['OrderDate'].max().date()} (data end {LAST.date()})")
display(obs[["TotalPrice", "value_12m", "followon_12m"]].describe().T)

# %% [markdown]
# ### 2. H1: first channel group vs repeat within 12 months

# %%
def rate_table(df, by, order=None):
    g = df.groupby(by, observed=True).agg(households=("repeat", "size"), repeaters=("repeat", "sum"),
                                           strict_repeaters=("repeat_strict", "sum"), value_12m=("value_12m", "mean"),
                                           followon_12m=("followon_12m", "mean"), first_order_value=("TotalPrice", "mean"))
    g["repeat_rate"] = g["repeaters"] / g["households"]
    lo, hi = proportion_confint(g["repeaters"], g["households"], method="wilson")
    g["ci_low"], g["ci_high"] = lo, hi
    g["strict_rate"] = g["strict_repeaters"] / g["households"]
    if order is not None:
        g = g.reindex(order)
    return g.reset_index()

ch = rate_table(obs, "FirstChannelGroup").sort_values("repeat_rate", ascending=False).reset_index(drop=True)
# reconcile with Power BI 'Repeat Within 12M Rate' by first channel group
REF = config.VALIDATION / "reference"
def pbi(grain, measure, col):
    r = pd.read_csv(REF / f"{grain}.csv", dtype=str, keep_default_na=False)
    r = r[r["measure"] == measure].copy()
    r[col] = r["key"].str.extract(r'": "(.*)"')[0]
    r = r[r["value"] != ""]
    return r.set_index(col)["value"].astype(float)
ch["power_bi_rate"] = ch["FirstChannelGroup"].map(pbi("first_channel", "Repeat Within 12M Rate", "g"))
assert np.allclose(ch["repeat_rate"], ch["power_bi_rate"], atol=1e-9), "channel repeat rates do not match Power BI"
display(ch.round(4))

tab = pd.crosstab(obs["FirstChannelGroup"], obs["repeat"])
h1 = stats.chi_square(tab)
print({k: (f"{v:.4e}" if k == "p_value" else round(v, 6) if isinstance(v, float) else v) for k, v in h1.items()})
gap_all = ch["repeat_rate"].max() - ch["repeat_rate"].min()
big = ch[ch["households"] >= 1000]
gap_big = big["repeat_rate"].max() - big["repeat_rate"].min()
print(f"best-worst gap, all groups: {gap_all*100:.2f} pp ({ch.iloc[0]['FirstChannelGroup']} vs {ch.iloc[-1]['FirstChannelGroup']}); "
      f"groups with >= 1,000 households: {gap_big*100:.2f} pp ({big.iloc[0]['FirstChannelGroup']} vs {big.iloc[-1]['FirstChannelGroup']})")

# %%
# Holm-corrected pairwise comparisons vs the largest channel (PARTNER)
ref_ch = ch.loc[ch["households"].idxmax(), "FirstChannelGroup"]
r0 = ch.set_index("FirstChannelGroup").loc[ref_ch]
pw = []
for _, r in ch[ch["FirstChannelGroup"] != ref_ch].iterrows():
    z, p = proportions_ztest([r["repeaters"], r0["repeaters"]], [r["households"], r0["households"]])
    pw.append({"channel": r["FirstChannelGroup"], "vs": ref_ch, "rate": r["repeat_rate"], "ref_rate": r0["repeat_rate"],
               "diff_pp": (r["repeat_rate"] - r0["repeat_rate"]) * 100, "cohen_h": stats.cohen_h(r["repeat_rate"], r0["repeat_rate"]),
               "z": z, "p_value": p})
pw = pd.DataFrame(pw)
pw["p_holm"] = stats.holm(pw["p_value"])
display(pw.round(5))

# %%
# robustness: does the channel effect survive the same-day tie rule and a control for first-order spend band?
tab_s = pd.crosstab(obs["FirstChannelGroup"], obs["repeat_strict"])
h1_strict = stats.chi_square(tab_s)
import statsmodels.formula.api as smf
lg = smf.logit("repeat ~ C(FirstChannelGroup, Treatment('PARTNER')) + C(FirstSpendBand)", data=obs).fit(disp=0)
lg0 = smf.logit("repeat ~ C(FirstSpendBand)", data=obs).fit(disp=0)
lr = 2 * (lg.llf - lg0.llf); lr_p = st.chi2.sf(lr, lg.df_model - lg0.df_model)
print(f"strict repeat: chi2 = {h1_strict['statistic']:.1f}, V = {h1_strict['effect_size']:.4f}; "
      f"channel given spend band: LR chi2 = {lr:.1f}, p = {lr_p:.2e}")
display(np.exp(lg.params.filter(like="FirstChannelGroup")).rename("odds ratio vs PARTNER").round(3).to_frame())

# %%
fig, ax = plt.subplots(figsize=(8, 4.2))
d = ch.sort_values("repeat_rate")
colors = [config.GOOD if c == ch.iloc[0]["FirstChannelGroup"] else config.PALETTE[0] for c in d["FirstChannelGroup"]]
ax.barh(d["FirstChannelGroup"], d["repeat_rate"], color=colors, xerr=[d["repeat_rate"] - d["ci_low"], d["ci_high"] - d["repeat_rate"]],
        error_kw={"ecolor": config.GREY, "capsize": 3, "lw": 1})
for y, (rate, n) in enumerate(zip(d["repeat_rate"], d["households"])):
    ax.text(max(d["ci_high"].iloc[y], base_rate) + 0.003, y, f"{rate:.1%}  (n={n:,})", va="center", fontsize=9, color=config.GREY)
ax.axvline(base_rate, color=config.GREY, ls="--", lw=1)
ax.text(base_rate, len(d) - 0.45, f" all {base_rate:.1%}", fontsize=8, color=config.GREY, va="bottom")
ax.set_xlim(0, 0.17); ax.set_xticks(np.arange(0, 0.17, 0.02)); ax.xaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1, decimals=0))
ax.set_xlabel("Repeat within 12 months (observable households, 95% Wilson CI)")
ax.set_title(f"Repeat differs modestly by first channel: {ch['repeat_rate'].min():.1%} to {ch['repeat_rate'].max():.1%}")
viz.save(fig, "repeat_by_first_channel", "04"); plt.show()

# %% [markdown]
# ### 3. H2: first-order spend band vs repeat and value

# %%
BANDS = ["$0", "Under $25", "$25-49", "$50-99", "$100-199", "$200+"]
sb = rate_table(obs, "FirstSpendBand", BANDS)
sb["power_bi_rate"] = sb["FirstSpendBand"].map(pbi("first_spend_band", "Repeat Within 12M Rate", "g"))
assert np.allclose(sb["repeat_rate"], sb["power_bi_rate"], atol=1e-9), "spend band rates do not match Power BI"
sb["median_value_12m"] = sb["FirstSpendBand"].map(obs.groupby("FirstSpendBand")["value_12m"].median())
display(sb.round(4))
ca = stats.cochran_armitage(sb["repeaters"].to_numpy(), sb["households"].to_numpy())
ca_strict = stats.cochran_armitage(sb["strict_repeaters"].to_numpy(), sb["households"].to_numpy())
ratio = sb["repeat_rate"].iloc[-1] / sb["repeat_rate"].iloc[0]
ratio_u25 = sb["repeat_rate"].iloc[-1] / sb["repeat_rate"].iloc[1]
h_top_bottom = stats.cohen_h(sb["repeat_rate"].iloc[-1], sb["repeat_rate"].iloc[0])
kw_val = stats.kruskal([obs.loc[obs["FirstSpendBand"] == b, "followon_12m"].to_numpy() for b in BANDS])
rho = stats.spearman(obs["FirstSpendBandSort"], obs["followon_12m"])
print(f"Cochran-Armitage z = {ca['statistic']:.2f}, p = {ca['p_value']:.2e}; strict repeat z = {ca_strict['statistic']:.2f}")
print(f"top ($200+) / bottom ($0) repeat ratio = {ratio:.2f} (Cohen's h {h_top_bottom:.3f}); $200+ / Under $25 = {ratio_u25:.2f}")
print(f"follow-on 12-month value by band: Kruskal-Wallis H = {kw_val['statistic']:.0f}, epsilon2 = {kw_val['effect_size']:.4f}; Spearman rho = {rho['statistic']:.3f}")
print(f"monotonic repeat across bands: {bool(np.all(np.diff(sb['repeat_rate']) > 0))} (100-199 dips below 50-99)")

# %%
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
ax = axes[0]
x = np.arange(len(BANDS))
ax.bar(x, sb["repeat_rate"], color=config.PALETTE[0], yerr=[sb["repeat_rate"] - sb["ci_low"], sb["ci_high"] - sb["repeat_rate"]],
       error_kw={"ecolor": config.GREY, "capsize": 3, "lw": 1})
for i, v in enumerate(sb["repeat_rate"]):
    ax.text(i, sb["ci_high"].iloc[i] + 0.003, f"{v:.1%}", ha="center", fontsize=9, color=config.GREY)
ax.set_xticks(x, BANDS); ax.set_ylim(0, 0.17)
ax.yaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1, decimals=0))
ax.set_xlabel("First-order spend band"); ax.set_ylabel("Repeat within 12 months")
ax.set_title(f"Repeat rises {ratio:.1f}x from " + r"\$0 to \$200+ first orders")
ax = axes[1]
ax.bar(x, sb["followon_12m"], color=config.PALETTE[2])
for i, v in enumerate(sb["followon_12m"]):
    ax.text(i, v + 0.3, f"${v:,.2f}", ha="center", fontsize=9, color=config.GREY)
ax.set_xticks(x, BANDS); ax.set_xlabel("First-order spend band"); ax.set_ylabel("Follow-on revenue per household, 12 months ($)")
ax.set_title("Follow-on 12-month revenue per household")
fig.tight_layout()
viz.save(fig, "repeat_value_by_spend_band", "04"); plt.show()

# %% [markdown]
# ### 4. Pattern 5 pivots on the first order: channel x spend band, offers, payment method

# %%
piv = obs.pivot_table(index="FirstChannelGroup", columns="FirstSpendBand", values="repeat", aggfunc="mean", observed=True)[BANDS]
pivn = obs.pivot_table(index="FirstChannelGroup", columns="FirstSpendBand", values="repeat", aggfunc="size", observed=True)[BANDS]
piv = piv.loc[ch["FirstChannelGroup"]]; pivn = pivn.loc[ch["FirstChannelGroup"]]
display((piv * 100).round(1))
fig, ax = plt.subplots(figsize=(9, 4.4))
im = ax.imshow(piv.to_numpy(), cmap="Blues", vmin=0, vmax=0.2, aspect="auto")
for i in range(piv.shape[0]):
    for j in range(piv.shape[1]):
        v, n = piv.iat[i, j], pivn.iat[i, j]
        if pd.notna(v):
            ax.text(j, i, f"{v:.0%}\nn={int(n):,}", ha="center", va="center", fontsize=7.5, color="white" if v > 0.13 else config.GREY)
ax.set_xticks(range(len(BANDS)), BANDS); ax.set_yticks(range(len(piv)), piv.index)
ax.set_xlabel("First-order spend band"); ax.set_ylabel("First channel group")
cb = fig.colorbar(im, ax=ax, ticks=[0, 0.05, 0.1, 0.15, 0.2], format=plt.matplotlib.ticker.PercentFormatter(1, decimals=0)); cb.ax.set_title("Repeat", fontsize=8)
ax.set_title("From under \\$25 to \\$200+, repeat rises in each large channel, but not steadily")
fig.tight_layout()
viz.save(fig, "repeat_channel_x_spend_band", "04"); plt.show()

# %%
offer = rate_table(obs, "Offer", ["No offer", "Discount", "Free shipping"])
pay_order = ["Visa", "MasterCard", "American Express", "Debit card", "Other card", "Unknown"]
pay = rate_table(obs, "FirstPaymentMethod", pay_order)
pay["power_bi_rate"] = pay["FirstPaymentMethod"].map(pbi("first_payment", "Repeat Within 12M Rate", "g"))
assert np.allclose(pay["repeat_rate"], pay["power_bi_rate"], atol=1e-9)
display(offer.round(4)); display(pay.round(4))
fam = {}
fam["offer"] = stats.chi_square(pd.crosstab(obs["Offer"], obs["repeat"]))
fam["payment"] = stats.chi_square(pd.crosstab(obs["FirstPaymentMethod"], obs["repeat"]))
# discount vs no discount stratified by first channel group (offers are channel-specific): Mantel-Haenszel
obs["has_discount"] = (obs["Discount"].fillna(0) > 0).astype(int)
strata = [pd.crosstab(g["has_discount"], g["repeat"]).reindex(index=[1, 0], columns=[1, 0], fill_value=0).to_numpy()
          for _, g in obs.groupby("FirstChannelGroup") if g["has_discount"].nunique() == 2]
mh = StratifiedTable(strata)
mh_test = mh.test_null_odds()
fam["discount_mh"] = {"statistic": mh_test.statistic, "p_value": mh_test.pvalue, "effect_size": mh.oddsratio_pooled, "effect_metric": "MH odds ratio"}
fs_strata = [pd.crosstab(g["FreeShippingFlag"] == "Yes", g["repeat"]).reindex(index=[True, False], columns=[1, 0], fill_value=0).to_numpy()
             for _, g in obs.groupby("FirstChannelGroup") if (g["FreeShippingFlag"] == "Yes").any()]
mh_fs = StratifiedTable(fs_strata); t_fs = mh_fs.test_null_odds()
fam["freeship_mh"] = {"statistic": t_fs.statistic, "p_value": t_fs.pvalue, "effect_size": mh_fs.oddsratio_pooled, "effect_metric": "MH odds ratio"}
famdf = pd.DataFrame(fam).T[["statistic", "p_value", "effect_size", "effect_metric"]]
famdf["p_holm"] = stats.holm(famdf["p_value"].astype(float))
display(famdf.assign(p_value=famdf["p_value"].map(lambda v: f"{float(v):.3e}"), p_holm=famdf["p_holm"].map(lambda v: f"{float(v):.3e}")))
print(f"offer chi-square gate ok: {fam['offer']['assumption_ok']}; payment gate ok: {fam['payment']['assumption_ok']}")
print("share of first orders with a discount by channel:"); display(obs.groupby("FirstChannelGroup")["has_discount"].mean().round(3).to_frame().T)

# %%
fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharex=True)
for ax, d, col, ttl in [(axes[0], offer, "Offer", "Offer on the first order"), (axes[1], pay, "FirstPaymentMethod", "First payment method")]:
    d = d.iloc[::-1]
    ax.barh(d[col], d["repeat_rate"], color=config.PALETTE[0], xerr=[d["repeat_rate"] - d["ci_low"], d["ci_high"] - d["repeat_rate"]],
            error_kw={"ecolor": config.GREY, "capsize": 3, "lw": 1})
    for y, (v, hi, n) in enumerate(zip(d["repeat_rate"], d["ci_high"], d["households"])):
        ax.text(max(hi, base_rate) + 0.004, y, f"{v:.1%} (n={n:,})", va="center", fontsize=8.5, color=config.GREY)
    ax.axvline(base_rate, color=config.GREY, ls="--", lw=1)
    ax.set_title(ttl); ax.set_xlabel(f"Repeat within 12 months (dashed: all households {base_rate:.1%})")
axes[0].set_xlim(0, 0.2); axes[0].set_xticks([0, 0.05, 0.1, 0.15, 0.2]); axes[0].xaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1, decimals=0))
fig.suptitle("Discount and free-shipping first orders repeat more; Other card lags", fontweight="bold", y=0.99)
fig.tight_layout()
viz.save(fig, "repeat_by_offer_and_payment", "04"); plt.show()

# %% [markdown]
# ### 5. Value at stake: if lower-repeat channels matched the best

# %%
years = (obs["OrderDate"].max() - obs["OrderDate"].min()).days / 365.25
rep_value = obs.loc[obs["repeat"] == 1, "followon_12m"].mean()
# realistic benchmark: best of the four funded acquisition channels (>= 5,000 observable households);
# upper bound: OTHER (referral, catalog, employee, bulk), the best group overall but not a channel that can be bought at scale
funded = ch[ch["households"] >= 5000]
bench = funded.iloc[0]
vs = ch[["FirstChannelGroup", "households", "repeaters", "repeat_rate"]].copy()
vs["benchmark"] = bench["FirstChannelGroup"]
vs["benchmark_rate"] = bench["repeat_rate"]
vs["extra_repeat_households"] = np.maximum(0, vs["benchmark_rate"] - vs["repeat_rate"]) * vs["households"]
vs["extra_per_year"] = vs["extra_repeat_households"] / years
vs["extra_followon_revenue_per_year"] = vs["extra_per_year"] * rep_value
vs["extra_vs_best_overall"] = np.maximum(0, ch["repeat_rate"].max() - vs["repeat_rate"]) * vs["households"]
display(vs.round(2))
tot = vs[["extra_repeat_households", "extra_per_year", "extra_followon_revenue_per_year", "extra_vs_best_overall"]].sum()
print(f"observable acquisition window {years:.2f} years; mean 12-month follow-on revenue per repeater ${rep_value:,.2f}")
print(f"if every channel matched {bench['FirstChannelGroup']} ({bench['repeat_rate']:.2%}): +{tot['extra_repeat_households']:,.0f} repeat households "
      f"(+{tot['extra_per_year']:,.0f}/year, about ${tot['extra_followon_revenue_per_year']:,.0f}/year follow-on revenue)")
print(f"upper bound (match {ch.iloc[0]['FirstChannelGroup']} {ch['repeat_rate'].max():.2%}): +{tot['extra_vs_best_overall']:,.0f} repeat households "
      f"(+{tot['extra_vs_best_overall']/years:,.0f}/year)")

# %% [markdown]
# ### 6. Exports and hypothesis register

# %%
out_ch = ch[["FirstChannelGroup", "households", "repeaters", "repeat_rate", "ci_low", "ci_high", "strict_rate", "first_order_value", "value_12m", "followon_12m"]].merge(
    vs[["FirstChannelGroup", "extra_repeat_households", "extra_per_year"]], on="FirstChannelGroup")
print(io.export_csv(out_ch, "04_first_order_repeat_by_channel"))
out_sb = sb[["FirstSpendBand", "households", "repeaters", "repeat_rate", "ci_low", "ci_high", "strict_rate", "first_order_value", "value_12m", "median_value_12m", "followon_12m"]].copy()
out_sb.insert(1, "band_sort", range(1, len(out_sb) + 1))
print(io.export_csv(out_sb, "04_repeat_by_spend_band"))

ch_r = ch.assign(sort=range(len(ch)))
sb_r = sb.assign(sort=range(len(sb)))
rr = lambda *a, **k: report.results_rows(*a, **k).astype({c: float for c in ['x', 'lower', 'upper', 'n']})
res = pd.concat([
    rr("repeat_by_first_channel", ch_r, "FirstChannelGroup", "repeat_rate", lower="ci_low", upper="ci_high", n="households", item_sort="sort"),
    rr("repeat_by_spend_band", sb_r, "FirstSpendBand", "repeat_rate", lower="ci_low", upper="ci_high", n="households", item_sort="sort"),
    rr("followon_value_by_spend_band", sb_r, "FirstSpendBand", "followon_12m", n="households", item_sort="sort"),
    rr("repeat_by_first_offer", offer.assign(sort=range(len(offer))), "Offer", "repeat_rate", lower="ci_low", upper="ci_high", n="households", item_sort="sort"),
    rr("repeat_by_first_payment", pay.assign(sort=range(len(pay))), "FirstPaymentMethod", "repeat_rate", lower="ci_low", upper="ci_high", n="households", item_sort="sort"),
    rr("value_at_stake_by_channel", vs.assign(sort=range(len(vs))), "FirstChannelGroup", "extra_per_year", n="households", item_sort="sort"),
], ignore_index=True)
res.to_csv(config.OUTPUTS / "results" / "04.csv", index=False)
print(f"results rows: {len(res)}")

# %%
prim = stats.holm([h1["p_value"], ca["p_value"]])
reg = report.Register("04")
h1_sig = prim[0] < 0.05
if h1_sig and h1["effect_size"] >= 0.05 and gap_all >= 0.03:
    v1 = "Supported"
elif h1_sig and (h1["effect_size"] < 0.05 or 0.01 <= gap_all < 0.03):
    v1 = "Partly supported"
else:
    v1 = "Rejected"
reg.record("H1", "The channel of a household's first order is associated with whether it orders again.",
           "Supported if p_holm < 0.05 and Cramer's V >= 0.05 and best-worst gap >= 3 pp; Partly if significant but V < 0.05 or gap 1-3 pp; else Rejected",
           "Chi-square, first channel group x repeat within 12 months (observable)", v1, statistic=h1["statistic"], p_value=h1["p_value"],
           p_holm=prim[0], effect_size=h1["effect_size"], effect_metric="Cramer's V",
           evidence=f"Repeat {ch['repeat_rate'].min():.1%}-{ch['repeat_rate'].max():.1%}; gap {gap_all*100:.1f} pp ({gap_big*100:.1f} pp among channels with >= 1,000 households); n = {n_obs:,}",
           caveat="Same-day second orders count as repeats; channel effect holds after controlling for spend band")
ca_sig = prim[1] < 0.05
c1, c2 = ca_sig and ca["statistic"] > 0, ratio >= 1.3
v2 = "Supported" if c1 and c2 else ("Partly supported" if c1 or c2 else "Rejected")
reg.record("H2", "Households with a higher first-order spend band repeat more and are worth more.",
           "Supported if trend p < 0.05 and top vs bottom band repeat ratio >= 1.3; Partly if only one holds; else Rejected",
           "Cochran-Armitage trend test across six ordered spend bands", v2, statistic=ca["statistic"], p_value=ca["p_value"], p_holm=prim[1],
           effect_size=ratio, effect_metric="repeat rate ratio $200+ / $0",
           evidence=f"Repeat {sb['repeat_rate'].iloc[0]:.1%} ($0) to {sb['repeat_rate'].iloc[-1]:.1%} ($200+); follow-on 12M revenue ${sb['followon_12m'].iloc[0]:.2f} to ${sb['followon_12m'].iloc[-1]:.2f} per household",
           caveat="Not strictly monotonic: $100-199 is below $50-99")
hyp = reg.save(); display(hyp[["hypothesis", "verdict", "statistic", "p_value", "p_holm", "effect_size", "effect_metric", "evidence"]])
print(f"H1: {v1}; V = {h1['effect_size']:.4f}; gap {gap_all*100:.2f} pp; p_holm = {prim[0]:.2e}")
print(f"H2: {v2}; z = {ca['statistic']:.2f}; ratio = {ratio:.2f}; p_holm = {prim[1]:.2e}")

# %% [markdown]
# ## Conclusion
# Observable households: 134,865 (first orders 2009-10-04 to 2015-09-21); 12-month repeat rate 9.29% (8.70% if a
# same-day second order is not counted). Channel, spend band and payment rates reconcile exactly with Power BI
# `Repeat Within 12M Rate`.
#
# | ID | Verdict | Key numbers |
# |---|---|---|
# | H1 | **Partly supported** | chi-square 169.3 (5 df), p_holm 1.0e-34, **Cramer's V 0.035 (< 0.05)**; best-worst gap 5.29 pp (OTHER 11.39% vs MAIL 6.10%; 5.15 pp among channels with >= 1,000 households). All five pairwise tests vs PARTNER (10.05%) are significant after Holm; INSERT/EMAIL is 3.81 pp lower (Cohen's h -0.14) and WEB 1.62 pp lower. The channel effect survives a control for spend band (LR chi-square 200.9; WEB odds ratio 0.77, INSERT/EMAIL 0.64 vs PARTNER). The gap clears 3 pp but V is below 0.05, so the rule gives Partly supported. |
# | H2 | **Supported** | Cochran-Armitage z = 23.54, p_holm 3.2e-122; repeat rises from 5.11% ($0) to 14.19% ($200+), **ratio 2.78** (Cohen's h 0.32; 1.79 against Under $25). Follow-on 12-month revenue per household rises from $3.47-$5.08 in the bands under $50 to $44.67 at $200+, but the value effect is tiny at household level (Kruskal-Wallis epsilon-squared 0.0031, Spearman rho 0.054): the difference sits in the tail of a few large repeaters. The trend is not strictly monotonic ($100-199 at 10.92% sits below $50-99 at 12.71%). |
#
# **Heatmap reading.** The rise from Under $25 to $200+ holds in every large channel, but not steadily: WEB's $0 cell is its
# highest, INSERT/EMAIL $200+ sits below its $50-99, and PARTNER and AD dip at $100-199. Cells with n < 100 (all of MAIL,
# WEB $0, INSERT/EMAIL $100+) are noisy and should not be read individually.
#
# **Offers and payment (descriptive).** First orders with a discount repeat at 10.61% and free-shipping orders at
# 13.81%, against 8.32% with no offer (V 0.043). Discounts are mostly a PARTNER feature (90.5% of PARTNER first orders), so the
# channel-stratified Mantel-Haenszel odds ratios matter more: 2.02 for discount and 1.53 for free shipping (both p_holm < 1e-9).
# Payment method is a weak signal (V 0.027): Debit card 10.33% and American Express 10.13% against Other card 6.71%.
#
# ## Recommendations
# | Decision | Owner | Value at stake |
# |---|---|---|
# | Keep PARTNER and AD as the core acquisition channels; ask WEB and INSERT/EMAIL for a second-order plan (welcome series, follow-up offer) before raising their budget | Head of acquisition | Lifting every channel to PARTNER's 10.05% adds about 1,054 repeat households over the 5.96-year cohort (about 177 a year, roughly $14,600 a year of 12-month follow-on revenue at $82.74 per repeater); matching OTHER's 11.39% sets an upper bound of 2,829 (474 a year) |
# | Grow referral-type sources (OTHER: referral, catalog, employee), which have the highest repeat rate | CRM | Small base (2,537 observable households); test a referral incentive before scaling |
# | Use a first-order spend band of $50+ as a free signal for onboarding priority; a $0 or under-$25 first order earns a low-cost follow-up, not a premium one | CRM | $200+ first orders repeat 2.8x as often as $0 orders and bring $44.67 follow-on revenue against $3.47-$5.08 under $50 |
# | Keep the first-order discount while running a hold-out test, and test free shipping at larger scale (randomised); today's evidence is an association only, and discounts are concentrated in PARTNER (90.5% of its first orders) | Marketing | Discount associated with odds ratio 2.02 within channel; free shipping 1.53 on 1,905 households |
#
# ## Data caveats
# The repeat label counts a second order on the same day as a repeat, so all 938 observable first-day-tie households are
# repeaters; without that rule the rate falls from 9.29% to 8.70% and both conclusions hold (strict V 0.043; trend z 23.02).
# Households whose first order is after 2015-09-21 are "Not observable" (21,393) and excluded. The OTHER and MAIL groups
# are small and OTHER mixes referral, catalog and employee orders. Offer and payment effects are observational:
# discount offers are tied to channel and campaign timing, so the stratified odds ratios are associations, not causal lifts.
# Value at stake uses mean 12-month follow-on revenue only (not margin, not longer-term value).
