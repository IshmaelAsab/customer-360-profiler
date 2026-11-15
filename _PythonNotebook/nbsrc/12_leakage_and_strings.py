# %% [markdown]
# # 12 Leakage and string features: what did we know, and when did we know it?
#
# ## Introduction and hypotheses
# A signature is only usable for prediction if every input was known at the cutoff. Reference patterns 3 and 6 build the
# same summaries twice, once naively over the customer's lifetime and once cutoff-aware, to make leakage visible. This
# notebook measures how many households' signatures change when the cutoff is ignored, how much a simple model's accuracy
# is inflated by that leakage (technique T32, leakage control), and then applies pattern 8 string parsing (technique T33,
# text features) to the only free-text field with content in this data, the order City.
#
# | ID | Area | Hypothesis | Decision rule |
# |---|---|---|---|
# | H3 | Governance | Lifetime (naive) summaries leak future information that materially changes signatures and inflates model accuracy | Supported if >= 10% of households change or AUC inflation >= 0.03; Partly supported if 3-10% change or inflation 0.01-0.03; else Rejected |
#
# Power BI governance measure to reconcile: 2,177 households that ordered before the 2016 cutoff also ordered after it (1.51%).
#
# ## Review
# * Pattern 6 contrasts a naive lifetime household summary (large orders, product diversity, ship delays) with the same
#   SQL restricted to `OrderDate < cutoff AND ShipDate < cutoff`. Pattern 3 does the same for ZIP penetration: dynamic
#   lookups built on all history leak the future even when the household's own columns do not.
# * Pattern 8 turns raw strings into features (email domain, apartment / PO Box flags, description keywords and first /
#   last tokens) and insists on small QA tables before rules go into production.
# * Practical relevance: a leaky signature makes a propensity model look better in development than it can ever be in
#   use; the board sees an inflated forecast of campaign response. The governance control is the cutoff rule itself.
#
# ## Methodology
# * **Unit:** household at the 2016-01-01 cutoff. `signature_2016` (cutoff-aware) and `signature_2016_naive` (lifetime
#   inputs, same households) are aligned on HouseholdId.
# * **Change measure:** a household "changes" if any household-level input differs (absolute tolerance 1e-9, missing
#   treated as a value). The prior-shrunk weekend share depends on a population prior and is reported separately as a
#   population-level (pattern 3 style) leak. Magnitude: median and 90th percentile change among changed households.
# * **Model inflation:** the same logistic regression (8 fixed features: log1p orders, revenue, units, products, AOV;
#   recency days; tenure days; max ship delay; median-imputed, standardised; L2, C = 1, lbfgs, max_iter 2000) predicts
#   `target_buy` (any order 2016-01-01 to 2016-09-20) from naive vs cutoff-aware inputs. Both are trained on the same
#   70% stratified split (seed 42) and evaluated on the same 30% holdout. AUC inflation = naive AUC - cutoff-aware AUC,
#   with a paired bootstrap 95% CI (1,000 resamples of the holdout).
# * **Dimension leak:** columns looked up from the Households dimension are the same in both layers, so they are checked
#   separately: does lifetime `Members` (customer records ever) exceed pre-cutoff orders, and what does adding it to the
#   cutoff-aware model do to AUC?
# * **Strings:** product and campaign tables carry no names or descriptions, so the email, address and description rules
#   are demonstrated on the reference's own sample strings (illustrative only). Real token features are built from
#   `orders.City` (normalised: upper case, trimmed, single spaces), with a QA table per rule. One association test
#   (city group vs 2016 buy rate, chi-square with the expected-count gate, Cramer's V) checks whether the feature carries
#   signal; no multiple-testing family arises.

# %%
import re
import numpy as np, pandas as pd, matplotlib.pyplot as plt
from IPython.display import Markdown
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import roc_auc_score, roc_curve
from c360lib import config, io, viz, report, stats
pd.set_option("display.width", 180); pd.set_option("display.max_columns", 30)
reg = report.Register("12")
cut = io.layer("signature_2016").set_index("HouseholdId").sort_index()
nai = io.layer("signature_2016_naive").set_index("HouseholdId").sort_index()
orders, lines = io.layer("orders"), io.layer("order_lines")
assert cut.index.equals(nai.index)
print(f"{len(cut):,} households in both layers")

# %% [markdown]
# ## Analysis
# ### 1. Reconcile the governance count (2,177 households)

