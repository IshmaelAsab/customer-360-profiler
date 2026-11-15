# %% [markdown]
# # 09 Subscriber survival: tenure-based Kaplan-Meier curves, hazards and start-month cohorts
#
# ## Introduction and hypotheses
# The subscription business has 5.07M subscribers. The board question is **when** subscribers leave and **which**
# groups leave faster, so retention money can be put on the right tenure window and segment. This notebook builds
# tenure-based survival curves (overall, by market, channel and rate plan), the hazard by tenure window, restricted mean
# survival time to 365 days (RMST-365), the first-anniversary hazard spike, a check of the left-truncation rule against
# proper delayed entry, and one hypothesis about start-month seasonality.
#
# | ID | Theme | Hypothesis | Decision rule (written before the analysis) |
# |---|---|---|---|
# | H8 | Lifecycle | Subscriber start-month cohorts (Jan, May, Aug 2005) have different first-year survival. | KM per cohort with log-rank test and RMST-365. **Supported** if p < 0.05 and max RMST-365 difference >= 5 days; **Partly supported** if significant but < 5 days; else **Rejected**. |
#
# ## Review
# Reference chapter 13, Code Pattern 1 (Seasonality-aware survival signatures; techniques T29 Kaplan-Meier on the tenure
# timeline, T30 hazard / RMST summaries): dates are converted to tenures before modelling, because calendar dates
# manufacture false seasonal stories; seasonality is then added back deliberately by comparing start-month cohorts on a
# common tenure axis. The SQL builds reverse-cumulative at-risk counts and a cumulative product of (1 - hazard), with
# left truncation: stops are only recorded from 2004-01-01 (Smallville 2004-10-27), so only subscribers who started on or
# after that date are kept. Practical relevance: survival at 90 / 365 / 730 days and RMST-365 are the retention KPIs in
# the Power BI report; the tenure window with the highest hazard is where a retention offer has most leverage.
#
# ## Methodology
# * **Unit:** subscriber. **Scope:** `InSurvivalScope = Yes` (StartDate >= truncation date and Tenure >= 0; 2,943,883
#   subscribers), as in Power BI. Event = stopped (`IsActive = 0`); active subscribers are censored at their tenure on
#   2006-12-28.
# * **Estimator (T29):** discrete-day Kaplan-Meier, aggregated with `bincount` by (tenure, group) before computing curves.
#   hazard(t) = stops(t) / at-risk(t), at-risk(t) = subscribers with Tenure >= t; survival S(t) = prod over k < t of
#   (1 - hazard(k)), i.e. survival at the **start** of day t (the Power BI convention). lifelines' `KaplanMeierFitter`
#   reports S(t) **including** day t, so S_here(t) = S_lifelines(t - 1); both are checked below.
# * **Summaries (T30):** window hazard = stops / subscriber-days at risk in the window (0-30, 31-90, 91-180, 181-365);
#   RMST-365 = sum of S(t) for t = 0..364 (expected days retained out of the first 365) with a Greenwood-type standard
#   error; median = first day with S(t) <= 0.5.
# * **Delayed entry check:** subscribers who started before the truncation date and were still active on it enter the
#   risk set at their tenure on that date (lifelines `entry=`; lifelines counts entrants at t as at risk only after t, so
#   entry is passed as entry - 0.5 to keep the "at risk on the entry day" convention).
# * **H8 assumption gate:** log-rank assumes non-informative censoring and is weak when curves cross. First-year
#   follow-up is complete for all three 2005 cohorts (no censoring before day 365), and crossing is checked; RMST-365
#   (valid under crossing) is the effect size. First year = tenure days 0-364 (`t_0 = 364`). Pairwise log-rank tests
#   are Holm-corrected.

# %%
import warnings
import numpy as np, pandas as pd
import matplotlib.pyplot as plt
from lifelines import KaplanMeierFitter
from lifelines.statistics import multivariate_logrank_test, pairwise_logrank_test
from c360lib import config, io, report, stats, viz, survival as sv
pd.set_option("display.width", 180); pd.set_option("display.max_columns", 30)
NB = "09"
subs = io.layer("subscribers")
d = sv.prepare(subs)
sc = d[d["in_scope"]].copy()
print(f"subscribers {len(subs):,}; valid tenure {len(d):,}; in survival scope {len(sc):,}; stopped in scope {sc['event'].sum():,}")
print("scope flag equals StartDate >= truncation date and Tenure >= 0:",
      bool((d["in_scope"] == ((d["StartDate"] >= d["trunc_date"]) & (d["Tenure"] >= 0))).all()))

