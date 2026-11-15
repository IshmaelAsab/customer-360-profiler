# %% [markdown]
# # 05 Behavioural pivots: RFM, pivots, complex summaries and value concentration
#
# ## Introduction and hypotheses
# This notebook profiles households **as of the 2016-01-01 cutoff** (`signature_2016`, 144,348 households with an order
# before the cutoff) and links each profile to what happened next (the target window from 2016-01-01 to the end of the
# data on 2016-09-20: **264 days**, not a full year). It builds the RFM score, summarises the pattern 5 pivots
# (payment, channel, relative year, product group) and pattern 6 complex summaries (big orders, product diversity, ship
# delay, heavy tails, one extreme household), measures revenue concentration (Pareto), and tests one hypothesis.
#
# | ID | Area | Hypothesis | Test | Decision rule (written before the analysis) |
# |---|---|---|---|---|
# | H12 | Basket | Households buying across more product groups are worth more and repeat more. | Value and repeat by number of product groups (1, 2, 3+); Jonckheere-Terpstra if available, else Cochran-Armitage for repeat + Kruskal-Wallis for value | **Supported** if monotonic and 3+ group households have >= 1.5x revenue per household vs 1 group; **Partly supported** if one condition holds; else **Rejected** |
#
# ## Review
# Reference pattern 5 (pivoting behaviour into columns: one row per household with counts by payment type, channel,
# relative year and product group) and pattern 6 (complex summaries: largest order, diversity, service experience).
# RFM (recency, frequency, monetary) is the classic retailer segmentation; its practical test is whether the cells rank
# future value. Pareto concentration tells the board how much revenue depends on a small group of households.
#
# ## Methodology
# * **Unit:** household; inputs from `signature_2016` use only facts before 2016-01-01; targets (`target_buy`,
#   `target_revenue`) come only from the 264-day window after it.
# * **RFM scoring:** quintile scores 1-5 (5 = best) from percentile ranks with **average ranks for ties**, so equal values
#   always share a score. Recency and monetary give near-equal fifths. Frequency cannot be split into quintiles: 86% of
#   households have exactly one order, so F uses fixed, documented breaks (1, 2, 3, 4-5, 6+ orders -> F1-F5).
# * **Pareto:** households ranked by revenue; top k = ROUNDUP(20% x households) with ties at the boundary included (the
#   Power BI `Top 20% Household Revenue Share` rule). Lifetime figure reconciled to Power BI within 1e-6.
# * **Assumption gate:** revenue is heavily right-skewed (checked below), so value comparisons use Kruskal-Wallis
#   (rank-based) plus means for the business ratio; repeat uses Cochran-Armitage (ordered groups, one row per household).
# * **Effect sizes:** epsilon-squared, Spearman rho, Cohen's h, ratios. **Multiple testing:** Holm across the H12 tests and
#   across the ship-delay family.
# * **Outlier:** the household with 746 orders is flagged, not removed; key statistics are recomputed without it.

# %%
import math
import numpy as np, pandas as pd
import matplotlib.pyplot as plt
from scipy import stats as st
from c360lib import config, io, stats, viz, report
pd.set_option("display.width", 180); pd.set_option("display.max_columns", 30)
rng = np.random.default_rng(config.SEED)

s = io.layer("signature_2016")
orders = io.layer("orders")
WINDOW = int(s["target_window_days"].iloc[0])
print(f"households {len(s):,}; target window {WINDOW} days; buy rate in window {s['target_buy'].mean():.2%}; "
      f"target revenue per household ${s['target_revenue'].mean():.2f}")

# %% [markdown]
# ## Analysis
# ### 1. Heavy tails and the extreme household

# %%
cols = ["n_orders", "revenue", "aov", "max_order_value", "n_groups", "target_revenue"]
tail = pd.DataFrame({c: {"mean": s[c].mean(), "median": s[c].median(), "p90": s[c].quantile(.9), "p99": s[c].quantile(.99),
                         "max": s[c].max(), "skew": st.skew(s[c].dropna())} for c in cols}).T
display(tail.round(2))
life_orders = orders[orders["HouseholdId"] != 0].groupby("HouseholdId").size()
OUT_ID = int(s.loc[s["n_orders"].idxmax(), "HouseholdId"])  # selected on pre-cutoff orders (cutoff discipline)
assert OUT_ID == int(life_orders.idxmax())
out = s[s["HouseholdId"] == OUT_ID].iloc[0]
print(f"extreme household {OUT_ID}: {life_orders[OUT_ID]} lifetime orders; before cutoff {int(out['n_orders'])} orders, "
      f"${out['revenue']:,.2f} revenue, {int(out['n_groups'])} product groups; members at cutoff {out['members_at_cutoff']}; "
      f"target window {int(out['target_orders'])} orders / ${out['target_revenue']:,.2f}")
print(f"its share of pre-cutoff orders {out['n_orders']/s['n_orders'].sum():.2%} and revenue {out['revenue']/s['revenue'].sum():.2%}")

