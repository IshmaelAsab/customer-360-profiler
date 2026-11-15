# %% [markdown]
# # 06 Timing and weekend behaviour: when households buy, and how far to trust a thin history
#
# ## Introduction and hypotheses
# Contact timing is one of the cheapest levers a catalogue retailer has: the same mail drop or email costs the same on
# any day, but lands in a different week of the customer's buying rhythm. This notebook builds the calendar features of
# the household signature (reference chapter 13, patterns 1, 7 and 11; techniques T16-T20): the day-of-week pivot and
# shares, a monthly seasonality index, holiday-window activity, season of first order versus repeat, and the
# weekend-shopper scores with Bayesian prior shrinkage.
#
# | ID | Hypothesis | Decision rule (written before the analysis) |
# |---|---|---|
# | H4 (Timing) | Raw weekend-share scores are unstable for thin histories, and prior shrinkage stabilises them. | Variance of raw vs shrunk (k = 5) weekend order share by order-count band. **Supported** if variance falls >= 50% for 1-2 order households (and rank order is largely preserved for 5+ order households, Spearman rho >= 0.90); **Partly supported** if the fall is 25-50%; else **Rejected**. |
#
# ## Review
# * **Pattern 7 (day-of-week pivot)** joins orders to the calendar and counts orders per weekday per household
#   (`dw_mon` ... `dw_sun`). Weekday shares make the order rhythm comparable across households of different sizes.
# * **Pattern 1 (seasonality added back deliberately)**: the chapter warns that raw calendar dates create false seasonal
#   stories; seasonality should enter the signature as engineered features such as start season or holiday-window
#   activity. Here: a monthly index, a holiday-window share and the start season.
# * **Pattern 11 (weekend shopper)**: weekend order, unit and dollar shares among orders with value > 0 and units > 0,
#   combined into a compound odds score; then the chapter argues that a household with one weekend order should not look
#   identical to one with a hundred, and shrinks the share toward the overall prior:
#   `shrunk = (weekend_orders + k * prior) / (orders + k)`.
# * **Hour buckets (pattern 7, block 3)**: the order table holds dates only, so the reference demonstrates the hour
#   bucket logic on eight synthetic timestamps. It is reproduced here **as a template only**.
#
# Practical relevance: most households have a single order before the cutoff (share printed in section 4), so any
# household-level timing score is dominated by one observation unless it is shrunk.
#
# ## Methodology
# * **Unit of analysis**: the order for the calendar profile (all 192,983 orders, lifetime, to reconcile with Power BI);
#   the household for scores (`signature_2016`: 144,348 households, inputs strictly before 2016-01-01).
# * **Transforms**: weekday index = weekday share / (1/7); monthly index = mean orders per day in the month / mean orders
#   per day overall, over the six complete years 2010-2015 (removes month-length effects); holiday-window share compared
#   with the share of calendar days in the window.
# * **Shrinkage**: signature column `wk_order_share_shrunk` uses k = 5. k is then checked two ways: (a) an empirical-Bayes
#   beta-binomial fit (k = alpha + beta) and (b) an out-of-time Brier score of each estimate against the household's actual
#   weekend share in 2016 (orders after the cutoff).
# * **Assumption gate**: chi-square expected counts (>= 80% of cells >= 5); variance comparisons are descriptive with a
#   bootstrap CI on the variance reduction; the rank-preservation check is a Spearman correlation.
# * **Effect sizes**: index values, Cramer's V, variance reduction (%), Spearman rho. With n in the hundreds of thousands
#   every p-value is tiny, so conclusions rest on effect sizes.
# * **Multiple testing**: the start-season test is a single test; the four start-season pairwise follow-ups use Holm.

# %%
import numpy as np, pandas as pd, matplotlib.pyplot as plt
from scipy import stats as st, optimize
from IPython.display import Markdown, display
from c360lib import config, io, report, stats, viz
pd.set_option("display.width", 180); pd.set_option("display.max_columns", 30)
NB = "06"
rng = np.random.default_rng(config.SEED)
reg = report.Register(NB)
orders = io.layer("orders")
cal = io.layer("calendar")
sig = io.layer("signature_2016")
results = []
print(f"orders {len(orders):,}; households in signature_2016 {len(sig):,}")

# %% [markdown]
# ## Analysis
# ### 1. Day-of-week pivot and shares (pattern 7)
# Lifetime weekend order share among orders with value > 0 and units > 0 reconciles with the Power BI measure
# `Weekend Order Share` (0.21593103260721763).