# %% [markdown]
# ## Analysis
# ### 1. Reconciliation with Power BI

# %%
lt_all = sv.life_table(sc["Tenure"], sc["event"])
by_market = sv.grouped_tables(sc, "Market")
PBI = {("All", 90): 0.8977577483366459, ("All", 365): 0.7125717564569695, ("All", 730): 0.41051776993207617,
       ("Gotham", 365): 0.6815866060552207, ("Metropolis", 365): 0.7095690982289209, ("Smallville", 365): 0.829396880074363}
# lifelines on (tenure, event) counts as weights: S_lifelines(t - 1) is survival at the start of day t
agg = sc.groupby(["Market", "Tenure", "event"]).size().rename("w").reset_index()
def kmf(x):
    return KaplanMeierFitter().fit(x["Tenure"], x["event"], weights=x["w"])
kmf_all = kmf(agg.groupby(["Tenure", "event"], as_index=False)["w"].sum())
kmf_mkt = {m: kmf(x) for m, x in agg.groupby("Market")}
rows = []
for (g, t), v in PBI.items():
    mine = (lt_all if g == "All" else by_market[g]).loc[t, "survival"]
    ll = float((kmf_all if g == "All" else kmf_mkt[g]).survival_function_at_times(t - 1).iloc[0])
    rows.append({"check": f"S({t}) {g}", "power_bi": v, "python": mine, "lifelines_S(t-1)": ll,
                 "abs_diff_python": abs(mine - v), "abs_diff_lifelines": abs(ll - v)})
rec = pd.DataFrame(rows)
# the full Power BI grid: 228 tenure days overall and 38 per market (Hazard, Survival, at-risk, stops)
grid = pd.concat([sv.pbi_reference("tenure_grid"), sv.pbi_reference("tenure_x_market")])
mine = pd.concat([lt_all.assign(group="All")] + [t.assign(group=m) for m, t in by_market.items()])
g = grid.merge(mine, on=["group", "tenure_days"], how="left")
grid_check = pd.DataFrame({"grid_points": [len(g)],
    "max_abs_diff_survival": [(g["Survival"] - g["survival"]).abs().max()],
    "max_abs_diff_hazard": [(g["Hazard"] - g["hazard"]).abs().max()],
    "max_abs_diff_at_risk": [(g["Subscribers at Risk"] - g["at_risk"]).abs().max()],
    "max_abs_diff_stops": [(g["Stops at Tenure"] - g["stops"]).abs().max()]})
display(rec); display(grid_check)
assert (rec["abs_diff_python"] < 1e-9).all() and (rec["abs_diff_lifelines"] < 1e-9).all()
assert grid_check.iloc[0, 1:].max() < 1e-9
print("lifelines S(t) at t = 365 (includes the day-365 stops):", round(float(kmf_all.survival_function_at_times(365).iloc[0]), 6))

# %% [markdown]
# All six validated Power BI values are reproduced to better than 1e-9 by the own implementation and by lifelines (read
# at t - 1), and the full Power BI survival grid (hazard, survival, at-risk and stops at every exported tenure day,
# overall and by market) matches exactly.
#
# ### 2. Survival curves by market, channel and rate plan

# %%
GROUPS = {"market": "Market", "channel": "Channel", "rate_plan": "RatePlan"}
tables = {("overall", "All"): lt_all}
for gt, col in GROUPS.items():
    for g, t in sv.grouped_tables(sc, col).items():
        tables[(gt, g)] = t

def summary_row(gt, g, t, n):
    return {"group_type": gt, "group": g, "subscribers": n, "S90": t.loc[90, "survival"], "S365": t.loc[365, "survival"],
            "S730": t.loc[730, "survival"], "median_days": sv.median_survival(t), "rmst_365": sv.rmst(t),
            "rmst_365_se": sv.rmst_se(t)}
counts = {("overall", "All"): len(sc)}
for gt, col in GROUPS.items():
    for g, n in sc[col].value_counts().items():
        counts[(gt, g)] = n
summ = pd.DataFrame([summary_row(gt, g, t, counts[(gt, g)]) for (gt, g), t in tables.items()])
display(summ.round(4))