# %% [markdown]
# ### 2. Pareto: share of revenue from the top 20% of households

# %%
def top20_share(rev: pd.Series) -> tuple[float, int, int]:
    """Power BI rule: k = ROUNDUP(0.2 n); TOPN keeps ties at the boundary."""
    r = rev.sort_values(ascending=False).to_numpy()
    k = math.ceil(len(r) * 0.2)
    thr = r[k - 1]
    top = r[r >= thr]
    return top.sum() / r.sum(), k, len(top)

life_rev = orders[orders["HouseholdId"] != 0].groupby("HouseholdId")["TotalPrice"].sum()
ref = pd.read_csv(config.VALIDATION / "reference" / "total.csv")
pbi_share = float(ref.loc[ref["measure"] == "Top 20% Household Revenue Share", "value"].iloc[0])
life_share, life_k, life_top = top20_share(life_rev)
pre_share, pre_k, pre_top = top20_share(s["revenue"])
pre_share_wo, _, _ = top20_share(s.loc[s["HouseholdId"] != OUT_ID, "revenue"])
print(f"lifetime: {len(life_rev):,} households, k = {life_k:,} (+{life_top - life_k} boundary ties), top-20% share {life_share:.10f}; "
      f"Power BI {pbi_share:.10f}; difference {abs(life_share - pbi_share):.2e}")
assert abs(life_share - pbi_share) < 1e-6, "Pareto share does not reconcile with Power BI"
print(f"pre-cutoff (signature_2016): k = {pre_k:,} (+{pre_top - pre_k} ties), share {pre_share:.2%}; without household {OUT_ID}: {pre_share_wo:.2%}")
fut = s.sort_values("revenue", ascending=False)
top_ids = s.loc[s["revenue"] >= fut["revenue"].iloc[pre_k - 1], "HouseholdId"]
fut_share = s.loc[s["HouseholdId"].isin(top_ids), "target_revenue"].sum() / s["target_revenue"].sum()
print(f"the pre-cutoff top 20% delivered {fut_share:.2%} of revenue in the {WINDOW}-day target window")

# %%
def curve(rev):
    r = np.sort(rev.to_numpy())[::-1]
    x = np.arange(1, len(r) + 1) / len(r)
    y = np.cumsum(r) / r.sum()
    grid = np.linspace(0, 1, 101)
    return grid, np.interp(grid, np.concatenate([[0], x]), np.concatenate([[0], y]))
fig, ax = plt.subplots(figsize=(7.5, 4.6))
curves = {}
for lab, rev in [("Lifetime", life_rev), ("Before 2016 cutoff", s["revenue"])]:
    gx, gy = curve(rev)
    ax.plot(gx, gy, label=lab, lw=2)
    curves[lab] = (gx, gy)
ax.plot([0, 1], [0, 1], color=config.LIGHT, lw=1, ls=":")
ax.axvline(0.2, color=config.GREY, lw=1, ls="--")
ax.annotate(f"top 20% = {life_share:.1%} lifetime\n{pre_share:.1%} before cutoff", (0.2, life_share), xytext=(0.3, 0.45),
            fontsize=9, color=config.GREY, arrowprops={"arrowstyle": "-", "color": config.GREY})
ax.set_xlabel("Share of households (ranked by revenue)"); ax.set_ylabel("Cumulative share of revenue")
for a in (ax.xaxis, ax.yaxis):
    a.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1, decimals=0))
ax.set_xlim(0, 1); ax.set_ylim(0, 1.02)
for (lab, (gx, gy)), dy, va, col in zip(curves.items(), [0.03, -0.03], ["bottom", "top"], config.PALETTE[:2]):
    ax.text(0.62, np.interp(0.62, gx, gy) + dy, lab, color=col, fontsize=9, va=va, ha="center")
ax.set_title(f"One household in five brings {life_share:.1%} of lifetime revenue")
viz.save(fig, "pareto_curve", "05"); plt.show()

# %% [markdown]
# ### 3. RFM scores at the 2016-01-01 cutoff

# %%
def qscore(x: pd.Series, higher_is_better=True) -> pd.Series:
    pct = (x if higher_is_better else -x).rank(method="average", pct=True)
    return np.ceil(pct * 5).clip(1, 5).astype(int)

rfm = s[["HouseholdId", "recency_days", "n_orders", "revenue", "target_buy", "target_revenue", "target_orders"]].copy()
rfm["R"] = qscore(rfm["recency_days"], higher_is_better=False)
rfm["F"] = pd.cut(rfm["n_orders"], [0, 1, 2, 3, 5, np.inf], labels=[1, 2, 3, 4, 5]).astype(int)
rfm["M"] = qscore(rfm["revenue"])
rfm["RFM"] = rfm["R"].astype(str) + rfm["F"].astype(str) + rfm["M"].astype(str)
rfm["rfm_sum"] = rfm[["R", "F", "M"]].sum(axis=1)
thr_top = np.sort(rfm["revenue"].to_numpy())[::-1][pre_k - 1]
thr_mid = np.sort(rfm["revenue"].to_numpy())[::-1][math.ceil(len(rfm) * 0.5) - 1]
rfm["value_tier"] = np.select([rfm["revenue"] >= thr_top, rfm["revenue"] >= thr_mid], ["Top 20%", "Next 30%"], "Bottom 50%")
for c in ["R", "F", "M"]:
    print(c, (rfm[c].value_counts(normalize=True).sort_index() * 100).round(1).to_dict())
