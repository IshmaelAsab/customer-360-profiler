# %% [markdown]
# # 13 Propensity and value: who will buy next year, and what are they worth?
#
# ## Introduction and hypotheses
# The customer signature exists to feed models (reference chapter 13: inputs before the cutoff, target after it). This
# notebook trains a next-year purchase model out of time (technique T15, propensity modelling), checks that it ranks and
# is calibrated, then scores the current base at the 2016 cutoff and converts probability into expected value and a
# contact budget (technique T34, expected value scoring). The board decision is how many households to contact and what
# a contact may cost before it loses money.
#
# | ID | Area | Hypothesis | Decision rule |
# |---|---|---|---|
# | H11 | Prediction | A leakage-safe signature predicts next-year purchase out of time | Supported if test AUC >= 0.65 and top-decile lift >= 2.0; Partly supported if one holds; else Rejected |
#
# ## Review
# * Out-of-time design: train on the 2014-01-01 signature (target = any order in 2014), test on the 2015-01-01
#   signature (target = any order in 2015). The test households and the test year are both unseen, so the test mimics
#   real use. The 2016 target window holds only 264 days, so 2016 is used for scoring, not testing.
# * Inputs come only from the signature layers, which notebook 12 showed to be leakage-safe (the naive lifetime version
#   inflated holdout AUC to about 1.0).
# * Practical relevance: with a base buy rate of 3.6-4.9%, untargeted contact wastes most of the budget; a ranked list,
#   calibrated probabilities and an expected value per household turn the model into a budget decision.
#
# ## Methodology
# * **Unit:** household with at least one order before the cutoff (85,871 train, 121,463 test, 144,348 scored).
# * **Features:** all numeric signature inputs (counts, value, recency, tenure, pivots, ship delay, weekday, weekend,
#   census, and the cutoff-aware household composition `members_at_cutoff`, `males_at_cutoff`, `females_at_cutoff`)
#   plus one-hot first channel group, first payment method and start season. Relative-year pivots are aligned by name
#   (`yr_1` = the year before each cutoff); a pivot absent at a cutoff is 0. The composition columns count customer records
#   with an order before the cutoff; because every customer ID has exactly one order, `members_at_cutoff` duplicates
#   `n_orders` (checked below), so it is harmless but adds nothing. The lifetime `Members`/`Males`/`Females` columns,
#   which flag every future buyer (notebook 12), are no longer in the layers and are also listed in DROP as a guard.
#   A single-feature leakage screen (train AUC of each feature alone; any > 0.90 stops the notebook) guards the rest.
# * **Models:** (1) regularised logistic regression (signed log1p transform, median imputation with missing indicators,
#   standardisation, L2 with C = 0.1, lbfgs, max_iter 5000); (2) `HistGradientBoostingClassifier` (learning rate 0.05,
#   up to 400 iterations with early stopping, 31 leaves, min 100 per leaf, L2 = 1). Class imbalance: `class_weight =
#   "balanced"` in both. Calibration: the 2014 signature is split 75% fit / 25% calibration (stratified, seed 42); an
#   isotonic map is fitted on the calibration split, which also undoes the balanced weighting.
# * **Test metrics (2015):** ROC AUC, PR-AUC (vs base rate), Brier score, decile lift (1 = highest), cumulative gains,
#   reliability curve, and permutation importance (AUC drop when a feature is shuffled, 3 repeats, seed 42). Ranking
#   metrics (AUC, PR-AUC, decile lift, gains) use the uncalibrated model score, which is continuous: isotonic calibration
#   creates tied plateaus that would make decile boundaries depend on the order of ties. Calibration metrics (Brier,
#   reliability, mean predicted rate) and expected value use the calibrated probability.
# * **Model choice:** the model with the higher test AUC, unless the gap is < 0.005, then the simpler logistic model.
# * **Scoring:** the chosen specification is refit on the 2015 signature (target 2015) with the same 75/25 calibration
#   split and applied to the 2016 signature. Expected value = calibrated probability x expected spend given purchase.
# * **Spend model:** candidates (a) overall mean, (b) mean by RFM-like cell (recency band x orders band x value tercile,
#   cells with < 30 buyers fall back to the overall mean), (c) gamma GLM with log link on log value, order and recency
#   inputs. Each is fitted on 2014-target buyers and judged on 2015-target buyers: the candidate with the highest Spearman
#   rank correlation among those whose total predicted spend is within +/-15% of actual is chosen (a mean model is needed
#   because expected value must add up to revenue).
# * **No hypothesis family:** H11 is a single decision rule; metric uncertainty is shown with bootstrap 95% CIs.

