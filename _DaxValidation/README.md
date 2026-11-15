# _DaxValidation: every DAX measure, recomputed in Python

Programmatic proof that each of the 108 measures in `PBIReport.SemanticModel` returns the same value as an
independent Python calculation from the offline extracts in `_Data\raw` (no database connection).

## Re-run

Power BI Desktop must be open on `PBIReport.pbip` for step 1 only.

```
..\.venv\Scripts\python.exe extract_reference.py   # 1. catalogue + DAX reference results (~6 min)
..\.venv\Scripts\python.exe build_notebook.py      # 2. rebuild tables, reconcile, execute 00_dax_validation.ipynb (~35 min)
```

## Files

| File | Role |
|---|---|
| `pbi_client.py` | DAX client for the local Power BI Desktop engine (ADOMD via pythonnet), full-precision values |
| `extract_reference.py` | Exports `measures_catalog.json/.csv` and reference results for 41 grains; isolates DAX errors per cell |
| `reference\` | `<grain>.csv` (long: grain, key, measure, value, value_type), `queries\<grain>.dax`, `_manifest.csv` (SHA-256), `_errors.csv`, `_samples.json` |
| `pipeline.py` | Rebuilds every model table from `_Data\raw` with the saved Power Query rules and DAX calculated columns; caches parquet in `_cache\` |
| `dax_engine.py` | Python implementation of all 108 measures with DAX semantics |
| `reconcile.py` | Cell-by-cell comparison (relative tolerance 1e-9; dates/text exact; BLANK and errors must match) |
| `00_dax_validation.ipynb` | Executed audit notebook: baselines, reconciliation, scorecard, coverage, discrepancies, remediation |
| `results\` | `cell_results.csv`, `scorecard.csv`, `discrepancies.csv`, `coverage.csv`, `remediation_log.csv` |

## DAX behaviours emulated

* Filter context per column; `CALCULATE` replaces filters on the same column and intersects others; multi-column table filters.
* Single-direction many-to-one propagation along active relationships; the blank member for orphan keys.
* Marked date table: a filter on `'Calendar'[Date]` replaces all Calendar filters.
* `ALLSELECTED` / `REMOVEFILTERS` / `ALL` on columns and tables; disconnected selector tables and `SELECTEDVALUE`.
* BLANK arithmetic and comparisons (BLANK = 0), `DIVIDE`, `COALESCE`, `DISTINCTCOUNT` vs `DISTINCTCOUNTNOBLANK`.
* Fixed Decimal (Currency): 4 dp, half away from zero; currency / integer and currency x double stay currency;
  currency / currency is a double; `AVERAGE`, `MEDIAN`, `PERCENTILEX.INC`, `STDEV.S` of currency return currency.
* `SAMEPERIODLASTYEAR` (end-of-month extension), `DATESYTD`, `DATESINPERIOD`, `DATESBETWEEN`, `EDATE`.
* `TOPN` ties, `PRODUCTX`, `FORMAT` patterns used by the narrative measures, and DAX errors (`STDEV.S` over one row).

Model defects found here are not patched in Python: the engine reproduces the model as saved. Each defect is listed
in `results\remediation_log.csv` with a proposed fix for approval.