print("value tiers:", rfm["value_tier"].value_counts().to_dict(), f"(top threshold ${thr_top:,.2f}, middle ${thr_mid:,.2f})")
print(f"Spearman of RFM sum with target revenue: {stats.spearman(rfm['rfm_sum'], rfm['target_revenue'])['statistic']:.3f}")

# %%
grid = rfm.groupby(["R", "F"]).agg(households=("HouseholdId", "size"), buyers=("target_buy", "sum"),
                                    buy_rate=("target_buy", "mean"), target_revenue_per_hh=("target_revenue", "mean"),
                                    revenue_per_hh=("revenue", "mean"), mean_M=("M", "mean")).reset_index()
grid["target_revenue_share"] = grid["target_revenue_per_hh"] * grid["households"] / rfm["target_revenue"].sum()
grid["household_share"] = grid["households"] / len(rfm)
display(grid.round(4))
best = grid.sort_values("buy_rate", ascending=False).head(5)
print("top 5 R x F cells by buy rate:"); display(best[["R", "F", "households", "buy_rate", "target_revenue_per_hh"]].round(4))
r5 = rfm[(rfm["R"] == 5) & (rfm["F"] >= 2)]
print(f"R5 and F2+: {len(r5):,} households ({len(r5)/len(rfm):.1%}) give {r5['target_revenue'].sum()/rfm['target_revenue'].sum():.1%} of target-window revenue; "
      f"buy rate {r5['target_buy'].mean():.1%} vs {rfm['target_buy'].mean():.1%} overall")
low = rfm[rfm["R"] <= 2]
print(f"R1-R2: {len(low):,} households ({len(low)/len(rfm):.1%}), buy rate {low['target_buy'].mean():.2%}, target revenue share {low['target_revenue'].sum()/rfm['target_revenue'].sum():.1%}")

# %%
hm = grid.pivot(index="R", columns="F", values="buy_rate").sort_index(ascending=False)
hn = grid.pivot(index="R", columns="F", values="households").sort_index(ascending=False)
fig, ax = plt.subplots(figsize=(8, 4.6))
im = ax.imshow(hm.to_numpy(), cmap="Blues", vmin=0, vmax=0.25, aspect="auto")
for i in range(hm.shape[0]):
    for j in range(hm.shape[1]):
        v, n = hm.iat[i, j], hn.iat[i, j]
        if pd.notna(v):
            ax.text(j, i, f"{v:.1%}\nn={int(n):,}", ha="center", va="center", fontsize=8, color="white" if v > 0.15 else config.GREY)
ax.set_xticks(range(5), ["F1\n1 order", "F2\n2", "F3\n3", "F4\n4-5", "F5\n6+"])
ax.set_yticks(range(5), [f"R{r}" for r in hm.index])
ax.set_xlabel("Frequency score (orders before cutoff)"); ax.set_ylabel("Recency score (5 = most recent)")
cb = fig.colorbar(im, ax=ax, ticks=[0, 0.05, 0.1, 0.15, 0.2, 0.25], format=plt.matplotlib.ticker.PercentFormatter(1, decimals=0))
cb.ax.set_title("Buy", fontsize=8)
ax.set_title(f"Recent, frequent households buy most in the {WINDOW}-day window")
fig.tight_layout()
viz.save(fig, "rfm_buy_rate_grid", "05"); plt.show()

# %% [markdown]
# ### 4. Pattern 5 pivots: payment, channel, relative year, product group

# %%
fam_map = {"pt_": "Payment type", "ca_": "Campaign channel", "yr_": "Relative year", "orders_with_": "Product group"}
rows = []
for pre, fam in fam_map.items():
    for c in [c for c in s.columns if c.startswith(pre)]:
        has = s[c] > 0
        rows.append({"family": fam, "column": c, "level": c[len(pre):], "households_with": int(has.sum()), "share_with": has.mean(),
                     "mean_count": s[c].mean(), "buy_rate_with": s.loc[has, "target_buy"].mean(),
                     "buy_rate_without": s.loc[~has, "target_buy"].mean(),
                     "target_revenue_per_hh_with": s.loc[has, "target_revenue"].mean()})
piv = pd.DataFrame(rows)
piv["lift"] = piv["buy_rate_with"] / s["target_buy"].mean()
display(piv.round(4))