# %%
known = orders[orders["HouseholdId"] != 0]
pre = set(known.loc[known["OrderDate"] < config.CUTOFF, "HouseholdId"])
post = set(known.loc[known["OrderDate"] >= config.CUTOFF, "HouseholdId"])
both = pre & post
late_ship = lines[(lines["OrderDate"] < config.CUTOFF) & (lines["ShipDate"] >= config.CUTOFF)]
late_ship_hh = set(late_ship["HouseholdId"].dropna())
gov = pd.DataFrame({
    "check": ["Households ordering before the cutoff", "...that also ordered on/after the cutoff",
              "Share of pre-cutoff households", "Power BI governance measure", "Match",
              "Households with pre-cutoff lines shipped on/after the cutoff", "...of which did not order after the cutoff"],
    "value": [len(pre), len(both), len(both) / len(pre), 2177, len(both) == 2177, len(late_ship_hh), len(late_ship_hh - post)],
})
display(gov)
assert len(both) == 2177 and len(pre) == len(cut)

# %% [markdown]
# ### 2. Household by household: which features change, and by how much? (patterns 3 and 6)

# %%
skip = {"cutoff", "is_naive", "target_orders", "target_revenue", "target_buy", "target_window_days", "wk_order_share_shrunk"}
feats = [c for c in cut.columns if c not in skip and c in nai.columns]

def differs(a: pd.Series, b: pd.Series) -> pd.Series:
    if a.dtype.kind in "iufb" or str(a.dtype) in ("Int64", "Float64"):
        x, y = a.astype("float64"), b.astype("float64")
        return ~(np.isclose(x, y, rtol=0, atol=1e-9) | (x.isna() & y.isna()))
    if a.dtype.kind == "M":
        return ~((a == b) | (a.isna() & b.isna()))
    return ~((a.astype(str) == b.astype(str)))

chg = pd.DataFrame({c: differs(cut[c], nai[c]) for c in feats})
by_feat = chg.sum().rename("households_changed").to_frame()
by_feat["share_of_households"] = by_feat["households_changed"] / len(cut)
by_feat = by_feat[by_feat["households_changed"] > 0].sort_values("households_changed", ascending=False)
any_change = chg.any(axis=1)
n_changed = int(any_change.sum()); share_changed = n_changed / len(cut)
print(f"features compared: {len(feats)}; features that change for >= 1 household: {len(by_feat)} ; unchanged: {len(feats) - len(by_feat)}")
print(f"households with any household-level change: {n_changed:,} = {share_changed:.2%}")
print(f"  ...explained by post-cutoff orders: {int(any_change[list(both)].sum()):,}; by late shipments only: {int(any_change.sum() - any_change[list(both)].sum()):,}")
display(by_feat.head(25).round(4))

# population-level leak (pattern 3 style): the shrinkage prior is computed from all households' history
prior_shift = (nai["wk_order_share_shrunk"] - cut["wk_order_share_shrunk"]).abs()
own = prior_shift[~any_change]
print(f"Prior-shrunk weekend share: differs for {(prior_shift > 1e-9).mean():.1%} of households because the prior "
      f"({cut['weekend_orders'].sum() / cut['pos_orders'].sum():.4f} cutoff-aware vs {nai['weekend_orders'].sum() / nai['pos_orders'].sum():.4f} naive) uses all history; "
      f"for households with no own change the max |change| is {own.max():.5f} (population-level leak, immaterial in size); "
      f"the overall max {prior_shift.max():.3f} comes from households whose own orders changed")

# %%
mag_cols = ["n_orders", "revenue", "units", "n_products", "recency_days", "tenure_days", "n_orders_gt200", "max_products_per_order", "max_ship_delay", "n_orders_ship_gt7"]
mag = []
for c in mag_cols:
    m = chg[c]
    d = (nai.loc[m, c].astype(float) - cut.loc[m, c].astype(float))
    rel = d / cut.loc[m, c].astype(float).abs().replace(0, np.nan)
    mag.append({"feature": c, "households_changed": int(m.sum()), "median_change": d.median(), "p90_change": d.quantile(0.9),
                "median_relative_change": rel.median(), "naive_total": nai[c].astype(float).sum(), "cutoff_total": cut[c].astype(float).sum()})
mag = pd.DataFrame(mag)
mag["total_inflation"] = mag["naive_total"] / mag["cutoff_total"] - 1
display(mag.round(3))
neg_rec = int((nai["recency_days"] < 0).sum())
print(f"Naive recency is negative (last order after the cutoff) for {neg_rec:,} households: an impossible value at prediction time.")

# %%
top = by_feat.head(15).iloc[::-1]
fig, ax = plt.subplots(figsize=(8, 5))
ax.barh(top.index, top["share_of_households"], color=config.PALETTE[5])
for i, (v, n_) in enumerate(zip(top["share_of_households"], top["households_changed"])):
    ax.text(v + 0.0002, i, f"{n_:,} ({v:.2%})", va="center", fontsize=8)