# %%
MIN_RISK = 1000   # curves are drawn only while at least 1,000 subscribers are at risk
fig, axes = plt.subplots(1, 3, figsize=(15, 4.8), sharey=True)
for ax, (gt, col) in zip(axes, GROUPS.items()):
    keys = [k for k in tables if k[0] == gt]
    keys = sorted(keys, key=lambda k: -tables[k].loc[365, "survival"])
    for i, k in enumerate(keys):
        t = tables[k][tables[k]["at_risk"] >= MIN_RISK]
        ax.plot(t["tenure_days"], t["survival"], label=f"{k[1]} ({tables[k].loc[365, 'survival']:.0%} at 1 yr)", color=config.PALETTE[i], lw=1.8)
    t = lt_all[lt_all["at_risk"] >= MIN_RISK]
    ax.plot(t["tenure_days"], t["survival"], color=config.GREY, lw=1, ls="--", label=f"All ({lt_all.loc[365, 'survival']:.0%})")
    ax.axvline(365, color=config.LIGHT, lw=0.8)
    ax.set_xlim(0, 1100); ax.set_xticks([0, 180, 365, 730, 1095]); ax.set_ylim(0, 1.02)
    ax.yaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1))
    ax.set_xlabel("Tenure (days)")
    ax.legend(loc="lower left", fontsize=9)
    best, worst = keys[0], keys[-1]
    ax.set_title(f"{col}: {best[1]} {tables[best].loc[365, 'survival']:.0%} vs {worst[1]} {tables[worst].loc[365, 'survival']:.0%} at 1 year", fontsize=11)
axes[0].set_ylabel("Still subscribed (survival at start of day)")
best_by = {gt: summ[summ["group_type"] == gt].sort_values("S365").iloc[-1]["group"] for gt in GROUPS}
fig.suptitle(f"{best_by['market']}, {best_by['channel']}-channel and {best_by['rate_plan']}-plan subscribers survive the first year best "
             "(dashed = all in scope; drawn while >= 1,000 at risk)", fontsize=12, fontweight="bold", y=1.02)
viz.save(fig, "km_by_segment", NB); plt.show()

# %% [markdown]
# ### 3. Hazard by tenure window and the first-anniversary spike

# %%
wh = []
for (gt, g), t in tables.items():
    wh.append(sv.window_hazard(t).assign(group_type=gt, group=g))
wh = pd.concat(wh, ignore_index=True)
wh_pivot = wh.pivot_table(index=["group_type", "group"], columns="window", values="daily_hazard", sort=False)[["0-30", "31-90", "91-180", "181-365"]]
display((wh_pivot * 100).round(3).rename(columns=lambda c: f"{c} (% per day)"))
h360, h365 = lt_all.loc[360, "hazard"], lt_all.loc[365, "hazard"]
near = lt_all[(lt_all["tenure_days"] >= 335) & (lt_all["tenure_days"] <= 395) & (lt_all["tenure_days"] != 365)]["hazard"].mean()
print(f"daily hazard day 360 = {h360:.3%}, day 365 = {h365:.3%} ({h365 / h360:.1f}x); mean of days 335-395 excl. 365 = {near:.3%}")
print(f"stops on day 365 = {lt_all.loc[365, 'stops']:,.0f} = {lt_all.loc[365, 'stops'] / sc['event'].sum():.1%} of all in-scope stops")
spike = pd.DataFrame([{"group_type": gt, "group": g, "hazard_360": t.loc[360, "hazard"], "hazard_365": t.loc[365, "hazard"],
                       "ratio": t.loc[365, "hazard"] / t.loc[360, "hazard"]} for (gt, g), t in tables.items()])
display(spike.round(4))

# %%
fig, ax = plt.subplots(figsize=(11, 4.5))
x = lt_all[lt_all["tenure_days"] <= 760]
ax.plot(x["tenure_days"], x["hazard"] * 100, color=config.PALETTE[0], lw=1)
for day in (365, 730):
    ax.annotate(f"day {day}: {lt_all.loc[day, 'hazard']:.1%}", (day, lt_all.loc[day, "hazard"] * 100), xytext=(12, -4),
                textcoords="offset points", fontsize=9, color=config.ALERT)
ax.annotate(f"day 360: {h360:.2%}", (360, h360 * 100), xytext=(-75, 18), textcoords="offset points", fontsize=9,
            color=config.GREY, arrowprops=dict(arrowstyle="-", color=config.GREY, lw=0.6))
ax.set_xticks([0, 30, 90, 180, 365, 545, 730]); ax.set_xlim(0, 790)
ax.set_xlabel("Tenure (days)"); ax.set_ylabel("Daily hazard (% of at-risk subscribers stopping)")
ax.set_title(f"Stops spike on the first anniversary: daily hazard {h365:.1%} on day 365 vs {h360:.2%} on day 360 ({h365 / h360:.1f}x)")
viz.save(fig, "daily_hazard_anniversary", NB); plt.show()

