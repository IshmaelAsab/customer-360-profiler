# %% [markdown]
# # 10 Subscriber hazard drivers: Cox model, stop types and the value of a retention programme
#
# ## Introduction and hypotheses
# Notebook 09 showed **when** subscribers stop (first 30 days, first anniversary). This notebook asks **who** stops
# faster once market, channel, rate plan, fee level and start year are considered together, whether the drivers differ
# by stop type (voluntary, involuntary, migration), and what a retention programme targeted by tenure window, channel
# and plan is worth.
#
# | ID | Theme | Hypothesis | Decision rule (written before the analysis) |
# |---|---|---|---|
# | H9 | Lifecycle | Market, channel and rate plan materially change stop hazard. | Cox PH on in-scope subscribers. Supported if at least one factor level has HR <= 0.8 or >= 1.25 with 95% CI excluding 1; Partly if only factors with 0.8-1.25 are significant; else Rejected. (Factors: Market, Channel, RatePlan; fee tier and start year are controls.) |
#
# ## Review
# Technique T31 (Cox proportional hazards, chapter 13 pattern 1 extended): the Kaplan-Meier curves of notebook 09 compare
# one factor at a time, but the segments overlap (for example Gotham is mostly Dealer). A Cox model gives each factor's
# hazard ratio (HR) holding the others fixed, without assuming a shape for the baseline hazard. Its key assumption is
# proportional hazards (PH): the HR is the same at every tenure. Contract-driven businesses often break PH (stops pile up
# at the end of a 12-month contract), so the model is checked and, where PH fails, refitted stratified and split at day
# 365. Stop types compete with each other: a subscriber who migrates can no longer stop voluntarily, so stop types are
# analysed with cause-specific hazards and Aalen-Johansen cumulative incidence rather than one KM curve per type.
#
# ## Methodology
# * **Unit / scope:** in-scope subscribers (notebook 09; 2,943,883; left truncation at 2004-01-01, Smallville
#   2004-10-27). Event = stop; actives censored at 2006-12-28. Duration = Tenure + 0.5 days (a stop on day t happens
#   during day t; avoids zero durations).
# * **Sample:** Cox models use a deterministic stratified sample of 300,000 subscribers (strata = market x channel x plan x
#   start year, proportional allocation, `random_state = 42`), because lifelines' Cox fit on 2.9M rows with heavy ties is
#   slow; KM, cumulative incidence and the value-at-stake use all in-scope subscribers.
# * **Covariates (reference level):** Market (Gotham), Channel (Dealer), RatePlan (Bottom), fee tier within plan
#   (Mid; Low / High = below / above the plan's typical fee: Bottom <= $30 / $40, Middle $45 / $60, Top <= $75 / >= $120),
#   start year (2004). Fee is banded **within** plan because fee and plan are nested (every Top fee is above every Bottom
#   fee), so a raw fee band would be aliased with plan.
# * **Assumption gate:** PH via scaled Schoenfeld residuals (lifelines `proportional_hazard_test`, rank time transform) on
#   a 30,000-row sub-sample (the test is quadratic in n; with n = 300k every covariate would be "significant" anyway).
#   If PH fails, report (a) a model stratified on the non-PH hypothesis factors (Channel and RatePlan) and (b) a time-split model: days 0-364 and day 365
#   onwards (entry at 365), and judge H9 on whether the conclusion survives in both windows.
# * **Effect size:** HR with 95% CI; Holm correction over the covariate p-values of each model.
# * **Stop types:** cause-specific Cox (other stop types censored) and discrete Aalen-Johansen cumulative incidence,
#   CIF_k(t) = sum over s <= t of S(s) d_k(s) / n(s); check: the CIFs add up to 1 - S(t).

# %%
import numpy as np, pandas as pd
import matplotlib.pyplot as plt
from lifelines import CoxPHFitter
from lifelines.statistics import proportional_hazard_test
from c360lib import config, io, report, stats, viz, survival as sv
pd.set_option("display.width", 180); pd.set_option("display.max_columns", 30)
NB = "10"
d = sv.prepare(io.layer("subscribers"))
sc = d[d["in_scope"]].copy()
lo = sc["RatePlan"].map({"Bottom": 30, "Middle": 45, "Top": 75})
hi = sc["RatePlan"].map({"Bottom": 40, "Middle": 60, "Top": 120})
sc["FeeTier"] = np.where(sc["MonthlyFee"] <= lo, "Low", np.where(sc["MonthlyFee"] >= hi, "High", "Mid"))
sc["StartYear"] = sc["StartDate"].dt.year.astype(str)
print(f"in-scope subscribers {len(sc):,}; stops {sc['event'].sum():,}")
display(pd.crosstab(sc["RatePlan"], sc["FeeTier"]))
display(sc["StopTypeName"].value_counts().to_frame("in-scope subscribers"))

# %% [markdown]
# ## Analysis
# ### 1. Cox proportional hazards model (300k stratified sample)