ax.axvline(0.10, color=config.ALERT, ls="--", lw=1)
ax.text(0.10, -0.9, " H3 threshold 10%", color=config.ALERT, fontsize=8, va="bottom")
ax.set_xlim(0, 0.115)
ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
ax.set_xlabel("Share of 144,348 households whose feature changes")
ax.set_title(f"Lifetime summaries change {share_changed:.1%} of signatures: few, but concentrated in the future buyers")
viz.save(fig, "features_changed_by_leakage", "12"); plt.show()

# %% [markdown]
# ### 3. Does leakage inflate model accuracy? Same model, same holdout

# %%
def model_frame(s: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "log_orders": np.log1p(s["n_orders"].astype(float)), "log_revenue": np.log1p(s["revenue"].clip(lower=0)),
        "log_units": np.log1p(s["units"].clip(lower=0)), "log_products": np.log1p(s["n_products"]),
        "log_aov": np.log1p(s["aov"].clip(lower=0)), "recency_days": s["recency_days"].astype(float),
        "tenure_days": s["tenure_days"].astype(float), "max_ship_delay": s["max_ship_delay"].astype(float)}, index=s.index)

y = cut["target_buy"].to_numpy()
idx_tr, idx_te = train_test_split(np.arange(len(cut)), test_size=0.3, stratify=y, random_state=config.SEED)
aucs, probs = {}, {}
for label, s in [("Cutoff-aware", cut), ("Naive (lifetime)", nai)]:
    Xm = model_frame(s)
    pipe = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(C=1.0, max_iter=2000))
    pipe.fit(Xm.iloc[idx_tr], y[idx_tr])
    p = pipe.predict_proba(Xm.iloc[idx_te])[:, 1]
    probs[label] = p; aucs[label] = roc_auc_score(y[idx_te], p)
    print(f"{label:<18} holdout AUC = {aucs[label]:.4f}  (iterations {pipe[-1].n_iter_[0]})")
infl = aucs["Naive (lifetime)"] - aucs["Cutoff-aware"]
rng = np.random.default_rng(config.SEED)
yt = y[idx_te]; boots = []
for _ in range(1000):
    b = rng.integers(0, len(yt), len(yt))
    if yt[b].min() == yt[b].max():
        continue
    boots.append(roc_auc_score(yt[b], probs["Naive (lifetime)"][b]) - roc_auc_score(yt[b], probs["Cutoff-aware"][b]))
lo, hi = np.quantile(boots, [0.025, 0.975])
print(f"AUC inflation = {infl:.4f} (paired bootstrap 95% CI {lo:.4f} to {hi:.4f}); holdout n = {len(yt):,}, buyers = {yt.sum():,}")

# %%
fig, ax = plt.subplots(figsize=(6.2, 5))
for (label, p), col in zip(probs.items(), [config.PALETTE[0], config.PALETTE[5]]):
    fpr, tpr, _ = roc_curve(yt, p)
    ax.plot(fpr, tpr, color=col, lw=2, label=f"{label}: AUC {aucs[label]:.3f}")
ax.plot([0, 1], [0, 1], color=config.LIGHT, lw=1, ls="--")
ax.set_xlabel("False positive rate"); ax.set_ylabel("True positive rate")
ax.legend(loc="lower right")
ax.set_title(f"Leaky inputs inflate holdout AUC by {infl:.2f}")
viz.save(fig, "roc_naive_vs_cutoff", "12"); plt.show()

# %%
chg_rec = pd.DataFrame({"Cutoff-aware": cut.loc[list(both), "recency_days"], "Naive (lifetime)": nai.loc[list(both), "recency_days"]})
fig, ax = plt.subplots(figsize=(8, 4))
bins = np.arange(-300, 2400, 60)
ax.hist(chg_rec["Cutoff-aware"], bins=bins, color=config.PALETTE[0], alpha=0.75, label="Cutoff-aware")
ax.hist(chg_rec["Naive (lifetime)"], bins=bins, color=config.PALETTE[5], alpha=0.75, label="Naive (lifetime)")
ax.axvline(0, color=config.GREY, lw=1)
ax.text(70, ax.get_ylim()[1] * 0.92, "<- cutoff (2016-01-01)", color=config.GREY, fontsize=9)
ax.set_xlabel("Recency days at the 2016 cutoff"); ax.set_ylabel("Households")
ax.legend(loc="upper right")
n_neg = int((chg_rec["Naive (lifetime)"] < 0).sum()); n_zero = int((chg_rec["Naive (lifetime)"] == 0).sum())
ax.set_title(f"For the {len(chg_rec):,} future buyers, naive recency is negative ({n_neg:,}) or zero ({n_zero:,}): the target is in the input")
viz.save(fig, "recency_naive_vs_cutoff", "12"); plt.show()

