"""Statistics helpers: effect sizes, tests with assumption gates, multiple testing."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as st


def cramers_v(table: pd.DataFrame) -> float:
    chi2 = st.chi2_contingency(table, correction=False)[0]
    n = table.to_numpy().sum()
    r, k = table.shape
    return float(np.sqrt(chi2 / (n * (min(r, k) - 1))))


def chi_square(table: pd.DataFrame) -> dict:
    """Chi-square of independence with the expected-count gate (>= 80% of cells >= 5, none < 1)."""
    chi2, p, dof, exp = st.chi2_contingency(table, correction=False)
    gate = (exp >= 5).mean() >= 0.8 and (exp >= 1).all()
    return {"test": "chi-square", "statistic": float(chi2), "dof": int(dof), "p_value": float(p),
            "effect_size": cramers_v(table), "effect_metric": "Cramer's V", "assumption_ok": bool(gate)}


def cohen_h(p1: float, p2: float) -> float:
    return float(2 * np.arcsin(np.sqrt(p1)) - 2 * np.arcsin(np.sqrt(p2)))


def kruskal(groups: list[np.ndarray]) -> dict:
    h, p = st.kruskal(*groups)
    n = sum(len(g) for g in groups)
    k = len(groups)
    eps2 = (h - k + 1) / (n - k)
    return {"test": "Kruskal-Wallis", "statistic": float(h), "p_value": float(p), "effect_size": float(eps2), "effect_metric": "epsilon-squared"}


def spearman(x, y) -> dict:
    r, p = st.spearmanr(x, y, nan_policy="omit")
    return {"test": "Spearman", "statistic": float(r), "p_value": float(p), "effect_size": float(r), "effect_metric": "rho"}


def cochran_armitage(successes: np.ndarray, totals: np.ndarray, scores: np.ndarray | None = None) -> dict:
    """Trend test for proportions across ordered groups."""
    successes, totals = np.asarray(successes, float), np.asarray(totals, float)
    x = np.arange(len(totals), dtype=float) if scores is None else np.asarray(scores, float)
    p = successes.sum() / totals.sum()
    t = np.sum(x * (successes - totals * p))
    var = p * (1 - p) * (np.sum(totals * x ** 2) - np.sum(totals * x) ** 2 / totals.sum())
    z = t / np.sqrt(var)
    return {"test": "Cochran-Armitage trend", "statistic": float(z), "p_value": float(2 * st.norm.sf(abs(z)))}


def holm(pvals) -> np.ndarray:
    p = np.asarray(pvals, float)
    order = np.argsort(p)
    m = len(p)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * p[i])
        adj[i] = min(1.0, running)
    return adj


def bootstrap_ci(x: np.ndarray, fn=np.mean, n: int = 2000, seed: int = 42, alpha: float = 0.05):
    rng = np.random.default_rng(seed)
    x = np.asarray(x)
    vals = [fn(rng.choice(x, len(x), replace=True)) for _ in range(n)]
    return float(np.quantile(vals, alpha / 2)), float(np.quantile(vals, 1 - alpha / 2))


def lift_table(y: np.ndarray, score: np.ndarray, bins: int = 10) -> pd.DataFrame:
    """Decile table: 1 = highest scores."""
    d = pd.DataFrame({"y": y, "s": score}).sort_values("s", ascending=False).reset_index(drop=True)
    d["decile"] = (np.arange(len(d)) * bins // len(d)) + 1
    t = d.groupby("decile").agg(n=("y", "size"), buyers=("y", "sum"), mean_score=("s", "mean"))
    base = d["y"].mean()
    t["rate"] = t["buyers"] / t["n"]
    t["lift"] = t["rate"] / base
    t["cum_capture"] = t["buyers"].cumsum() / t["buyers"].sum()
    return t.reset_index()