# %%
N_SAMPLE = 300_000
STRATA = ["Market", "Channel", "RatePlan", "StartYear"]
smp = sc.groupby(STRATA, group_keys=False).sample(frac=N_SAMPLE / len(sc), random_state=config.SEED)
REF = {"Market": "Gotham", "Channel": "Dealer", "RatePlan": "Bottom", "FeeTier": "Mid", "StartYear": "2004"}
FACTORS = list(REF)

def design(df, factors=FACTORS):
    X = pd.get_dummies(df[factors], dtype=float)
    X = X.drop(columns=[f"{f}_{REF[f]}" for f in factors])
    X = X.loc[:, X.std() > 0]
    X["T"] = df["Tenure"].to_numpy() + 0.5
    X["E"] = df["event"].to_numpy()
    return X

# the sample mirrors the population
mix = pd.concat({"population": sc[FACTORS].apply(lambda s: s.value_counts(normalize=True)).stack(),
                 "sample": smp[FACTORS].apply(lambda s: s.value_counts(normalize=True)).stack()}, axis=1)
print(f"sample {len(smp):,} subscribers, {smp['event'].sum():,} stops; max |share difference| vs population = "
      f"{(mix['population'] - mix['sample']).abs().max():.4%}")

def hr_table(cph, model, n, events):
    s = cph.summary
    t = pd.DataFrame({"model": model, "covariate": s.index, "hr": s["exp(coef)"], "lower": s["exp(coef) lower 95%"],
                      "upper": s["exp(coef) upper 95%"], "p": s["p"], "n": n, "events": events}).reset_index(drop=True)
    t["factor"] = t["covariate"].str.split("_").str[0]
    t["level"] = t["covariate"].str.split("_", n=1).str[1]
    t["reference"] = t["factor"].map(REF)
    t["p_holm"] = stats.holm(t["p"])
    t["material"] = ((t["hr"] <= 0.8) | (t["hr"] >= 1.25)) & ((t["upper"] < 1) | (t["lower"] > 1))
    return t

Xs = design(smp)
cph = CoxPHFitter().fit(Xs, "T", "E")
main = hr_table(cph, "main", len(Xs), int(Xs["E"].sum()))
print(f"concordance {cph.concordance_index_:.3f}; log-likelihood ratio test chi2 {cph.log_likelihood_ratio_test().test_statistic:,.0f}")
display(main[["factor", "level", "reference", "hr", "lower", "upper", "p_holm", "material"]].round(4))

# %% [markdown]
# ### 2. Proportional-hazards check, stratified and time-split models

# %%
sub = smp.groupby(STRATA, group_keys=False).sample(frac=30_000 / len(smp), random_state=config.SEED)
Xsub = design(sub)
cph_sub = CoxPHFitter().fit(Xsub, "T", "E")
ph = proportional_hazard_test(cph_sub, Xsub, time_transform="rank").summary.reset_index()
ph.columns = ["covariate", "chi2", "p", "log2p"]
ph["p_holm"] = stats.holm(ph["p"])
ph["factor"] = ph["covariate"].str.split("_").str[0]
display(ph.sort_values("chi2", ascending=False).round(4))
ph_fail = ph[ph["p_holm"] < 0.05]
worst = ph.groupby("factor")["chi2"].sum().idxmax()
print(f"PH violated (Holm p < 0.05) for {len(ph_fail)} of {len(ph)} covariates; largest violation: {worst}")

# %%
# (a) stratified on Channel and RatePlan, the hypothesis factors that fail PH (their effects move into
#     stratum-specific baselines, so the remaining HRs no longer average opposite channel / plan effects)
STRAT_ON = ["Channel", "RatePlan"]
Xstr = design(smp, [f for f in FACTORS if f not in STRAT_ON])
for f in STRAT_ON:
    Xstr[f] = smp[f].to_numpy()
cph_str = CoxPHFitter().fit(Xstr, "T", "E", strata=STRAT_ON)
strat = hr_table(cph_str, "stratified_Channel_RatePlan", len(Xstr), int(Xstr["E"].sum()))
# (b) time split at day 365: days 0-364 and day 365 onwards (delayed entry at 365)
w1 = Xs.copy()
w1["E"] = ((Xs["E"] == 1) & (Xs["T"] < 365)).astype(int)
w1["T"] = Xs["T"].clip(upper=365)
X2 = design(smp[smp["Tenure"] >= 365])
X2["entry"] = 365.0
cph_w1 = CoxPHFitter().fit(w1, "T", "E")
cph_w2 = CoxPHFitter().fit(X2, "T", "E", entry_col="entry")
win1 = hr_table(cph_w1, "days_0_364", len(w1), int(w1["E"].sum()))
win2 = hr_table(cph_w2, "days_365_plus", len(X2), int(X2["E"].sum()))
split = win1[["factor", "level", "hr", "lower", "upper"]].merge(win2[["factor", "level", "hr", "lower", "upper"]],
                                                                on=["factor", "level"], how="outer", suffixes=("_0_364", "_365_plus"))