# %%
pg = piv[piv["family"] == "Product group"].sort_values("buy_rate_with")
yr = piv[piv["family"] == "Relative year"].copy()
yr["k"] = yr["level"].str.replace("_plus", "").astype(int); yr = yr.sort_values("k")
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharex=True)
ax = axes[0]
ax.barh(pg["level"].str.title(), pg["buy_rate_with"], color=config.PALETTE[0])
for y, (v, n) in enumerate(zip(pg["buy_rate_with"], pg["households_with"])):
    ax.text(max(v, s["target_buy"].mean()) + 0.001, y, f"{v:.1%} (n={n:,})", va="center", fontsize=8.5, color=config.GREY)
ax.axvline(s["target_buy"].mean(), color=config.GREY, ls="--", lw=1)
ax.set_title("Households that bought the group"); ax.set_xlabel(f"Buy rate in {WINDOW}-day window")
ax = axes[1]
lbl = {1: "2015", 2: "2014", 3: "2013", 4: "2012", 5: "2011", 6: "2010", 7: "2009"}
ax.barh([lbl[k] for k in yr["k"]][::-1], yr["buy_rate_with"].to_numpy()[::-1], color=config.PALETTE[2])
for y, (v, n) in enumerate(zip(yr["buy_rate_with"].to_numpy()[::-1], yr["households_with"].to_numpy()[::-1])):
    ax.text(max(v, s["target_buy"].mean()) + 0.001, y, f"{v:.1%} (n={n:,})", va="center", fontsize=8.5, color=config.GREY)
ax.axvline(s["target_buy"].mean(), color=config.GREY, ls="--", lw=1)
ax.set_title("Households that ordered in the year"); ax.set_xlabel(f"Buy rate in {WINDOW}-day window")
axes[0].set_xlim(0, 0.05); axes[0].set_xticks([0, 0.01, 0.02, 0.03, 0.04, 0.05]); axes[0].xaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1, decimals=0))
fig.suptitle("A 2015 order more than doubles the buy rate; Other, calendar, freebie and game buyers lead the groups", fontweight="bold", y=0.99)
fig.tight_layout()
viz.save(fig, "pivot_buy_rates", "05"); plt.show()

# %% [markdown]
# ### 5. Pattern 6 complex summaries: big orders, diversity, ship delay

# %%
cs = pd.DataFrame({
    "households with an order > $200": [(s["n_orders_gt200"] > 0).mean(), s.loc[s["n_orders_gt200"] > 0, "target_buy"].mean(), s.loc[s["n_orders_gt200"] == 0, "target_buy"].mean()],
    "households with 3+ products on one order": [(s["max_products_per_order"] >= 3).mean(), s.loc[s["max_products_per_order"] >= 3, "target_buy"].mean(), s.loc[s["max_products_per_order"] < 3, "target_buy"].mean()],
    "households with an order shipped > 7 days": [(s["n_orders_ship_gt7"] > 0).mean(), s.loc[s["n_orders_ship_gt7"] > 0, "target_buy"].mean(), s.loc[s["n_orders_ship_gt7"] == 0, "target_buy"].mean()],
}, index=["share", "buy_rate_with", "buy_rate_without"]).T
display(cs.round(4))
print(f"households with no line shipped before the cutoff (no product group / ship delay): {(s['n_groups'] == 0).sum():,}")

# %%
SD_BANDS = ["0-3 days", "4-7 days", "8-14 days", "15-30 days", "31+ days"]
sd = s[s["mean_ship_delay"].notna() & (s["mean_ship_delay"] >= 0)].copy()
sd["delay_band"] = pd.cut(sd["mean_ship_delay"], [-0.1, 3, 7, 14, 30, np.inf], labels=SD_BANDS)
sd["recent"] = sd["yr_1"] > 0
def sd_table(d):
    t = d.groupby("delay_band", observed=False).agg(households=("target_buy", "size"), buyers=("target_buy", "sum"))
    t["buy_rate"] = t["buyers"] / t["households"]
    return t
sdt = sd_table(sd); sdr = sd_table(sd[sd["recent"]])
display(pd.concat({"all": sdt, "ordered in 2015": sdr}, axis=1).round(4))
sd_tests = {"all": stats.cochran_armitage(sdt["buyers"], sdt["households"]), "ordered in 2015": stats.cochran_armitage(sdr["buyers"], sdr["households"])}
sd_rho = stats.spearman(sd["mean_ship_delay"], sd["target_buy"])
sd_p = stats.holm([v["p_value"] for v in sd_tests.values()])
for (k, v), ph in zip(sd_tests.items(), sd_p):
    print(f"ship delay trend ({k}): z = {v['statistic']:.2f}, p_holm = {ph:.2e}")
fast, slow = sdr.loc["0-3 days", "buy_rate"], sdr.loc[["8-14 days", "15-30 days", "31+ days"], "buyers"].sum() / sdr.loc[["8-14 days", "15-30 days", "31+ days"], "households"].sum()
print(f"2015 buyers: 0-3 day mean delay buy rate {fast:.2%} vs over 7 days {slow:.2%} (Cohen's h {stats.cohen_h(fast, slow):.3f}); "
      f"Spearman rho (all) {sd_rho['statistic']:.3f}")