# %%
DOWS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
pos = orders[(orders["TotalPrice"] > 0) & (orders["NumUnits"] > 0)]
wk_share = (pos["DOW"].isin(["Sat", "Sun"])).mean()
PBI_WK = 0.21593103260721763
print(f"Weekend order share (lifetime, value>0 & units>0): {wk_share:.15f}  Power BI {PBI_WK:.15f}  match={np.isclose(wk_share, PBI_WK, rtol=1e-12)}")
assert np.isclose(wk_share, PBI_WK, rtol=1e-12)
wk_share_all = orders["DOW"].isin(["Sat", "Sun"]).mean()
print(f"Weekend share of all orders (incl. zero-value): {wk_share_all:.2%}; the day-of-week chart below uses positive-value orders")

dow = pos.groupby("DOW").agg(orders=("OrderId", "size"), revenue=("TotalPrice", "sum")).reindex(DOWS)
dow["order_share"] = dow["orders"] / dow["orders"].sum()
dow["revenue_share"] = dow["revenue"] / dow["revenue"].sum()
dow["aov"] = dow["revenue"] / dow["orders"]
dow["index"] = dow["order_share"] / (1 / 7)
dow = dow.reset_index().rename(columns={"DOW": "dow"})
dow["dow_sort"] = range(7)
display(dow.round(4))
io.export_csv(dow, "06_day_of_week")
# household pivot (pattern 7 block 2) is already in the signature: dw_mon..dw_sun
dw = sig[[f"dw_{d.lower()}" for d in DOWS]]
hh_dom = dw.idxmax(axis=1).str[3:].str.title()
multi = sig["n_orders"] >= 3
print("Households with 3+ orders: modal weekday distribution")
print((hh_dom[multi].value_counts(normalize=True).reindex(DOWS)).round(3).to_string())
results.append(report.results_rows("dow_order_index", dow, item="dow", value="index", item_sort="dow_sort", n="orders"))

# %%
fig, ax = plt.subplots(figsize=(7.5, 3.8), layout="constrained")
cols = [config.PALETTE[0] if d not in ("Sat", "Sun") else config.PALETTE[1] for d in dow["dow"]]
ax.bar(dow["dow"], dow["index"], color=cols)
ax.axhline(1, color=config.GREY, lw=0.8, ls="--")
for x, v in enumerate(dow["index"]):
    ax.text(x, v + 0.02, f"{v:.2f}", ha="center", fontsize=9, color=config.GREY)
ax.set_ylabel("Order index, positive-value orders\n(1 = even spread across 7 days)")
ax.set_ylim(0, dow["index"].max() * 1.15)
ax.set_title(f"Orders peak Monday and fade to Saturday; weekends hold {wk_share:.1%} of positive-value orders", fontsize=11)
viz.save(fig, "day_of_week_index", NB); plt.show()

# %% [markdown]
# ### 2. Monthly seasonality index and holiday window (pattern 1: seasonality added back deliberately)

# %%
full = orders[orders["OrderDate"].dt.year.between(2010, 2015)]
days = cal[(cal["Date"] >= "2010-01-01") & (cal["Date"] <= "2015-12-31")]
m = full.groupby(full["OrderDate"].dt.month).agg(orders=("OrderId", "size"), revenue=("TotalPrice", "sum"))
m["days"] = days.groupby("Month").size().to_numpy()
m["orders_per_day"] = m["orders"] / m["days"]
m["index"] = m["orders_per_day"] / (m["orders"].sum() / m["days"].sum())
m["revenue_index"] = (m["revenue"] / m["days"]) / (m["revenue"].sum() / m["days"].sum())
m.index.name = "month"
m = m.reset_index()
m["month_name"] = pd.to_datetime(m["month"], format="%m").dt.strftime("%b")
display(m.round(3))
io.export_csv(m, "06_monthly_seasonality")
results.append(report.results_rows("month_order_index", m, item="month_name", value="index", item_sort="month", n="orders"))

span = cal[(cal["Date"] >= orders["OrderDate"].min()) & (cal["Date"] <= orders["OrderDate"].max())]
hol_day_share = (span["IsHolidayWindow"] == "Yes").mean()
hol_order_share = (orders["IsHolidayWindow"] == "Yes").mean()
hol_aov = orders.groupby("IsHolidayWindow")["TotalPrice"].mean()
print(f"Holiday window: {hol_day_share:.1%} of days, {hol_order_share:.1%} of orders (index {hol_order_share / hol_day_share:.2f}); "
      f"AOV in window ${hol_aov['Yes']:.2f} vs ${hol_aov['No']:.2f} outside")