split = split.merge(main[["factor", "level", "hr"]].rename(columns={"hr": "hr_main"}), on=["factor", "level"])
display(split.round(3))
display(strat[["factor", "level", "hr", "lower", "upper", "p_holm"]].round(3))

# %%
fig, ax = plt.subplots(figsize=(9, 6))
m = main.iloc[::-1].reset_index(drop=True)
y = np.arange(len(m))
col = [config.PALETTE[0] if r else config.GREY for r in m["material"]]
ax.axvspan(0.8, 1.25, color=config.LIGHT, alpha=0.3, lw=0)
ax.axvline(1, color=config.GREY, lw=0.8)
for yi, (h, l, u, c) in enumerate(zip(m["hr"], m["lower"], m["upper"], col)):
    ax.errorbar([h], [yi], xerr=[[h - l], [u - h]], fmt="none", ecolor=c, capsize=3)
ax.scatter(m["hr"], y, color=col, zorder=3)
for yi, (h, u) in enumerate(zip(m["hr"], m["upper"])):
    ax.annotate(f"{h:.2f}", (u, yi), xytext=(5, 0), textcoords="offset points", va="center", fontsize=8.5)
ax.set_yticks(y); ax.set_yticklabels([f"{f}: {l} vs {r}" for f, l, r in zip(m["factor"], m["level"], m["reference"])])
ax.set_xscale("log"); ax.set_xticks([0.5, 0.67, 0.8, 1, 1.25, 1.5]); ax.set_xticklabels(["0.5", "0.67", "0.8", "1", "1.25", "1.5"])
ax.minorticks_off()
ax.set_xlabel("Hazard ratio (95% CI, log scale); shaded band 0.8-1.25 = not material")
top2 = main.loc[(main["hr"] - 1).abs().sort_values(ascending=False).index[:2]]
lowest, highest = main.loc[main["hr"].idxmin()], main.loc[main["hr"].idxmax()]
ax.set_title(f"Holding other factors fixed, {lowest['level']} has the lowest stop hazard (HR {lowest['hr']:.2f}) "
             f"and the {highest['level']} plan the highest ({highest['hr']:.2f})", fontsize=11)
viz.save(fig, "cox_hazard_ratios", NB); plt.show()

# %%
fig, ax = plt.subplots(figsize=(9, 6))
s2 = split.iloc[::-1].reset_index(drop=True)
y = np.arange(len(s2))
ax.axvspan(0.8, 1.25, color=config.LIGHT, alpha=0.3, lw=0)
ax.axvline(1, color=config.GREY, lw=0.8)
for yi, (a, b) in enumerate(zip(s2["hr_0_364"], s2["hr_365_plus"])):
    if pd.notna(a) and pd.notna(b):
        ax.plot([a, b], [yi, yi], color=config.LIGHT, lw=2, zorder=1)
ax.scatter(s2["hr_0_364"], y, color=config.PALETTE[0], label="Days 0-364", zorder=3)
ax.scatter(s2["hr_365_plus"], y, color=config.PALETTE[1], marker="D", label="Day 365 onwards", zorder=3)
ax.set_yticks(y); ax.set_yticklabels([f"{f}: {l}" for f, l in zip(s2["factor"], s2["level"])])
ax.set_xscale("log"); ax.set_xticks([0.3, 0.5, 0.8, 1, 1.25, 2, 3]); ax.set_xticklabels(["0.3", "0.5", "0.8", "1", "1.25", "2", "3"])
ax.minorticks_off()
ax.set_xlabel("Hazard ratio (log scale) by tenure window")
ax.legend(loc="lower right")
big = split.assign(shift=(np.log(split["hr_365_plus"]) - np.log(split["hr_0_364"])).abs()).sort_values("shift", ascending=False).iloc[0]
ax.set_title(f"Proportional hazards fails: {big['factor']} {big['level']} moves from HR {big['hr_0_364']:.2f} "
             f"in year 1 to {big['hr_365_plus']:.2f} after", fontsize=11)
viz.save(fig, "hr_time_split", NB); plt.show()

# %% [markdown]
# ### 3. Stop types: cause-specific hazards and cumulative incidence

# %%
CAUSES = {"V": "Voluntary", "I": "Involuntary", "M": "Migration"}
cs = []
for k, name in CAUSES.items():
    Xk = Xs.copy()
    Xk["E"] = ((smp["StopType"] == k).to_numpy()).astype(int)
    cs.append(hr_table(CoxPHFitter().fit(Xk, "T", "E"), f"cause_{name}", len(Xk), int(Xk["E"].sum())))
cs = pd.concat(cs, ignore_index=True)
display(cs.pivot_table(index=["factor", "level"], columns="model", values="hr", sort=False).round(3))
print(cs.groupby("model")["events"].first().to_dict())

