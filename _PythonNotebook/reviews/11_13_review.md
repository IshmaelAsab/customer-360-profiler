# Independent review: notebooks 11 (segmentation), 12 (leakage and strings), 13 (propensity and value)

Reviewer: independent ML/statistics + BI audit. Date: 2026-11-15. Scope: current sources in `nbsrc\`, the signature layers
in `_Data\` (rebuilt 14:44-14:47 after the cutoff-aware composition fix), the executed notebooks, the CSV outputs and the
images. No notebook, source, output or library file was edited by the reviewer. Re-running `run_notebooks.py` (as the
review asked) did regenerate the 11 and 13 notebooks and outputs, and the 12 figures had already been partly rewritten.

## Verdict: REJECT (as delivered). After fixes 1-4 the work is acceptable; the method and leakage control are sound.

The models and the leakage fix are good: my independent recomputation finds no leak, and all three verdicts follow
their rules. The deliverable is still not in a releasable state:

1. **Notebook 12 does not run.** `run_notebooks.py 11 12 13` fails in section 3b with `KeyError: 'HouseholdId'`.
   The runner stops there, so notebook 13 never runs in that command. The executed `12_leakage_and_strings.ipynb`
   (14:27) and `outputs\12_*.csv`, `outputs\results\12.csv` and `outputs\hypotheses\12.csv` all date from before the
   signature fix. The 12 figures are mixed: three are from a later partial run (14:54) and one is from 14:27. The
   statement that "all notebooks were re-run end to end" is wrong for 12.
2. **Notebook 13's delivered outputs were stale.** They were written at 14:41, before the signature layers were rebuilt
   (14:44-14:47). I re-ran 13 on its own: zero errors, zero stderr. Every printed metric moved slightly, but the
   conclusion and recommendations are hard-coded prose and still quote the old numbers (fix 3). Notebook 14
   (14:56) probably exported the old 13 scores.

## Checks

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | Reproducibility (`run_notebooks.py 11 12 13`) | **FAIL** | 11: 108 s, stderr 0. 12: `CellExecutionError` in section 3b, `life_members = cut["HouseholdId"].map(...)` raises `KeyError: 'HouseholdId'` because `cut` is indexed by HouseholdId (line 58). The runner stops there. 13 run alone: 570 s, stderr 0, exit 0. No `FIGURE CHECK:` lines in 11 or 13. |
| 2a | Leakage: signature construction | PASS | `signatures.py`: inputs use `OrderDate < cutoff` and lines use `ShipDate < cutoff`; the target is `[cutoff, cutoff+365)`. The Households join is limited to first-order columns. Lifetime `Members/Males/Females/HouseholdSize` are not joined, and none of these appear in any signature layer. |
| 2b | Leakage: Households dimension first-order attributes | PASS | I checked independently at all three cutoffs: `FirstOrderDate >= cutoff` 0, `FirstOrderId` dated on/after the cutoff 0, and `FirstZipKey` not among pre-cutoff order ZIPs 0 (85,871 / 121,463 / 144,348 households). |
| 2c | Leakage: single-feature AUC (my code, numeric + categorical) | PASS | 2014: max is recency_days 0.643, members_at_cutoff 0.610, males 0.547, females 0.508; categorical FirstChannelGroup 0.552, FirstState 0.531. 2015: max is recency_days 0.672, members_at_cutoff 0.625. No input is > 0.85 at either cutoff. `members_at_cutoff == n_orders` for 100% of 2016 households (redundant but harmless). |
| 2d | Leakage: calibration, imputation, scoring | PASS | Isotonic is fitted on a 25% hold-back of the training year only. The imputer and scaler are inside the pipeline, fitted on the fit split. HGB early stopping uses its internal split of the training data. The test year (2015) is never used to fit. The final model is refit on signature_2015, whose target (calendar 2015) ends before the 2016 cutoff, and is then applied to signature_2016 inputs. The spend model is fitted on 2014 for evaluation and on 2015 for scoring. The census table is a static reference. |
| 2e | Leakage guard in 01 | PASS (note) | `01_data_preparation.py` asserts that the top single-feature AUC is < 0.90 on 2014/2015 and that the lifetime columns are absent. It screens numeric columns only, so categorical first-order attributes are not covered (I checked them above: max 0.555). |
| 3a | H11 recompute | PASS | Fresh 13 run: GB test AUC 0.7197 (CI 0.712-0.729), top-decile lift 3.64 (CI 3.54-3.80). My own minimal code on the same signatures: logistic (signed log1p, L2 C=0.1, balanced) AUC 0.725, lift 3.69; HGB on raw numeric features AUC 0.722, lift 3.71. From the saved `13_household_scores.csv`, the 2016 partial AUC is 0.719, as printed. |
| 3b | H10 recompute | PASS | From the saved `11_household_segments.csv` I rebuilt the 31 features. Silhouette on the notebook's seed-42 20k sample is 0.1550, and 0.1552 on a different sample. Kruskal-Wallis H = 12,544.4 and epsilon-squared = 0.0869 match. |
| 3c | H3 recompute | PASS | Pre-cutoff households 144,348, of which 2,177 also ordered on/after 2016-01-01 (= Power BI 2,177 = target_buy sum). Same 8-feature logistic regression: AUC cutoff-aware 0.7120, naive 0.9999, inflation 0.2879. 2,589 households change (1.79%). Lifetime Members > pre-cutoff orders for exactly the 2,177 buyers. |
| 4 | Verdicts follow rules | PASS | H10: 0.155 < 0.20 and 0.0869 >= 0.06, so Partly supported (correct). H3: inflation 0.288 >= 0.03, so Supported (correct). The notebook says plainly that the change arm is 1.79% (< 3%), so the verdict is not a reinterpretation. H11: 0.720 >= 0.65 and 3.64 >= 2.0, so Supported (correct). |
| 5a | Class imbalance / calibration | PASS (note) | `class_weight="balanced"` is followed by isotonic calibration on a separate split, which is correct. Drift is reported honestly (2015 mean predicted 4.92% vs observed 3.64%). 2016 shows 3.37% predicted over 365 days vs 1.51% observed in 264 days, so treating 2016 as an upper bound is justified. Isotonic leaves only 191 distinct 2016 scores, so decile boundaries split tied blocks (see suggestion S3). |
| 5b | Expected value / tiers / budget arithmetic | PASS (arithmetic) / **FAIL** (one claim) | Tiers: High 14,434 / Medium 43,305 / Low 86,609, consistent with the 10%/40% cuts. Break-even = EV/n checks out, e.g. 213,112.83/14,435 = $14.76. The claim "on the 2015 back-test ... so the plan is not optimistic" compares realised 2015 revenue per contact with *expected* 2016 values from a different model and year. That is not a test of optimism, and the 2016 partial year already runs below forecast (fix 5). |
| 5c | Out-of-time discipline | PASS | Train 2014, test 2015 (unseen year and population), score 2016. The model choice rule (AUC gap 0.0152 > 0.005) is applied as written. |
| 6 | Segmentation | PASS (note) | Shares / log1p / z-scores are appropriate. My extension of the k range: k=9 0.154, k=10 0.140, k=12/14/16 0.176/0.175/0.189, but the smallest segment there is 0.7% (fails the 2% gate). So the range-capped k = 8 is reasonable and H10 does not change. The naming rule is applied as written. The circularity caveat (revenue is an input) is stated. |
| 7 | Household exports | PASS | `13_household_scores.csv` (fresh run) has 144,348 rows, unique HouseholdId = signature_2016 set, no NaN, deciles 14,434-14,435, ValueTierSort 1/2/3 consistent with the tier labels, deciles monotone in score. `11_household_segments.csv` has 144,348 rows, unique, same set, no NaN, SegmentSort 1-8 consistent with `11_segment_profile.csv`. |
| 8 | Text matches outputs | **FAIL** | 11: all numbers match; one title is inaccurate (fix 6). 12: the notebook is stale ("62 of 95" features, old "Action:" line); the current layers give 65 changing features. 13: about 20 numbers in the conclusion and recommendations differ from the fresh outputs (fix 3). |
| 9 | Images | PASS with fixes | All 12 images were opened: readable, no clipping. Issues: `11_segment_centres_heatmap` uses RdBu (red for non-alerts, against the brief); `11_segment_share_households_revenue` title is inaccurate; `12_recency_naive_vs_cutoff` title says negative for all 2,177 households (2,174 negative, 3 zero); `11_segment_value_and_buy_rate` right panel: the "1.4%" label touches the base-rate line (cosmetic). 13 images were regenerated by my run and their titles are data-driven and correct. |
| 10 | Structure | PASS | All three follow Intro & Hypotheses, Review, Methodology, Analysis, Conclusion, Recommendations, Data caveats. |

## Required fixes

1. **Notebook 12, section 3b (line 212): make it run.** `cut` is indexed by HouseholdId, so replace
   `cut["HouseholdId"].map(...)` with `cut.index.map(io.layer("households").set_index("HouseholdId")["Members"])` and
   wrap the result in a Series with `index=cut.index`, so that `life_members > cut["n_orders"]` aligns. Then re-run 12
   so the notebook, `12_leakage_by_feature.csv`, `results\12.csv`, `hypotheses\12.csv` and all four 12 images come
   from the current layers.
2. **Re-run 11, 12 and 13 in one command** (`run_notebooks.py 11 12 13`) and confirm zero errors and zero stderr.
   Then re-run 14 so the Power BI exports carry the post-fix 13 scores.
3. **Notebook 13: update every hard-coded number in the conclusion and recommendations to the fresh outputs** (or
   generate the text from variables). Changes from the fresh run:
   - **Model metrics:** AUC 0.717 (0.709-0.726) -> 0.720 (0.712-0.729); lift 3.70 (3.54-3.81) -> 3.64 (3.54-3.80);
     logistic AUC 0.708 -> 0.705; AUC gap 0.010 -> 0.015; PR-AUC 0.157 -> 0.152; top-10% capture 37.0% -> 36.4%;
     Brier 0.0329 -> 0.0330; logistic mean prediction 4.31% -> 4.27%; top decile observed 13.1% -> 13.3%.
   - **Drivers:** recency 0.067 -> 0.060; positive-value orders 0.023 -> 0.024; discounted 0.018 -> 0.019;
     orders per year 0.003 -> 0.0015, and aov (0.0033) is now sixth.
   - **2016 scoring:** expected buyers 4,881 (3.38%) -> 4,866 (3.37%); expected revenue $455,282 -> $454,622;
     decile 10 0.49% -> 0.48%.
   - **Value tiers:** shares 46.1/33.3/20.7% -> 46.9/32.7/20.4%; "46% of expected value" -> 47%.
   - **Budget:** expected buyers 1,282/1,842/2,540/3,052 -> 1,294/1,891/2,572/3,078; expected revenue
     $151k/$210k/$281k/$328k -> $153k/$213k/$284k/$330k; break-even $20.87/$14.53/$9.75/$7.58 ->
     $21.24/$14.76/$9.83/$7.63; back-test $22.27/$15.40/$10.29/$8.07 -> $22.19/$15.24/$10.16/$7.92;
     "$14.53 -> $9.75 at 20%" -> "$14.76 -> $9.83".
4. **Notebook 12 text: make it consistent with the fixed layers.**
   - **Section 2 / conclusion:** "62 of 95 compared features" becomes 65 of 95. The cutoff-aware
     `members_at_cutoff` (2,177), `males_at_cutoff` and `females_at_cutoff` now differ between the naive and
     cutoff-aware layers, as they should.
   - **Recommendation:** replace "Specifically drop `Members`, `Males`, `Females` from predictive signatures (or
     rebuild them as of the cutoff...)" with a statement that this was done at source (`*_at_cutoff` columns,
     notebook 01 guard). Note that `members_at_cutoff` equals pre-cutoff orders for every household, so it adds no
     information.
5. **Notebook 13, budget recommendation: remove or re-base "so the plan is not optimistic".** Either compare 2015
   *realised* revenue per contact with the 2015 *expected* value of the same 2014-fit model at the same depth (a real
   optimism test), or state that the comparison only shows that a similar ranking realised about $22 per contact at
   5% depth in 2015. Add that the buy rate is falling (4.92% -> 3.64% -> 1.51% in 264 days of 2016), so break-even
   figures are upper bounds, consistent with the data caveats.
6. **Notebook 11 figures.**
   - **(a)** Retitle `11_segment_share_households_revenue`. The 2014 (23.2% vs 22.1%) and 2013 (16.8% vs 16.0%)
     cohorts also over-index, so the title should say something like "2012-2015 buyers over-index on revenue,
     strongest for 2015; pre-2012 segments under-index".
   - **(b)** Replace the RdBu colormap in `11_segment_centres_heatmap` with a non-red diverging map (e.g. PuOr or
     BrBG), because red is reserved for alerts.
7. **Notebook 13 methodology/conclusion: name the cutoff-aware composition inputs.** Say that `members_at_cutoff`,
   `males_at_cutoff` and `females_at_cutoff` are model inputs (train AUC 0.610 alone, equal to n_orders). Today's text
   discusses only the excluded lifetime columns.

## Suggestions (not blocking)

- S1. In notebook 11's data caveats, add the reviewer's range extension: silhouette for k = 9-10 is <= 0.155, and
  k >= 12 fails the 2% size gate (smallest segment 0.7%), so the cap at 8 does not hide a passing solution.
- S2. Circularity in H10: add a sensitivity test, Kruskal-Wallis on 2016 `target_revenue` or clustering without
  `log_revenue`/`log_aov`, so that "value differs" is not built in by construction.
- S3. With isotonic plateaus (191 distinct 2016 scores) the top-decile lift depends on the order of tied scores.
  Compute decile lift on the raw (pre-isotonic) score, or report a tie-aware lift. My raw-score HGB gives 3.71, so
  the verdict is safe.
- S4. Extend the 01 leakage guard to categorical columns (target-mean encoded) and lower its alert level to 0.85, in
  line with this review's threshold.
- S5. `12_recency_naive_vs_cutoff` title: "negative or zero for the 2,177 future buyers" (2,174 negative, 3 on the
  cutoff day).
- S6. Notebook 11 calls segments "year of last order" cohorts, but the naming rule uses the year with the most orders
  (dominant relative-year pivot). Use one term; for the 86% single-order households they coincide.
- S7. `members_at_cutoff` duplicates `n_orders` exactly. Drop it from model inputs or note the redundancy.