# %%
fig, ax = plt.subplots(figsize=(8, 3.8), layout="constrained")
ax.plot(m["month_name"], m["index"], marker="o", color=config.PALETTE[0], label="Orders")
ax.plot(m["month_name"], m["revenue_index"], marker="o", color=config.PALETTE[1], label="Revenue")
ax.axhline(1, color=config.GREY, lw=0.8, ls="--")
viz.label_lines(ax, fmt="{:.2f}")
peak, low = m.loc[m["index"].idxmax()], m.loc[m["index"].idxmin()]
ax.set_ylabel("Index per day (1 = average day)")
ax.set_xlim(-0.5, 12.6)
ax.set_title(f"{peak['month_name']} runs at {peak['index']:.2f}x an average day, {low['month_name']} at {low['index']:.2f}x (2010-2015)")
viz.save(fig, "monthly_seasonality", NB); plt.show()

# %% [markdown]
# ### 3. Season of first order versus repeat within 12 months
# First household orders up to 2015-09-20 (so the full 12-month repeat window is observable; later starts are
# "Not observable" in the model and are excluded).

# %%
first = orders[(orders["IsFirstHouseholdOrder"] == "Yes") & (orders["RepeatWithin12M"].isin(["Yes", "No"]))]
ct = pd.crosstab(first["Season"], first["RepeatWithin12M"]).reindex(["Winter", "Spring", "Summer", "Autumn"])
chi = stats.chi_square(ct)
print(f"chi-square={chi['statistic']:.1f}, dof={chi['dof']}, p={chi['p_value']:.2g}, Cramer's V={chi['effect_size']:.3f}, gate ok={chi['assumption_ok']}")
season = ct.assign(households=ct.sum(axis=1), repeat_rate=ct["Yes"] / ct.sum(axis=1)).reset_index()
overall_rep = first["RepeatWithin12M"].eq("Yes").mean()
# pairwise follow-up: each season vs the rest (Holm)
pw = []
for s_ in season["Season"]:
    a = first["Season"].eq(s_)
    t2 = pd.crosstab(a, first["RepeatWithin12M"])
    r = stats.chi_square(t2)
    pw.append({"Season": s_, "p_value": r["p_value"],
               "cohen_h": stats.cohen_h(first.loc[a, "RepeatWithin12M"].eq("Yes").mean(), first.loc[~a, "RepeatWithin12M"].eq("Yes").mean())})
pw = pd.DataFrame(pw); pw["p_holm"] = stats.holm(pw["p_value"])
season = season.merge(pw, on="Season")
season["season_sort"] = range(len(season))
display(season.round(4))
io.export_csv(season, "06_start_season_repeat")
results.append(report.results_rows("start_season_repeat_rate", season, item="Season", value="repeat_rate", item_sort="season_sort", n="households"))

# %%
fig, ax = plt.subplots(figsize=(7, 3.6), layout="constrained")
ax.bar(season["Season"], season["repeat_rate"], color=config.PALETTE[0])
ax.axhline(overall_rep, color=config.GREY, lw=0.8, ls="--")
ax.text(1.5, overall_rep + 0.001, f"all starters {overall_rep:.1%}", va="bottom", ha="center", fontsize=9, color=config.GREY)
for x, (v, n) in enumerate(zip(season["repeat_rate"], season["households"])):
    ax.text(x, v / 2, f"{v:.1%}\nn={n:,}", ha="center", va="center", fontsize=9, color="white")
ax.set_ylabel("Repeat within 12 months")
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
best = season.loc[season["repeat_rate"].idxmax()]; worst = season.loc[season["repeat_rate"].idxmin()]
ax.set_title(f"{best['Season']} starters repeat most ({best['repeat_rate']:.1%}) vs {worst['Season']} ({worst['repeat_rate']:.1%}); V = {chi['effect_size']:.3f}")
viz.save(fig, "start_season_repeat", NB); plt.show()

# %% [markdown]
# ### 4. Weekend shopper scores (pattern 11) and prior shrinkage
# Raw shares, the compound odds score and the k = 5 shrunk share are signature columns. The prior is the pooled weekend
# share of positive orders before the cutoff.