# %% [markdown]
# ### 3b. A leak the naive/cutoff comparison cannot see: lifetime household composition (pattern 3, dimension lookup)
# `Members`, `Males` and `Females` in the Households dimension count customer records over the household's whole life,
# and every customer ID has exactly one order, so Members > orders before the cutoff means the household ordered again
# later. Found here, this leak was fixed at source: the signature layers now carry `members_at_cutoff`,
# `males_at_cutoff`, `females_at_cutoff` built as of the cutoff, and the lifetime columns are no longer in any signature.
# The demonstration below therefore joins the lifetime value from the Households dimension.

# %%
_hh_members = io.layer("households").set_index("HouseholdId")["Members"]
life_members = pd.Series(cut.index.map(_hh_members), index=cut.index, dtype="float64")  # cut is indexed by HouseholdId
assert "Members" not in cut.columns, "lifetime Members must not be in the signature layer"
dim = pd.DataFrame({"members_gt_orders": life_members > cut["n_orders"], "target_buy": cut["target_buy"]})
dim_ct = pd.crosstab(dim["members_gt_orders"], dim["target_buy"])
display(dim_ct)
n_dim = int(dim["members_gt_orders"].sum())
dim_capture = dim_ct.loc[True, 1] / dim["target_buy"].sum() if True in dim_ct.index else 0.0
dim_precision = dim_ct.loc[True, 1] / n_dim if n_dim else 0.0
print(f"Members > pre-cutoff orders: {n_dim:,} households; captures {dim_capture:.1%} of 2016 buyers with precision {dim_precision:.1%}")
Xd = model_frame(cut).assign(log_members=np.log1p(life_members))
pipe = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(C=1.0, max_iter=2000)).fit(Xd.iloc[idx_tr], y[idx_tr])
auc_dim = roc_auc_score(yt, pipe.predict_proba(Xd.iloc[idx_te])[:, 1])
infl_dim = auc_dim - aucs["Cutoff-aware"]
print(f"Cutoff-aware features + lifetime Members: holdout AUC {auc_dim:.4f} (inflation {infl_dim:.4f}). "
      "Action taken: lifetime Members/Males/Females removed from the signature layers; cutoff-aware composition used instead.")
assert {"members_at_cutoff", "males_at_cutoff", "females_at_cutoff"} <= set(cut.columns)
mac_eq = float((cut["members_at_cutoff"].astype(float) == cut["n_orders"].astype(float)).mean())
mac_gt_lifetime = int((cut["members_at_cutoff"].astype(float) > life_members).sum())
print(f"members_at_cutoff equals pre-cutoff orders for {mac_eq:.2%} of households (redundant with n_orders); "
      f"households where it exceeds lifetime Members: {mac_gt_lifetime}")

# %% [markdown]
# ### 4. Pattern 8 string features, part 1: reference sample strings (ILLUSTRATIVE ONLY)
# The products table has no description column and campaigns have no names (columns checked below), so these rules run
# on the reference's inline sample strings. They show the parsing logic and the QA loop; they are not customer data.

# %%
print("products columns:", io.layer("products").columns.tolist())
print("campaigns columns:", io.layer("campaigns").columns.tolist())
emails = pd.DataFrame({"emailaddress": ["ava.smith@gmail.com", "brian+promo@yahoo.com", "charlie@school.edu", "invalid_email", "dana@sub.domain.co.uk"]})
at = emails["emailaddress"].str.find("@")
emails["username"] = np.where(at > 0, emails["emailaddress"].str.split("@").str[0], None)
emails["domain"] = np.where(at > 0, emails["emailaddress"].str.split("@").str[-1], None)
emails["extension"] = np.where(emails["emailaddress"].str.contains(r"\."), emails["emailaddress"].str.rsplit(".", n=1).str[-1], None)
emails["has_plus_tag"] = emails["username"].fillna("").str.contains(r"\+").astype(int)
emails["parse_ok"] = emails["domain"].notna().astype(int)
print("ILLUSTRATIVE email sample: parse success", f"{emails['parse_ok'].mean():.0%}"); display(emails)

addr = pd.DataFrame({"address": ["123 Main St Apt. 4B", "PO Box 981", "88 Elm Street", "45 Oak Rd Unit 12", "910 Pine Ave #7"]})
low = " " + addr["address"].str.lower() + " "
addr["hasapt"] = (addr["address"].str.contains("#") | low.str.contains(r"apt\.| apt | unit ")).astype(int)
addr["haspobox"] = addr["address"].str.upper().str.replace(r"[.\s]", "", regex=True).str.startswith("POBOX").astype(int)
print("ILLUSTRATIVE address sample: apartment x PO Box cross-tab"); display(addr); display(pd.crosstab(addr["hasapt"], addr["haspobox"]))