rec = sd[sd["recent"]]
le30, gt30 = rec.loc[rec["mean_ship_delay"] <= 30, "target_buy"], rec.loc[rec["mean_ship_delay"] > 30, "target_buy"]
from statsmodels.stats.proportion import proportions_ztest
z30, p30 = proportions_ztest([gt30.sum(), le30.sum()], [len(gt30), len(le30)])
extra30 = (le30.mean() - gt30.mean()) * len(gt30)
print(f"2015 buyers: mean delay <= 30 days buy rate {le30.mean():.2%} (n={len(le30):,}) vs > 30 days {gt30.mean():.2%} (n={len(gt30):,}); "
      f"Cohen's h {stats.cohen_h(gt30.mean(), le30.mean()):.3f}, z = {z30:.2f}, p = {p30:.2e}")
sd_p3 = stats.holm([v["p_value"] for v in sd_tests.values()] + [p30])
print(f"EXPLORATORY (30-day cut chosen after viewing the bands): unadjusted p = {p30:.2e}, Holm p within the 3-test ship-delay family = {sd_p3[2]:.2e}")
print(f"share of 2015 buyers with mean delay over 30 days: {len(gt30)/len(rec):.1%}; extra buyers if they matched the <= 30 day rate: {extra30:.0f} per {WINDOW}-day window")

# %%
fig, ax = plt.subplots(figsize=(8, 4.2))
x = np.arange(len(SD_BANDS))
ax.plot(x, sdt["buy_rate"], marker="o", lw=2, label="All households")
ax.plot(x, sdr["buy_rate"], marker="o", lw=2, label="Ordered in 2015")
ax.set_xticks(x, SD_BANDS); ax.set_xlim(-0.3, len(SD_BANDS) + 0.6)
ax.yaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1, decimals=0)); ax.set_ylim(0, None)
ax.set_xlabel("Mean ship delay of the household's orders (before cutoff)"); ax.set_ylabel(f"Buy rate in {WINDOW}-day window")
viz.label_lines(ax, fmt="{:.1%}")
ax.set_title("Among 2015 buyers, households averaging 31+ day shipping buy least")
viz.save(fig, "buy_rate_by_ship_delay", "05"); plt.show()

# %% [markdown]
# ### 6. H12: product-group breadth vs value and repeat

# %%
h = s[s["n_groups"] >= 1].copy()
h["groups"] = pd.cut(h["n_groups"], [0, 1, 2, np.inf], labels=["1", "2", "3+"])
h["repeat_before"] = (h["n_orders"] >= 2).astype(int)
def h12_table(d):
    t = d.groupby("groups", observed=False).agg(households=("target_buy", "size"), revenue_per_hh=("revenue", "mean"),
                                                median_revenue=("revenue", "median"), buyers=("target_buy", "sum"),
                                                buy_rate=("target_buy", "mean"), target_revenue_per_hh=("target_revenue", "mean"),
                                                repeat_before=("repeat_before", "mean"))
    return t
gt = h12_table(h)
display(gt.round(4))
try:
    from scipy.stats import jonckheere_terpstra  # not in scipy at the time of writing
    jt_available = True
except ImportError:
    jt_available = False
print("Jonckheere-Terpstra available:", jt_available, "-> Cochran-Armitage (repeat) + Kruskal-Wallis (value)")
ca12 = stats.cochran_armitage(gt["buyers"].to_numpy(), gt["households"].to_numpy())
kw12 = stats.kruskal([h.loc[h["groups"] == g, "revenue"].to_numpy() for g in gt.index])
rho12 = stats.spearman(h["n_groups"], h["revenue"])
p12 = stats.holm([ca12["p_value"], kw12["p_value"]])
ratio12 = gt.loc["3+", "revenue_per_hh"] / gt.loc["1", "revenue_per_hh"]
ratio12_fut = gt.loc["3+", "target_revenue_per_hh"] / gt.loc["1", "target_revenue_per_hh"]
h_buy = stats.cohen_h(gt.loc["3+", "buy_rate"], gt.loc["1", "buy_rate"])
mono = bool(np.all(np.diff(gt["revenue_per_hh"]) > 0) and np.all(np.diff(gt["buy_rate"]) > 0))
lo, hi = [stats.bootstrap_ci(h.loc[h["groups"] == g, "revenue"].to_numpy(), n=1000, seed=config.SEED) for g in ["1", "3+"]]
print(f"Cochran-Armitage (buy in window) z = {ca12['statistic']:.2f}, p_holm = {p12[0]:.2e}; Cohen's h 3+ vs 1 = {h_buy:.3f}")
print(f"Kruskal-Wallis (revenue) H = {kw12['statistic']:.0f}, p_holm = {p12[1]:.2e}, epsilon2 = {kw12['effect_size']:.4f}; Spearman rho = {rho12['statistic']:.3f}")
print(f"revenue per household 3+ / 1 = {ratio12:.2f} (95% bootstrap CIs of the means: 1 group {lo[0]:.2f}-{lo[1]:.2f}, 3+ {hi[0]:.2f}-{hi[1]:.2f}); "
      f"target-window revenue ratio {ratio12_fut:.2f}; monotonic = {mono}")

