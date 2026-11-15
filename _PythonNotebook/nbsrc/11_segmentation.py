# %% [markdown]
# # 11 Segmentation: do pivoted behaviour signatures form distinct household segments?
#
# ## Introduction and hypotheses
# Reference pattern 5 pivots repetitive transaction history (payment type, campaign channel, relative year, product group)
# into wide signature columns and then asks what higher-order segments emerge. The board question is practical: can the
# 144,348 households known at the 2016-01-01 cutoff be grouped into a handful of named segments whose value differs
# enough to justify different treatment (techniques T09 segmentation, T13 profiling)?
#
# | ID | Area | Hypothesis | Decision rule |
# |---|---|---|---|
# | H10 | Behaviour | Pivoted behaviour signatures form distinct household segments with different value | Supported if silhouette >= 0.20 and revenue per household differs between segments (Kruskal-Wallis epsilon-squared >= 0.06); Partly supported if one holds; else Rejected |
#
# ## Review
# Pattern 5 builds payment, channel, relative-year and product-group pivots, shown in both line-count and order-presence
# form, and proposes standardisation plus k-means on the merged matrix, then reading the cluster centres to see which
# pivots drive the differences. Practical relevance: a segment label that is stable, nameable and value-ranked can be
# carried into Power BI as a slicer (`11_household_segments.csv`) and used to set contact and offer rules per segment.
# The caveat for this data is sparsity: 86% of households have one order, so most pivot columns are 0/1 indicators
# and clustering separates "which single order" more than "which kind of customer".
#
# ## Methodology
# * **Unit:** household at the 2016-01-01 cutoff (`signature_2016`, inputs strictly before the cutoff).
# * **Transforms (31 features):** payment-type and channel shares of orders (counts / orders); relative-year counts as
#   log1p; product-group order-presence shares; log1p of revenue, average order value, orders, recency days and tenure
#   days. All features are standardised (z-scores) so no unit dominates.
# * **Model:** k-means (k-means++, 10 starts, seed 42) for k = 3..8. k is chosen by silhouette on a deterministic
#   20,000-household sample (seed 42), subject to an interpretability gate: the smallest segment must hold >= 2% of
#   households. Segments are named from their centres by a written rule (dominant relative year + strongest
#   non-year trait + value flag).
# * **Value test:** revenue per household (pre-cutoff) across segments. Assumption gate: ANOVA needs roughly normal,
#   equal-variance groups; revenue is heavily skewed, so if skewness > 1 or Levene rejects, the robust Kruskal-Wallis
#   test is used with epsilon-squared as the effect size. Follow-ups: each segment vs the rest (Mann-Whitney U,
#   rank-biserial effect), Holm-corrected. The 2016 target buy rate (264-day window) is profiled, not tested.

# %%
import numpy as np, pandas as pd, matplotlib.pyplot as plt
from IPython.display import Markdown
from scipy import stats as st
from sklearn.preprocessing import StandardScaler
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from c360lib import config, io, viz, report, stats
pd.set_option("display.width", 180); pd.set_option("display.max_columns", 30)
reg = report.Register("11")
sig = io.layer("signature_2016")
print(f"{len(sig):,} households; single-order share {(sig['n_orders'] == 1).mean():.1%}")

# %% [markdown]
# ## Analysis
# ### 1. Pivoted behaviour matrix

# %%
n = sig["n_orders"].astype(float)
X = pd.DataFrame(index=sig.index)
PT = [c for c in sig.columns if c.startswith("pt_")]
CA = [c for c in sig.columns if c.startswith("ca_")]
YR = [c for c in sig.columns if c.startswith("yr_")]
GR = [c for c in sig.columns if c.startswith("orders_with_")]
for c in PT + CA + GR:
    X[c + "_share"] = sig[c] / n
for c in YR:
    X["log_" + c] = np.log1p(sig[c])