# %%
order = [k for k in tables]
mat = wh_pivot.loc[order] * 100
fig, ax = plt.subplots(figsize=(8, 6.2))
im = ax.imshow(mat.to_numpy(), cmap="Blues", aspect="auto")
ax.set_xticks(range(4)); ax.set_xticklabels([f"{c} days" for c in mat.columns])
ax.set_yticks(range(len(mat))); ax.set_yticklabels([f"{g} ({gt.replace('_', ' ')})" for gt, g in mat.index])
vmax = mat.to_numpy().max()
for i in range(mat.shape[0]):
    for j in range(mat.shape[1]):
        v = mat.iat[i, j]
        ax.text(j, i, f"{v:.3f}%", ha="center", va="center", fontsize=8.5, color="white" if v > vmax * 0.78 else "black")
cb = fig.colorbar(im, ax=ax, label="Average daily hazard (%)", shrink=0.8)
cb.ax.set_title("%", fontsize=9)
top = wh_pivot["0-30"].idxmax()
ax.set_title(f"The first 30 days carry the highest daily hazard;\n{top[1]} {top[0].replace('_', ' ')} is worst at {wh_pivot.loc[top, '0-30']:.2%} per day")
viz.save(fig, "window_hazard_heatmap", NB); plt.show()

# %% [markdown]
# ### 4. Left truncation versus proper delayed entry
# The reference rule drops the 2.12M subscribers who started before the truncation date. Delayed entry keeps those still
# active on that date and adds them to the risk set from their tenure on that date onwards.

# %%
de = d[(d["Tenure"] >= 0) & (d["entry"] <= d["Tenure"])]
n_added = int((de["StartDate"] < de["trunc_date"]).sum())
lt_de = sv.life_table(de["Tenure"], de["event"], de["entry"])
agg_de = de.groupby(["Tenure", "event", "entry"]).size().rename("w").reset_index()
kmf_de = KaplanMeierFitter().fit(agg_de["Tenure"], agg_de["event"], entry=agg_de["entry"] - 0.5, weights=agg_de["w"])
chk = max(abs(float(kmf_de.survival_function_at_times(t - 1).iloc[0]) - lt_de.loc[t, "survival"]) for t in (90, 365, 730, 1095))
print(f"delayed-entry subscribers added: {n_added:,}; lifelines (entry - 0.5) vs own delayed-entry curve max |diff| = {chk:.1e}")
cmp_rows = []
de_tables = {("overall", "All"): lt_de}
for m, t in sv.grouped_tables(de, "Market", entry=True).items():
    de_tables[("market", m)] = t
for k, t_de in de_tables.items():
    t_lt = tables[k]
    cmp_rows.append({"group": k[1], "S365_left_trunc": t_lt.loc[365, "survival"], "S365_delayed": t_de.loc[365, "survival"],
                     "S730_left_trunc": t_lt.loc[730, "survival"], "S730_delayed": t_de.loc[730, "survival"],
                     "max_abs_diff": (t_lt["survival"] - t_de["survival"])[(t_lt["at_risk"] >= MIN_RISK) & (t_de["at_risk"] >= MIN_RISK)].abs().max(),
                     "last_day_compared": int(t_lt.loc[(t_lt["at_risk"] >= MIN_RISK) & (t_de["at_risk"] >= MIN_RISK), "tenure_days"].max()),
                     "rmst365_left_trunc": sv.rmst(t_lt), "rmst365_delayed": sv.rmst(t_de)})
cmp = pd.DataFrame(cmp_rows)
cmp["rmst365_diff_days"] = cmp["rmst365_delayed"] - cmp["rmst365_left_trunc"]
display(cmp.round(4))

# %%
fig, ax = plt.subplots(figsize=(10, 4.8))
a, b = lt_all[lt_all["at_risk"] >= MIN_RISK], lt_de[lt_de["at_risk"] >= MIN_RISK]
ax.plot(a["tenure_days"], a["survival"], color=config.PALETTE[0], lw=2, label="Left truncation (reference)")
ax.plot(b["tenure_days"], b["survival"], color=config.PALETTE[1], lw=2, ls="--", label="Delayed entry")
ax.set_xticks([0, 180, 365, 730, 1095]); ax.set_xlim(0, 1300); ax.set_ylim(0, 1.02)
ax.yaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1))
ax.set_xlabel("Tenure (days)"); ax.set_ylabel("Still subscribed")
viz.label_lines(ax)
c0 = cmp.iloc[0]
ax.set_title(f"Delayed entry moves the curve by at most {c0['max_abs_diff'] * 100:.1f} points "
             f"(1 year {c0['S365_left_trunc']:.1%} vs {c0['S365_delayed']:.1%})")
