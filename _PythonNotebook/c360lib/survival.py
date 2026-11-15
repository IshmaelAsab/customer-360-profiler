"""Discrete-time survival helpers for the subscriber notebooks (09, 10). Owned by notebooks 09/10.

Convention (matches the Power BI model): tenure is measured in whole days; a subscriber is at risk on day t when
Tenure >= t (and, with delayed entry, entry <= t); a stop at Tenure = t is an event on day t.
hazard(t) = stops(t) / at_risk(t); survival S(t) = prod_{k < t} (1 - hazard(k)), i.e. survival at the START of day t
(S(0) = 1). lifelines' Kaplan-Meier S(t) includes day t, so S_here(t) = S_lifelines(t - 1).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .config import VALIDATION

TRUNC_DEFAULT = pd.Timestamp("2004-01-01")
TRUNC_SMALLVILLE = pd.Timestamp("2004-10-27")
WINDOWS = [(0, 30, "0-30"), (31, 90, "31-90"), (91, 180, "91-180"), (181, 365, "181-365")]


def truncation_date(market: pd.Series) -> pd.Series:
    """Left-truncation date per subscriber: stops are only recorded from 2004-01-01 (Smallville 2004-10-27)."""
    return pd.Series(np.where(market.eq("Smallville"), TRUNC_SMALLVILLE, TRUNC_DEFAULT), index=market.index)


def prepare(subs: pd.DataFrame) -> pd.DataFrame:
    """Valid-tenure subscribers with event flag, truncation date, delayed-entry tenure and scope flag."""
    d = subs[subs["Tenure"].notna() & subs["StartDate"].notna()].copy()
    d["Tenure"] = d["Tenure"].astype("int64")
    d["event"] = (d["IsActive"].astype("int64") == 0).astype("int8")
    d["trunc_date"] = truncation_date(d["Market"])
    d["entry"] = (d["trunc_date"] - d["StartDate"]).dt.days.clip(lower=0).astype("int64")
    d["in_scope"] = d["InSurvivalScope"].eq("Yes")
    return d


def life_table(tenure, event, entry=None, max_t: int = 1095) -> pd.DataFrame:
    """Discrete life table on days 0..max_t from unit-level arrays (aggregated with bincount, so 5M rows is cheap)."""
    tenure = np.asarray(tenure, dtype=np.int64)
    event = np.asarray(event, dtype=np.int64)
    n_t = int(max(tenure.max(), max_t)) + 1
    exits = np.bincount(tenure, minlength=n_t).astype(float)
    stops = np.bincount(tenure, weights=event, minlength=n_t)
    # at risk on day t: Tenure >= t minus those not yet entered (entry > t)
    at_risk = exits[::-1].cumsum()[::-1]
    if entry is not None:
        entry = np.asarray(entry, dtype=np.int64)
        ok = entry <= tenure                                   # entry after exit cannot contribute
        late = np.bincount(entry[ok], minlength=n_t + 1)[:n_t]  # entries on day e: at risk from e onwards
        not_entered = len(entry[ok]) - late.cumsum()            # entry > t
        at_risk = np.bincount(tenure[ok], minlength=n_t)[::-1].cumsum()[::-1] - not_entered
        stops = np.bincount(tenure[ok], weights=event[ok], minlength=n_t)
    hazard = np.divide(stops, at_risk, out=np.zeros_like(stops), where=at_risk > 0)
    surv = np.concatenate([[1.0], np.cumprod(1 - hazard)[:-1]])
    t = pd.DataFrame({"tenure_days": np.arange(n_t), "at_risk": at_risk, "stops": stops, "hazard": hazard,
                      "survival": surv})
    return t[t["tenure_days"] <= max_t].reset_index(drop=True)


def rmst(lt: pd.DataFrame, horizon: int = 365) -> float:
    """Restricted mean survival time (days) = sum_{t=0}^{horizon-1} S(t): expected days survived out of the first `horizon`."""
    return float(lt.loc[lt["tenure_days"] < horizon, "survival"].sum())


def rmst_se(lt: pd.DataFrame, horizon: int = 365) -> float:
    """Greenwood-type standard error of the discrete RMST: Var = sum_k A_k^2 d_k / (n_k (n_k - d_k)),
    A_k = sum_{t=k+1}^{horizon-1} S(t) (area after day k that a stop on day k removes)."""
    w = lt[lt["tenure_days"] < horizon]
    s = w["survival"].to_numpy()
    a = s[::-1].cumsum()[::-1]                       # sum_{t>=k} S(t)
    a = np.concatenate([a[1:], [0.0]])               # sum_{t>=k+1} S(t)
    n, d = w["at_risk"].to_numpy(float), w["stops"].to_numpy(float)
    ok = (n - d) > 0
    return float(np.sqrt(np.sum(a[ok] ** 2 * d[ok] / (n[ok] * (n[ok] - d[ok])))))


def median_survival(lt: pd.DataFrame) -> float:
    """First tenure day on which survival (start of day) is <= 0.5; NaN if not reached in the table."""
    hit = lt.loc[lt["survival"] <= 0.5, "tenure_days"]
    return float(hit.iloc[0]) if len(hit) else np.nan


def window_hazard(lt: pd.DataFrame, windows=WINDOWS) -> pd.DataFrame:
    """Average daily hazard per tenure window = stops / subscriber-days at risk within the window."""
    rows = []
    for lo, hi, name in windows:
        w = lt[(lt["tenure_days"] >= lo) & (lt["tenure_days"] <= hi)]
        rows.append({"window": name, "window_sort": lo, "stops": w["stops"].sum(), "risk_days": w["at_risk"].sum(),
                     "daily_hazard": w["stops"].sum() / w["at_risk"].sum(),
                     "p_stop_in_window": 1 - (1 - w["hazard"]).prod()})
    return pd.DataFrame(rows)


def grouped_tables(d: pd.DataFrame, by: str, max_t: int = 1095, entry: bool = False) -> dict[str, pd.DataFrame]:
    out = {}
    for g, x in d.groupby(by, observed=True, sort=True):
        out[g] = life_table(x["Tenure"], x["event"], x["entry"] if entry else None, max_t)
    return out


def cumulative_incidence(tenure, cause, causes, max_t: int = 1095) -> pd.DataFrame:
    """Aalen-Johansen cumulative incidence per cause in discrete time: CIF_k(t) = sum_{s<=t} S(s) * d_k(s) / n(s),
    where S(s) is all-cause survival at the start of day s. `cause` holds the cause label, or None for censored."""
    tenure = np.asarray(tenure, dtype=np.int64)
    cause = pd.Series(cause).to_numpy()
    lt = life_table(tenure, pd.notna(cause).astype(int), max_t=max_t)
    n = lt["at_risk"].to_numpy()
    out = {"tenure_days": lt["tenure_days"], "survival": lt["survival"]}
    for k in causes:
        dk = np.bincount(tenure, weights=(cause == k).astype(float), minlength=len(n))[: len(n)]
        hk = np.divide(dk, n, out=np.zeros_like(dk), where=n > 0)
        out[f"cif_{k}"] = np.cumsum(lt["survival"].to_numpy() * hk)
    return pd.DataFrame(out)


def pbi_reference(grain: str) -> pd.DataFrame:
    """Power BI survival grid (Phase 2 extract): one row per key with Hazard / Survival / at-risk / stops."""
    r = pd.read_csv(VALIDATION / "reference" / f"{grain}.csv", dtype=str, keep_default_na=False)
    r = r[r["measure"].isin(["Hazard", "Survival", "Subscribers at Risk", "Stops at Tenure"]) & (r["value"] != "")]
    keys = r["key"].map(json.loads)
    r = r.assign(tenure_days=keys.map(lambda k: int(k["Tenure Days[Tenure Day]"])),
                 group=keys.map(lambda k: k.get("Subscribers[Market]", "All")), value=r["value"].astype(float))
    return r.pivot_table(index=["group", "tenure_days"], columns="measure", values="value").reset_index()