# %%
import numpy as np, pandas as pd, matplotlib.pyplot as plt
from IPython.display import Markdown
import statsmodels.api as sm
from scipy import stats as st
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss
from c360lib import config, io, viz, report, stats
pd.set_option("display.width", 180); pd.set_option("display.max_columns", 30)
reg = report.Register("13")
s14, s15, s16 = io.layer("signature_2014"), io.layer("signature_2015"), io.layer("signature_2016")
for name, s in [("2014 (train)", s14), ("2015 (test)", s15), ("2016 (score)", s16)]:
    print(f"{name}: {len(s):,} households, target buy rate {s['target_buy'].mean():.2%} over {s['target_window_days'].iloc[0]} days")

# %% [markdown]
# ## Analysis
# ### 1. Feature matrix (identical columns at every cutoff)

# %%
DROP = {"HouseholdId", "cutoff", "is_naive", "target_orders", "target_revenue", "target_buy", "target_window_days",
        "first_order_date", "last_order_date", "Latitude", "Longitude", "direction_degrees", "weekend_score",
        "FirstChannel", "FirstSpendBand", "FirstState", "FirstZipKey", "HasFirstDayTie",
        "Members", "Males", "Females"}   # lifetime composition (leaks the target, notebook 12) - no longer in the layers; kept as a guard
CATS = ["FirstChannelGroup", "FirstPaymentMethod", "StartSeason"]
num_cols = sorted(set().union(*[[c for c in s.columns if c not in DROP and c not in CATS] for s in (s14, s15, s16)]))

def features(s: pd.DataFrame) -> pd.DataFrame:
    X = s.reindex(columns=num_cols).astype("float64")
    X[[c for c in num_cols if c.startswith(("yr_", "pt_", "ca_", "line_", "orders_with_", "dw_"))]] = \
        X[[c for c in num_cols if c.startswith(("yr_", "pt_", "ca_", "line_", "orders_with_", "dw_"))]].fillna(0)
    D = pd.get_dummies(s[CATS].astype(str), prefix=CATS, dtype="float64")
    return pd.concat([X, D], axis=1)

X14, X15, X16 = features(s14), features(s15), features(s16)
cols = sorted(set(X14.columns) | set(X15.columns) | set(X16.columns))
X14, X15, X16 = (x.reindex(columns=cols, fill_value=0.0) for x in (X14, X15, X16))
y14, y15, y16 = s14["target_buy"].to_numpy(), s15["target_buy"].to_numpy(), s16["target_buy"].to_numpy()
print(f"{len(cols)} features; missing cells (train) {X14.isna().mean().mean():.2%}")
print("columns all-zero in train:", [c for c in cols if X14[c].abs().sum() == 0])
screen = pd.Series({c: roc_auc_score(y14, X14[c].fillna(X14[c].median()).to_numpy()) for c in cols if X14[c].nunique() > 1})
screen = (screen - 0.5).abs() + 0.5
print("single-feature train AUC, top 8:", screen.sort_values(ascending=False).head(8).round(3).to_dict())
assert screen.max() < 0.90, "leakage screen failed"
mac_eq = {name: float((s["members_at_cutoff"].astype(float) == s["n_orders"].astype(float)).mean()) for name, s in [("2014", s14), ("2015", s15), ("2016", s16)]}
mac_auc = float(screen.get("members_at_cutoff", np.nan))
print(f"members_at_cutoff == n_orders share by cutoff: {mac_eq}; single-feature train AUC of members_at_cutoff = {mac_auc:.3f}")

# %% [markdown]
# ### 2. Train on 2014, calibrate on a 2014 hold-back, test on 2015

# %%
def slog(x):
    return np.sign(x) * np.log1p(np.abs(x))

def make_model(kind: str):
    if kind == "Logistic (L2)":
        return make_pipeline(FunctionTransformer(slog, feature_names_out="one-to-one"), SimpleImputer(strategy="median", add_indicator=True),
                             StandardScaler(), LogisticRegression(C=0.1, class_weight="balanced", max_iter=5000))
    return HistGradientBoostingClassifier(learning_rate=0.05, max_iter=400, max_leaf_nodes=31, min_samples_leaf=100,
                                          l2_regularization=1.0, class_weight="balanced", early_stopping=True,
                                          validation_fraction=0.15, n_iter_no_change=20, random_state=config.SEED)

class Calibrated:
    """Model + isotonic map fitted on a separate calibration split."""
    def __init__(self, kind):
        self.kind = kind
    def fit(self, X, y):
        i_fit, i_cal = train_test_split(np.arange(len(y)), test_size=0.25, stratify=y, random_state=config.SEED)
        self.model = make_model(self.kind).fit(X.iloc[i_fit], y[i_fit])
        self.iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(self.raw(X.iloc[i_cal]), y[i_cal])
        return self
    def raw(self, X):
        return self.model.predict_proba(X)[:, 1]
    def predict_proba(self, X):
        return self.iso.predict(self.raw(X))