viz.save(fig, "left_truncation_vs_delayed_entry", NB); plt.show()

# %% [markdown]
# ### 5. H8: January, May and August 2005 start cohorts

# %%
coh = sc[(sc["StartDate"].dt.year == 2005) & sc["StartDate"].dt.month.isin([1, 5, 8])].copy()
coh["cohort"] = coh["StartDate"].dt.strftime("%b 2005")
COH = ["Jan 2005", "May 2005", "Aug 2005"]
coh_tables = {c: sv.life_table(x["Tenure"], x["event"]) for c, x in coh.groupby("cohort")}
first_year_censored = int(((coh["event"] == 0) & (coh["Tenure"] < 365)).sum())
print(f"cohort sizes: {coh['cohort'].value_counts().reindex(COH).to_dict()}; censored before day 365: {first_year_censored}")
h8 = pd.DataFrame([{"cohort": c, "subscribers": int((coh["cohort"] == c).sum()), "S90": coh_tables[c].loc[90, "survival"],
                    "S365": coh_tables[c].loc[365, "survival"], "rmst_365": sv.rmst(coh_tables[c]),
                    "rmst_365_se": sv.rmst_se(coh_tables[c])} for c in COH])
# crossing check on days 1..364: does the ordering of the curves change?
S = np.vstack([coh_tables[c].loc[1:364, "survival"].to_numpy() for c in COH])
rank_changes = int((np.diff(np.argsort(S, axis=0), axis=1) != 0).any(axis=0).sum())
print(f"days on which the cohort ordering changes (crossing check): {rank_changes}")
lr = multivariate_logrank_test(coh["Tenure"], coh["cohort"], coh["event"], t_0=364)
pw = pairwise_logrank_test(coh["Tenure"], coh["cohort"], coh["event"], t_0=364).summary.reset_index()
pw.columns = ["cohort_a", "cohort_b", "chi2", "p", "log2p"]
pw["p_holm"] = stats.holm(pw["p"])
r = h8.set_index("cohort")
pw["rmst_diff_days"] = [r.loc[a, "rmst_365"] - r.loc[b, "rmst_365"] for a, b in zip(pw["cohort_a"], pw["cohort_b"])]
pw["rmst_diff_se"] = [np.hypot(r.loc[a, "rmst_365_se"], r.loc[b, "rmst_365_se"]) for a, b in zip(pw["cohort_a"], pw["cohort_b"])]
pw["ci_low"], pw["ci_high"] = pw["rmst_diff_days"] - 1.96 * pw["rmst_diff_se"], pw["rmst_diff_days"] + 1.96 * pw["rmst_diff_se"]
max_diff = h8["rmst_365"].max() - h8["rmst_365"].min()
print(f"log-rank (first year, 2 df): chi2 = {lr.test_statistic:,.1f}, p = {lr.p_value:.3g}; max RMST-365 difference = {max_diff:.2f} days")
display(h8.round(4)); display(pw.round(4))

# %%
fig, ax = plt.subplots(figsize=(10, 4.8))
for i, c in enumerate(COH):
    t = coh_tables[c].loc[0:365]
    ax.plot(t["tenure_days"], t["survival"], color=config.PALETTE[i], lw=2, label=c)
ax.set_xticks([0, 30, 90, 180, 270, 365]); ax.set_xlim(0, 420)
ax.yaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1))
ax.set_xlabel("Tenure (days)"); ax.set_ylabel("Still subscribed")
viz.label_lines(ax, fmt="{:.1%}")
best, worst = h8.loc[h8["rmst_365"].idxmax()], h8.loc[h8["rmst_365"].idxmin()]
ax.set_title(f"Start month matters: {best['cohort']} keeps {best['rmst_365']:.0f} of the first 365 days vs "
             f"{worst['cohort']} {worst['rmst_365']:.0f} (log-rank p {lr.p_value:.1g})")
viz.save(fig, "h8_cohort_first_year", NB); plt.show()

# %%
fig, ax = plt.subplots(figsize=(8, 3.6))
y = np.arange(len(h8))
ax.errorbar(h8["rmst_365"], y, xerr=1.96 * h8["rmst_365_se"], fmt="o", color=config.PALETTE[0], capsize=4)
for yi, (v, se) in enumerate(zip(h8["rmst_365"], h8["rmst_365_se"])):
    ax.annotate(f"{v:.1f} days", (v, yi), xytext=(0, 9), textcoords="offset points", ha="center", fontsize=9)
