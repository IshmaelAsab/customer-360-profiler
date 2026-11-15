# customer-360-profiler
Consolidating scattered customer data into rich, summarized profiles for reporting, ad hoc analysis, and predictive modeling.

Household customer signatures built from offline extracts, delivered as a Power BI semantic model and leadership report, validated
cell by cell in Python, and extended with 14 analytics notebooks.

## Contents

| Folder / file | What it holds |
|---|---|
| `PBIReport.pbip`, `PBIReport.SemanticModel`, `PBIReport.Report` | Power BI project (TMDL model: 19 tables, 146 measures; PBIR report: 16 pages, CorporateRed theme) |
| `_DaxValidation` | Python re-implementation of the DAX measures, reference extracts and reconciliation (82,647 / 82,647 cells) |
| `_PythonNotebook` | `c360lib` shared library, notebooks 01-14 (`nbsrc` sources), outputs read by Power BI, figures, reviews |
| `_staging` | Report generator (`build_report.py`), theme, refresh and reconciliation scripts |
| `_doc` | Living plan (v1.0), master documentation and decision-science report (.docx and .pdf); generators in `_doc/build` |
| `_Data` | Extract and manifest scripts; `raw/_manifest.csv` lists the source files with SHA-256 |
| `Techniques-Reference` | Reference chapter on building customer signatures |

## Not in the repository (regenerate locally)

| Item | How to rebuild |
|---|---|
| `_Data/raw/*.tsv` (offline extracts, 450 MB) | `_Data/run_extract.cmd`, then `_Data/build_manifest.py`; check hashes against `_manifest.csv` |
| `_PythonNotebook/_Data/*.parquet` | Run notebook 01 (`_PythonNotebook/run_notebooks.py`) |
| `.venv` | Python 3.12; `pip install -r _PythonNotebook/requirements.txt` |
| Power BI data cache (`.pbi/cache.abf`) | Open `PBIReport.pbip` in Power BI Desktop and refresh; set the `DataFolder` and `AnalyticsFolder` parameters to your paths |
| `_backup/`, documentation screenshots | Created during each phase / by the scripts in `_doc/build` |

The refresh order and controls are in Chapter 7 of `_doc/Customer360_Master_Documentation.pdf`.