X["log_revenue"] = np.log1p(sig["revenue"])
X["log_aov"] = np.log1p(sig["aov"])
X["log_orders"] = np.log1p(n)
X["log_recency"] = np.log1p(sig["recency_days"])
X["log_tenure"] = np.log1p(sig["tenure_days"])
assert X.notna().all().all()
Z = StandardScaler().fit_transform(X)
print(X.shape)
display(X.describe().T[["mean", "std", "min", "max"]].round(3))

# %% [markdown]
# ### 2. Choosing k: silhouette (20k deterministic sample) and segment-size gate

# %%
rng = np.random.default_rng(config.SEED)
sample = rng.choice(len(Z), 20_000, replace=False)
fits, rows = {}, []
for k in range(3, 9):
    km = KMeans(n_clusters=k, n_init=10, random_state=config.SEED).fit(Z)
    fits[k] = km
    sizes = np.bincount(km.labels_)
    rows.append({"k": k, "silhouette": silhouette_score(Z[sample], km.labels_[sample]),
                 "inertia": km.inertia_, "smallest_share": sizes.min() / len(Z)})
ksel = pd.DataFrame(rows)
ksel["size_gate_ok"] = ksel["smallest_share"] >= 0.02
display(ksel.round(4))
K = int(ksel.loc[ksel["size_gate_ok"], :].sort_values("silhouette", ascending=False)["k"].iloc[0])
SIL = float(ksel.loc[ksel["k"] == K, "silhouette"].iloc[0])
print(f"chosen k = {K}, silhouette = {SIL:.3f}")

# sensitivity: does a larger k (outside the planned 3-8 range) give a passing solution?
ext = []
for k in [9, 10, 12, 14, 16]:
    kmx = KMeans(n_clusters=k, n_init=10, random_state=config.SEED).fit(Z)
    ext.append({"k": k, "silhouette": silhouette_score(Z[sample], kmx.labels_[sample]), "smallest_share": np.bincount(kmx.labels_).min() / len(Z)})
ext = pd.DataFrame(ext); ext["size_gate_ok"] = ext["smallest_share"] >= 0.02
ext_pass = ext[ext["size_gate_ok"] & (ext["silhouette"] > SIL)]
display(ext.round(4))
print("extended k that beat the chosen silhouette and pass the size gate:", ext_pass["k"].tolist())

# %%
fig, ax = plt.subplots(figsize=(7, 3.8))
ax.plot(ksel["k"], ksel["silhouette"], marker="o", color=config.PALETTE[0], label="Silhouette")
ax.axhline(0.20, color=config.ALERT, ls="--", lw=1)
ax.text(3, 0.203, "H10 threshold 0.20", color=config.ALERT, fontsize=9, va="bottom")
ax.scatter([K], [SIL], s=90, facecolors="none", edgecolors=config.GREY, zorder=3)
ax.annotate(f"chosen k = {K} ({SIL:.3f})", (K, SIL), xytext=(-12, 12), textcoords="offset points", ha="right", fontsize=9, color=config.GREY)
ax.set_ylim(0, 0.25); ax.set_xlabel("Number of segments (k)"); ax.set_ylabel("Silhouette (20k sample)")
ax.set_title(f"Best silhouette {SIL:.3f} at k = {K}: below the 0.20 bar, segments overlap" if SIL < 0.20 else f"Best silhouette {SIL:.3f} at k = {K} clears the 0.20 bar")
viz.save(fig, "silhouette_by_k", "11"); plt.show()

# %% [markdown]
# ### 3. Naming segments from their centres
# Rule: (a) a segment whose value centre (log revenue) is below -1.5 SD is named by its value ("Zero-value"); (b) every
# other segment is named by its dominant order year (the relative-year pivot with the highest centre: `yr_k` = year
# 2016 - k) and (c) its strongest non-year trait with a centre >= +0.4 SD, if any.