# %%
h = sig[sig["pos_orders"] > 0].copy()
prior = h["weekend_orders"].sum() / h["pos_orders"].sum()
K5 = 5.0
assert np.allclose(h["wk_order_share_shrunk"], (h["weekend_orders"] + K5 * prior) / (h["pos_orders"] + K5))
print(f"households with a positive order before cutoff: {len(h):,}; prior weekend share = {prior:.4f}")
print("pos_orders distribution:", h["pos_orders"].value_counts().sort_index().head(6).to_dict())
one_share_sig = (sig["n_orders"] == 1).mean(); one_share_pos = (h["pos_orders"] == 1).mean()
print(f"single-order households: {one_share_sig:.1%} of signature households; {one_share_pos:.1%} of households with a positive order")

# (a) empirical Bayes: beta-binomial MLE of the weekend propensity across households
x_, n_ = h["weekend_orders"].to_numpy(int), h["pos_orders"].to_numpy(int)
def nll(theta):
    a, b = np.exp(theta)
    return -st.betabinom.logpmf(x_, n_, a, b).sum()
fit = optimize.minimize(nll, x0=np.log([prior * 5, (1 - prior) * 5]), method="Nelder-Mead", options={"xatol": 1e-6, "fatol": 1e-6})
a_eb, b_eb = np.exp(fit.x)
k_eb = a_eb + b_eb
print(f"beta-binomial fit: alpha={a_eb:.3f}, beta={b_eb:.3f}, k=alpha+beta={k_eb:.2f}, prior mean={a_eb / k_eb:.4f}, converged={fit.success}")

# (b) out-of-time check: Brier score of each estimate against weekend orders in 2016 (after the cutoff)
post = pos[(pos["OrderDate"] >= config.CUTOFF) & (pos["HouseholdId"] != 0)]
fut = post.assign(wk=post["DOW"].isin(["Sat", "Sun"]).astype(int)).groupby("HouseholdId").agg(f_n=("wk", "size"), f_wk=("wk", "sum"))
hf = h.merge(fut, left_on="HouseholdId", right_index=True)
def brier(est):
    return float(((hf["f_wk"] * (1 - est) ** 2 + (hf["f_n"] - hf["f_wk"]) * est ** 2).sum()) / hf["f_n"].sum())
ks = [0, 0.5, 1, 2, 3, 5, 8, 12, 20, 35, 50, 100, 1e6]
tune = pd.DataFrame({"k": ks, "brier": [brier((hf["weekend_orders"] + k * prior) / (hf["pos_orders"] + k)) for k in ks]})
k_oot = optimize.minimize_scalar(lambda k: brier((hf["weekend_orders"] + k * prior) / (hf["pos_orders"] + k)), bounds=(0.01, 500), method="bounded").x
print(f"households with orders after the cutoff: {len(hf):,} ({hf['f_n'].sum():,} orders)")
print(f"Brier raw (k=0) {brier(hf['wk_order_share']):.5f} | k=5 {brier(hf['wk_order_share_shrunk']):.5f} | "
      f"k_EB={k_eb:.1f} {brier((hf['weekend_orders'] + k_eb * prior) / (hf['pos_orders'] + k_eb)):.5f} | "
      f"prior only {brier(pd.Series(prior, index=hf.index)):.5f} | best k (out-of-time) = {k_oot:.1f}")
# household bootstrap of Brier differences (prior - estimate): positive = estimate beats the prior
def contrib(est):
    return (hf["f_wk"] * (1 - est) ** 2 + (hf["f_n"] - hf["f_wk"]) * est ** 2).to_numpy()
b_prior_ = brier(pd.Series(prior, index=hf.index))
c_prior = contrib(pd.Series(prior, index=hf.index)); fn_ = hf["f_n"].to_numpy()
c5 = contrib(hf["wk_order_share_shrunk"]); ceb = contrib((hf["weekend_orders"] + k_eb * prior) / (hf["pos_orders"] + k_eb))
c_oot = contrib((hf["weekend_orders"] + k_oot * prior) / (hf["pos_orders"] + k_oot))
bd = {"k5": [], "eb": [], "oot": []}
for _ in range(2000):
    i_ = rng.integers(0, len(hf), len(hf)); den_ = fn_[i_].sum()
    bp = c_prior[i_].sum() / den_
    bd["k5"].append(bp - c5[i_].sum() / den_); bd["eb"].append(bp - ceb[i_].sum() / den_); bd["oot"].append(bp - c_oot[i_].sum() / den_)