ax.set_yticks(y); ax.set_yticklabels(h8["cohort"]); ax.set_ylim(-0.6, len(h8) - 0.3)
pad = max(3, max_diff * 0.4)
ax.set_xlim(h8["rmst_365"].min() - pad, h8["rmst_365"].max() + pad)
ax.set_xlabel("RMST-365: expected days subscribed in the first year (95% CI)")
ax.set_title(f"First-year RMST differs by up to {max_diff:.1f} days between 2005 start cohorts")
viz.save(fig, "h8_rmst365", NB); plt.show()

# %% [markdown]
# ### 6. Export for Power BI and results
# `subscriber_survival.csv` rule: `reliable` = at least 1,000 subscribers at risk on that tenure day (the same rule as
# the plotted curves). Where it is False, `hazard` and `survival` are left blank instead of carrying the last value
# forward, so Power BI lines stop where the data run out. `rmst_365` uses days 0-364, which are reliable for every group.

# %%
SORTS = {"overall": {"All": 0}, "market": {"Gotham": 1, "Metropolis": 2, "Smallville": 3},
         "channel": {"Chain": 1, "Dealer": 2, "Mail": 3, "Store": 4}, "rate_plan": {"Bottom": 1, "Middle": 2, "Top": 3},
         "cohort_2005": {"Jan 2005": 1, "May 2005": 2, "Aug 2005": 3}}
TYPE_SORT = {k: i for i, k in enumerate(SORTS)}
all_tables = dict(tables)
all_tables.update({("cohort_2005", c): t for c, t in coh_tables.items()})
parts = []
for (gt, g), t in all_tables.items():
    t = t.loc[0:1095].copy()
    rmst365 = sv.rmst(t)                                  # computed before blanking (every group has >= 1,000 at risk to day 364)
    assert t.loc[364, "at_risk"] >= MIN_RISK
    t["reliable"] = t["at_risk"] >= MIN_RISK              # same rule as the plotted curves
    t.loc[~t["reliable"], ["hazard", "survival"]] = np.nan   # thin or empty risk set: no carried-forward flat tails
    parts.append(t.assign(group_type=gt, group=g, rmst_365=rmst365, group_sort=SORTS[gt][g], group_type_sort=TYPE_SORT[gt]))
out = pd.concat(parts, ignore_index=True)[["group_type", "group", "tenure_days", "at_risk", "stops", "hazard", "survival",
                                           "reliable", "rmst_365", "group_sort", "group_type_sort"]]
print(f"rows with reliable = False (fewer than {MIN_RISK:,} at risk; hazard and survival left blank): {(~out['reliable']).sum():,}")
display(out[~out["reliable"]].groupby(["group_type", "group"])["tenure_days"].min().rename("first_unreliable_day").to_frame())
out[["at_risk", "stops"]] = out[["at_risk", "stops"]].astype("int64")
print(io.export_csv(out, "subscriber_survival"))
print(out.groupby("group_type")["group"].nunique().to_dict(), len(out))

# %%
summ_all = pd.concat([summ, h8.assign(group_type="cohort_2005", group=h8["cohort"])], ignore_index=True)
summ_all["group_sort"] = [SORTS[gt][g] for gt, g in zip(summ_all["group_type"], summ_all["group"])]
summ_all["item"] = summ_all["group_type"] + ": " + summ_all["group"].astype(str)
summ_all["lo"] = summ_all["rmst_365"] - 1.96 * summ_all["rmst_365_se"]
summ_all["hi"] = summ_all["rmst_365"] + 1.96 * summ_all["rmst_365_se"]
whl = wh.merge(pd.DataFrame([(gt, g, SORTS[gt][g]) for gt, g in tables], columns=["group_type", "group", "group_sort"]))
whl["item"] = whl["group_type"] + ": " + whl["group"].astype(str)
cmpl = cmp.melt(id_vars="group", value_vars=["S365_left_trunc", "S365_delayed"], var_name="method", value_name="S365")
cmpl["method_sort"] = cmpl["method"].map({"S365_left_trunc": 0, "S365_delayed": 1})
cmpl["gsort"] = cmpl["group"].map({"All": 0, "Gotham": 1, "Metropolis": 2, "Smallville": 3})
results = [
    report.results_rows("rmst_365_by_group", summ_all, item="item", value="rmst_365", lower="lo", upper="hi",
                        n="subscribers", item_sort="group_sort"),
    report.results_rows("survival_365_by_group", summ_all, item="item", value="S365", n="subscribers", item_sort="group_sort"),
    report.results_rows("median_survival_days", summ_all.dropna(subset=["median_days"]), item="item", value="median_days",
                        item_sort="group_sort"),
    report.results_rows("window_daily_hazard", whl, item="item", series="window", value="daily_hazard", n="stops",
                        item_sort="group_sort", series_sort="window_sort"),
    report.results_rows("left_trunc_vs_delayed_S365", cmpl, item="group", series="method", value="S365",
                        item_sort="gsort", series_sort="method_sort"),
    report.results_rows("pbi_reconciliation_abs_diff", rec, item="check", value="abs_diff_python"),
]
results = pd.concat([r.astype({c: "float64" for c in ["x", "lower", "upper", "n"]}) for r in results], ignore_index=True)
results.to_csv(config.OUTPUTS / "results" / f"{NB}.csv", index=False)
print(results.groupby("result_set").size().to_dict())

