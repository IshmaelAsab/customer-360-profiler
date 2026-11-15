# %% [markdown]
# # 02 Method cross-checks: every headline statistic by two independent routes
#
# ## Introduction and objectives
# Before any hypothesis is tested, the headline statistics the board will see are computed twice, by independent routes,
# and compared: (a) two Python routes (different tables or formulas), and (b) Python against the Power BI result exported
# in Phase 2 (`_DaxValidation\reference`). A disagreement stops the analysis.
#
# | Check | Route A | Route B |
# |---|---|---|
# | Revenue | sum of order headers | sum of order lines |
# | Households / repeat rate | groupby of orders | household signature table |
# | Repeat rate | households with 2+ orders | multi-member households (finding from Phase 1) |
# | Top-20% revenue share, median and P90 household revenue | numpy | Power BI measures |
# | Weekend order share | orders x calendar | Power BI measure |
# | Kaplan-Meier survival at 90 / 365 / 730 days | cumulative product of daily hazards | lifelines (day-shifted) and Power BI |
# | ZIP slope (pattern 9) | intermediate sums | expanded formula and numpy least squares |
#
# ## Review
# The reference chapter repeatedly shows two formulations of the same quantity (pivot vs row slopes; intermediate vs
# expanded sums) to keep SQL auditable. This notebook applies that habit to every headline number.
#
# ## Methodology
# Tolerance: relative 1e-9 for numbers that should be identical; exact for counts.

# %%
import json
import numpy as np, pandas as pd
from c360lib import config, io
pd.set_option("display.width", 180)
REF = config.VALIDATION / "reference"
def pbi(grain, measure, key=None):
    r = pd.read_csv(REF / f"{grain}.csv", dtype=str, keep_default_na=False)
    r = r[r["measure"] == measure]
    if key is not None:
        r = r[r["key"].map(lambda k: key in json.loads(k).values())]
    return float(r["value"].iloc[0])
orders, lines = io.layer("orders"), io.layer("order_lines")
sig = io.layer("signature_2016")
checks = []
def check(name, a, b, label_a, label_b, rtol=1e-9):
    ok = bool(np.isclose(float(a), float(b), rtol=rtol, atol=1e-9))
    checks.append({"statistic": name, "route_a": label_a, "value_a": float(a), "route_b": label_b, "value_b": float(b), "match": ok})

# %% [markdown]
# ## Analysis
# ### Revenue, households, repeat

# %%
check("Revenue", orders["TotalPrice"].sum(), lines["TotalPrice"].sum(), "order headers", "order lines")
check("Revenue", orders["TotalPrice"].sum(), pbi("total", "Revenue"), "Python", "Power BI")
known = orders[orders["HouseholdId"] != 0]
n_hh = known["HouseholdId"].nunique()
check("Households", n_hh, io.layer("households").query("HouseholdId != 0").shape[0], "orders groupby", "households table")
check("Households", n_hh, pbi("total", "Households"), "Python", "Power BI")
vc = known["HouseholdId"].value_counts()
repeat = (vc >= 2).mean()
members = io.layer("households").query("HouseholdId != 0")["Members"]
check("Repeat household rate", repeat, (members >= 2).mean(), "households with 2+ orders", "multi-member households")
check("Repeat household rate", repeat, pbi("total", "Repeat Household Rate"), "Python", "Power BI")

# %% [markdown]
# ### Distribution statistics

# %%
rev = known.groupby("HouseholdId")["TotalPrice"].sum().sort_values(ascending=False)
k = int(np.ceil(len(rev) * 0.2))
thr = rev.iloc[k - 1]
top = rev[rev >= thr].sum() / rev.sum()   # TOPN includes ties at the boundary, as DAX does
check("Top 20% household revenue share", top, pbi("total", "Top 20% Household Revenue Share"), "Python (ties included)", "Power BI")
check("Median household revenue", np.median(rev), pbi("total", "Median Household Revenue"), "numpy median", "Power BI")
check("P90 household revenue", np.percentile(rev, 90), pbi("total", "P90 Household Revenue"), "numpy percentile", "Power BI", rtol=1e-6)
pos = orders[(orders["TotalPrice"] > 0) & (orders["NumUnits"] > 0)]
check("Weekend order share", pos["DOW"].isin(["Sat", "Sun"]).mean(), pbi("total", "Weekend Order Share"), "orders x calendar", "Power BI")
check("Weekend order share", (pos["OrderDate"].dt.dayofweek >= 5).mean(), pos["DOW"].isin(["Sat", "Sun"]).mean(), "date arithmetic", "calendar table")

