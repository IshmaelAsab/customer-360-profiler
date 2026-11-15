# Shared brief for Phase 3 notebook authors

Project: Customer 360 Profiler (`C:\Users\hp\Projects\customer-360-profiler`). Household-level customer signatures for a
catalogue retailer (orders 2009-10 to 2016-09) plus a separate subscription business (5.07M subscribers). Board-level
decision support: every finding must end in an action, threshold, ranked list or value at stake.

## Environment (Windows, Git Bash)
* Python: `..\.venv\Scripts\python.exe` from `_PythonNotebook` (Python 3.12; pandas, numpy, scipy, statsmodels,
  scikit-learn, lifelines, matplotlib, pyarrow available). Do not pip install anything; if a package is missing, say so.
* Author notebooks as percent-format sources in `nbsrc\NN_name.py` (`# %% [markdown]` and `# %%` cells), then build and
  execute with `..\.venv\Scripts\python.exe run_notebooks.py NN` (fresh kernel, outputs embedded into `NN_name.ipynb`).
* Data: read only the parquet layers via `c360lib.io.layer(name)`: `signature_2016`, `signature_2015`, `signature_2014`,
  `signature_2016_naive`, `orders`, `order_lines`, `households`, `customers`, `subscribers`, `zipcensus`, `calendar`,
  `campaigns`, `products`. Column meanings: `_Data\data_dictionary.csv`. Never connect to a database; never open Power BI.
* Shared library `c360lib` (config, io, signatures, stats, viz, report): use it; do NOT edit existing files. If you need
  reusable helpers, add a new module `c360lib\<your_topic>.py` that only you own.

## Files you may create or change
Only: your `nbsrc\NN_*.py`, your `NN_*.ipynb`, `images\NN_*.png`, `outputs\NN_*.csv`, `outputs\hypotheses\NN.csv`
(via `Register.save()`), `outputs\results\NN.csv` (long rows via `report.results_rows`), and your own new c360lib module.
Do not touch other notebooks, `_Data`, `_DaxValidation`, Power BI files, `_doc`, or git.

## Notebook structure (every notebook)
Introduction & Hypotheses (table with written decision rules, copied from below) -> Review (reference pattern and
practical relevance) -> Methodology (unit of analysis, transforms, assumption gate, effect sizes, multiple testing) ->
Analysis -> Conclusion (hypothesis register: Supported / Partly supported / Rejected, applying the decision rule exactly)
-> Recommendations (decision, owner, value at stake) -> Data caveats paragraph.

## Statistical standards
* Seed `config.SEED`. Effect size with every test (`c360lib.stats`); judge on effect size, not p-values (n is large).
* Assumption gate before each test; use a robust alternative if it fails (permutation, Welch, Kruskal-Wallis, stratified models).
* Holm correction (`stats.holm`) for families of follow-up tests.
* Cutoff discipline: inputs from `signature_*` already respect the cutoff; any new feature you build from `orders` must
  use `OrderDate < cutoff`. Targets only from the window after the cutoff.
* Record every hypothesis with `report.Register("NN")` and `.save()`; numbers in the conclusion must come from outputs.

## Visual standards
* `from c360lib import viz` (sets Okabe-Ito palette, red only for alerts). One value axis; direct labels for up to 4
  series (`viz.label_lines`), legend otherwise; titles state the insight; `viz.save(fig, "name", "NN")` runs automatic
  checks (prints `FIGURE CHECK:` issues) and writes `images\NN_name.png`. Fix every reported issue; look at each image.

## Done when
`run_notebooks.py NN` runs with zero errors and zero stderr outputs (no warnings printed), every figure saved and
checked, hypotheses saved, results CSVs saved, and the conclusion text matches the printed numbers. Finish with a short
report: files written, hypothesis verdicts with key numbers, decisions, and any caveats or issues you could not resolve.