desc = pd.DataFrame({"description": ["Organic Red Apple Juice", "Diet Cola 12 Pack", "Blue Ceramic Mug", "Organic Granola Family Size", "Red Wool Scarf"]})
d = desc["description"].str.lower()
for kw in ["diet", "red", "organic"]:
    desc[f"is_{kw}"] = d.str.contains(rf"\b{kw}\b").astype(int)
desc["first_word"] = desc["description"].str.split().str[0]
desc["last_word"] = desc["description"].str.split().str[-1]
print("ILLUSTRATIVE description sample: keyword coverage", desc[["is_diet", "is_red", "is_organic"]].mean().to_dict()); display(desc)

# %% [markdown]
# ### 5. Pattern 8 string features, part 2: real token features from Orders City

# %%
QUEENS = {"QUEENS", "FLUSHING", "JAMAICA", "ASTORIA", "LONG ISLAND CITY", "BAYSIDE", "FOREST HILLS", "ELMHURST",
          "JACKSON HEIGHTS", "WOODSIDE", "SUNNYSIDE", "RIDGEWOOD", "FRESH MEADOWS", "KEW GARDENS", "REGO PARK", "CORONA",
          "OZONE PARK", "RICHMOND HILL", "WHITESTONE", "LITTLE NECK", "MIDDLE VILLAGE", "MASPETH", "FAR ROCKAWAY",
          "EAST ELMHURST", "OAKLAND GARDENS", "HOLLIS", "WOODHAVEN", "GLEN OAKS", "COLLEGE POINT", "BELLEROSE"}
NYC_VARIANTS = {"NEW YORK", "NY", "NYC", "NEW YORK CITY", "NEW YORKCITY", "NEW YORK NY", "NEW YORK NEW YORK", "MANHATTAN"}
BOROUGHS = {"BROOKLYN": "Brooklyn", "BRONX": "Bronx", "STATEN ISLAND": "Staten Island"}

c = orders[["OrderId", "HouseholdId", "OrderDate", "City", "State"]].copy()
raw = c["City"].fillna("")
norm = raw.str.upper().str.strip().str.replace(r"\s+", " ", regex=True)
c["city_norm"] = norm
c["city_base"] = norm.str.split(",").str[0].str.strip()          # text before a comma ("BRONX, NY" -> "BRONX")
c["n_tokens"] = c["city_base"].str.split().str.len().fillna(0).astype(int)
c["first_token"] = c["city_base"].str.split().str[0]
c["last_token"] = c["city_base"].str.split().str[-1]
c["is_blank"] = (norm == "").astype(int)
c["has_digit"] = norm.str.contains(r"\d").astype(int)
c["has_comma_suffix"] = norm.str.contains(",").astype(int)
c["has_other_punct"] = c["city_base"].str.contains(r"[^A-Z0-9 .'\-]").astype(int)
c["invalid_city"] = ((c["is_blank"] == 1) | (c["has_digit"] == 1) | (c["has_other_punct"] == 1)).astype(int)
c["saint_prefix"] = c["first_token"].isin(["ST", "ST.", "SAINT"]).astype(int)
c["direction_prefix"] = (c["first_token"].isin(["NORTH", "SOUTH", "EAST", "WEST", "N", "S", "E", "W"]) & (c["n_tokens"] > 1)).astype(int)
c["naive_contains_new_york"] = c["city_base"].str.contains("NEW YORK").astype(int)
ny_state = c["State"].fillna("").str.upper().eq("NY")
c["nyc_group"] = np.select(
    [c["is_blank"] == 1,
     c["city_base"].isin(NYC_VARIANTS) & ny_state,
     c["city_base"].isin(BOROUGHS) & ny_state,
     c["city_base"].isin(QUEENS) & ny_state],
    ["Blank city", "Manhattan (NEW YORK)", "Other borough", "Other borough"], default="Outside NYC")
c["borough"] = np.select([c["city_base"].isin(NYC_VARIANTS) & ny_state, c["city_base"].isin(QUEENS) & ny_state],
                         ["Manhattan", "Queens"], default=c["city_base"].map(BOROUGHS).where(ny_state).fillna(""))

def qa(rule, mask, note):
    m = mask.astype(bool)
    ex = c.loc[m, "city_norm"].replace("", "(blank)").value_counts().head(3).index.tolist()
    return {"rule": rule, "orders": int(m.sum()), "share_of_orders": m.mean(), "distinct_values": int(c.loc[m, "city_norm"].nunique()),
            "top_examples": "; ".join(ex), "note": note}

