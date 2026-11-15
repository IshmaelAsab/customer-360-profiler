"""Builds and executes 00_dax_validation.ipynb (re-runnable; outputs embedded).

    ..\\.venv\\Scripts\\python.exe build_notebook.py
"""
import sys
from pathlib import Path

import nbformat as nbf
from nbclient import NotebookClient

import os
# Use this project's .venv kernel (kernelspec 'c360' installed with --sys-prefix), never a user-level 'python3'
os.environ["JUPYTER_PATH"] = str(Path(sys.prefix) / "share" / "jupyter") + os.pathsep + os.environ.get("JUPYTER_PATH", "")
KERNEL = "c360"

HERE = Path(__file__).parent
NB = HERE / "00_dax_validation.ipynb"

md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
cells = [
    md("""# 00 DAX Validation: every measure, recomputed in Python

**Goal.** Provide programmatic proof that every DAX measure in the Customer 360 semantic model calculates identically
from the raw offline data, using a Python re-implementation that follows DAX engine rules.

**Inputs**
* `_Data\\raw\\*.tsv`: the offline extracts (the only data source; no database connection).
* `reference\\*.csv`: DAX results exported from the live model by `extract_reference.py` (41 grains, all 108 measures),
  with the exact DAX in `reference\\queries\\` and a SHA-256 manifest.
* `measures_catalog.json / .csv`: every measure's folder, format string, description and DAX expression.

**Method**
1. `pipeline.py` rebuilds every model table with the saved Power Query rules and DAX calculated columns.
2. `dax_engine.py` re-implements each measure with DAX semantics: filter context and relationship propagation,
   the blank member, CALCULATE replacement, ALLSELECTED, BLANK arithmetic, Fixed Decimal (4 dp, half away from zero),
   SAMEPERIODLASTYEAR / DATESYTD / DATESINPERIOD / DATESBETWEEN, FORMAT and DAX errors.
3. `reconcile.py` compares every reference cell with the Python value: numbers within a relative tolerance of 1e-9,
   dates and text exactly, BLANK with BLANK and error with error.
4. Every failure is classified as a Python engine defect or a model (DAX / Power Query) defect, fixed or logged, and re-run."""),
    code("""import json, time
from decimal import Decimal
from pathlib import Path
import pandas as pd
pd.set_option("display.width", 200); pd.set_option("display.max_columns", 20); pd.set_option("display.max_colwidth", 80)
from pipeline import load_model, SCALE
from dax_engine import Engine
from reconcile import run, TOL
HERE = Path.cwd(); REF = HERE / "reference"; RES = HERE / "results"
print("tolerance:", TOL)"""),
    md("## 1. Reference set and measure catalogue"),
    code("""cat = pd.read_csv(HERE / "measures_catalog.csv")
manifest = pd.read_csv(REF / "_manifest.csv")
print(f"{len(cat)} measures in {cat['DisplayFolder'].nunique()} folders; {len(manifest)} grains; {manifest['cells'].sum():,} reference cells")
display(cat.groupby("DisplayFolder").size().rename("measures").to_frame().T)
display(manifest[["grain", "rows", "measures", "cells", "query_seconds", "sha256"]])"""),
    md("## 2. Pipeline: rebuild the model tables from `_Data\\\\raw`"),
    code("""t0 = time.time()
model = load_model(rebuild=True, verbose=False)
counts = pd.DataFrame({"table": list(model), "rows": [len(v) for v in model.values()], "columns": [v.shape[1] for v in model.values()]})
expected = {"Orders": 192983, "OrderLines": 286017, "Customers": 189560, "Households": 156259, "Products": 4040,
            "Campaigns": 239, "Calendar": 21550, "ZipCensus": 32989, "Subscribers": 5068035,
            "Cutoff Date": 7, "Relative Year": 7, "Tenure Days": 1096}
counts["model_rows"] = counts["table"].map(expected)
counts["match"] = counts["rows"] == counts["model_rows"]
print(f"built in {time.time() - t0:.0f}s"); display(counts)
assert counts["match"].all()"""),
    code("""o, ol = model["Orders"], model["OrderLines"]
base = pd.DataFrame([
    ("Revenue (orders)", Decimal(int(o["TotalPrice"].sum())) / SCALE),
    ("Revenue (lines)", Decimal(int(ol["TotalPrice"].sum())) / SCALE),
    ("Households (excl. Unknown)", o.loc[o["HouseholdId"] != 0, "HouseholdId"].nunique()),
    ("First orders", int((o["HouseholdOrderSeq"] == 1).sum())),
    ("Repeat within 12M: Yes / No / Not observable", tuple(o["RepeatWithin12M"].value_counts().reindex(["Yes", "No", "Not observable"]))),
    ("Subscribers in survival scope", int((model["Subscribers"]["InSurvivalScope"] == "Yes").sum())),
], columns=["baseline", "python"])
display(base)"""),
    md("## 3. Reconcile every reference cell"),
    code("""cells, score = run(verbose=True)"""),
    md("## 4. Scorecard"),
    code("""summary = pd.DataFrame({
    "measures": [len(score)], "measures_at_100pct": [int((score["pass_rate"] == 1).sum())],
    "cells": [len(cells)], "cells_passed": [int(cells["passed"].sum())], "cells_failed": [int((~cells["passed"]).sum())],
    "max_abs_diff": [cells["abs_diff"].max()]})
display(summary)
display(score.groupby("DisplayFolder").agg(measures=("measure", "size"), cells=("cells", "sum"), passed=("passed", "sum"),
                                           at_100pct=("pass_rate", lambda s: int((s == 1).sum()))))
display(score.sort_values(["pass_rate", "DisplayFolder"]).head(15))"""),
    md("## 5. Coverage: measures x grains"),
    code("""cov = cells.groupby(["measure", "grain"]).size().unstack(fill_value=0)
cov_summary = pd.DataFrame({"grains_tested": (cov > 0).sum(axis=1), "cells": cov.sum(axis=1)})
cov_summary.to_csv(RES / "coverage.csv")
print("measures with < 3 grains:", list(cov_summary[cov_summary["grains_tested"] < 3].index))
display(cov_summary.describe().T)
types = cells.groupby(["ref_type", "py_type"]).size().rename("cells").reset_index()
display(types)"""),
    md("## 6. Discrepancy log"),
    code("""disc = cells[~cells["passed"]]
print(f"{len(disc)} failing cells")
display(disc.head(20))"""),
    md("## 7. DAX errors captured in the reference\n\nCells where the live model raises an error are kept as `error` in the reference; the engine must raise the same error."),
    code("""errs = pd.read_csv(REF / "_errors.csv")
display(errs["measure"].value_counts().rename("error cells").to_frame())
err_cells = cells[cells["ref_type"] == "error"]
print(f"{len(err_cells)} error cells; matched by the engine: {int(err_cells['passed'].sum())}")"""),
    md("## 8. Remediation and findings log"),
    code("""rem = pd.read_csv(RES / "remediation_log.csv")
display(rem)"""),
    md("""## 9. Conclusion

See the printed scorecard above: the target is 100% of cells for 100% of measures at a 1e-9 tolerance.
Python-side defects found during the build were fixed in the engine or pipeline. Model defects (DAX or Power Query)
are listed in the remediation log with a proposed fix; they are applied to the model only after approval, after which
`extract_reference.py`, `reconcile.py` and this notebook are re-run."""),
]

nb = nbf.v4.new_notebook(cells=cells, metadata={"kernelspec": {"name": "c360", "display_name": "Python (customer-360 .venv)"}})
NotebookClient(nb, timeout=7200, kernel_name=KERNEL, resources={"metadata": {"path": str(HERE)}}).execute()
nbf.write(nb, NB)
print("executed and saved", NB)