# %% [markdown]
# ## Conclusion

# %%
reg = report.Register(NB)
p_ok, big = lr.p_value < 0.05, max_diff >= 5
verdict = "Supported" if (p_ok and big) else ("Partly supported" if p_ok else "Rejected")
reg.record("H8", "Subscriber start-month cohorts (Jan, May, Aug 2005) have different first-year survival.",
           "KM per cohort with log-rank test and RMST-365. Supported if p < 0.05 and max RMST-365 difference >= 5 days; "
           "Partly if significant but < 5 days; else Rejected.",
           "Multivariate log-rank (first year, t_0 = 364) + RMST-365; pairwise log-rank Holm-corrected", verdict,
           statistic=lr.test_statistic, p_value=lr.p_value, p_holm=float(pw["p_holm"].max()), effect_size=max_diff,
           effect_metric="max RMST-365 difference (days)",
           evidence="; ".join(f"{c}: RMST-365 {v:.1f} d, S(365) {s:.1%}" for c, v, s in zip(h8["cohort"], h8["rmst_365"], h8["S365"])),
           caveat="Cohorts also differ in market/channel/plan mix; the difference is descriptive, not causal.")
hyp = reg.save(); display(hyp[["hypothesis", "verdict", "statistic", "p_value", "p_holm", "effect_size", "evidence"]])
o = summ.set_index(["group_type", "group"])
print(f"Overall: S(90) {o.loc[('overall', 'All'), 'S90']:.1%}, S(365) {o.loc[('overall', 'All'), 'S365']:.1%}, "
      f"S(730) {o.loc[('overall', 'All'), 'S730']:.1%}, median {o.loc[('overall', 'All'), 'median_days']:.0f} days, "
      f"RMST-365 {o.loc[('overall', 'All'), 'rmst_365']:.1f} days")
for gt in GROUPS:
    x = summ[summ["group_type"] == gt].sort_values("rmst_365")
    print(f"{gt}: RMST-365 " + ", ".join(f"{g} {v:.1f}" for g, v in zip(x["group"], x["rmst_365"]))
          + " | median " + ", ".join(f"{g} {v:.0f}" for g, v in zip(x["group"], x["median_days"])))

# %% [markdown]
# **Reconciliation.** Survival at 90, 365 and 730 days (89.78%, 71.26%, 41.05%) and the 365-day market values
# (Gotham 68.16%, Metropolis 70.96%, Smallville 82.94%) match Power BI to better than 1e-9, as does the full Power BI
# grid of hazard, survival, at-risk and stops; lifelines agrees once its "S(t) includes day t" convention is shifted
# by one day.
#
# **Curves (T29/T30).** The median in-scope subscriber stops after 550 days; RMST-365 is 302.5 of the first 365 days.
# By market, Smallville keeps subscribers longest (S(365) 82.9%, RMST-365 325.7 days, median not reached within its 790
# observable days) and Gotham shortest (68.2%, 297.1 days, median 453). By channel, Store is best (81.9%, 326.0 days,
# median 894) and Mail worst (61.7%, 270.5 days), with Chain (64.5%) close behind; Dealer is second in year one (72.8%)
# but falls below all others after the anniversary. By plan, Top loses subscribers fastest (55.6%, 262.8 days, median
# 420) against Bottom 72.7% / 306.2 days. The first 30 days carry the highest average daily hazard (0.25% per day
# overall; Mail 0.47%, Top 0.39%). The dominant feature is the first-anniversary spike: daily hazard 2.38% on day 365
# against 0.15% on day 360 (15.7x); 38,876 stops (2.8% of all in-scope stops) fall on that single day, the end of the
# one-year contract. The spike is strongest for Dealer (18x) and Gotham (17x) and weakest for Store, Mail and the Top plan (7-8x).
#
# **Left truncation vs delayed entry.** Adding the 2,123,969 pre-truncation subscribers through delayed entry lowers
# 1-year survival from 71.3% to 69.9% (RMST-365 -1.9 days) and raises the curve after about day 730 (S(730) 41.1% vs
# 41.3%); the largest gap is 3.9 points, at long tenures where the long-lived pre-2004 survivors dominate the risk set.
# Smallville is almost unchanged at one year (82.9% vs 82.8%). The effect is not uniform: Metropolis shows the largest
# gap (5.6 points) and Smallville's S(730) is lower under delayed entry (57.9% vs 59.3%). Overall, the reference rule is an
# acceptable reporting convention for year one but understates survival beyond two years.
#