# %% [markdown]
# ### Kaplan-Meier survival (reference pattern 1)

# %%
from lifelines import KaplanMeierFitter
subs = io.layer("subscribers")
s = subs[subs["InSurvivalScope"] == "Yes"][["Tenure", "IsActive"]]
g = s.groupby("Tenure").agg(n=("IsActive", "size"), stops=("IsActive", lambda v: int((v == 0).sum())))
g["at_risk"] = g["n"][::-1].cumsum()[::-1]
g["h"] = g["stops"] / g["at_risk"]
surv_end = (1 - g["h"]).cumprod()                     # survival at the end of day t
kmf = KaplanMeierFitter().fit(s["Tenure"], event_observed=(s["IsActive"] == 0))
for t in (90, 365, 730):
    start_of_day = surv_end[surv_end.index < t].iloc[-1]   # DAX convention: product over k < t
    check(f"KM survival day {t}", start_of_day, pbi("tenure_grid", "Survival", str(t)), "cumulative product (k < t)", "Power BI")
    check(f"KM survival day {t}", start_of_day, kmf.survival_function_at_times(t - 1).iloc[0], "cumulative product (k < t)", "lifelines S(t-1)")

# %% [markdown]
# ### ZIP slope (reference pattern 9): three formulations

# %%
cut = config.CUTOFF
v = known[(known["OrderDate"] < cut) & (known["IsValidZip"] == "Yes")].copy()
v["ya"] = (cut.year - v["OrderDate"].dt.year).clip(upper=7)
piv = v.groupby(["ZipKey", "ya"])["HouseholdId"].nunique().unstack(fill_value=0).reindex(columns=range(1, 8), fill_value=0)
top_zip = piv.sum(axis=1).idxmax()
y = piv.loc[top_zip].to_numpy()[::-1].astype(float)  # x = 1 for Year 7+ ... 7 for Year 1
x = np.arange(1, 8, dtype=float)
n, sx, sy, sxx, sxy = 7, x.sum(), y.sum(), (x * x).sum(), (x * y).sum()
slope_inter = (n * sxy - sx * sy) / (n * sxx - sx * sx)
slope_expanded = (7 * (1 * y[0] + 2 * y[1] + 3 * y[2] + 4 * y[3] + 5 * y[4] + 6 * y[5] + 7 * y[6]) - 28 * y.sum()) / (7 * 140 - 28 ** 2)
check(f"ZIP slope ({top_zip})", slope_inter, slope_expanded, "intermediate sums", "expanded formula")
check(f"ZIP slope ({top_zip})", slope_inter, np.polyfit(x, y, 1)[0], "intermediate sums", "numpy least squares")
check("Relative-year households, Year 1", v.loc[v["ya"] == 1, "HouseholdId"].nunique(), pbi("relative_year", "ZIP Households (Relative Year)", "Year 1"), "Python", "Power BI")

# %%
res = pd.DataFrame(checks)
display(res)
res.to_csv(config.OUTPUTS / "02_crosschecks.csv", index=False)
assert res["match"].all(), res[~res["match"]]
print(f"{len(res)} cross-checks, all match")

# %% [markdown]
# ## Conclusion
# Every headline statistic agrees across independent routes and with Power BI (table above). Two results are worth
# carrying forward: the repeat-household rate equals the multi-member share exactly (each order creates a new customer
# record), and Kaplan-Meier survival in Power BI is survival at the *start* of day t, which equals lifelines' S(t-1).
#
# ## Recommendations
# Treat these numbers as the agreed baseline for all notebooks and for the report. Re-run this notebook after any data refresh.
#
# **Data caveats.** P90 uses linear interpolation (numpy default = PERCENTILEX.INC); the Top-20% share includes ties at
# the boundary, matching TOPN.