# %%
# sensitivity 1: breadth is partly a by-product of more orders -> single-order households only
one = h[h["n_orders"] == 1]
g1 = h12_table(one)
print("single-order households only:"); display(g1.round(4))
r_one = g1.loc["3+", "revenue_per_hh"] / g1.loc["1", "revenue_per_hh"]
print(f"single-order 3+ / 1 revenue ratio {r_one:.2f}; buy rate {g1.loc['1', 'buy_rate']:.2%} -> {g1.loc['3+', 'buy_rate']:.2%}")
# sensitivity 2: influence of the extreme household
h_wo = h[h["HouseholdId"] != OUT_ID]
gt_wo = h12_table(h_wo)
ratio12_wo = gt_wo.loc["3+", "revenue_per_hh"] / gt_wo.loc["1", "revenue_per_hh"]
infl = pd.DataFrame({
    "with": [s["revenue"].mean(), s["n_orders"].mean(), s["revenue"].std(), pre_share, ratio12, stats.spearman(s["n_orders"], s["revenue"])["statistic"]],
    "without": [s.loc[s["HouseholdId"] != OUT_ID, "revenue"].mean(), s.loc[s["HouseholdId"] != OUT_ID, "n_orders"].mean(),
                s.loc[s["HouseholdId"] != OUT_ID, "revenue"].std(), pre_share_wo, ratio12_wo,
                stats.spearman(s.loc[s["HouseholdId"] != OUT_ID, "n_orders"], s.loc[s["HouseholdId"] != OUT_ID, "revenue"])["statistic"]]},
    index=["mean revenue", "mean orders", "sd revenue", "top-20% share (pre-cutoff)", "H12 revenue ratio 3+/1", "Spearman orders~revenue"])
infl["change_pct"] = (infl["without"] / infl["with"] - 1) * 100
display(infl.round(5))

# %%
fig, axes = plt.subplots(1, 2, figsize=(10, 4))
x = np.arange(3)
ax = axes[0]
ax.bar(x, gt["revenue_per_hh"], color=config.PALETTE[0])
for i, v in enumerate(gt["revenue_per_hh"]):
    ax.text(i, v + 3, f"${v:,.0f}", ha="center", fontsize=9, color=config.GREY)
ax.set_xticks(x, ["1 group", "2 groups", "3+ groups"]); ax.set_ylabel("Revenue per household before cutoff ($)")
ax.set_title(f"Revenue per household: {ratio12:.1f}x for 3+ groups")
ax = axes[1]
ax.bar(x, gt["buy_rate"], color=config.PALETTE[2])
for i, v in enumerate(gt["buy_rate"]):
    ax.text(i, v + 0.001, f"{v:.1%}", ha="center", fontsize=9, color=config.GREY)
ax.set_xticks(x, ["1 group", "2 groups", "3+ groups"]); ax.set_ylabel(f"Buy rate in {WINDOW}-day window")
ax.yaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1, decimals=1))
ax.set_title(f"Buy rate rises {gt.loc['3+', 'buy_rate'] / gt.loc['1', 'buy_rate']:.1f}x from 1 to 3+ groups")
fig.tight_layout()
viz.save(fig, "value_repeat_by_groups", "05"); plt.show()

# %% [markdown]
# ### 7. Decision numbers: protect, cross-sell, service

# %%
top = rfm["value_tier"] == "Top 20%"
print(f"Top 20% tier: {top.sum():,} households, {rfm.loc[top, 'revenue'].sum()/rfm['revenue'].sum():.1%} of pre-cutoff revenue, "
      f"buy rate {rfm.loc[top, 'target_buy'].mean():.2%} vs {rfm.loc[~top, 'target_buy'].mean():.2%}; "
      f"${rfm.loc[top, 'target_revenue'].sum():,.0f} of ${rfm['target_revenue'].sum():,.0f} target-window revenue ({fut_share:.1%})")
top_lapsing = top & (rfm["R"] <= 2)
print(f"Top 20% households with R1-R2 (last order at least {int(rfm.loc[rfm['R'] <= 2, 'recency_days'].min())} days before the cutoff): {top_lapsing.sum():,}; "
      f"target-window revenue ${rfm.loc[top_lapsing, 'target_revenue'].sum():,.0f} ({rfm.loc[top_lapsing, 'target_revenue'].sum()/rfm['target_revenue'].sum():.1%}), "
      f"buy rate {rfm.loc[top_lapsing, 'target_buy'].mean():.2%}")
one_g = gt.loc["1"]
extra_x = (gt.loc["2", "buy_rate"] - one_g["buy_rate"]) * one_g["households"] * 0.10
print(f"cross-sell: if 10% of the {int(one_g['households']):,} one-group households bought a second group and took the 2-group buy rate, "
      f"+{extra_x:.0f} buyers per {WINDOW}-day window (associational upper bound, not a causal lift)")