qa_tab = pd.DataFrame([
    qa("Blank / null city", c["is_blank"], "expected 17"),
    qa("Contains a digit", c["has_digit"], "military PSC codes, postcodes, typos (L0S)"),
    qa("Comma suffix (CITY, STATE or COUNTRY)", c["has_comma_suffix"], "base token kept before the comma"),
    qa("Other punctuation in base city", c["has_other_punct"], ""),
    qa("Invalid city (blank, digit or punctuation)", c["invalid_city"], "excluded from city features"),
    qa("NYC variants with state NY (Manhattan)", c["nyc_group"].eq("Manhattan (NEW YORK)"), "NEW YORK, NY, NYC, NEW YORK CITY..."),
    qa("Naive 'contains NEW YORK' rule", c["naive_contains_new_york"], "false positives: WEST NEW YORK (NJ)"),
    qa("...naive rule hits that are not Manhattan", (c["naive_contains_new_york"] == 1) & ~c["nyc_group"].eq("Manhattan (NEW YORK)"), "why exact-token rules are needed"),
    qa("Brooklyn / Bronx / Staten Island (state NY)", c["city_base"].isin(BOROUGHS) & ny_state, ""),
    qa("Queens postal names (state NY)", c["city_base"].isin(QUEENS) & ny_state, "list-based approximation"),
    qa("NEW YORK city but state not NY", c["city_base"].eq("NEW YORK") & ~ny_state, "state/city conflict"),
    qa("Saint prefix (ST / SAINT)", c["saint_prefix"], "spelling variants of the same city"),
    qa("Direction prefix (NORTH/SOUTH/EAST/WEST)", c["direction_prefix"], ""),
])
display(qa_tab.round(4))
assert int(c["is_blank"].sum()) == 17
tok = c.loc[c["is_blank"] == 0, "n_tokens"].value_counts().sort_index()
print("tokens per city:", tok.to_dict())
print("borough split of NYC orders:", c.loc[c["borough"] != "", "borough"].value_counts().to_dict())

# %%
nyc = c.loc[c["borough"] != "", "borough"].value_counts()
toks = c.loc[c["is_blank"] == 0, "n_tokens"].clip(upper=4).value_counts().sort_index()
fig, axes = plt.subplots(1, 2, figsize=(11, 4))
ax = axes[0]
ax.bar([str(i) if i < 4 else "4+" for i in toks.index], toks.values, color=config.PALETTE[0])
for i, v in enumerate(toks.values):
    sh = v / toks.sum()
    ax.text(i, v, f"{sh:.1%}" if sh >= 0.001 else "<0.1%", ha="center", va="bottom", fontsize=9)
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
ax.set_xlabel("Tokens in city name"); ax.set_ylabel("Orders")
share12 = toks.loc[[1, 2]].sum() / toks.sum()
ax.set_title(f"{share12:.0%} of city names are one or two tokens")
ax = axes[1]
ax.barh(nyc.index[::-1], nyc.values[::-1], color=config.PALETTE[2])
for i, v in enumerate(nyc.values[::-1]):
    ax.text(v, i, f" {v:,}", va="center", fontsize=9)
ax.set_xlim(0, nyc.max() * 1.18); ax.set_xlabel("Orders (state NY)")
ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
ax.set_title(f"NYC orders: {nyc.index[0]} holds {nyc.iloc[0] / nyc.sum():.0%}")
fig.suptitle("City token features: structure and New York borough split", fontweight="bold", y=1.02)
fig.tight_layout()
viz.save(fig, "city_tokens_and_boroughs", "12"); plt.show()

# %% [markdown]
# ### 6. Does the city feature carry signal? Household city group (last pre-cutoff order) vs 2016 buy rate

# %%
hc = c[(c["OrderDate"] < config.CUTOFF) & (c["HouseholdId"] != 0)].sort_values(["HouseholdId", "OrderDate", "OrderId"])
hh_city = hc.groupby("HouseholdId").agg(city_group=("nyc_group", "last"), n_distinct_cities=("city_base", "nunique"),
                                         any_invalid_city=("invalid_city", "max"))
hh_city = hh_city.join(cut[["target_buy"]], how="inner")
assert len(hh_city) == len(cut)
ct = pd.crosstab(hh_city["city_group"], hh_city["target_buy"])
gate = stats.chi_square(ct)
if not gate["assumption_ok"]:   # sparse 'Blank city' cell: merge into 'Outside NYC' and retest
    hh_city["city_group_test"] = hh_city["city_group"].replace({"Blank city": "Outside NYC"})
    ct = pd.crosstab(hh_city["city_group_test"], hh_city["target_buy"]); gate = stats.chi_square(ct)
    print("expected-count gate failed with the blank group; merged blank into 'Outside NYC'")
