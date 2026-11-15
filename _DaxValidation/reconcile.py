"""Reconcile Power BI reference results against the Python engine, cell by cell.

    from reconcile import run
    cells, scorecard = run()          # writes results\\*.csv
"""
from __future__ import annotations

import json
import math
import re
import time
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from dax_engine import Ctx, DaxError, Engine, Spec
from pipeline import load_model

HERE = Path(__file__).parent
REF = HERE / "reference"
RES = HERE / "results"
TOL = 1e-9
COL_RE = re.compile(r"^'?(?P<t>[^'\[]+)'?\[(?P<c>[^\]]+)\]$")


def parse_col(name: str):
    m = COL_RE.match(name.strip())
    if not m:
        raise ValueError(name)
    return m.group("t"), m.group("c")


def typed_value(tables, table, column, text):
    """Key value from the reference: JSON null = BLANK; "" = empty text (text columns) or BLANK (others)."""
    s = tables[table][column]
    if text is None:
        return None
    if text == "":
        return "" if (s.dtype == object and (s == "").any()) else None
    if pd.api.types.is_datetime64_any_dtype(s):
        return pd.Timestamp(text)
    if pd.api.types.is_integer_dtype(s) or str(s.dtype) == "Int64":
        return int(float(text))
    return text


def key_to_ctx(tables, key: dict) -> Ctx:
    f = {}
    for name, text in key.items():
        t, c = parse_col(name)
        f[(t, c)] = Spec.isin([typed_value(tables, t, c, text)])
    return Ctx(f)


def ref_value(v: str, t: str):
    if t == "blank":
        return None
    if t == "error":
        return DaxError
    if t == "int":
        return int(v)
    if t == "decimal":
        return Decimal(v)
    if t == "double":
        return float(v)
    if t == "datetime":
        return pd.Timestamp(v)
    if t == "bool":
        return v == "True"
    return v


def py_type(x):
    if x is None:
        return "blank"
    if x is DaxError:
        return "error"
    if isinstance(x, bool):
        return "bool"
    if isinstance(x, Decimal):
        return "decimal"
    if isinstance(x, (int, np.integer)):
        return "int"
    if isinstance(x, float):
        return "double"
    if isinstance(x, pd.Timestamp):
        return "datetime"
    return "text"


def compare(ref, py):
    """(passed, abs_diff, note)."""
    if ref is None or py is None:
        return (ref is None and py is None), None, "" if ref is None and py is None else "blank mismatch"
    if ref is DaxError or py is DaxError:
        return ref is py, None, "" if ref is py else "error mismatch"
    if isinstance(ref, pd.Timestamp) or isinstance(py, pd.Timestamp):
        return pd.Timestamp(ref) == pd.Timestamp(py), None, ""
    if isinstance(ref, str) or isinstance(py, str):
        return str(ref) == str(py), None, ""
    a, b = float(ref), float(py)
    d = abs(a - b)
    tol = TOL * max(1.0, abs(a), abs(b))
    return d <= tol, d, ""


def run(rebuild_model: bool = False, grains: list[str] | None = None, verbose: bool = True):
    t0 = time.time()
    tables = load_model(rebuild=rebuild_model, verbose=False)
    eng = Engine(tables)
    manifest = pd.read_csv(REF / "_manifest.csv")
    out = []
    for g in manifest["grain"]:
        if grains and g not in grains:
            continue
        ref = pd.read_csv(REF / f"{g}.csv", dtype=str, keep_default_na=False)
        s = time.time()
        for key_text, grp in ref.groupby("key", sort=False):
            key = json.loads(key_text)
            ctx = key_to_ctx(tables, key)
            for _, r in grp.iterrows():
                rv = ref_value(r["value"], r["value_type"])
                try:
                    pv = eng.m(r["measure"], ctx)
                except DaxError:
                    pv = DaxError
                except Exception as ex:  # engine defect
                    pv = f"PYTHON EXCEPTION: {type(ex).__name__}: {ex}"
                ok, diff, note = compare(rv, pv)
                out.append({"grain": g, "key": key_text, "measure": r["measure"], "ref_value": r["value"],
                            "ref_type": r["value_type"], "py_value": "" if pv is None else ("#ERROR" if pv is DaxError else str(pv)),
                            "py_type": py_type(pv), "abs_diff": diff, "passed": ok, "note": note})
        if verbose:
            sub = [x for x in out if x["grain"] == g]
            print(f"{g:<26}{len(sub):>7} cells {sum(x['passed'] for x in sub):>7} pass  {time.time() - s:6.1f}s", flush=True)
        eng.clear()
    cells = pd.DataFrame(out)
    RES.mkdir(exist_ok=True)
    cells.to_csv(RES / "cell_results.csv", index=False)
    score = cells.groupby("measure").agg(cells=("passed", "size"), passed=("passed", "sum"),
                                         grains=("grain", "nunique"), max_abs_diff=("abs_diff", "max")).reset_index()
    score["pass_rate"] = score["passed"] / score["cells"]
    cat = pd.read_csv(HERE / "measures_catalog.csv")[["Name", "DisplayFolder"]].rename(columns={"Name": "measure"})
    score = cat.merge(score, on="measure", how="left").sort_values(["DisplayFolder", "measure"])
    score.to_csv(RES / "scorecard.csv", index=False)
    cells[~cells["passed"]].to_csv(RES / "discrepancies.csv", index=False)
    if verbose:
        print(f"TOTAL {len(cells):,} cells, {int(cells['passed'].sum()):,} pass, {int((~cells['passed']).sum()):,} fail; "
              f"{(score['pass_rate'] == 1).sum()}/{len(score)} measures at 100%  ({time.time() - t0:.0f}s)")
    return cells, score


if __name__ == "__main__":
    run()
