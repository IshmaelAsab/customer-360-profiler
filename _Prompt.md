- This Github project seeks to develop a comprehensive customer-360-profiler Analysis Solution in both Power BI and Python Notebooks

- The goal is consolidating scattered customer data into rich, summarized profiles for reporting, ad hoc analysis, and predictive modeling.

- This solution will be developed strictly in Phases. Do not bunch the steps together in a disorderly manner

- The resources in \Techniques-Reference are reference SQL Script that contains several code patterns and the business research question it asks based on the provided original datasets. Review these code patterns, script, and notes and use them to inform a comprehensive set of analytics techniques that can be used on the provided dataset

- The SQL code patterns are available in "13 Building Customer Signatures for Further Analysis.md" file along side their business or research question

- Since we are developing part in Power BI and Part in Python Notebook and Integrating the results back into Power BI, it would be great to finish the data modelling, dax metrics, validations, python notebooks before creating the comprehensive power bi reports

- Also, empty folders such as '_PythonNotebook', '_DaxValidation', and '_doc' have been provided in the workspace. These are dedicated to the Python Notebook, the Python Dax Validation, and all documentation. They are important phase dedicated to creating the Python version of the solution in Notebooks and validating the Dax calculations, all the dax measures and metrics used in the power bi dashboard with Python in procedurial manner. _Data contains an offline version of all datasets. Do not connect to the database use the data offline.

- The attached provides what I want to do


--- 


## Step 1 and Step 2: Connect to the Power BI App, the brief, review of existing and provided resources, and development of Detailed implementation Plan

## Step 1: Connect to Power BI and understand the context

Goal: This is to use these resources as input or adopt them to develop a comprehensive Solution in both Power BI and Python Notebooks.

The resources provided below will give the required context that will inform the implementation

- Connect to the open Power BI desktop Project file "PBIReport.pbip" in the folder "C:\Users\hp\Projects\customer-360-profiler" and review the existing solution and assets.

- An offline version of the data has been extracted in this path in the project 'C:\Users\hp\Projects\customer-360-profiler\_Data'. Important note: This is the main data for all Python Notebook task both the Dax Validation and the python notebook implementation. Do not connect to the database use the data offline

- Review the provided resources on various Analysis techniques in the  

'C:\Users\hp\Projects\customer-360-profiler\Techniques-Reference\Techniques-Reference' 

Important note: The resources in \Techniques-Reference are reference SQL Script that contains several techniques on this solution



## Step 2: Develop Implementation Plan

Objective: Develop and present a comprehensive Solution plan across Power BI and Python Notebook for review and sign-off before implementation.

### Step-by-Step Instructions

1. Asset & Literature Review: Audit the provided Power BI project (tables, fields, measures, metrics) and review the provided reference materials.

2. Analytics Techniques Catalogue: Review the reference techniques and develop a detailed catalogue of analytics techniques and Reports that can be implemented in this solution, itemizing each technique by Purpose, Data Needed, Tool (Power BI or Python), and Priority.

3. Develop these comprehensive techniques in Python notebooks and reuse the resulting output back into power bi to inform the executive level report

4. Requirements & Roadmap: Detail phases, deliverables, measures/metrics to create, Python folder structure, technical standards, and risk mitigations.

5. Living Document Drafting: Produce an executive, board-level document (using a red corporate colour palette for theme/styling; omit brand name, logos, and meta-references) structured as follows:

* *1. Solution Overview:* Introduction, business problem, goals, objectives, hypotheses.
* *2. Review:* Context and practical relevance (synonymous with literature review).
* *3. Methodology:* Specific Analysis methods applied.
* *4. Analysis & Insights:* Proposed report page layouts and walkthroughs.
* *5. Findings & Conclusion:* Expected outcomes and strategic summary.
* *6. Technical Specs:* Complete documentation of columns, measures, metrics, and reports.

6. Review & Sign-Off: Publish the document, surface all open questions, and await explicit approval before implementation begins.