city_prof = hh_city.groupby("city_group").agg(households=("target_buy", "size"), buy_rate_2016=("target_buy", "mean"))
display(city_prof.round(4)); display(ct)
print(f"chi-square = {gate['statistic']:.1f}, p = {gate['p_value']:.3g}, Cramer's V = {gate['effect_size']:.4f}, gate ok = {gate['assumption_ok']}")
print("households with 2+ distinct cities before the cutoff:", int((hh_city["n_distinct_cities"] >= 2).sum()))

# %% [markdown]
# ### 7. Hypothesis register and exports

# %%
r1, r2 = share_changed >= 0.10, infl >= 0.03
p1, p2 = 0.03 <= share_changed < 0.10, 0.01 <= infl < 0.03
verdict = "Supported" if (r1 or r2) else ("Partly supported" if (p1 or p2) else "Rejected")
reg.record("H3", "Lifetime (naive) summaries leak future information that materially changes signatures and inflates model accuracy",
           "Supported if >= 10% of households change or AUC inflation >= 0.03; Partly supported if 3-10% change or inflation 0.01-0.03; else Rejected",
           "naive vs cutoff-aware signature comparison + same logistic regression on the same holdout", verdict,
           statistic=infl, effect_size=infl, effect_metric="AUC inflation (naive - cutoff-aware)",
           evidence=(f"{n_changed:,} households change ({share_changed:.2%}); 2,177 ordered on both sides of the cutoff (reconciled to Power BI); "
                     f"AUC cutoff-aware {aucs['Cutoff-aware']:.3f} vs naive {aucs['Naive (lifetime)']:.3f}, inflation {infl:.3f} (95% CI {lo:.3f}-{hi:.3f}); "
                     f"lifetime Members in an otherwise cutoff-aware signature: AUC {auc_dim:.3f} (+{infl_dim:.3f})"),
           caveat="Only 1.5% of households change, but they are almost exactly the 2016 buyers, so the leak is concentrated where it matters")
hyp = reg.save(); display(hyp[["hypothesis", "verdict", "effect_size", "evidence"]])

leak_out = by_feat.reset_index().rename(columns={"index": "feature"})
io.export_csv(leak_out, "12_leakage_by_feature")
io.export_csv(qa_tab, "12_city_token_qa")

def rr(*a, **k):
    d = report.results_rows(*a, **k)
    return d.astype({col: "float64" for col in ["x", "lower", "upper", "n"] if d[col].isna().all()})

auc_df = pd.DataFrame({"inputs": list(aucs) + ["Cutoff-aware + lifetime Members"], "auc": list(aucs.values()) + [auc_dim], "n": len(yt)})
parts = [
    rr("12_leakage_share_by_feature", leak_out.head(25).assign(n=len(cut)), item="feature", value="share_of_households", n="n"),
    rr("12_auc_naive_vs_cutoff", auc_df, item="inputs", value="auc", n="n"),
    rr("12_auc_inflation", pd.DataFrame({"item": ["AUC inflation"], "v": [infl], "lo": [lo], "hi": [hi]}), item="item", value="v", lower="lo", upper="hi"),
    rr("12_city_token_qa", qa_tab, item="rule", value="orders"),
    rr("12_city_group_buy_rate", city_prof.reset_index(), item="city_group", value="buy_rate_2016", n="households"),
]
res = pd.DataFrame([r for d in parts for r in d.to_dict("records")])  # row-wise stack (avoids all-NA concat dtype warning)
res.to_csv(config.OUTPUTS / "results" / "12.csv", index=False)
print(len(res), "result rows")

# %% [markdown]
# ## Conclusion, recommendations and data caveats
# The text below is generated from the computed results, so every number matches the outputs.