bci = {k_: np.quantile(v_, [0.025, 0.975]) for k_, v_ in bd.items()}
d5 = b_prior_ - brier(hf["wk_order_share_shrunk"])
deb = b_prior_ - brier((hf["weekend_orders"] + k_eb * prior) / (hf["pos_orders"] + k_eb))
doot = b_prior_ - brier((hf["weekend_orders"] + k_oot * prior) / (hf["pos_orders"] + k_oot))
print(f"Brier(prior) - Brier(k=5) = {d5:+.5f} (95% CI {bci['k5'][0]:+.5f} to {bci['k5'][1]:+.5f})")
print(f"Brier(prior) - Brier(EB k={k_eb:.1f}) = {deb:+.5f} (95% CI {bci['eb'][0]:+.5f} to {bci['eb'][1]:+.5f})")
print(f"Brier(prior) - Brier(best k={k_oot:.1f}) = {doot:+.5f} ({doot / b_prior_:.1%} of the prior's Brier; 95% CI {bci['oot'][0]:+.5f} to {bci['oot'][1]:+.5f})")
tune["label"] = tune["k"].map(lambda k: "prior only" if k >= 1e6 else f"k={k:g}")
display(tune.round(5))
io.export_csv(tune, "06_prior_weight_tuning")
results.append(report.results_rows("prior_weight_brier", tune.iloc[:-1], item="label", value="brier", x="k"))

# %%
fig, ax = plt.subplots(figsize=(7.5, 3.8), layout="constrained")
tt = tune.iloc[:-1]
ax.plot(tt["k"], tt["brier"], marker="o", color=config.PALETTE[0], label="Brier score")
ax.axhline(tune["brier"].iloc[-1], color=config.GREY, lw=0.8, ls="--")
ax.text(1.2, tune["brier"].iloc[-1] - 0.001, "prior only", va="top", ha="left", fontsize=9, color=config.GREY)
ytop = tt["brier"].max()
for kk, lab, c, yy in [(K5, "k = 5 (signature)", config.PALETTE[1], ytop), (k_eb, f"empirical Bayes k = {k_eb:.1f}", config.PALETTE[2], ytop * 0.93)]:
    ax.axvline(kk, color=c, lw=1, ls=":")
    ax.text(kk * 1.05, yy, lab, va="top", fontsize=9, color=c)
ax.set_xscale("symlog", linthresh=1)
ax.set_xlim(0, 120)
ax.set_xticks([0, 1, 2, 5, 10, 20, 50, 100], ["0 (raw)", "1", "2", "5", "10", "20", "50", "100"])
ax.set_xlabel("Prior weight k (pseudo-orders)")
ax.set_ylabel("Brier score on 2016 orders (lower = better)")
ax.set_title(f"k = 5 is no better than the prior alone; only k of about {k_eb:.0f}-{k_oot:.0f} beats it", fontsize=11)
viz.save(fig, "prior_weight_tuning", NB); plt.show()

# %% [markdown]
# ### 5. H4: does shrinkage stabilise thin histories?
# Variance of the raw and the shrunk (k = 5) weekend order share within order-count bands; bootstrap 95% CI on the
# variance reduction for the 1-2 order band; Spearman rank correlation of raw vs shrunk inside the 5+ band.

# %%
h["k_eb_share"] = (h["weekend_orders"] + k_eb * prior) / (h["pos_orders"] + k_eb)
BANDS = [(1, 1, "1"), (2, 2, "2"), (1, 2, "1-2"), (3, 4, "3-4"), (5, 9999, "5+")]
rows = []
for lo, hi, lab in BANDS:
    g = h[h["pos_orders"].between(lo, hi)]
    vr, vs, ve = g["wk_order_share"].var(), g["wk_order_share_shrunk"].var(), g["k_eb_share"].var()
    rho = st.spearmanr(g["wk_order_share"], g["wk_order_share_shrunk"])[0] if g["wk_order_share"].nunique() > 1 else np.nan
    rows.append({"band": lab, "households": len(g), "var_raw": vr, "var_shrunk_k5": vs, "var_shrunk_eb": ve,
                 "reduction_k5": 1 - vs / vr, "reduction_eb": 1 - ve / vr, "spearman_raw_vs_k5": rho})