# %%
km = fits[K]
lab = km.labels_
centres = pd.DataFrame(km.cluster_centers_, columns=X.columns)
TRAIT = {"pt_db_share": "debit card", "pt_other_share": "other payment", "pt_ae_share": "Amex", "pt_mc_share": "MasterCard",
         "pt_vi_share": "Visa", "ca_ad_share": "ad channel", "ca_web_share": "web channel", "ca_partner_share": "partner channel",
         "ca_mail_share": "mail channel", "ca_insert_email_share": "insert/email", "ca_other_share": "other channel",
         "orders_with_apparel_share": "apparel", "orders_with_artwork_share": "artwork", "orders_with_book_share": "books",
         "orders_with_calendar_share": "calendars", "orders_with_freebie_share": "freebies", "orders_with_game_share": "games",
         "orders_with_occasion_share": "occasion", "orders_with_other_share": "other products", "log_orders": "repeat"}
YEARS = {"log_yr_1": "2015", "log_yr_2": "2014", "log_yr_3": "2013", "log_yr_4": "2012", "log_yr_5": "2011",
         "log_yr_6": "2010", "log_yr_7_plus": "2009 or earlier"}

def name_segment(c: pd.Series) -> str:
    traits = c[[k for k in TRAIT if k in c.index]].sort_values(ascending=False)
    top = [TRAIT[k] for k, v in traits.items() if v >= 0.4][:1]
    if c["log_revenue"] < -1.5:
        return "Zero-value " + (top[0] if top else "orders")
    yr = YEARS[c[list(YEARS)].idxmax()]
    return f"{yr} buyers" + (f", {top[0]}" if top else "")

names = {i: name_segment(centres.loc[i]) for i in centres.index}
assert len(set(names.values())) == len(names), names
sig["Segment"] = pd.Series(lab).map(names).values
display(pd.DataFrame({"segment": names}).join(centres.round(2)).set_index("segment").T)

# %% [markdown]
# ### 4. Segment profile: size, revenue share, revenue per household, 2016 target buy rate

# %%
prof = sig.groupby("Segment").agg(households=("HouseholdId", "size"), revenue=("revenue", "sum"),
                                  revenue_per_hh=("revenue", "mean"), median_revenue=("revenue", "median"),
                                  orders_per_hh=("n_orders", "mean"), median_recency_days=("recency_days", "median"),
                                  buyers_2016=("target_buy", "sum"), target_buy_rate_2016=("target_buy", "mean"))
prof["household_share"] = prof["households"] / prof["households"].sum()
prof["revenue_share"] = prof["revenue"] / prof["revenue"].sum()
ci = {s: stats.bootstrap_ci(g["revenue"].to_numpy(), n=1000, seed=config.SEED) for s, g in sig.groupby("Segment")}
prof["rev_per_hh_lower"] = [ci[s][0] for s in prof.index]
prof["rev_per_hh_upper"] = [ci[s][1] for s in prof.index]
prof = prof.sort_values("revenue_per_hh", ascending=False)
prof["SegmentSort"] = np.arange(1, len(prof) + 1)
prof["value_index"] = prof["revenue_per_hh"] / sig["revenue"].mean()
prof["buy_rate_index"] = prof["target_buy_rate_2016"] / sig["target_buy"].mean()
prof = prof.reset_index()
display(prof.round(3))

# %% [markdown]
# ### 5. Do segments differ in value? (H10, second condition)

# %%
groups = [g["revenue"].to_numpy() for _, g in sig.groupby("Segment")]
skew = sig.groupby("Segment")["revenue"].apply(lambda v: st.skew(v)).round(1)
lev = st.levene(*groups, center="median")
print("skewness by segment:", skew.to_dict())
print(f"Levene (median) W = {lev.statistic:.1f}, p = {lev.pvalue:.3g}")
gate_anova = (skew.abs().max() <= 1) and (lev.pvalue >= 0.05)
print("ANOVA assumptions hold:", gate_anova, "-> using", "ANOVA" if gate_anova else "Kruskal-Wallis")
kw = stats.kruskal(groups)
print(f"Kruskal-Wallis H = {kw['statistic']:,.1f}, p = {kw['p_value']:.3g}, epsilon-squared = {kw['effect_size']:.4f}")