Output: Living review and implementation plan .docx document with section (Sections 1–n) for approval.

Done When: Plan is formally approved and open questions are resolved.

- I need the plan in .docx format and should be a living document that would be updated as we progress down the phases on this solution



Expected Steps:

* Review the provided project files and notes

* Connect to Power BI and audit what is available

* Profile the available data

* Draft pillars, Analytics techniques catalogue, roadmap

* Build the plan .docx (brand-styled)

* Verify document and list open questions

---


## Phase 0: Before you start

Below is just a One Shot Example of how to develop the phases of the project and the expectation for approval 

- Since we are developing part in Power BI and Part in Python Notebook and Integrating the results back into Power BI, it would be great to finish the data modelling, dax metrics, validations, python notebooks before creating the comprehensive power bi reports




## Phase 1: Model Foundations (Semantic Model & DAX)

Goal: Build a governed KPI layer across the various pillars that every report page and notebook can trust.

### Step-by-Step Instructions

1. Backup: Back up `<name>.SemanticModel\definition` to `_backup\definition_before_phase2_<date>`.
2. Calculated Columns & Helpers: Add required calculated columns and analytical helper tables (e.g., waterfall bridges, parameter selectors, sort-order tables).
3. `_Measures` Table & Organization: Create `_Measures` and organize measures into numbered display folders aligned with the Phase pillars: Example here only
* `00 Narrative`, `01 Performance`, `02 Growth Drivers`, `03 Customers`, `04 Basket`, `05 Stores`, `06 Price`, `08 Statistics`, `09 Helpers`.
* Provide a description and format string for every measure.
4. Time-Intelligence Guards: Guard against empty future dates using `[Last Sales Date]` and `IF ( MIN ( 'Date'[Date] ) <= [Last Sales Date], … )`.
5. DAX Logic Testing: Test all measures via DAX queries across core grains (by year, store, customer, product) to catch scalar errors, circular dependencies, or incorrect filter scopes (e.g., ensuring `ALLSELECTED`).
6. Save & Synchronize: Apply changes via offline TMDL edits or save in Power BI Desktop; reopen to verify all measures calculate cleanly.

Outputs: Extended semantic model, backup, and measure catalog.

- Remove irrelevant and redundant thing from the exisiting report

Done When: Every measure returns expected values and on-disk TMDL reflects all updates.

---



## Phase 2: Validate Every DAX Measure in Python Notebook in _DaxValidation\ folder using the offline data in _Data\

Goal: Provide programmatic proof in a Python notebook that every DAX measure in the report calculates identically from raw data.

### Step-by-Step Instructions