KINDS = ["Logistic (L2)", "Gradient boosting"]
models, ptest, rtest = {}, {}, {}
for k in KINDS:
    models[k] = Calibrated(k).fit(X14, y14)
    ptest[k] = models[k].predict_proba(X15)       # calibrated probability: calibration metrics and expected value
    rtest[k] = models[k].raw(X15)                 # continuous model score: ranking metrics (no isotonic ties)
    print(f"{k}: distinct calibrated values {len(np.unique(ptest[k])):,}; distinct raw scores {len(np.unique(rtest[k])):,}")
    m = models[k].model
    it = m[-1].n_iter_[0] if k.startswith("Logistic") else m.n_iter_
    print(f"{k}: iterations {it}")

def boot_ci(fn, y, p, n=500):
    rng = np.random.default_rng(config.SEED); v = []
    for _ in range(n):
        b = rng.integers(0, len(y), len(y)); v.append(fn(y[b], p[b]))
    return np.quantile(v, [0.025, 0.975])

def top_decile_lift(y, p):
    return stats.lift_table(y, p)["lift"].iloc[0]

rows = []
for k in KINDS:
    p, r = ptest[k], rtest[k]
    auc = roc_auc_score(y15, r); alo, ahi = boot_ci(roc_auc_score, y15, r)
    lt = stats.lift_table(y15, r)
    llo, lhi = boot_ci(top_decile_lift, y15, r, n=200)
    rows.append({"model": k, "test_auc": auc, "auc_lower": alo, "auc_upper": ahi, "test_auc_calibrated": roc_auc_score(y15, p),
                 "pr_auc": average_precision_score(y15, r), "base_rate": y15.mean(),
                 "brier": brier_score_loss(y15, p), "brier_base_rate_only": brier_score_loss(y15, np.full(len(y15), y14.mean())),
                 "top_decile_lift": lt["lift"].iloc[0], "lift_lower": llo, "lift_upper": lhi,
                 "top_decile_capture": lt["cum_capture"].iloc[0], "top3_decile_capture": lt["cum_capture"].iloc[2],
                 "mean_predicted": p.mean(), "observed_rate": y15.mean()})
metrics = pd.DataFrame(rows)
display(metrics.round(4))
best = metrics.sort_values("test_auc", ascending=False).iloc[0]
gap = metrics["test_auc"].max() - metrics["test_auc"].min()
CHOSEN = "Logistic (L2)" if gap < 0.005 else best["model"]
cm = metrics.set_index("model").loc[CHOSEN]
print(f"chosen model: {CHOSEN} (AUC gap {gap:.4f})")

# %%
lifts = pd.concat([stats.lift_table(y15, rtest[k]).assign(model=k) for k in KINDS], ignore_index=True)   # raw score: no ties
display(lifts.round(4))

fig, ax = plt.subplots(figsize=(7.5, 4.6))
x = np.arange(0, 11) / 10
for k, col in zip(KINDS, [config.PALETTE[0], config.PALETTE[1]]):
    t = lifts[lifts["model"] == k]
    ax.plot(x, np.r_[0, t["cum_capture"].to_numpy()], marker="o", ms=4, color=col, label=k)
ax.plot([0, 1], [0, 1], color=config.LIGHT, ls="--", lw=1, label="_random")
ax.text(0.62, 0.55, "random contact", color=config.GREY, fontsize=8, rotation=33)
ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
ax.set_xlabel("Share of 2015 households contacted (ranked by score)"); ax.set_ylabel("Share of 2015 buyers captured")
ax.set_xlim(0, 1); ax.set_ylim(0, 1.05)
ax.legend(loc="lower right")
c1 = lifts[(lifts["model"] == CHOSEN) & (lifts["decile"] == 1)]["cum_capture"].iloc[0]
c3 = lifts[(lifts["model"] == CHOSEN) & (lifts["decile"] == 3)]["cum_capture"].iloc[0]
ax.set_title(f"Out of time, the top 10% of scores capture {c1:.0%} of buyers and the top 30% {c3:.0%}")
viz.save(fig, "cumulative_gains", "13"); plt.show()

# %%
fig, ax = plt.subplots(figsize=(8, 4.2))
w = 0.4
for i, (k, col) in enumerate(zip(KINDS, [config.PALETTE[0], config.PALETTE[1]])):
    t = lifts[lifts["model"] == k]
    ax.bar(t["decile"] + (i - 0.5) * w, t["lift"], width=w, color=col, label=k)
    ax.text(1 + (i - 0.5) * w, t["lift"].iloc[0], f"{t['lift'].iloc[0]:.1f}x", ha="center", va="bottom", fontsize=8)
ax.axhline(2.0, color=config.ALERT, ls="--", lw=1)
ax.text(10.6, 2.03, "H11 threshold 2.0", color=config.ALERT, fontsize=8, ha="right", va="bottom")
ax.axhline(1.0, color=config.GREY, lw=0.8)
ax.set_xticks(range(1, 11)); ax.set_xlabel("Score decile on the 2015 test year (1 = highest)"); ax.set_ylabel("Lift vs base buy rate")
ax.legend(loc="upper right", bbox_to_anchor=(1, 0.9))
lc = lifts[lifts["model"] == CHOSEN].set_index("decile")["lift"]
n_above = int((lc > 1).sum())
ax.set_title(f"{CHOSEN}: lift {lc.iloc[0]:.1f}x in decile 1, above 1.0 only in the top {n_above} decile{'s' if n_above > 1 else ''}")
viz.save(fig, "decile_lift", "13"); plt.show()