# segment vs rest follow-ups (Mann-Whitney, rank-biserial), Holm-corrected
fu = []
for s in prof["Segment"]:
    a = sig.loc[sig["Segment"] == s, "revenue"].to_numpy(); b = sig.loc[sig["Segment"] != s, "revenue"].to_numpy()
    u, p = st.mannwhitneyu(a, b, alternative="two-sided")
    fu.append({"Segment": s, "U": u, "p_value": p, "rank_biserial": 2 * u / (len(a) * len(b)) - 1})
fu = pd.DataFrame(fu)
fu["p_holm"] = stats.holm(fu["p_value"])
display(fu.round(4))

# also: does the 2016 buy rate differ across segments? (profiling, chi-square with Cramer's V)
ct = pd.crosstab(sig["Segment"], sig["target_buy"])
chi = stats.chi_square(ct)
print(f"Buy rate by segment: chi-square = {chi['statistic']:,.1f}, Cramer's V = {chi['effect_size']:.3f}, expected-count gate ok = {chi['assumption_ok']}")

# circularity check: pre-cutoff revenue is a clustering input, so also test FUTURE value (2016 target revenue)
kw_future = stats.kruskal([g["target_revenue"].to_numpy() for _, g in sig.groupby("Segment")])
print(f"Kruskal-Wallis on 2016 target revenue (not a clustering input): H = {kw_future['statistic']:,.1f}, epsilon-squared = {kw_future['effect_size']:.4f}")

# %%
order = prof["Segment"].tolist()
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
y = np.arange(len(order))
ax = axes[0]
ax.barh(y, prof["revenue_per_hh"], color=config.PALETTE[0])
ax.errorbar(prof["revenue_per_hh"], y, xerr=[prof["revenue_per_hh"] - prof["rev_per_hh_lower"], prof["rev_per_hh_upper"] - prof["revenue_per_hh"]],
            fmt="none", ecolor=config.GREY, capsize=3)
for i, (v, u) in enumerate(zip(prof["revenue_per_hh"], prof["rev_per_hh_upper"])):
    ax.text(u + 2, i, f"${v:,.0f}", va="center", fontsize=9)
ax.set_yticks(y, order); ax.invert_yaxis(); ax.set_xlabel("Revenue per household before 2016 ($, 95% CI)")
ax.set_xlim(0, prof["rev_per_hh_upper"].max() * 1.2)
ax.set_title("Revenue per household by segment")
ax = axes[1]
ax.barh(y, prof["target_buy_rate_2016"], color=config.PALETTE[2])
for i, v in enumerate(prof["target_buy_rate_2016"]):
    ax.text(v + 0.0005, i, f"{v:.1%}", va="center", fontsize=9, bbox=dict(facecolor="white", edgecolor="none", pad=0.5))
ax.axvline(sig["target_buy"].mean(), color=config.GREY, ls="--", lw=1)
ax.text(sig["target_buy"].mean(), len(order) - 0.4, " all households", color=config.GREY, fontsize=8, va="bottom")
ax.set_xlim(0, prof["target_buy_rate_2016"].max() * 1.3)
ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.1%}"))
ax.set_xlabel("Bought in 2016 (264-day window)")
ax.set_title("2016 buy rate by segment")
top_val = prof.iloc[0]["Segment"]; top_buy = prof.sort_values("target_buy_rate_2016", ascending=False).iloc[0]["Segment"]
low_val = prof.iloc[-1]
fig.suptitle((f"'{top_val}' is worth most" + (" and buys again most" if top_buy == top_val else f"; '{top_buy}' buys again most")
              + f"; '{low_val['Segment']}' is worth ${low_val['revenue_per_hh']:,.0f} per household"), fontweight="bold", y=1.02)