# %%
q = qa_tab.set_index("rule")["orders"]
cp = city_prof["buy_rate_2016"]
mag_i = mag.set_index("feature")
late_only = int(any_change.sum() - any_change[list(both)].sum())
md = f"""
## Conclusion
**H3 (Governance): {verdict}** (AUC inflation {infl:.3f} against the 0.03 bar; households changed {share_changed:.2%} against the 3% / 10% bars).
* **Reconciliation:** {len(both):,} of {len(pre):,} pre-cutoff households ({len(both) / len(pre):.2%}) also ordered on or after 2016-01-01,
  {'exactly' if len(both) == 2177 else 'NOT'} the Power BI governance measure (2,177).
* **How many signatures change:** {n_changed:,} households ({share_changed:.2%}) have at least one household-level input that differs between
  the naive and cutoff-aware layers: {int(any_change[list(both)].sum()):,} who ordered again, plus {late_only:,} whose pre-cutoff lines shipped after
  the cutoff (ship-date leakage, pattern 6). {len(by_feat)} of {len(feats)} compared features change for at least one household, including the
  cutoff-aware composition columns (`members_at_cutoff` changes for {int(chg['members_at_cutoff'].sum()) if 'members_at_cutoff' in chg else 0:,} households).
  Among changed households the median shift is {mag_i.loc['n_orders', 'median_change']:+.0f} order, {'+' if mag_i.loc['revenue', 'median_change'] >= 0 else '-'}${abs(mag_i.loc['revenue', 'median_change']):,.2f} revenue and
  {mag_i.loc['recency_days', 'median_change']:+,.0f} recency days. Naive recency is negative (an impossible value at prediction time) for {neg_rec:,}
  households. The prior-shrunk weekend share moves for every household because its prior uses all history, but by at most
  {own.max():.5f} for households with no change of their own.
* **How much accuracy is inflated:** the same 8-feature logistic regression on the same 30% holdout scores AUC {aucs['Cutoff-aware']:.3f}
  with cutoff-aware inputs and {aucs['Naive (lifetime)']:.3f} with naive inputs: an inflation of {infl:.3f} (paired bootstrap 95% CI {lo:.3f}-{hi:.3f}),
  {infl / 0.03:.0f} times the 0.03 bar. The leak is small in headcount but sits exactly on the households the model must find.
* **Hidden dimension leak:** lifetime `Members` (customer records ever) exceeds pre-cutoff orders for {n_dim:,} households, capturing
  {dim_capture:.0%} of 2016 buyers with {dim_precision:.0%} precision. Adding it to the cutoff-aware model gives AUC {auc_dim:.3f}. A naive/cutoff
  comparison cannot detect this, because a dimension lookup is identical in both layers.

**Pattern 8 strings.** Product and campaign tables carry no names or descriptions, so the email, address and description rules were
demonstrated on the reference's sample strings only (illustrative): {int(emails['parse_ok'].sum())} of {len(emails)} emails parse, and the
apartment and PO Box flags never overlap ({int((addr['hasapt'] & addr['haspobox']).sum())} rows with both). On real Orders City there are
{int(q['Blank / null city'])} blank cities and {int(q['Invalid city (blank, digit or punctuation)']):,} invalid ones
({qa_tab.set_index('rule').loc['Invalid city (blank, digit or punctuation)', 'share_of_orders']:.2%}: blank, digits such as PSC military codes and foreign
postcodes, or stray punctuation); {share12:.0%} of names have one or two tokens. Exact-token rules find
{int(q['NYC variants with state NY (Manhattan)']):,} Manhattan orders ("NEW YORK" and variants, state NY), while a naive "contains NEW YORK" rule
has {int(q['...naive rule hits that are not Manhattan'])} false hits (WEST NEW YORK, NJ; NEW YORK outside NY state). NYC orders by borough:
{', '.join(f'{b} {v:,}' for b, v in nyc.items())} (Queens from a list of postal names). The household city group carries no purchase
signal: 2016 buy rate {cp.get('Manhattan (NEW YORK)', np.nan):.2%} Manhattan, {cp.get('Other borough', np.nan):.2%} other boroughs,
{cp.get('Outside NYC', np.nan):.2%} elsewhere (chi-square p = {gate['p_value']:.2f}, Cramer's V = {gate['effect_size']:.3f}).

## Recommendations
* **Decision (data governance owner):** make the cutoff rule a release gate for every signature and model: inputs use `OrderDate < cutoff`
  and `ShipDate < cutoff`, and no lifetime dimension attributes are allowed. **Done at source:** the lifetime `Members`/`Males`/`Females`
  columns have been removed from every signature layer and replaced by `members_at_cutoff`, `males_at_cutoff` and `females_at_cutoff`,
  and notebook 01 now has a single-feature AUC leakage guard. Verified here: `members_at_cutoff` equals pre-cutoff orders for {mac_eq:.2%} of
  households, so it is safe but adds no information beyond `n_orders`. Value at stake: a model trained on leaky inputs would promise
  AUC {aucs['Naive (lifetime)']:.2f} and deliver about {aucs['Cutoff-aware']:.2f}, and any campaign budget sized on the promised response would be
  badly over-committed.
* **Control (analytics):** keep a single-feature leakage screen (flag any input that reaches AUC > 0.90 on its own) in every model
  notebook; notebook 13 applies it.
* **Strings (data quality owner):** standardise City at capture (NYC variants, ST/SAINT, a trailing ", STATE") and route the
  {int(q['Invalid city (blank, digit or punctuation)']):,} invalid cities to address cleansing. Do not use city tokens for targeting (no signal).

**Data caveats.** The naive layer exists only to measure leakage. The 2016 target covers 264 days, so by construction the households that
ordered after the cutoff are the target buyers; at a cutoff with a full later year the same mechanism applies. Queens is identified
from a fixed list of postal names and may miss small neighbourhoods. The sample strings in section 4 are not customer data.
"""
display(Markdown(md))