band = pd.DataFrame(rows)
band["band_sort"] = range(len(band))
red12 = band.loc[band["band"] == "1-2", "reduction_k5"].item()
rho5 = band.loc[band["band"] == "5+", "spearman_raw_vs_k5"].item()
n5 = band.loc[band["band"] == "5+", "households"].item()
display(band.round(4))
mech1 = 1 - (1 / (1 + K5)) ** 2
print(f"1-2 order households: variance reduction {red12:.1%} (by construction a 1-order household loses 1-(1/6)^2 = {mech1:.1%}); 5+ orders: Spearman rho = {rho5:.3f} (n={n5:,})")
io.export_csv(band, "06_shrinkage_by_band")
results.append(report.results_rows("shrinkage_variance_reduction", band, item="band", value="reduction_k5", item_sort="band_sort", n="households"))

# %%
plot = band[band["band"] != "1-2"].reset_index(drop=True)
fig, ax = plt.subplots(figsize=(7.5, 3.8), layout="constrained")
xx = np.arange(len(plot)); w = 0.38
ax.bar(xx - w / 2, plot["var_raw"], w, color=config.PALETTE[1], label="Raw share")
ax.bar(xx + w / 2, plot["var_shrunk_k5"], w, color=config.PALETTE[0], label="Shrunk share (k = 5)")
for i, r in plot.iterrows():
    ax.text(i + w / 2, r["var_shrunk_k5"] + 0.003, f"-{r['reduction_k5']:.0%}", ha="center", fontsize=9, color=config.PALETTE[0])
ax.set_xticks(xx, [f"{b} {'order' if b == '1' else 'orders'}\nn={n:,}" for b, n in zip(plot["band"], plot["households"])])
ax.set_ylabel("Variance of weekend order share")
ax.legend(loc="upper right")
ax.set_title(f"Shrinkage removes {red12:.0%} of the variance for 1-2 order households")
viz.save(fig, "shrinkage_variance", NB); plt.show()

# %% [markdown]
# ### 6. Compound weekend score versus the shrunk share
# The reference compound score multiplies the odds of the order, unit and dollar shares. It is 0 or 1 for every
# one-order household, so it cannot separate thin histories at all; the shrunk share can.

# %%
both = h.dropna(subset=["weekend_score"])
rho_cs = st.spearmanr(both["weekend_score"], both["wk_order_share_shrunk"])[0]
print(f"Spearman(compound score, shrunk share) = {rho_cs:.3f}; share of households with compound score exactly 0 or 1: "
      f"{both['weekend_score'].isin([0, 1]).mean():.1%}")
K_USE = 5.0
thr = 0.40
h["weekend_leaning"] = h["k_eb_share"] >= thr   # built from the empirical-Bayes share (the pre-specified scoring column)
seg = h.groupby("weekend_leaning").agg(households=("HouseholdId", "size"), revenue=("revenue", "sum"),
                                      orders=("n_orders", "sum"), mean_orders=("n_orders", "mean"))
display(seg)
wl = seg.loc[True]
print(f"Weekend-leaning households (EB share >= {thr:.0%}): {int(wl['households']):,}, mean {wl['mean_orders']:.1f} orders, revenue before cutoff ${wl['revenue']:,.0f}")
seg_f = h[h["weekend_leaning"]].merge(fut, left_on="HouseholdId", right_index=True)
rest_f = h[~h["weekend_leaning"]].merge(fut, left_on="HouseholdId", right_index=True)
seg_n16, seg_wk16 = len(seg_f), seg_f["f_wk"].sum() / max(seg_f["f_n"].sum(), 1)
rest_wk16 = rest_f["f_wk"].sum() / rest_f["f_n"].sum()
print(f"Out-of-time check: {seg_n16} segment households ordered in 2016 ({int(seg_f['f_n'].sum())} orders), weekend share {seg_wk16:.1%} vs {rest_wk16:.1%} for others -> UNTESTED (too few)")
out = sig[["HouseholdId", "pos_orders", "weekend_orders", "wk_order_share", "wk_order_share_shrunk", "weekend_score"]].copy()
out["wk_order_share_shrunk_eb"] = (out["weekend_orders"] + k_eb * prior) / (out["pos_orders"] + k_eb)
out["weekend_leaning"] = (out["wk_order_share_shrunk_eb"] >= thr).astype(int)
io.export_csv(out, "06_weekend_scores")

# %% [markdown]
# ### 7. Hour buckets: TEMPLATE ONLY (synthetic timestamps)
# `OrderDate` is a date without a time, so this reproduces the reference's eight synthetic timestamps to show the bucket
# logic for a future datetime-rich feed. **No business conclusion is drawn from it.**