fig.tight_layout()
viz.save(fig, "segment_value_and_buy_rate", "11"); plt.show()

# %%
fig, ax = plt.subplots(figsize=(8, 4.2))
w = 0.38
ax.barh(y - w / 2, prof["household_share"], height=w, color=config.PALETTE[4], label="Share of households")
ax.barh(y + w / 2, prof["revenue_share"], height=w, color=config.PALETTE[0], label="Share of revenue")
for i, (a, b) in enumerate(zip(prof["household_share"], prof["revenue_share"])):
    ax.text(a + 0.003, i - w / 2, f"{a:.1%}", va="center", fontsize=8)
    ax.text(b + 0.003, i + w / 2, f"{b:.1%}" if b >= 0.001 else "<0.1%", va="center", fontsize=8)
ax.set_yticks(y, order); ax.invert_yaxis()
ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
ax.set_xlim(0, max(prof["household_share"].max(), prof["revenue_share"].max()) * 1.2)
ax.set_xlabel("Share of total")
ax.legend(loc="lower right")
def short(sname):
    return sname.split(" buyers")[0] if " buyers" in sname else sname.split(" ")[0]
prof["rev_over_index"] = prof["revenue_share"] - prof["household_share"]
over = prof[prof["rev_over_index"] > 0].sort_values("rev_over_index", ascending=False)
under = prof[prof["rev_over_index"] <= 0]
ax.set_title(f"Over-index on revenue: {', '.join(short(x) for x in over['Segment'])} (most: {short(over.iloc[0]['Segment'])}, "
             f"{over.iloc[0]['rev_over_index'] * 100:+.1f} pts)\nUnder-index: {', '.join(short(x) for x in under['Segment'])}")
viz.save(fig, "segment_share_households_revenue", "11"); plt.show()

# %%
show = centres.copy(); show.index = [names[i] for i in centres.index]
show = show.loc[order]
import textwrap
show = show.T  # features down, segments across
fig, ax = plt.subplots(figsize=(12, 9))
im = ax.imshow(show.to_numpy(), cmap="PuOr_r", vmin=-3, vmax=3, aspect="auto")  # non-red diverging map (red is reserved for alerts)
ax.set_xticks(range(len(order)), [chr(10).join(textwrap.wrap(s, 14)) for s in order], fontsize=8)
ax.set_yticks(range(show.shape[0]), [c.replace("_share", " share").replace("log_", "log ").replace("orders_with_", "group: ") for c in show.index], fontsize=8)
for i in range(show.shape[0]):
    for j in range(show.shape[1]):
        v = show.iat[i, j]
        if abs(v) >= 1:
            ax.text(j, i, f"{v:.1f}", ha="center", va="center", fontsize=7, color="white" if abs(v) >= 1.8 else "black")
cb = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.01); cb.ax.set_title("z-score", fontsize=8)
fam = {"relative-year": [c for c in centres.columns if c.startswith("log_yr_")], "payment": [c for c in centres.columns if c.startswith("pt_")],
       "channel": [c for c in centres.columns if c.startswith("ca_")], "product-group": [c for c in centres.columns if c.startswith("orders_with_")],
       "value/recency/tenure": ["log_revenue", "log_aov", "log_orders", "log_recency", "log_tenure"]}
fam_strength = pd.Series({f: centres[cs].abs().max(axis=0).mean() for f, cs in fam.items()}).sort_values(ascending=False)
print("mean over features of the max |centre| across segments, by family:", fam_strength.round(2).to_dict())
ax.set_title(f"Segment centres: {fam_strength.index[0]} features separate segments most, then {fam_strength.index[1]} and {fam_strength.index[2]}")
viz.save(fig, "segment_centres_heatmap", "11"); plt.show()

# %% [markdown]
# ### 6. Exports and hypothesis register

