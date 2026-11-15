# _PythonNotebook: Customer 360 analytics notebooks

Household-level customer signatures (reference chapter 13, "Building Customer Signatures for Further Analysis") and the
analyses that test the solution's hypotheses H1-H12. All data comes from the offline extracts in `_Data\raw` through the
pipeline validated against every DAX measure in `_DaxValidation` (no database connection).

## Run

```
cd _PythonNotebook
..\.venv\Scripts\python.exe run_notebooks.py          # every notebook, in order, fresh kernel each
..\.venv\Scripts\python.exe run_notebooks.py 01 04    # selected notebooks
```

Environment: Python 3.12 virtual environment `..\.venv` (created with `--system-site-packages`); versions in
`requirements.txt`. Notebook sources are percent-format scripts in `nbsrc\` (diff-friendly); `run_notebooks.py` converts
and executes them into `NN_name.ipynb` with outputs embedded.

## Notebooks

| # | Notebook | Techniques | Hypotheses |
|---|---|---|---|
| 01 | data_preparation | T01, T21 | (reconciliation with Power BI) |
| 02 | method_crosschecks | all headline statistics by two routes | |
| 03 | driving_tables_and_grain | T01-T03 | G1, G2 |
| 04 | initial_transaction | T04-T07 | H1, H2 |
| 05 | behavioural_pivots | T08-T12, T14 | H12 |
| 06 | timing_and_weekend | T16-T20 | H4 |
| 07 | geography_and_census | T21-T25 | H5, H6 |
| 08 | zip_trend_and_decline | T26-T28 | H7 |
| 09 | subscriber_survival | T29, T30 | H8 |
| 10 | subscriber_hazard_drivers | T31 | H9 |
| 11 | segmentation | T09, T13 | H10 |
| 12 | leakage_and_strings | T32, T33 | H3 |
| 13 | propensity_and_value | T15, T34 | H11 |
| 14 | exports_for_powerbi | consolidation | |

## Folders

* `c360lib\`: shared library (config, io, signatures, stats, viz, report).
* `_Data\`: parquet layers from notebook 01 (`signature_2016/2015/2014`, `signature_2016_naive`, orders, lines,
  households, customers, subscribers, census, calendar, campaigns, products) and `data_dictionary.csv`.
* `outputs\`: Power BI inputs (`customer_analytics.csv`, `c360_results.csv`, `c360_test_results.csv`,
  `subscriber_survival.csv`, `_manifest.csv` with SHA-256), per-notebook tables `NN_*.csv`, `results\NN.csv`, `hypotheses\NN.csv`.
* `images\`: figures `NN_<name>.png`.

## Standards

Every notebook: Introduction & Hypotheses (decision rules written first) -> Review -> Methodology -> Analysis ->
Conclusion (Supported / Partly supported / Rejected) -> Recommendations -> Data caveats. Fixed seed 42; effect sizes with
every test; assumption gates with robust alternatives; Holm correction for follow-ups; out-of-time validation for
models; Okabe-Ito palette with red only for alerts; automatic figure checks. Notebooks 04-13 were written by parallel
agents to `AGENT_BRIEF.md` and independently reviewed before acceptance.