# %%
from IPython.display import Markdown
hc = h8.set_index("cohort")
lo_c, hi_c = h8.loc[h8["rmst_365"].idxmin(), "cohort"], h8.loc[h8["rmst_365"].idxmax(), "cohort"]
big_pw = pw.loc[pw["rmst_diff_days"].abs().idxmax()]
others = [c for c in COH if c != lo_c]
gaps90 = sorted((hc.loc[c, "S90"] - hc.loc[lo_c, "S90"]) * 100 for c in others)
display(Markdown(f"""**H8 {verdict}.** First-year survival differs by start month: log-rank chi2 = {lr.test_statistic:,.0f} (2 df,
p = {lr.p_value:.1e}; all pairwise Holm p <= {pw['p_holm'].max():.1e}). RMST-365 is
{', '.join(f"{hc.loc[c, 'rmst_365']:.1f} days for {c}" for c in h8.sort_values('rmst_365', ascending=False)['cohort'])}; the maximum
difference ({max_diff:.1f} days, 95% CI {abs(big_pw['ci_low'] if big_pw['rmst_diff_days'] > 0 else big_pw['ci_high']):.1f}-{abs(big_pw['ci_high'] if big_pw['rmst_diff_days'] > 0 else big_pw['ci_low']):.1f})
is {'above' if max_diff >= 5 else 'below'} the 5-day threshold. {lo_c} starters lose {gaps90[0]:.1f}-{gaps90[-1]:.1f} points more than
the other cohorts in the first 90 days (S(90) {hc.loc[lo_c, 'S90']:.1%} vs {', '.join(f"{hc.loc[c, 'S90']:.1%} ({c})" for c in others)})
and reach day 365 at {hc.loc[lo_c, 'S365']:.1%} vs {', '.join(f"{hc.loc[c, 'S365']:.1%} ({c})" for c in others)}. The curves change
order on {rank_changes} days (crossing check), so RMST is the safer effect size. The cohort chart's y-axis starts at
70% to make the gaps visible; the gaps are a few points, not a collapse."""))

# %% [markdown]
# ## Recommendations
# * **Anniversary save desk (owner: Retention / Customer Care).** Contact subscribers 30-45 days before day 365 with a
#   renewal offer, starting with Dealer and Gotham, where the day-365 hazard is 17-18x the days before it. Notebook 10
#   sizes the value per tenure window, channel and plan.
# * **First-30-day onboarding (owner: Sales channels).** The 0-30-day window has the highest daily hazard; Mail (0.47%
#   per day) and Chain (0.33%) starts and Top-plan starts (0.39%) need a welcome / activation check.
# * **Spring acquisition quality (owner: Marketing).** May 2005 starters kept 14.1-16.6 fewer days in their first year than
#   January / August starters; review the spring offers and channel mix before the next spring campaign, and always
#   compare campaigns on a tenure axis by start month.
# * **Report convention (owner: BI team).** Keep left truncation in Power BI (it reconciles), with a footnote that
#   delayed entry gives a 1-year survival 1.3 points lower and a 3-year curve up to 3.9 points higher.
#
# **Data caveats.** Stops are only recorded from 2004-01-01 (Smallville 2004-10-27), so survival is estimated on the
# 2,943,883 in-scope subscribers (left truncation); tenure beyond about 1,092 days is not observable (data end
# 2006-12-28), so curves stop at 3 years and 2006 starters contribute only to the first year. 181 subscribers without a
# start date and 145 with invalid (negative) tenure are excluded. Cohort and segment differences are descriptive: the
# segments differ in mix, which notebook 10 adjusts for with a Cox model.