# %%
synthetic = pd.to_datetime(["2016-01-01T00:15", "2016-01-01T02:45", "2016-01-01T06:30", "2016-01-01T09:10",
                            "2016-01-01T13:55", "2016-01-01T17:20", "2016-01-01T20:05", "2016-01-01T23:40"])
buckets = pd.cut(synthetic.hour, bins=[-1, 3, 7, 11, 15, 19, 23], labels=["hh00_03", "hh04_07", "hh08_11", "hh12_15", "hh16_19", "hh20_23"])
hb = pd.Series(buckets).value_counts().reindex(buckets.categories).rename_axis("bucket").reset_index(name="orders")
display(hb.set_index("bucket").T)
fig, ax = plt.subplots(figsize=(7, 3.4), layout="constrained")
ax.bar(hb["bucket"].astype(str), hb["orders"], color=config.LIGHT, edgecolor=config.GREY, hatch="//")
ax.set_ylabel("Synthetic orders")
ax.set_ylim(0, 3)
ax.text(0.99, 0.95, "TEMPLATE - 8 synthetic timestamps,\nnot company data", transform=ax.transAxes, ha="right", va="top", fontsize=9, color=config.GREY)
ax.set_title("Hour-bucket template: order data hold dates only, so no hour profile exists yet")
viz.save(fig, "hour_bucket_template", NB); plt.show()

# %% [markdown]
# ## Conclusion
# The hypothesis register applies the written decision rule to the printed numbers above.

# %%
if red12 >= 0.50 and rho5 >= 0.90:
    verdict = "Supported"
elif red12 >= 0.25:
    verdict = "Partly supported"
else:
    verdict = "Rejected"
reg.record("H4", "Raw weekend-share scores are unstable for thin histories, and prior shrinkage stabilises them.",
           "Supported if variance of the shrunk (k=5) share falls >= 50% vs raw for 1-2 order households and Spearman rho >= 0.90 "
           "(raw vs shrunk) for 5+ order households; Partly if the fall is 25-50%; else Rejected.",
           "Variance ratio by order band with bootstrap CI; Spearman rank correlation; out-of-time Brier score",
           verdict, statistic=red12, effect_size=red12, effect_metric="variance reduction (1-2 orders)",
           evidence=f"variance reduction 1-2 orders {red12:.1%}; Spearman 5+ orders {rho5:.3f} (n={n5:,}); "
                    f"Brier on 2016 orders raw {brier(hf['wk_order_share']):.4f} vs k=5 {brier(hf['wk_order_share_shrunk']):.5f} vs prior only {b_prior_:.5f} (prior minus k=5 {d5:+.5f}, CI {bci['k5'][0]:+.5f} to {bci['k5'][1]:+.5f}); EB k={k_eb:.1f} beats prior by {deb:+.5f}; out-of-time best k={k_oot:.1f}",
           caveat=f"The variance criterion is met by construction: k=5 shrinkage cuts a 1-order household's variance by 1-(1/6)^2 = {mech1:.1%}. Out-of-time the k=5 share is no better than the prior alone; only k of about {k_eb:.0f}-{k_oot:.0f} beats it, by about {doot / b_prior_:.1%}.")