cif = sv.cumulative_incidence(sc["Tenure"], sc["StopType"].where(sc["event"] == 1), list(CAUSES))
gap = (cif[[f"cif_{k}" for k in CAUSES]].sum(axis=1) - (1 - cif["survival"] * (1 - sv.life_table(sc["Tenure"], sc["event"])["hazard"]))).abs().max()
print(f"check: sum of CIFs vs 1 - S (end of day) max |diff| = {gap:.1e}")
cif_pts = cif.set_index("tenure_days").loc[[90, 365, 730, 1095], [f"cif_{k}" for k in CAUSES]]
display(cif_pts.round(4))
cif_plan = {}
for p, x in sc.groupby("RatePlan"):
    c = sv.cumulative_incidence(x["Tenure"], x["StopType"].where(x["event"] == 1), list(CAUSES))
    cif_plan[p] = c.loc[365, [f"cif_{k}" for k in CAUSES]]
cif_plan = pd.DataFrame(cif_plan).T
display(cif_plan.round(4))

# %%
fig, axes = plt.subplots(1, 2, figsize=(14, 4.8), gridspec_kw={"width_ratios": [1.3, 1]})
ax = axes[0]
c = cif[sv.life_table(sc["Tenure"], sc["event"])["at_risk"] >= 1000]
for i, (k, name) in enumerate(CAUSES.items()):
    ax.plot(c["tenure_days"], c[f"cif_{k}"], color=config.PALETTE[i], lw=2, label=name)
ax.set_xticks([0, 180, 365, 730, 1095]); ax.set_xlim(0, 1300)
ax.yaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1, decimals=0))
ax.set_xlabel("Tenure (days)"); ax.set_ylabel("Cumulative incidence of stops")
viz.label_lines(ax, fmt="{:.1%}")
ax.set_title(f"Year 1: involuntary {cif_pts.loc[365, 'cif_I']:.1%} ~ voluntary {cif_pts.loc[365, 'cif_V']:.1%} of starts;\n"
             f"by day 1095 voluntary leads {cif_pts.loc[1095, 'cif_V']:.1%} vs {cif_pts.loc[1095, 'cif_I']:.1%}", fontsize=11)
ax = axes[1]
xx = np.arange(len(cif_plan))
w = 0.27
for i, (k, name) in enumerate(CAUSES.items()):
    ax.bar(xx + (i - 1) * w, cif_plan[f"cif_{k}"], w, color=config.PALETTE[i], label=name)
    for xi, v in zip(xx, cif_plan[f"cif_{k}"]):
        ax.annotate(f"{v:.1%}", (xi + (i - 1) * w, v), xytext=(0, 2), textcoords="offset points", ha="center", fontsize=8)
ax.set_xticks(xx); ax.set_xticklabels(cif_plan.index)
ax.yaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1, decimals=0))
ax.set_ylabel("Share of starts stopped by day 365")
ax.legend(loc="upper left")
ax.set_title(f"Top plan: involuntary stops {cif_plan.loc['Top', 'cif_I']:.1%} by day 365\n"
             f"vs {cif_plan.loc['Bottom', 'cif_I']:.1%} on Bottom", fontsize=11)
viz.save(fig, "cumulative_incidence_stop_type", NB); plt.show()

# %%
fig, ax = plt.subplots(figsize=(9, 6))
piv = cs.pivot_table(index=["factor", "level"], columns="model", values="hr", sort=False)
piv = piv.iloc[::-1]
y = np.arange(len(piv))
ax.axvspan(0.8, 1.25, color=config.LIGHT, alpha=0.3, lw=0)
ax.axvline(1, color=config.GREY, lw=0.8)
for i, (name, mk) in enumerate(zip(CAUSES.values(), ["o", "s", "D"])):
    ax.scatter(piv[f"cause_{name}"], y + (i - 1) * 0.22, color=config.PALETTE[i], marker=mk, label=name, zorder=3)
ax.set_yticks(y); ax.set_yticklabels([f"{f}: {l}" for f, l in piv.index])
ax.set_xscale("log"); ax.set_xticks([0.2, 0.5, 0.8, 1, 1.25, 2, 4]); ax.set_xticklabels(["0.2", "0.5", "0.8", "1", "1.25", "2", "4"])
ax.minorticks_off()
ax.set_xlabel("Cause-specific hazard ratio (log scale; other stop types censored)")
ax.legend(loc="lower right")
ti = cs[(cs["model"] == "cause_Involuntary") & (cs["covariate"] == "RatePlan_Top")].iloc[0]
tv = cs[(cs["model"] == "cause_Voluntary") & (cs["covariate"] == "RatePlan_Top")].iloc[0]
ax.set_title(f"Drivers differ by stop type: Top plan HR {ti['hr']:.2f} for involuntary vs {tv['hr']:.2f} for voluntary stops", fontsize=11)
viz.save(fig, "cause_specific_hr", NB); plt.show()