# %%
def reliability(y, p, bins=10):
    d = pd.DataFrame({"y": y, "p": p})
    d["bin"] = pd.qcut(d["p"].rank(method="first"), bins, labels=False)
    return d.groupby("bin").agg(predicted=("p", "mean"), observed=("y", "mean"), n=("y", "size")).reset_index()

rel = pd.concat([reliability(y15, ptest[k]).assign(model=k) for k in KINDS], ignore_index=True)
display(rel.round(4))
fig, ax = plt.subplots(figsize=(6.2, 5))
lim = max(rel["predicted"].max(), rel["observed"].max()) * 1.1
ax.plot([0, lim], [0, lim], color=config.LIGHT, ls="--", lw=1)
ax.text(lim * 0.62, lim * 0.68, "perfect calibration", color=config.GREY, fontsize=8, rotation=38)
for k, col in zip(KINDS, [config.PALETTE[0], config.PALETTE[1]]):
    r = rel[rel["model"] == k]
    ax.plot(r["predicted"], r["observed"], marker="o", color=col, label=k)
ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v * 100:g}%"))
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v * 100:g}%"))
ax.set_xlim(0, lim); ax.set_ylim(0, lim)
ax.set_xlabel("Mean predicted probability (score decile)"); ax.set_ylabel("Observed 2015 buy rate")
ax.legend(loc="upper left")
direction = "over-state" if cm["mean_predicted"] > cm["observed_rate"] else "under-state"
ax.set_title(f"Calibrated on 2014, probabilities {direction} the 2015 rate\n(mean predicted {cm['mean_predicted']:.2%} vs observed {cm['observed_rate']:.2%})")
viz.save(fig, "calibration", "13"); plt.show()

# %% [markdown]
# ### 3. Drivers: permutation importance on the 2015 test year (chosen model)

# %%
rng = np.random.default_rng(config.SEED)
base_auc = roc_auc_score(y15, models[CHOSEN].raw(X15))
imp = []
for c in cols:
    if X15[c].nunique(dropna=False) <= 1:
        continue
    drops = []
    for r in range(3):
        Xp = X15.copy(); Xp[c] = rng.permutation(Xp[c].to_numpy())
        drops.append(base_auc - roc_auc_score(y15, models[CHOSEN].raw(Xp)))
    imp.append({"feature": c, "auc_drop": np.mean(drops), "auc_drop_sd": np.std(drops)})
imp = pd.DataFrame(imp).sort_values("auc_drop", ascending=False).reset_index(drop=True)
display(imp.head(20).round(5))

top = imp.head(15).iloc[::-1]
fig, ax = plt.subplots(figsize=(8, 5))
ax.barh(top["feature"], top["auc_drop"], xerr=top["auc_drop_sd"], color=config.PALETTE[0], ecolor=config.GREY)
for i, (v, sd) in enumerate(zip(top["auc_drop"], top["auc_drop_sd"])):
    ax.text(v + sd + top["auc_drop"].max() * 0.02, i, f"{v:.4f}", va="center", fontsize=8)
ax.set_xlim(0, top["auc_drop"].max() * 1.25)
ax.set_xlabel("Drop in 2015 test AUC when the feature is shuffled")
ax.set_title(f"Drivers ({CHOSEN}): {', '.join(imp['feature'].head(3))} matter most")
viz.save(fig, "driver_importance", "13"); plt.show()

# %% [markdown]
# ### 4. Expected spend given purchase: choose the spend model out of time

# %%
def spend_X(s):
    return pd.DataFrame({"const": 1.0, "log_revenue": np.log1p(s["revenue"].clip(lower=0)), "log_aov": np.log1p(s["aov"].clip(lower=0)),
                         "log_orders": np.log1p(s["n_orders"].astype(float)), "log_recency": np.log1p(s["recency_days"].astype(float)),
                         "log_max_order": np.log1p(s["max_order_value"].clip(lower=0))}, index=s.index)

def rfm_cell(s, edges=None):
    rec = pd.cut(s["recency_days"], [-np.inf, 365, 730, np.inf], labels=["<1y", "1-2y", "2y+"]).astype(str)
    frq = np.where(s["n_orders"] >= 2, "2+", "1")
    if edges is None:
        edges = s["revenue"].quantile([1 / 3, 2 / 3]).to_numpy()
    mon = np.select([s["revenue"] <= edges[0], s["revenue"] <= edges[1]], ["low", "mid"], "high")
    return rec + "|" + frq + "|" + mon, edges