# %%
eps2 = kw["effect_size"]
c1, c2 = SIL >= 0.20, eps2 >= 0.06
verdict = "Supported" if (c1 and c2) else ("Partly supported" if (c1 or c2) else "Rejected")
reg.record("H10", "Pivoted behaviour signatures form distinct household segments with different value",
           "Supported if silhouette >= 0.20 and revenue per household differs between segments (Kruskal-Wallis epsilon-squared >= 0.06); Partly supported if one holds; else Rejected",
           f"k-means (k={K}) silhouette + Kruskal-Wallis on revenue per household", verdict,
           statistic=kw["statistic"], p_value=kw["p_value"], effect_size=eps2, effect_metric="epsilon-squared",
           evidence=f"silhouette {SIL:.3f} (k={K}); epsilon-squared {eps2:.4f}; revenue per household ${prof['revenue_per_hh'].min():,.0f}-${prof['revenue_per_hh'].max():,.0f}; 2016 buy rate {prof['target_buy_rate_2016'].min():.1%}-{prof['target_buy_rate_2016'].max():.1%}",
           caveat="86% single-order households: pivots are near-binary, so clusters mainly separate year of last order")
hyp = reg.save(); display(hyp[["hypothesis", "verdict", "effect_size", "evidence"]])

seg_out = sig[["HouseholdId", "Segment"]].merge(prof[["Segment", "SegmentSort"]], on="Segment")
seg_out["HouseholdId"] = seg_out["HouseholdId"].astype("int64")
m1 = io.export_csv(seg_out.sort_values("HouseholdId"), "11_household_segments")
prof_out = prof[["SegmentSort", "Segment", "households", "household_share", "revenue", "revenue_share", "revenue_per_hh",
                 "rev_per_hh_lower", "rev_per_hh_upper", "median_revenue", "orders_per_hh", "median_recency_days",
                 "buyers_2016", "target_buy_rate_2016", "value_index", "buy_rate_index"]]
m2 = io.export_csv(prof_out, "11_segment_profile")
print(m1, m2, sep="\n")

def rr(*a, **k):
    d = report.results_rows(*a, **k)
    return d.astype({c: "float64" for c in ["x", "lower", "upper", "n"] if d[c].isna().all()})

parts = [
    rr("11_silhouette_by_k", ksel.assign(item=ksel["k"].astype(str)), item="item", value="silhouette", item_sort="k"),
    rr("11_segment_revenue_per_hh", prof, item="Segment", value="revenue_per_hh", lower="rev_per_hh_lower",
                        upper="rev_per_hh_upper", n="households", item_sort="SegmentSort"),
    rr("11_segment_buy_rate_2016", prof, item="Segment", value="target_buy_rate_2016", n="households", item_sort="SegmentSort"),
    rr("11_segment_household_share", prof, item="Segment", value="household_share", n="households", item_sort="SegmentSort"),
    rr("11_segment_revenue_share", prof, item="Segment", value="revenue_share", n="households", item_sort="SegmentSort"),
]
res = pd.DataFrame([r for d in parts for r in d.to_dict("records")])  # row-wise stack (avoids all-NA concat dtype warning)
res.to_csv(config.OUTPUTS / "results" / "11.csv", index=False)
print(len(res), "result rows")

# %% [markdown]
# ## Conclusion, recommendations and data caveats
# The text below is generated from the computed results, so every number matches the outputs.

# %%
zero = prof[prof["revenue_per_hh"] == prof["revenue_per_hh"].min()].iloc[0]
top1 = prof.iloc[0]; base_rate = sig["target_buy"].mean()
lowbuy = prof.sort_values("target_buy_rate_2016").iloc[0]
ext_txt = (f"k = {', '.join(str(int(k)) for k in ext['k'])} give silhouettes of {', '.join(f'{v:.3f}' for v in ext['silhouette'])}, with smallest "
           f"segments of {', '.join(f'{v:.1%}' for v in ext['smallest_share'])}; "
           + ("none beats the chosen silhouette while passing the 2% size gate, so capping k at 8 hides no better solution" if ext_pass.empty
              else f"k = {', '.join(str(int(k)) for k in ext_pass['k'])} would beat it while passing the gate (outside the planned range), "
                   f"but its best silhouette {ext_pass['silhouette'].max():.3f} is {'still below' if ext_pass['silhouette'].max() < 0.20 else 'at or above'} the 0.20 bar, "
                   f"so H10 {'does not change' if ext_pass['silhouette'].max() < 0.20 else 'would change on the silhouette arm'}"))