# %% [markdown]
# ### 4. Decision: retention programme by tenure window, channel and plan
# Value at stake per cell = expected stops per year in the window x retention uplift x monthly fee x months retained.
# * Annual starts = 2005 in-scope starts (the one complete calendar year observed for every market).
# * Expected stops per start in window [a, b] = S(a) - S(b + 1) from the cell's own KM curve (all in-scope subscribers).
# * **Retention uplift = 10%** of those stops avoided (stated assumption, to be tested in a pilot).
# * Months retained = expected months subscribed in the 12 months after the window for a subscriber who survives it,
#   sum of S(t) / S(b + 1) for t = b + 1 .. b + 365, divided by 30.44 (from the same KM curve).
# * Fee = cell mean `MonthlyFee`.
# * The value is **gross subscription revenue** before the cost of the offer, discount or contact. "A year" means per
#   year's intake of new subscribers (one annual start cohort), with the revenue arriving over up to about two years after
#   start. The 10% is applied to all stops; because about half of first-year stops are involuntary (non-payment), where
#   the right lever is credit / billing action rather than a retention offer, the voluntary-only value is shown as well.

# %%
UPLIFT = 0.10
starts = sc[sc["StartYear"] == "2005"].groupby(["Channel", "RatePlan"]).size()
cells = []
for (ch, pl), x in sc.groupby(["Channel", "RatePlan"]):
    lt = sv.life_table(x["Tenure"], x["event"], max_t=1095)
    S = lt["survival"].to_numpy()
    fee = x["MonthlyFee"].mean()
    cv = sv.cumulative_incidence(x["Tenure"], x["StopType"].where(x["event"] == 1), ["V"], max_t=1095)["cif_V"].to_numpy()
    for a, b, name in sv.WINDOWS:
        p_stop = S[a] - S[b + 1]
        p_vol = cv[b] - (cv[a - 1] if a > 0 else 0.0)        # voluntary stops on days a..b per start
        months = S[b + 1: b + 366].sum() / S[b + 1] / 30.44
        n_start = starts.get((ch, pl), 0)
        cells.append({"window": name, "window_sort": a, "channel": ch, "plan": pl, "annual_starts": n_start,
                      "reach_window": n_start * S[a], "p_stop_in_window": p_stop, "stops_per_year": n_start * p_stop,
                      "vol_stops_per_year": n_start * p_vol, "monthly_fee": fee, "months_retained": months})
vs = pd.DataFrame(cells)
vs["stops_avoided"] = vs["stops_per_year"] * UPLIFT
vs["value_at_stake"] = vs["stops_avoided"] * vs["monthly_fee"] * vs["months_retained"]
vs["value_voluntary"] = vs["vol_stops_per_year"] * UPLIFT * vs["monthly_fee"] * vs["months_retained"]
vs["value_per_contact"] = vs["value_at_stake"] / vs["reach_window"]
vs = vs.sort_values("value_at_stake", ascending=False).reset_index(drop=True)
vs["rank"] = np.arange(1, len(vs) + 1)
vs["cum_share"] = vs["value_at_stake"].cumsum() / vs["value_at_stake"].sum()
total = vs["value_at_stake"].sum()
top10 = vs.head(10)
print(f"all 48 cells: {vs['stops_avoided'].sum():,.0f} stops avoided a year, value ${total / 1e6:.2f}M a year at {UPLIFT:.0%} uplift")
print(f"top 10 cells: {top10['stops_avoided'].sum():,.0f} stops avoided, ${top10['value_at_stake'].sum() / 1e6:.2f}M "
      f"({top10['value_at_stake'].sum() / total:.0%} of the total) from {top10['reach_window'].sum() / vs['reach_window'].sum():.0%} of the window contacts")
total_vol = vs["value_voluntary"].sum()
print(f"voluntary stops only: ${total_vol / 1e6:.2f}M a year ({total_vol / total:.0%} of the total); "
      f"months retained per saved subscriber: {vs['months_retained'].min():.1f}-{vs['months_retained'].max():.1f} across all 48 cells, "
      f"{top10['months_retained'].min():.1f}-{top10['months_retained'].max():.1f} in the top 10")
by_window = vs.groupby(["window_sort", "window"])[["stops_per_year", "stops_avoided", "value_at_stake", "value_voluntary"]].sum().reset_index()
display(by_window.round(0))
vpc = vs.sort_values("value_per_contact", ascending=False).reset_index(drop=True)
vpc["vpc_rank"] = np.arange(1, len(vpc) + 1)
print("highest value per subscriber reaching the window (all 48 cells):")
display(vpc.head(5)[["vpc_rank", "window", "channel", "plan", "reach_window", "value_per_contact", "value_at_stake"]].round(2))
display(top10[["rank", "window", "channel", "plan", "annual_starts", "p_stop_in_window", "stops_avoided", "monthly_fee",
               "months_retained", "value_at_stake", "value_per_contact", "cum_share"]].round(3))

# %%
fig, ax = plt.subplots(figsize=(10, 5.2))
t = top10.iloc[::-1]
lab = [f"{w} d | {c} | {p}" for w, c, p in zip(t["window"], t["channel"], t["plan"])]
ax.barh(lab, t["value_at_stake"] / 1e3, color=config.PALETTE[0])
for yi, (v, n) in enumerate(zip(t["value_at_stake"], t["stops_avoided"])):
    ax.annotate(f"${v / 1e3:,.0f}k ({n:,.0f} stops)", (v / 1e3, yi), xytext=(4, 0), textcoords="offset points", va="center", fontsize=9)