xs = piv[piv["family"] == "Product group"].sort_values("lift", ascending=False)[["level", "households_with", "buy_rate_with", "lift"]]
display(xs.round(3))

# %% [markdown]
# ### 8. Exports and hypothesis register

# %%
hh_out = rfm[["HouseholdId", "R", "F", "M", "RFM", "rfm_sum", "value_tier", "recency_days", "n_orders", "revenue"]].copy()
hh_out["is_outlier_household"] = hh_out["HouseholdId"] == OUT_ID
print(io.export_csv(hh_out, "05_household_rfm"))
grid_out = grid.copy(); grid_out["target_window_days"] = WINDOW
print(io.export_csv(grid_out, "05_rfm_grid"))

rr = lambda *a, **k: report.results_rows(*a, **k).astype({c: float for c in ["x", "lower", "upper", "n"]})
g_r = grid.assign(item=lambda d: "R" + d["R"].astype(str), series=lambda d: "F" + d["F"].astype(str))
pc = []
for lab, rev, srt in [("Lifetime", life_rev, 0), ("Before 2016 cutoff", s["revenue"], 1)]:
    gx, gy = curve(rev)
    pc.append(pd.DataFrame({"item": [f"{v:.0%}" for v in gx], "x": gx, "value": gy, "series": lab, "ss": srt, "isort": range(len(gx))}))
pc = pd.concat(pc, ignore_index=True)
gt_r = gt.reset_index().assign(sort=range(3), lab=lambda d: d["groups"].astype(str) + " groups")
sd_r = pd.concat([sdt.reset_index().assign(series="All households", ss=0, sort=range(5)), sdr.reset_index().assign(series="Ordered in 2015", ss=1, sort=range(5))], ignore_index=True)
piv_r = piv.assign(sort=range(len(piv)))
res = pd.concat([
    rr("rfm_grid_buy_rate", g_r, "item", "buy_rate", series="series", n="households", item_sort="R", series_sort="F"),
    rr("rfm_grid_target_revenue", g_r, "item", "target_revenue_per_hh", series="series", n="households", item_sort="R", series_sort="F"),
    rr("pareto_curve", pc, "item", "value", series="series", x="x", item_sort="isort", series_sort="ss"),
    rr("pivot_buy_rate", piv_r, "level", "buy_rate_with", series="family", n="households_with", item_sort="sort"),
    rr("value_by_groups", gt_r, "lab", "revenue_per_hh", n="households", item_sort="sort"),
    rr("buy_rate_by_groups", gt_r, "lab", "buy_rate", n="households", item_sort="sort"),
    rr("buy_rate_by_ship_delay", sd_r, "delay_band", "buy_rate", series="series", n="households", item_sort="sort", series_sort="ss"),
], ignore_index=True)
res.to_csv(config.OUTPUTS / "results" / "05.csv", index=False)
print(f"results rows: {len(res)}")

# %%
reg = report.Register("05")
c_mono, c_ratio = mono and p12[0] < 0.05 and p12[1] < 0.05, ratio12 >= 1.5
v12 = "Supported" if c_mono and c_ratio else ("Partly supported" if c_mono or c_ratio else "Rejected")
reg.record("H12", "Households buying across more product groups are worth more and repeat more.",
           "Supported if monotonic and 3+ group households have >= 1.5x revenue per household vs 1 group; Partly if one condition holds; else Rejected",
           "Cochran-Armitage (buy in target window; statistic/p/p_holm recorded) + Kruskal-Wallis (revenue before cutoff; in evidence), groups 1 / 2 / 3+", v12,
           statistic=ca12["statistic"], p_value=ca12["p_value"], p_holm=p12[0], effect_size=ratio12, effect_metric="revenue per household ratio 3+ / 1",
           evidence=(f"Revenue/hh ${gt.loc['1','revenue_per_hh']:.2f} / ${gt.loc['2','revenue_per_hh']:.2f} / ${gt.loc['3+','revenue_per_hh']:.2f}; "
                     f"buy rate {gt.loc['1','buy_rate']:.2%} / {gt.loc['2','buy_rate']:.2%} / {gt.loc['3+','buy_rate']:.2%}; KW H {kw12['statistic']:.0f}, p_holm < 1e-300 (underflow), epsilon2 {kw12['effect_size']:.3f}; "
                     f"target-window revenue ratio 3+/1 {ratio12_fut:.2f}"),
           caveat=(f"Breadth grows with order count; among single-order households the ratio is {r_one:.2f} and target-window revenue/hh is not monotonic "
                   f"(${g1.loc['1','target_revenue_per_hh']:.2f} / ${g1.loc['2','target_revenue_per_hh']:.2f} / ${g1.loc['3+','target_revenue_per_hh']:.2f}). Target window is {WINDOW} days."))
hyp = reg.save(); display(hyp[["hypothesis", "verdict", "statistic", "p_holm", "effect_size", "evidence"]])
print(f"H12: {v12}; ratio {ratio12:.2f}; monotonic {mono}")

