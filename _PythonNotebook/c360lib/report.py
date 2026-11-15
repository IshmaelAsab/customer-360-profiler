"""Hypothesis register: decision rules are written before the analysis; verdicts are recorded per notebook in
outputs\\hypotheses\\<NN>.csv and consolidated by notebook 14 into c360_test_results.csv."""
from __future__ import annotations

import pandas as pd

from .config import OUTPUTS

VERDICTS = ("Supported", "Partly supported", "Rejected")
HDIR = OUTPUTS / "hypotheses"
HDIR.mkdir(parents=True, exist_ok=True)


class Register:
    def __init__(self, notebook: str):
        self.notebook = notebook
        self.rows: list[dict] = []

    def record(self, hypothesis: str, statement: str, decision_rule: str, test: str, verdict: str,
               statistic=None, p_value=None, effect_size=None, effect_metric: str = "", p_holm=None,
               evidence: str = "", caveat: str = ""):
        assert verdict in VERDICTS, verdict
        self.rows.append({"notebook": self.notebook, "hypothesis": hypothesis, "statement": statement,
                          "decision_rule": decision_rule, "test": test, "statistic": statistic, "p_value": p_value,
                          "p_holm": p_holm, "effect_size": effect_size, "effect_metric": effect_metric,
                          "verdict": verdict, "evidence": evidence, "caveat": caveat})

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows)

    def save(self) -> pd.DataFrame:
        df = self.frame()
        df.to_csv(HDIR / f"{self.notebook}.csv", index=False)
        return df


def results_rows(result_set: str, df: pd.DataFrame, item: str, value: str, series: str | None = None,
                 x: str | None = None, lower: str | None = None, upper: str | None = None, n: str | None = None,
                 item_sort: str | None = None, series_sort: str | None = None) -> pd.DataFrame:
    """Long rows for c360_results.csv (one row per plotted point / cell); each item/series text gets one sort order."""
    out = pd.DataFrame({
        "result_set": result_set,
        "item": df[item].astype(str),
        "item_sort": df[item_sort] if item_sort else range(len(df)),
        "series": df[series].astype(str) if series else "",
        "series_sort": df[series_sort] if series_sort else 0,
        "x": df[x] if x else None,
        "value": df[value],
        "lower": df[lower] if lower else None,
        "upper": df[upper] if upper else None,
        "n": df[n] if n else None,
    })
    return out