md = f"""
## Conclusion
**H10 (Behaviour): {verdict}.** k-means on the {X.shape[1]} transformed pivot features chose k = {K} (highest silhouette in
3-8 with every segment >= 2% of households). The silhouette is {SIL:.3f}, {'below' if SIL < 0.20 else 'at or above'} the 0.20 bar. Value
differs between segments: Kruskal-Wallis on revenue per household gives H = {kw['statistic']:,.0f} and epsilon-squared = {eps2:.3f}
({'>=' if eps2 >= 0.06 else '<'} 0.06). ANOVA was not used: skewness ranged {skew.min():.1f}-{skew.max():.1f} and Levene p = {lev.pvalue:.2g}.
Revenue per household runs from ${top1['revenue_per_hh']:,.0f} ("{top1['Segment']}", 95% CI ${top1['rev_per_hh_lower']:,.0f}-${top1['rev_per_hh_upper']:,.0f})
down to ${zero['revenue_per_hh']:,.2f} for "{zero['Segment']}". {int((fu['p_holm'] < 0.05).sum())} of {len(fu)} segment-vs-rest comparisons
differ after Holm correction (rank-biserial {fu['rank_biserial'].min():+.2f} to {fu['rank_biserial'].max():+.2f}). Circularity check: future (2016)
revenue, which is not a clustering input, differs only weakly (epsilon-squared = {kw_future['effect_size']:.4f}).

**What the segments are.** {(sig['n_orders'] == 1).mean():.1%} of households have a single order, so the relative-year pivots dominate the
centres. Most segments are dominant-order-year cohorts (for single-order households, the year of their only order) with a secondary trait.
"{top1['Segment']}" holds {top1['household_share']:.1%} of households and {top1['revenue_share']:.1%} of revenue, and buys again in 2016 at
{top1['target_buy_rate_2016']:.1%}, {top1['buy_rate_index']:.1f} times the {base_rate:.2%} base; "{lowbuy['Segment']}" buys at {lowbuy['target_buy_rate_2016']:.1%}.
Segments whose revenue share exceeds their household share: {', '.join(over['Segment'])}. The 2016 buy rate differs only weakly across
segments (Cramer's V = {chi['effect_size']:.3f}).

## Recommendations
* **Decision (CRM owner):** use the segment as a reporting and creative-theme slicer in Power BI (`11_household_segments.csv`), not as
  the targeting rule. Segments overlap (silhouette {SIL:.3f}) and are mostly order-year cohorts, which the propensity score in
  notebook 13 ranks better.
* **Value at stake:** "{top1['Segment']}" ({int(top1['households']):,} households, ${top1['revenue']:,.0f} pre-cutoff revenue, {top1['revenue_share']:.1%}
  of the total) is the retention priority. "{zero['Segment']}" ({int(zero['households']):,} households, ${zero['revenue']:,.0f} revenue) should be
  excluded from paid contact.
* **Next step (analytics):** re-segment only repeat households (n_orders >= 2), where pivot shares carry real mix information, and test
  whether the silhouette clears 0.20 there.

**Data caveats.** For one-order households the pivot shares are 0/1 indicators, which caps the achievable silhouette. The silhouette is
computed on a 20,000-household sample (seed 42). Range check beyond the plan: {ext_txt}. Pre-cutoff revenue is a clustering input,
so part of its difference across segments is built in; the 2016 buy rate covers only 264 days. Segment names are generated from the
centres by a written rule and change if the features change.
"""
display(Markdown(md))