class SpendModel:
    def __init__(self, kind): self.kind = kind
    def fit(self, s):
        b = s[s["target_buy"] == 1]
        self.overall = b["target_revenue"].mean()
        if self.kind == "RFM cell mean":
            cell, self.edges = rfm_cell(s)
            g = b.assign(cell=cell[b.index]).groupby("cell")["target_revenue"].agg(["mean", "size"])
            self.cells = g.loc[g["size"] >= 30, "mean"]
        elif self.kind == "Gamma GLM":
            bp = b[b["target_revenue"] > 0]
            self.n_zero = int((b["target_revenue"] <= 0).sum())
            self.glm = sm.GLM(bp["target_revenue"], spend_X(bp), family=sm.families.Gamma(sm.families.links.Log())).fit()
            self.scale_adj = b["target_revenue"].sum() / self.glm.predict(spend_X(b)).sum()   # zero-spend buyers kept in the mean
        return self
    def predict(self, s):
        if self.kind == "Overall mean":
            return pd.Series(self.overall, index=s.index)
        if self.kind == "RFM cell mean":
            cell, _ = rfm_cell(s, self.edges)
            return cell.map(self.cells).fillna(self.overall)
        return self.glm.predict(spend_X(s)) * self.scale_adj

b15 = s15[s15["target_buy"] == 1]
sp_rows, sp_models = [], {}
for k in ["Overall mean", "RFM cell mean", "Gamma GLM"]:
    sm_ = SpendModel(k).fit(s14); sp_models[k] = sm_
    pred = sm_.predict(b15)
    rho = st.spearmanr(pred, b15["target_revenue"]).statistic if pred.nunique() > 1 else 0.0
    sp_rows.append({"spend_model": k, "spearman_rho": rho, "mae": (pred - b15["target_revenue"]).abs().mean(),
                    "predicted_total": pred.sum(), "actual_total": b15["target_revenue"].sum()})
spend_eval = pd.DataFrame(sp_rows)
spend_eval["total_bias"] = spend_eval["predicted_total"] / spend_eval["actual_total"] - 1
display(spend_eval.round(3))
ok = spend_eval[spend_eval["total_bias"].abs() <= 0.15]
SPEND = (ok if len(ok) else spend_eval).sort_values("spearman_rho", ascending=False)["spend_model"].iloc[0]
print(f"chosen spend model: {SPEND}; 2014 buyers {int(s14['target_buy'].sum()):,}, 2015 buyers {len(b15):,}")
print(sp_models["Gamma GLM"].glm.params.round(4).to_dict(), "| zero-spend buyers excluded from the GLM fit:", sp_models["Gamma GLM"].n_zero)

# %% [markdown]
# ### 5. Score the current base: refit on 2015, apply at the 2016 cutoff