ax.set_xlabel(f"Value at stake per year ($ thousand) at {UPLIFT:.0%} fewer stops")
ax.set_xlim(0, top10["value_at_stake"].max() / 1e3 * 1.3)
ax.set_title(f"Ten cells hold {top10['value_at_stake'].sum() / total:.0%} of the ${total / 1e6:.1f}M a year at stake;\n"
             f"{top10.iloc[0]['window']}-day {top10.iloc[0]['channel']} {top10.iloc[0]['plan']} subscribers come first", fontsize=11)
viz.save(fig, "retention_value_at_stake", NB); plt.show()

# %% [markdown]
# ### 5. Exports

# %%
hr_all = pd.concat([main, strat, win1, win2, cs], ignore_index=True)
MODEL_SORT = {m: i for i, m in enumerate(hr_all["model"].unique())}
FACTOR_SORT = {f: i for i, f in enumerate(FACTORS)}
hr_all["model_sort"] = hr_all["model"].map(MODEL_SORT)
hr_all["covariate_sort"] = hr_all["factor"].map(FACTOR_SORT) * 10 + hr_all.groupby(["model", "factor"]).cumcount()
hr_out = hr_all[["model", "factor", "level", "reference", "covariate", "hr", "lower", "upper", "p", "p_holm", "material",
                 "n", "events", "model_sort", "covariate_sort"]]
print(io.export_csv(hr_out, "10_hazard_ratios"))
hr_all["item"] = hr_all["factor"] + ": " + hr_all["level"]
vs["item"] = vs["window"] + " d | " + vs["channel"] + " | " + vs["plan"]
cif_long = cif_pts.reset_index().melt(id_vars="tenure_days", var_name="cause", value_name="cif")
cif_long["cause"] = cif_long["cause"].str[-1].map(CAUSES)
cif_long["cause_sort"] = cif_long["cause"].map({v: i for i, v in enumerate(CAUSES.values())})
results = [
    report.results_rows("cox_hazard_ratio", hr_all, item="item", series="model", value="hr", lower="lower", upper="upper",
                        n="events", item_sort="covariate_sort", series_sort="model_sort"),
    report.results_rows("retention_value_at_stake", vs, item="item", value="value_at_stake", n="stops_avoided", item_sort="rank"),
    report.results_rows("cumulative_incidence_by_cause", cif_long, item="cause", x="tenure_days", value="cif",
                        item_sort="cause_sort"),
    report.results_rows("ph_test_chi2", ph, item="covariate", value="chi2"),
]
results = pd.concat([r.astype({c: "float64" for c in ["x", "lower", "upper", "n"]}) for r in results], ignore_index=True)
results.to_csv(config.OUTPUTS / "results" / f"{NB}.csv", index=False)
print(results.groupby("result_set").size().to_dict())

# %% [markdown]
# ## Conclusion

# %%
from IPython.display import Markdown
reg = report.Register(NB)
H9F = ["Market", "Channel", "RatePlan"]
h9 = main[main["factor"].isin(H9F)]
sig = h9[(h9["upper"] < 1) | (h9["lower"] > 1)]
mat = h9[h9["material"]]
verdict = "Supported" if len(mat) else ("Partly supported" if len(sig) else "Rejected")   # the brief's rule, main model
# robustness: material levels that keep their direction in both tenure windows; the anchor also passes PH
ph_p = ph.set_index("covariate")["p_holm"]
sp = split.set_index(["factor", "level"]); st = strat.set_index(["factor", "level"]); mn = main.set_index(["factor", "level"])
def matl(h):
    return h <= 0.8 or h >= 1.25
anchor = []
for _, r in mat.iterrows():
    k = (r["factor"], r["level"])
    w1h, w2h = sp.loc[k, "hr_0_364"], sp.loc[k, "hr_365_plus"]
    if matl(w1h) and matl(w2h) and np.sign(np.log(w1h)) == np.sign(np.log(w2h)):
        anchor.append({"factor": k[0], "level": k[1], "covariate": r["covariate"], "hr_main": r["hr"],
                       "ph_holm_p": ph_p[r["covariate"]], "hr_0_364": w1h, "hr_365_plus": w2h,
                       "hr_stratified": st.loc[k, "hr"] if k in st.index else np.nan})