# %% [markdown]
# ## Conclusion
# **Value concentration.** The top 20% of households (ROUNDUP rule, boundary ties included) bring **74.76% of lifetime
# revenue**, matching Power BI to 1.1e-16; before the 2016 cutoff the figure is 73.89%. The pre-cutoff top 20% (28,886
# households, revenue >= $80.95) then delivered 62.95% of target-window revenue ($168,404 of $267,536) and bought at
# 2.82% against 1.18% for everyone else.
#
# **RFM.** R and M split into exact fifths; F uses fixed breaks because 86.1% of households have one order. Buy rate in
# the 264-day window climbs from 0.6% (R1 F1) to 18.0% (R5 F5). R5 households with 2+ orders (6,213 households, 4.3%) give
# 22.9% of target-window revenue at a 7.6% buy rate; R1-R2 (40.0% of households) buy at 0.78%.
#
# **Pivots and complex summaries.** A 2015 order is the strongest pivot signal (3.42% buy rate vs 1.06% without).
# Calendar (2.97%), freebie (2.84%) and game (2.56%) buyers out-buy book buyers (1.54%); the small OTHER group (n 4,219) is highest at 3.34% (lift 2.22). Households with an
# order over $200 buy at 3.11% (vs 1.40%) and with 3+ products on one order at 3.22% (vs 1.29%). Ship delay: across all
# households the trend is weakly negative (z -3.73) but it is confounded by era; among 2015 buyers the rate is not flat (0-3 days
# 2.95%, 4-30 days 4.23-4.50%) and is lowest above 30 days. An **exploratory, post-hoc** split at 30 days gives 3.53% vs 1.91%
# (Cohen's h -0.10; unadjusted p 3.7e-4, Holm p 7.3e-4 within the three-test ship-delay family).
#
# **Heavy tails and the outlier.** Revenue skew 14.2, orders skew 302. Household 19885296 has 746 lifetime orders (688
# before the cutoff, 0.39% of orders) but only $4,955.71 of revenue (0.04%); removing it changes mean revenue by -0.04%,
# the pre-cutoff Pareto share by -0.01 pp and the H12 ratio by -0.44%. It is flagged in `05_household_rfm.csv`, not removed.
#
# | ID | Verdict | Key numbers |
# |---|---|---|
# | H12 | **Supported** | Revenue per household $71.51 / $96.76 / $188.28 for 1 / 2 / 3+ groups (**ratio 2.63**, bootstrap CIs of the means do not overlap); buy rate 1.10% / 2.25% / 5.83%, both monotonic. Forward-looking target-window revenue per household rises 4.91x (3+ vs 1). Cochran-Armitage z 28.76, Kruskal-Wallis H 14,116 (epsilon-squared 0.098), both p_holm < 1e-180; Spearman rho 0.30. Jonckheere-Terpstra is not available in scipy, so the fallback tests were used. Among single-order households the ratio is still 1.61 and the buy rate 0.98% -> 2.20%, but target-window revenue per household is not monotonic ($1.16 / $1.59 / $1.31). |
#
# ## Recommendations
# | Decision | Owner | Value at stake |
# |---|---|---|
# | Protect the top 20% value tier: service priority and a retention contact for the 9,226 top-tier households with R1-R2 (no order for 1,069+ days) | CRM director | The tier delivers 62.95% of next-period revenue ($168,404 in 264 days); the 9,226 lapsing households themselves delivered $30,202 of target-window revenue (11.3%) at a 1.28% buy rate |
# | Target RFM cells R4-R5 with F2+ first; suppress mailings to R1-R2 F1 | Direct marketing | R5 F5 buys at 18.0% vs 0.6% for R1 F1; R1-R2 is 40% of the file but buys at 0.78% |
# | Cross-sell a second product group, prioritising calendars, freebies and games (and testing the OTHER group), which have the highest buy rates among product groups | Merchandising | Moving 10% of the 111,378 one-group households to the two-group buy rate is worth about +127 buyers per 264 days (associational upper bound: two-group households also had more prior orders) |
# | Test a candidate service threshold of a 30-day average ship delay (exploratory, observational, era-confounded) before adopting it as a target | Operations | 6.4% of 2015 buyers exceed it and buy at 1.91% vs 3.53%; if the gap were causal, about 28 buyers per 264 days |
#
# ## Data caveats
# The target window is 264 days (2016-01-01 to 2016-09-20), so buy rates and target revenue understate a full year and
# are low (1.51% overall). Product-group breadth grows with order count, so H12 is partly mechanical; the single-order
# check shows the association survives but is smaller. 226 households have no line shipped before the cutoff and are
# outside H12. Ship-delay results are observational and era-confounded; among 2015 buyers, 0-3 day households buy less
# than 4-30 day households, so speed alone is not the driver. Shipping features use only lines with ShipDate < cutoff, so December 2015 lines that
# shipped late are dropped, which biases mean delay downward for the 2015 group. Value-at-stake figures are associations, not causal lifts.