1. Extract Reference Values: Parse the live model into `measures_catalog.json`/`.csv`. Run DAX queries across all reporting grains (time, store, product, cohort, bridges) and export outputs to `_daxValidation\reference\` with an integrity manifest.
2. Replicate Data Pipeline: In `00_dax_validation.ipynb`, ingest raw offline data using the exact Power Query transformation rules; verify row counts and baseline totals.
3. Rebuild Engine in Python (`dax_engine.py`): Author native Python equivalents for each measure, explicitly matching DAX engine behaviors:
* BLANK arithmetic, comparisons, and missing-key handling.
* Fixed decimal truncations and half-away-from-zero rounding.
* Date shifts (`SAMEPERIODLASTYEAR`, `DATESINPERIOD`) preserving whole-month bounds.
4. Automated Reconciliation: Compare Power BI reference values against Python outputs using a $1 \times 10^{-9}$ tolerance threshold.
5. Diagnose & Remediate: Classify any failure as either a Python engine defect or a DAX logic bug. Apply approved DAX fixes via TMDL, refresh references, and rerun until 100% pass.
6. Export Audit Results: Save summary scorecards, discrepancy logs, and coverage reports to `_daxValidation\results\`.

Outputs: `_daxValidation\` folder (`00_dax_validation.ipynb`, `dax_engine.py`, references, scorecards).

Done When: Every DAX measure achieves 100% automated test coverage with zero numerical variance.

---

## Phase 3: Python Analytics Notebooks inside `_PythonNotebook\`. 

Goal: Implement the analytics techniques from the Phase 1 catalogue and listings as modular, reproducible notebooks inside `_PythonNotebook\`.

### Step-by-Step Instructions

1. Workspace Setup: Structure `_PythonNotebook\` with `_Data\`, `outputs\`, `images\`, `requirements.txt`, and `README.md`.
2. Data Prep (`01_data_preparation.ipynb`):
* Ingest offline data from `_Data\`.
* Reconstruct core observation, customer, and metric tables following the SQL listing rules.
* Reconcile baseline counts and metrics against Power BI DAX outputs; save clean sets to `_PythonNotebook\*.parquet` with an accompanying data dictionary.


3. Author Technique Notebooks: Create numbered notebooks (`02`, `03`, etc.) grouped by analytical technique from the catalogue. Adhere to a standard internal structure:

$$\text{Introduction \& Hypotheses} \longrightarrow \text{Review} \longrightarrow \text{Methodology} \longrightarrow \text{Analysis} \longrightarrow \text{Conclusion} \longrightarrow \text{Recommendations}$$


4. Execution & Statistical Rigor:
* Run appropriate statistical tests and models
* Evaluate hypotheses objectively, labeling outcomes as Supported, Partly Supported, or Rejected alongside documented data caveats.


5. Visualization Standards:
* Apply a validated color-blind-safe palette and single-axis designs.
* Use direct data labels for up to 4 series; otherwise use legends.
* Inspect every chart for clipping, overlaps, and correct labels; save all figures to `images\` using the notebook-number prefix.


6. End-to-End Verification: Run all notebooks top-to-bottom in a clean environment to ensure zero runtime errors. Export finalized consolidated datasets (e.g., `customer_analytics.csv`) to `outputs\`.

Outputs: `_PythonNotebook\` directory containing end-to-end executed notebooks, parquet data layers, exported images, requirements, and summary documentation.

Done When: All notebooks execute cleanly without errors, figures export correctly, and all conclusions align with verified statistical outputs.




## Phase 4: Integrate Python Analytics into Power BI

Goal: Ingest advanced Python analytics outputs back into the Power BI semantic model to enable board-level visual slicing and prescriptive reporting.

Below is just a guide

### Step-by-Step Instructions

1. Consolidate Export Dataset: Assemble customer-level model outputs (segments, clusters, risk scores, CLV tiers, defection status). Ensure all offline data paths strictly point to this directory.
2. Power Query Ingestion & Sort Keys:
* Ingest `.csv` as a new table via Power Query.
* Define all ordinal sort-order columns directly in Power Query (avoiding DAX calculated columns to prevent circular dependencies).
* Refresh only the new tables to avoid unintended re-queries of upstream SQL tables.
3. Data Modeling & Relationships: Establish a 1:1 relationship between (One shot example) `Customer[CustomerKey]` and `Customer Analytics[CustomerKey]` with bidirectional cross-filtering.
5. Reconciliation & TMDL Sync: Execute DAX queries to reconcile aggregate totals against the Phase 5 Python summary outputs. Confirm Ctrl+S in Power BI Desktop and verify updated TMDL definitions on disk.


---

## Phase 5: Build the Leadership Report

Goal: Deliver an executive, board-level report using the specified brand colors (without brand names, logos, or meta-references) aligned with the Phase 1 catalogue and SQL listings.

### Step-by-Step Instructions

1. Layout & Standards: Establish page standards: executive red header band, global slicers, KPI card tiers, 4 – 8  core visuals per page, drill-through details, and a glossary page.
2. Theme Configuration: Build `CorporateRed.json` (palette, text classes, visual container styles) and register it in `report.json`.
3. PBIR Page Generation: Generate page and visual definitions via generator script (`_staging\build_report.py`), producing `page.json` and `visual.json` files.
4. PBIR Schema Validation: Validate all generated JSON files against official Microsoft PBIR schemas before deployment.
5. Staging & Assembly: Back up `<name>.Report\definition` to `_backup\report_before_<change>`, copy generated pages into the project, and inspect in Power BI Desktop.
6. Visual Polish: Format values ($M / $K), suppress redundant axis titles and misleading matrix totals, apply heat-map conditional formatting, and use single-axis combo charts where appropriate.
7. Existing reports that are irrelevant to this solutions should be removed or deleted so the reports reflects only this solution

Outputs: PBIR report pages, custom theme file, and report backup.

Done When: All pages load in Power BI Desktop with zero visual errors and pass executive review.

---

## Phase 6: Document the End-to-End Solution

Goal: Deliver an audit-proof, executive- and analyst-ready master documentation package (`.docx` and `.pdf`) inside `_doc\`.

### Step-by-Step Instructions

1. Living Document Harmonization: Consolidate milestones, decisions, schema definitions, and statistical findings across Phases 1 through 6 into the master living solution document.
2. Automated Dictionary Extraction: Parse saved model TMDL files programmatically (not from memory) to generate exhaustive data dictionaries for all measures (including DAX expressions, format strings, and folders) and table columns.
3. Master Document Generation (`_doc\*.docx`): Compile the final solution specification using the standard executive template:
* *1. Executive Overview:* Business problem, objectives, and testable hypotheses.
* *2. Literature & Methodology Review:* Theoretical context and various Analysis technique appraisal.
* *3. Architecture & Data Model:* Schema diagrams, relationship definitions, and Power Query lineage.
* *4. Report Walkthrough:* Page-by-page visual breakdown and board interpretation notes.
* *5. Python Analytics & Hypotheses:* Core findings with embedded high-resolution figures from `_PythonNotebook\images\`, hypothesis verdicts (Supported, Partly Supported, Rejected), and data caveats.
* *6. Strategic Recommendations & Playbook:* Prescriptive interventions and operational action plans.
* *7. Operations & Maintenance:* Refresh cadence, TMDL change management, and notebook execution protocols.
* *Appendices:* TMDL-derived measure/column dictionaries, file manifests, and glossary.
4. Compilation, TOC & PDF Rendering:
* Open the generated `.docx` in Word and update all field codes to build the dynamic Table of Contents, List of Figures, and cross-references.
* Render the final document to PDF, perform visual QA across all charts, tables, and page breaks, and archive both files into `_doc\`.

Outputs: Comprehensive `.docx` and `.pdf` solution documentation inside `_doc\`, complete data dictionaries, and verified living solution log.

Done When: Every metric, measure, column, and notebook output is fully documented, the Table of Contents updates cleanly, and final `.docx`/`.pdf` deliverables are confirmed on disk.

---

## Phase 7: Present results of the Solution as a Decision Science Tool: 

I want a .docx and .pdf document dedicated to detailed walkthough of the business impact of the solution, the power bi reports page by page and the data.

Present the solution or reports as a decision science tool clearing showing the business impact or decision it can inform to senior management

You screenshot and walk through the following:

- The semantic model (1 or 2 pages)
- About the data (half or 1 page) for each data
- The report pages detailed coverage 

Structure

* *1. Solution Overview:* business problem it solves and may include: goals, objectives, hypotheses.
* *2. Review:* Context and practical relevance (synonymous with literature review).
* *3. Methodology:* Specific Analysis techniques applied.
* *4. Analysis & Insights:* detailed walk trhough the report page with focus on decision science.
* *5. Findings & Conclusion:* Expected business impact and key strategic business decision this can inform.

Deliverable:

A new document built on the finished solution: a decision-science report for senior management, as Word and PDF. 

Use screenshot of the individual report visuals, so each chart can be shown large in the walkthrough