anchor = pd.DataFrame(anchor)
display(anchor.round(3))
key = anchor.sort_values("ph_holm_p", ascending=False).iloc[0]       # the robust level that best satisfies PH
sm, stn, top = mn.loc[(key["factor"], key["level"])], sp.loc[("Channel", "Store")], sp.loc[("RatePlan", "Top")]
reg.record("H9", "Market, channel and rate plan materially change stop hazard.", 'Supported if at least one factor level has HR <= 0.8 or >= 1.25 with 95% CI excluding 1; Partly if only factors with 0.8-1.25 are significant; else Rejected.',
           "Cox PH (300k stratified sample, Efron ties) + Schoenfeld PH check; robustness: model stratified on Channel "
           "and RatePlan, and time-split at day 365", verdict,
           statistic=float(cph.log_likelihood_ratio_test().test_statistic), p_value=float(sm["p"]), p_holm=float(sm["p_holm"]),
           effect_size=float(sm["hr"]), effect_metric=f"HR {key['level']} vs {REF[key['factor']]} (main model)",
           evidence=(f"Anchor: {key['level']} vs {REF[key['factor']]} HR {sm['hr']:.2f} [{sm['lower']:.2f}-{sm['upper']:.2f}], "
                     f"passes PH (Holm p {key['ph_holm_p']:.2f}), {key['hr_0_364']:.3f} in days 0-364 and {key['hr_365_plus']:.3f} "
                     f"from day 365, {key['hr_stratified']:.3f} stratified on channel and plan. Supporting: Store vs Dealer "
                     f"{stn['hr_0_364']:.2f} / {stn['hr_365_plus']:.2f} (non-PH). Top vs Bottom plan is tenure-dependent: "
                     f"{top['hr_0_364']:.2f} in days 0-364, {top['hr_365_plus']:.2f} from day 365 (main-model average "
                     f"{mn.loc[('RatePlan', 'Top'), 'hr']:.2f}, not to be read alone)."),
           caveat="PH fails for channel and plan; their main-model HRs are tenure averages. Observational: channel and market "
                  "effects may reflect unmeasured mix (handset, contract type).")
hyp = reg.save(); display(hyp[["hypothesis", "verdict", "statistic", "p_value", "effect_size", "evidence"]])

# every number quoted in the conclusion and recommendations below is computed here
ctl = main[main["factor"] == "FeeTier"].set_index("level").loc["High"]
small = h9[~h9["material"] & ((h9["upper"] < 1) | (h9["lower"] > 1))]
s1, s2 = sp.loc[("Channel", "Mail")], sp.loc[("Channel", "Chain")]
c = cph.concordance_index_
csm = cs.set_index(["model", "factor", "level"])
v0 = vpc.head(3)
mat_txt = "; ".join(f"{l} vs {r} HR {h:.2f} ({a:.2f}-{b:.2f})" for l, r, h, a, b in
                    zip(mat["level"], mat["reference"], mat["hr"], mat["lower"], mat["upper"]))
small_txt = ", ".join(f"{l} ({h:.2f})" for l, h in zip(small["level"], small["hr"]))
vpc_txt = "; ".join(f"{r.channel} {r.plan} days {r.window} (${r.value_per_contact:.1f} per subscriber reaching the window)"
                    for r in v0.itertuples())