# %%
final = Calibrated(CHOSEN).fit(X15, y15)
spend_final = SpendModel(SPEND).fit(s15)
p16 = final.predict_proba(X16)
spend16 = spend_final.predict(s16).to_numpy()
sc = pd.DataFrame({"HouseholdId": s16["HouseholdId"].astype("int64"), "PropensityScore": p16, "ExpectedSpend": spend16})
sc["ExpectedValue"] = sc["PropensityScore"] * sc["ExpectedSpend"]
sc["_raw"] = final.raw(X16)   # deciles from the continuous model score (calibrated plateaus would split ties arbitrarily)
order = sc.sort_values(["_raw", "HouseholdId"], ascending=[False, True]).index
sc.loc[order, "PropensityDecile"] = (np.arange(len(sc)) * 10 // len(sc)) + 1
sc["PropensityDecile"] = sc["PropensityDecile"].astype(int)
vrank = sc["ExpectedValue"].rank(method="first", ascending=False) / len(sc)
sc["ValueTier"] = np.select([vrank <= 0.10, vrank <= 0.40], ["High", "Medium"], "Low")
sc["ValueTierSort"] = sc["ValueTier"].map({"High": 1, "Medium": 2, "Low": 3})
sc = sc.drop(columns="_raw")
auc16 = roc_auc_score(y16, p16)
print(f"2016 base: {len(sc):,} households; expected buyers next 365 days = {p16.sum():,.0f} ({p16.mean():.2%}); expected value = ${sc['ExpectedValue'].sum():,.0f}")
print(f"partial check against the 264 days of 2016 observed so far: AUC = {auc16:.3f}; observed buy rate {y16.mean():.2%} (365-day prediction {p16.mean():.2%})")
tier = sc.groupby(["ValueTierSort", "ValueTier"]).agg(households=("HouseholdId", "size"), mean_propensity=("PropensityScore", "mean"),
                                                       expected_value=("ExpectedValue", "sum"), mean_ev=("ExpectedValue", "mean")).reset_index()
tier["value_share"] = tier["expected_value"] / tier["expected_value"].sum()
display(tier.round(3))
dec16 = sc.assign(y=y16).groupby("PropensityDecile").agg(households=("y", "size"), mean_score=("PropensityScore", "mean"), observed_2016_partial=("y", "mean"))
display(dec16.round(4))

# %% [markdown]
# ### 6. Contact budget
# Households are ranked by expected value. Break-even cost per contact = expected value / households contacted (revenue
# basis; multiply by gross margin for a profit break-even). Optimism test: the same rule applied to the 2015 test year
# with the 2014-fit propensity and spend models compares, at the same contact depth, the EXPECTED value and buyers that
# the model promised with what was REALISED in 2015 (same model, same year).

# %%
ev15 = ptest[CHOSEN] * sp_models[SPEND].predict(s15).to_numpy()
r15 = pd.DataFrame({"ev": ev15, "p": ptest[CHOSEN], "y": y15, "rev": s15["target_revenue"].to_numpy()}).sort_values("ev", ascending=False, kind="mergesort").reset_index(drop=True)
s_ev = sc.sort_values(["ExpectedValue", "HouseholdId"], ascending=[False, True]).reset_index(drop=True)
bud = []
for b in [0.05, 0.10, 0.20, 0.30]:
    n = int(round(b * len(s_ev))); top_ = s_ev.head(n); n15 = int(round(b * len(r15))); t15 = r15.head(n15)
    bud.append({"budget_share": b, "households_contacted": n, "expected_buyers": top_["PropensityScore"].sum(),
                "expected_response_rate": top_["PropensityScore"].mean(), "expected_value": top_["ExpectedValue"].sum(),
                "breakeven_cost_per_contact": top_["ExpectedValue"].sum() / n,
                "share_of_expected_value": top_["ExpectedValue"].sum() / s_ev["ExpectedValue"].sum(),
                "test2015_buyer_capture": t15["y"].sum() / r15["y"].sum(), "test2015_revenue_capture": t15["rev"].sum() / r15["rev"].sum(),
                "test2015_revenue_per_contact": t15["rev"].sum() / n15,
                "test2015_expected_value_per_contact": t15["ev"].sum() / n15,
                "test2015_realised_to_expected_value": t15["rev"].sum() / t15["ev"].sum(),
                "test2015_expected_buyers": t15["p"].sum(), "test2015_realised_buyers": int(t15["y"].sum())})
budget = pd.DataFrame(bud)
display(budget.round(3))

# %% [markdown]
# ### 7. Hypothesis register and exports

# %%
a_ok, l_ok = cm["test_auc"] >= 0.65, cm["top_decile_lift"] >= 2.0
verdict = "Supported" if (a_ok and l_ok) else ("Partly supported" if (a_ok or l_ok) else "Rejected")
reg.record("H11", "A leakage-safe signature predicts next-year purchase out of time",
           "Supported if test AUC >= 0.65 and top-decile lift >= 2.0; Partly supported if one holds; else Rejected",
           f"out-of-time {CHOSEN}, train 2014 / test 2015", verdict, statistic=float(cm["test_auc"]),
           effect_size=float(cm["top_decile_lift"]), effect_metric="top-decile lift",
           evidence=(f"test AUC {cm['test_auc']:.3f} (95% CI {cm['auc_lower']:.3f}-{cm['auc_upper']:.3f}); top-decile lift {cm['top_decile_lift']:.2f} "
                     f"(95% CI {cm['lift_lower']:.2f}-{cm['lift_upper']:.2f}); PR-AUC {cm['pr_auc']:.3f} vs base {cm['base_rate']:.3f}; "
                     f"other model AUC {metrics.set_index('model').drop(CHOSEN)['test_auc'].iloc[0]:.3f}"),
           caveat="Test year 2015 only; 2016 can be checked only on a 264-day window")
hyp = reg.save(); display(hyp[["hypothesis", "verdict", "statistic", "effect_size", "evidence"]])

io.export_csv(sc[["HouseholdId", "PropensityScore", "PropensityDecile", "ExpectedValue", "ValueTier", "ValueTierSort"]].sort_values("HouseholdId"), "13_household_scores")
lift_out = lifts.rename(columns={"decile": "Decile"})[["model", "Decile", "n", "buyers", "mean_score", "rate", "lift", "cum_capture"]]
lift_out["chosen"] = lift_out["model"].eq(CHOSEN)
io.export_csv(lift_out, "13_lift_table")
io.export_csv(budget, "13_contact_budget")

def rr(*a, **k):
    d = report.results_rows(*a, **k)
    return d.astype({c: "float64" for c in ["x", "lower", "upper", "n"] if d[c].isna().all()})

ms = pd.DataFrame({"model": KINDS}).merge(metrics, on="model")
ms["series_sort"] = range(len(ms))
long_metrics = pd.concat([ms.assign(metric=m, v=ms[m], lo=ms[lo_] if lo_ else np.nan, hi=ms[hi_] if hi_ else np.nan)
                          for m, lo_, hi_ in [("test_auc", "auc_lower", "auc_upper"), ("pr_auc", None, None), ("top_decile_lift", "lift_lower", "lift_upper"), ("brier", None, None)]], ignore_index=True)
lifts["series_sort"] = lifts["model"].map({k: i for i, k in enumerate(KINDS)})
budget["label"] = (budget["budget_share"] * 100).round().astype(int).astype(str) + "%"
parts = [
    report.results_rows("13_test_metrics", long_metrics, item="metric", value="v", series="model", lower="lo", upper="hi", series_sort="series_sort"),
    rr("13_decile_lift", lifts, item="decile", value="lift", series="model", n="n", item_sort="decile", series_sort="series_sort"),
    rr("13_cumulative_gains", lifts, item="decile", value="cum_capture", series="model", n="n", item_sort="decile", series_sort="series_sort"),
    rr("13_calibration", rel.assign(series_sort=rel["model"].map({k: i for i, k in enumerate(KINDS)})), item="bin", value="observed", series="model", x="predicted", n="n", series_sort="series_sort"),
    rr("13_driver_importance", imp.head(20).assign(lo=lambda d: d["auc_drop"] - d["auc_drop_sd"], hi=lambda d: d["auc_drop"] + d["auc_drop_sd"]), item="feature", value="auc_drop", lower="lo", upper="hi"),
    rr("13_contact_budget_value", budget, item="label", value="expected_value", n="households_contacted"),
    rr("13_contact_budget_breakeven", budget, item="label", value="breakeven_cost_per_contact", n="households_contacted"),
    rr("13_value_tier", tier, item="ValueTier", value="expected_value", n="households", item_sort="ValueTierSort"),
]
res = pd.DataFrame([r for d in parts for r in d.to_dict("records")])  # row-wise stack (avoids all-NA concat dtype warning)
res.to_csv(config.OUTPUTS / "results" / "13.csv", index=False)
print(len(res), "result rows")

# %% [markdown]
# ## Conclusion, recommendations and data caveats
# The text below is generated from the computed results, so every number matches the outputs.

# %%
mi = metrics.set_index("model"); other = [k for k in KINDS if k != CHOSEN][0]; om = mi.loc[other]
rc = rel[rel["model"] == CHOSEN].set_index("bin")
ti = tier.set_index("ValueTier"); bd = budget.set_index("budget_share")
se = spend_eval.set_index("spend_model")
d16 = dec16["observed_2016_partial"]
census = [c for c in ["MedianHHInc", "pctBachelorsormore", "pctPoor", "pctNumHHPubAssist", "pctOwnerOcc", "TotPop", "miles_from_centroid"] if c in set(imp["feature"])]
census_max = imp.set_index("feature").loc[census, "auc_drop"].max() if census else float("nan")
drv = "; ".join(f"{r.feature} {r.auc_drop:.3f}" for r in imp.head(6).itertuples())
fmt_list = lambda col, f: " / ".join(f.format(v) for v in bd[col])
rate14, rate15, rate16 = y14.mean(), y15.mean(), y16.mean()
win16 = int(s16["target_window_days"].iloc[0])
opt = bd["test2015_realised_to_expected_value"]
short_txt = (f"Discount them by at least the 2015 shortfall ({1 - opt.max():.0%}-{1 - opt.min():.0%}) before committing spend." if opt.max() < 1
             else "In 2015 realised value met or exceeded expectation at some depths, but with a falling buy rate that need not repeat.")
md = f"""
## Conclusion
**H11 (Prediction): {verdict}.** Trained on the 2014 signature and tested out of time on 2015, the chosen model ({CHOSEN}) reaches
test AUC {cm['test_auc']:.3f} (95% CI {cm['auc_lower']:.3f}-{cm['auc_upper']:.3f}; bar 0.65) and top-decile lift {cm['top_decile_lift']:.2f}
(95% CI {cm['lift_lower']:.2f}-{cm['lift_upper']:.2f}; bar 2.0). Both are computed on the continuous model score; the calibrated probability
gives AUC {cm['test_auc_calibrated']:.3f}. The other model ({other}) reaches AUC {om['test_auc']:.3f} and lift {om['top_decile_lift']:.2f}; the AUC gap of
{gap:.3f} is {'above' if gap >= 0.005 else 'below'} the 0.005 tie rule. PR-AUC is {cm['pr_auc']:.3f} against a {cm['base_rate']:.3f} base rate. The top
10% of scores capture {cm['top_decile_capture']:.1%} of 2015 buyers and the top 30% capture {cm['top3_decile_capture']:.1%}. The Brier score is
{cm['brier']:.4f}, against {cm['brier_base_rate_only']:.4f} for the base rate alone.

* **Calibration:** isotonic calibration on the 2014 hold-back carries the 2014 buy rate ({rate14:.2%}) into 2015, where the rate fell to
  {rate15:.2%}. The chosen model's mean prediction is {cm['mean_predicted']:.2%}; its top decile predicts {rc['predicted'].iloc[-1]:.1%} against
  {rc['observed'].iloc[-1]:.1%} observed. Ranking is unaffected, but absolute probabilities are an upper bound ({other}: {om['mean_predicted']:.2%}).
* **Drivers (permutation, AUC drop on 2015):** {drv}; census inputs add at most {census_max:.4f} each.
* **Leakage guard:** the strongest single input on the training cutoff reaches AUC {screen.max():.3f} ({screen.idxmax()}), so no input leaks.
  `members_at_cutoff` (single-feature AUC {mac_auc:.3f}) equals `n_orders` for {(f'{min(mac_eq.values()):.1%}' if min(mac_eq.values()) == max(mac_eq.values()) else f'{min(mac_eq.values()):.1%}-{max(mac_eq.values()):.1%}')} of households
  at every cutoff, so it is redundant.
* **Spend given purchase:** {SPEND} was chosen out of time: Spearman {se.loc[SPEND, 'spearman_rho']:.3f} with 2015 buyer spend, total
  within {se.loc[SPEND, 'total_bias']:+.1%}, MAE ${se.loc[SPEND, 'mae']:.1f}. The alternatives were: {'; '.join(f"{k} rho {r.spearman_rho:.3f}, bias {r.total_bias:+.1%}" for k, r in se.drop(SPEND).iterrows())}.
  {sp_models['Gamma GLM'].n_zero} zero-spend buyers were excluded from the GLM fit and restored by rescaling, so totals add up.
* **Current base (2016 cutoff, refit on 2015):** {len(sc):,} households, {p16.sum():,.0f} expected buyers in the next 365 days ({p16.mean():.2%}) and
  ${sc['ExpectedValue'].sum():,.0f} expected revenue. The first {win16} days of 2016 confirm the ranking: AUC {auc16:.3f}; decile 1 has bought at
  {d16.loc[1]:.1%} against {d16.loc[10]:.2%} in decile 10. Value tiers: High {int(ti.loc['High', 'households']):,} households
  ({ti.loc['High', 'mean_propensity']:.1%} mean propensity, {ti.loc['High', 'value_share']:.1%} of expected value), Medium
  {int(ti.loc['Medium', 'households']):,} ({ti.loc['Medium', 'value_share']:.1%}), Low {int(ti.loc['Low', 'households']):,} ({ti.loc['Low', 'value_share']:.1%}).

## Recommendations
* **Decision (marketing director): contact budget.** Ranked by expected value, contacting 5% / 10% / 20% / 30% of the base reaches
  {fmt_list('households_contacted', '{:,.0f}')} households, about {fmt_list('expected_buyers', '{:,.0f}')} expected buyers and
  {fmt_list('expected_value', '${:,.0f}')} expected revenue. Break-even revenue per contact is {fmt_list('breakeven_cost_per_contact', '${:,.2f}')}.
  Contact down to the depth where break-even x gross margin still exceeds the full cost of a contact.
* **How far to trust these figures:** applying the same rule to 2015 with the 2014-fit models, realised revenue was
  {fmt_list('test2015_realised_to_expected_value', '{:.0%}')} of the expected value at the same depths ({fmt_list('test2015_revenue_per_contact', '${:,.2f}')}
  realised against {fmt_list('test2015_expected_value_per_contact', '${:,.2f}')} expected per contact). Realised buyers were
  {fmt_list('test2015_realised_buyers', '{:,.0f}')} against {fmt_list('test2015_expected_buyers', '{:,.0f}')} expected. The buy rate keeps falling
  ({rate14:.2%} in 2014, {rate15:.2%} in 2015, {rate16:.2%} in the first {win16} days of 2016), so the 2016 expected buyers, expected value and
  break-even figures are **upper bounds**. {short_txt}
* **Default:** the High tier (top 10%, `ValueTier = High` in `13_household_scores.csv`) carries {ti.loc['High', 'value_share']:.0%} of expected
  value with 10% of contacts. Extend to Medium only if the margin-adjusted break-even (${bd.loc[0.10, 'breakeven_cost_per_contact']:.2f} at 10%,
  ${bd.loc[0.20, 'breakeven_cost_per_contact']:.2f} at 20%) still covers cost after that discount.
* **Owner (analytics):** rescore at each new cutoff, recalibrate on the most recent full year, and monitor realised response by decile.
  Take Low-tier households out of paid channels unless they are reactivation targets.

**Data caveats.** There is one out-of-time test year (2015), and the buy rate is drifting down, so calibrated probabilities over-state
response. Expected value is revenue, not margin, and contact costs are not in the data. The 2016 check covers only {win16} days.
Households without a pre-cutoff order (new prospects) are not scored. Propensity deciles use the continuous model score; the value
tiers and the contact budget use expected value.
"""
display(Markdown(md))