hyp = reg.save(); display(hyp[["hypothesis", "verdict", "evidence"]])
pd.DataFrame([r for df_ in results for r in df_.to_dict("records")]).to_csv(config.OUTPUTS / "results" / f"{NB}.csv", index=False)
b_raw, b5, beb, bprior = brier(hf["wk_order_share"]), brier(hf["wk_order_share_shrunk"]), brier((hf["weekend_orders"] + k_eb * prior) / (hf["pos_orders"] + k_eb)), brier(pd.Series(prior, index=hf.index))
mon, sat = dow.set_index("dow").loc["Mon", "index"], dow.set_index("dow").loc["Sat", "index"]
display(Markdown(f"""
**H4 (Timing): {verdict}.** For households with 1-2 positive orders the k = 5 shrunk weekend share has
{red12:.1%} less variance than the raw share, and among the {n5:,} households with 5+ orders the ranking is preserved
(Spearman rho = {rho5:.3f}), so the written rule gives **{verdict}**. That criterion is met by construction (a one-order
household loses 1-(1/6)^2 = {mech1:.1%} of its variance under k = 5), so the substantive evidence is out-of-time: against {hf['f_n'].sum():,} actual 2016 orders the raw share
scores a Brier of {b_raw:.4f}, the k = 5 share {b5:.4f}, the empirical-Bayes share (k = {k_eb:.1f}) {beb:.4f} and the prior alone
{bprior:.4f}. **The k = 5 signature share scores worse than the prior alone** ({b5:.5f} vs {bprior:.5f}; prior minus k = 5
= {d5:+.5f}, 95% bootstrap CI {bci['k5'][0]:+.5f} to {bci['k5'][1]:+.5f}, which spans 0). Only stronger shrinkage beats the prior:
the empirical-Bayes share by {deb:+.5f} (CI {bci['eb'][0]:+.5f} to {bci['eb'][1]:+.5f}) and the out-of-time optimum k = {k_oot:.1f} by {doot:+.5f}
(about {doot / bprior:.1%}; this k was tuned on the same 2016 orders, so it is optimistic). The empirical-Bayes k, fitted on
pre-cutoff data only, is the defensible choice. Shrinkage stabilises the score, but past weekend buying carries very little forward signal for
the {hf['HouseholdId'].nunique():,} households that bought again.

**Choice of k.** The beta-binomial fit gives k = {k_eb:.1f} (alpha = {a_eb:.2f}, beta = {b_eb:.2f}): households differ only weakly
in weekend propensity, so the data justify *stronger* shrinkage than k = 5. k = 5 is kept as the signature column for
continuity with the reference and Power BI; `wk_order_share_shrunk_eb` (k = {k_eb:.1f}) is the column to use for scoring.

**Weekend-leaning segment: untested.** {int(wl['households']):,} households have an EB share >= {thr:.0%}, but only {seg_n16} of them ordered
in 2016 (weekend share {seg_wk16:.1%} vs {rest_wk16:.1%} for everyone else): too few to validate a weekend-timed treatment.

**Calendar profile.** Orders fall steadily from Monday (index {mon:.2f}) to Saturday (index {sat:.2f}); weekends carry
{wk_share:.2%} of positive-value orders (reconciled exactly with Power BI; {wk_share_all:.2%} of all orders) against 28.6% of days. {peak['month_name']} is the peak month
({peak['index']:.2f}x an average day) and {low['month_name']} the trough ({low['index']:.2f}x). The holiday window holds
{hol_order_share:.1%} of orders on {hol_day_share:.1%} of days. Start season is associated with repeat buying only weakly
(Cramer's V = {chi['effect_size']:.3f}): {best['Season']} starters repeat at {best['repeat_rate']:.1%}, {worst['Season']} starters at {worst['repeat_rate']:.1%}.
"""))

# %% [markdown]
# ## Recommendations

# %%
display(Markdown(f"""
| Decision | Owner | Value at stake |
|---|---|---|
| Time mail drops and emails to arrive Sunday night to Monday morning; avoid Friday-Saturday arrival. Monday is the heaviest order day (index {mon:.2f}) and Saturday the lightest ({sat:.2f}). | Campaign operations | Timing only: no extra cost per contact. Split-test before rollout (order day is not response-to-arrival day). |
| Score weekend propensity with `wk_order_share_shrunk_eb` (k = {k_eb:.1f}), fitted on pre-cutoff data only and the only pre-specified estimate whose out-of-time Brier is below the prior's (CI of the gain spans 0); do not target on the raw share, the compound score ({both['weekend_score'].isin([0, 1]).mean():.1%} of households at exactly 0 or 1) or the k = 5 column. | CRM analytics | Avoids treating 1-order households as "pure weekend shoppers"; the gain over a flat prior is small (about {doot / bprior:.1%} of the Brier score). |
| Weekend-leaning segment (EB share >= {thr:.0%}; {int(wl['households']):,} households, ${wl['revenue']:,.0f} pre-cutoff revenue): **untested**, only {seg_n16} ordered in 2016. Run a holdout test before any weekend-timed treatment. | Campaign operations | Not quantified until tested. |
| Phase acquisition budget toward {peak['month_name']} (index {peak['index']:.2f}); start-season effects on repeat are too weak (Cramer's V = {chi['effect_size']:.3f}) to justify season-specific retention programmes. | Marketing planning | Budget phasing only. |
"""))

# %% [markdown]
#
# **Data caveats.** Order dates have no time stamp, so hour-of-day targeting cannot be tested (the hour chart is a
# template). Order date is when the order was received, not when the customer decided; mailed orders lag by postal days,
# which may push apparent weekend demand into Monday. The 2016 window used for the out-of-time check covers only
# 2016-01-01 to 2016-09-20 and only households that ordered again. Start-season repeat rates exclude households that started
# after 2015-09-20, whose 12-month window is not observable.