txt = f"""
**H9 {verdict}.** The Cox model (sample of {len(Xs):,} subscribers, {int(Xs['E'].sum()):,} stops) finds {len(mat)} levels of
the hypothesis factors that pass the materiality rule: {mat_txt}. The fee-tier control is also outside the band (an
above-typical fee within a plan has HR {ctl['hr']:.2f}), but it is not part of H9. {small_txt} are significant but inside
the 0.8-1.25 band.

**What the verdict rests on.** Proportional hazards fails for {len(ph_fail)} of {len(ph)} covariates, mainly Channel and
RatePlan. The main-model Channel and RatePlan HRs (Top {mn.loc[('RatePlan', 'Top'), 'hr']:.2f}, Chain
{mn.loc[('Channel', 'Chain'), 'hr']:.2f}, Mail {mn.loc[('Channel', 'Mail'), 'hr']:.2f}) are therefore **averages over tenure and
should not be read alone**. In days 0-364, Mail ({s1['hr_0_364']:.2f}), Chain ({s2['hr_0_364']:.2f}) and Top
({top['hr_0_364']:.2f}) stop much faster than Dealer / Bottom. From day 365 the order reverses (Mail
{s1['hr_365_plus']:.2f}, Chain {s2['hr_365_plus']:.2f}, Top {top['hr_365_plus']:.2f}) as Dealer contracts reach their
anniversary. The verdict rests on **{key['level']} vs {REF[key['factor']]}**. It passes the PH test (Holm p
{key['ph_holm_p']:.2f}) and is material in both tenure windows ({key['hr_0_364']:.3f} / {key['hr_365_plus']:.3f}) and in the
model stratified on channel and plan ({key['hr_stratified']:.3f}). Store vs Dealer is supporting evidence: it is material
in the same direction in both windows ({stn['hr_0_364']:.2f} / {stn['hr_365_plus']:.2f}), but its effect is not proportional.

**Concordance {c:.3f}.** The model ranks a random pair of subscribers correctly only about {100 * (c - 0.5):.0f} points
more often than chance. That is modest discrimination: the model explains which segments stop faster but is not good
enough to target individuals. It is probably understated, because the model ignores the time-varying channel and plan
effects shown above.

**Stop types.** In year one, involuntary stops are as frequent as voluntary ones ({cif_pts.loc[365, 'cif_I']:.1%} vs
{cif_pts.loc[365, 'cif_V']:.1%} of starts by day 365). By day 1095 voluntary stops lead ({cif_pts.loc[1095, 'cif_V']:.1%} vs
{cif_pts.loc[1095, 'cif_I']:.1%}); migration is {cif_pts.loc[1095, 'cif_M']:.1%}. The Top plan's cause-specific HR is
{csm.loc[('cause_Involuntary', 'RatePlan', 'Top'), 'hr']:.2f} for involuntary stops and
{csm.loc[('cause_Voluntary', 'RatePlan', 'Top'), 'hr']:.2f} for voluntary ones. Mail and Chain raise the involuntary hazard
({csm.loc[('cause_Involuntary', 'Channel', 'Mail'), 'hr']:.2f}, {csm.loc[('cause_Involuntary', 'Channel', 'Chain'), 'hr']:.2f}) but
not the voluntary one. By day 365, {cif_plan.loc['Top', 'cif_I']:.1%} of Top-plan starts have stopped involuntarily, against
{cif_plan.loc['Bottom', 'cif_I']:.1%} on Bottom.

**Value at stake.** Avoiding {UPLIFT:.0%} of stops across the 48 window x channel x plan cells saves about
{vs['stops_avoided'].sum():,.0f} stops. That is worth **${total / 1e6:.1f}M of gross subscription revenue per year's intake of
new subscribers**, before the cost of offers or contacts, with the revenue arriving over up to about two years after
start. Counting voluntary stops only (where a retention offer is the right lever), the value is
**${total_vol / 1e6:.1f}M** ({total_vol / total:.0%} of the total). A saved subscriber stays for
{vs['months_retained'].min():.1f}-{vs['months_retained'].max():.1f} expected months across the 48 cells
({top10['months_retained'].min():.1f}-{top10['months_retained'].max():.1f} in the ten largest cells). The ten largest cells hold
${top10['value_at_stake'].sum() / 1e6:.2f}M ({top10['value_at_stake'].sum() / total:.0%}), but they also need
{top10['reach_window'].sum() / vs['reach_window'].sum():.0%} of the window contacts. Ranking cells by total value gives scale,
not efficiency.

## Recommendations
* **Retention programme (owner: Head of Retention).** Start with {vs.iloc[0]['channel']} {vs.iloc[0]['plan']}-plan
  subscribers in days {vs.iloc[0]['window']}, using an anniversary renewal offer 30-45 days before day 365
  (${vs.iloc[0]['value_at_stake'] / 1e6:.1f}M gross, ${vs.iloc[0]['value_voluntary'] / 1e6:.1f}M voluntary-only). Then cover
  {vs.iloc[1]['channel']} {vs.iloc[1]['plan']} in days {vs.iloc[1]['window']} and {vs.iloc[2]['window']}. Run it as a pilot with
  a randomised hold-out per cell, so that the {UPLIFT:.0%} uplift and the offer cost are measured, not assumed.
* **Costly one-to-one contact (owner: Head of Retention).** Use it where the value per contact is highest across all 48
  cells: {vpc_txt}.
* **Top plan and Mail / Chain early life (owner: Credit / Billing).** Involuntary stops drive these segments. Use a credit
  check at sale and a payment-reminder sequence before suspension, instead of a discount offer.
* **Market (owner: Regional GM).** After adjustment, Gotham's stop hazard is about {1 / sm['hr']:.1f}x Smallville's, in both
  tenure windows. Review Gotham network quality and competitor pricing before spending on offers there.
* **Pricing (owner: Product).** Above-typical fees within a plan raise the year-one hazard (HR
  {sp.loc[('FeeTier', 'High'), 'hr_0_364']:.2f} in days 0-364) and involuntary stops
  ({csm.loc[('cause_Involuntary', 'FeeTier', 'High'), 'hr']:.2f}). Test whether moving those subscribers to the plan's typical
  fee pays back.
"""
display(Markdown(txt.replace("$", "&#36;")))   # literal dollar signs, not LaTeX

# %% [markdown]
# **Data caveats.** Cox models are fitted on a 300k deterministic stratified sample (seed 42) of the 2.94M in-scope
# subscribers. The PH test uses a 30k sub-sample, so the size of the time-split HR shift, not the p-value, is the real
# evidence of non-proportionality. The cause-specific models are not PH-checked, and voluntary stops carry the
# anniversary spike. Left truncation (stops recorded from 2004; Smallville from 2004-10-27) and the data end (2006-12-28)
# limit follow-up to about 3 years. 2006 starters therefore inform only the first year, and the day-365+ model has no
# 2006 starters. Fee tiers are defined within plan by this notebook; they are not a model column. Migration has only 853
# events in the sample, so its HRs are imprecise. The value at stake uses an assumed 10% uplift, 2005 start volumes and
# KM-based months retained over the following 12 months, and it is gross of offer cost: it sizes a pilot and is not a
# forecast. Hazard ratios are associations, not causal effects.
