# Review: notebooks 09 (subscriber survival) and 10 (subscriber hazard drivers) + `c360lib/survival.py`

Reviewer: independent (survival statistics + BI audit). Date: 2026-11-15. No notebook, source, output or library file was edited.

## Verdict: **ACCEPT WITH FIXES**

The survival engine is correct and reproducible. All six Power BI values, the 342-point Power BI grid, RMST-365, the
anniversary hazard, the log-rank statistic, the cumulative incidences and the $14.8M arithmetic were recomputed
independently and match. Both verdicts follow their rules: H8 Supported, H9 Supported. H9 holds up despite the PH
failure, because the decisive level (Smallville vs Gotham) **passes** the PH test and is material in both tenure windows
and in the channel-stratified model. The fixes below deal with wording that over-claims, two factual errors in the
value narrative, and misleading flat tails in the Power BI export. None of them changes a verdict.

## Checks

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | Reproducibility | PASS | `run_notebooks.py 09 10`: 09 80.0 s, 10 194.9 s, `stderr outputs: 0` for both; no error outputs, no `FIGURE CHECK` issues. Notebooks now run on kernel `c360` (previously `python3`). Text outputs are byte-identical apart from kernel metadata. `subscriber_survival.csv`, `results/09.csv`, `results/10.csv`, `hypotheses/09.csv` and `hypotheses/10.csv` are byte-identical. `10_hazard_ratios.csv` differs only in last-bit p-values (max abs diff 5e-26); HR/CI are identical. Side note, not caused by 09/10: the runner printed a zmq `RuntimeWarning` from `C:\Python\Python312` because `.venv/pyvenv.cfg` has `include-system-site-packages = true`, so lifelines/pandas/nbclient load from the system Python. The kernel itself uses `.venv\Scripts\python.exe`. |
| 2a | Six Power BI values (own code) | PASS | Own scope rule (StartDate >= truncation date, Tenure >= 0) gives exactly 2,943,883, which equals `InSurvivalScope`. S(90) 0.8977577483366459 (diff 0), S(365) diff 1.1e-15, S(730) 5.6e-17, Gotham -1.1e-15, Metropolis 7.8e-16, Smallville 6.7e-16. |
| 2b | RMST-365 per 2005 cohort | PASS | Own: Jan 313.495, May 299.371, Aug 316.005 (n 124,993 / 95,399 / 122,953; 0 censored before day 365). Max diff 16.634 days, as reported. Own 3-group log-rank on days 0-364: chi2 1,073.15, p 9.3e-234, identical to lifelines. |
| 2c | Day-365 vs day-360 hazard | PASS | Own: 0.15158% vs 2.37612%, ratio 15.68. Day-365 stops 38,876 = 2.75% of in-scope stops. Median 550 days, overall RMST-365 302.50. |
| 2d | Cumulative incidence at day 365 | PASS | Own Aalen-Johansen: V 15.196%, I 15.016%, M 0.224% (sum 30.44% = 1 - S at the start of day 366, so day-365 stops are included). Day 1095: V 50.82%, I 24.22%, M 0.40%. Involuntary by plan: Top 31.83%, Middle 20.26%, Bottom 13.33%. All match. |
| 3 | Verdicts follow rules | PASS (wording fixes) | H8: p 9.3e-234 < 0.05 and 16.6 >= 5 days, so Supported. H9: material levels among market/channel/plan in the main model are Smallville 0.54 [0.53-0.55], Store 0.58 [0.57-0.59] and Top 1.45 [1.42-1.49], so Supported. **The PH issue:** 7 of 11 covariates fail the Schoenfeld test, so the main-model channel and plan HRs are averages of opposite effects (Mail 1.85 then 0.52; Top 2.14 then 0.78). On its own the main model is not a valid basis for the verdict. The verdict is still defensible on robust evidence: Smallville passes PH (chi2 0.77, Holm p 1.0), is 0.515 [0.50-0.53] in days 0-364 and 0.552 [0.54-0.57] from day 365, and is 0.537 in the channel-stratified model. Store is material in both windows (0.77 and 0.44) but is non-PH. The stratified model only absorbs Channel: RatePlan is still non-PH there, so its Top HR of 1.44 does not corroborate anything (fix 2). |
| 4a | Left truncation vs delayed entry | PASS | Delayed-entry life table matches lifelines `entry - 0.5` to 1.7e-14. Entry-after-exit rows are dropped. 2,123,969 subscribers added. S(365) moves from 71.3% to 69.9%; the largest gap is 3.9 points, at long tenure, where delayed entry is higher (visible in the figure). |
| 4b | Censoring | PASS | Actives are censored at their tenure on 2006-12-28. First-year follow-up is complete for the H8 cohorts (verified: 0 censored before 365). The time-split model uses entry at 365 correctly: a day-365 stop has T 365.5, after the entry at 365. |
| 4c | 300k stratified sample | PASS | Proportional allocation on Market x Channel x Plan x StartYear, so the sample is self-weighting and needs no weights. Max share difference vs population 0.05%. Stop rate 47.94% in the sample vs 47.96% in the population. n = 300,001 because of per-stratum rounding; the text says 300,001 correctly. |
| 4d | Concordance interpretation | FAIL (minor) | 0.605 is printed and quoted, but its meaning is never explained: modest ranking power, no use for individual targeting, and probably understated because of PH misspecification (fix 3). |
| 5 | $14.8M value at stake | PARTLY | Arithmetic re-derived independently: $14.828M, 39,018 stops avoided, windows $3.87M / $1.46M / $4.07M / $5.43M, top 10 $9.05M (61%). No double count: the windows partition days 0-365 of one annual start cohort, each avoided stop is valued once, and saved subscribers then follow the baseline hazard, which is conservative. Assumptions (10% uplift, 2005 starts, cell mean fee, months over the next 12) are stated. **Errors or over-claims:** (a) "Value per contact is highest for Dealer Top 181-365 ($18.7)" is false (fix 4). (b) "7.8-10.6 expected months" is the top-10 range, not the 48-cell range of 7.8-11.2 (fix 5). (c) The value applies the 10% retention uplift to involuntary stops (49% of stops in year one), and it is gross revenue with no offer or discount cost (fix 6). (d) "a year" means per annual start cohort, with revenue realised over up to ~2 years after start (fix 6). |
| 6 | Numbers in text and titles vs outputs | PASS with 3 exceptions | Every 09/10 conclusion, recommendation and title number was checked against the printed outputs. Exceptions: fix 4, fix 5, and in 09 "May starters lose 2-3 points more ... in the first 90 days", where the printed values are 2.3 (vs Jan) and 3.3 (vs Aug) points (fix 7). The anniversary title says "16x" and the text says "15.7x" (rounding only, suggestion). |
| 7 | `subscriber_survival.csv` | PASS with 1 fix | 15,344 rows = 14 groups x 1,096 days. No duplicate grain. Hazard = stops/at_risk everywhere. Survival = shifted cumprod(1 - hazard), max diff 1.1e-16. at_risk is non-increasing and stops <= at_risk. rmst_365 is constant per group and equals the sum of S(0..364). group_sort maps one-to-one per group_type. Overall and market rows reproduce the six PBI values. Hazard is NaN only where at_risk = 0 (1,772 rows). **Issue:** survival is carried forward flat on those rows (Aug 2005 cohort from day 515, May from 607, Jan from 727, Smallville from 793), and the tails just before them rest on very few subscribers. A Power BI line will draw 300-580-day flat tails that imply zero hazard (fix 8). |
| 8 | Figures (11 opened) | PASS | Titles state the insight and match the outputs. There is one value axis per panel. No overlap or clipping was found; the "day 730: 0.6%" label sits close to the right edge but is fully visible. Red is used only for the anniversary alerts in `09_daily_hazard_anniversary`. Minor: the heatmap uses white text on mid-blue cells (Middle 0.286%, Chain 0.331%), which has weak contrast. The H8 cohort chart's y-axis starts at 70%, which exaggerates the gaps; acceptable for a zoom, but say so. The cause-specific HR chart has no CIs, so the migration points (853 events) look as certain as the rest. |
| 9 | Scope and structure | PASS | New module `c360lib/survival.py` (13:50) postdates the untouched shared modules (13:27-13:33) and is imported only by 09/10. Writes are limited to their own nbsrc, ipynb, images, `outputs/subscriber_survival.csv`, `outputs/10_hazard_ratios.csv`, results and hypotheses. Both notebooks follow Intro & Hypotheses -> Review -> Methodology -> Analysis -> Conclusion -> Recommendations -> Data caveats, and the decision rules appear in the intro tables. |

## Required fixes

1. **H9 narrative and register (10, Conclusion cell and `reg.record`):** state that the verdict rests on Smallville vs
   Gotham, which passes PH (Holm p 1.0) and is material in both windows (0.515 / 0.552) and when stratified (0.537).
   Store is supporting evidence (0.77 / 0.44). Label the main-model Channel and RatePlan HRs (Top 1.45, Chain/Mail 1.12)
   as tenure-averaged and not interpretable alone. In `evidence`, replace "RatePlan Top HR 1.45" with the
   window-specific values (2.14 in days 0-364, 0.78 after).
2. **Stratified-model claim (10, Conclusion):** "The model stratified on channel gives almost the same HRs ... Top 1.44"
   is not corroboration, because RatePlan is still non-PH in that model. Either also stratify on RatePlan (or add
   RatePlan x period terms) or drop Top from the sentence. Also fix the narrative "four levels pass the materiality
   rule": FeeTier is a control and not part of H9, so say "three H9 levels (plus the fee-tier control)". Align the
   register rule text with the brief: "Supported if at least one level of market, channel or rate plan ...; Partly if
   only levels with HR within 0.8-1.25 are significant".
3. **Concordance (10, Conclusion):** add one sentence. C = 0.605 means modest discrimination: the model ranks pairs only
   about 10 points better than chance, so it is useful for explanation and not for targeting individuals, and C is
   likely understated because the model ignores the time-varying effects.
4. **Value per contact (10, Recommendations):** "Value per contact is highest for Dealer Top 181-365 ($18.7 ...)" is
   wrong. Across the 48 cells the highest are Mail Top 181-365 ($22.5), Mail Top 91-180 ($20.4) and Chain Top 181-365
   ($20.2); Dealer Top 181-365 ($18.7) ranks 4th and is highest only among the top-10 cells by total value. Correct the
   sentence, and preferably print the top cells by `value_per_contact`.
5. **Months retained (10, Conclusion):** "7.8-10.6 expected months per saved subscriber" is the top-10 range. The 48-cell
   range is 7.8-11.2 (max Store Bottom 0-30). Say which range is meant.
6. **Value-at-stake framing (10, section 4 and Conclusion):** state explicitly that (a) the $14.8M is gross subscription
   revenue, before the cost of the offer, discount or contact; (b) the 10% uplift is applied to all stops, about half
   of which are involuntary in year one, while the notebook's own recommendation for those is credit and billing action,
   not retention offers. Show the voluntary-only value next to the total. (c) "a year" means per annual start cohort,
   with revenue realised over up to about two years after start.
7. **H8 wording (09, Conclusion):** "May starters lose 2-3 points more ... in the first 90 days". The printed S(90) gaps
   are 2.3 points vs Jan and 3.3 vs Aug, so write "2.3-3.3 points".
8. **Power BI export tails (09, export cell):** in `subscriber_survival.csv`, set `survival` blank for days after the
   first day with `at_risk = 0`; keep that first day, which is the valid S after the last observed day. Better still,
   add an `at_risk >= 1000` reliability flag (the same rule as the notebook plots) so the report can hide thin tails.
   Today the cohort lines would show flat 300-580-day tails. Re-run 09 so the 14_exports manifest picks up the new
   checksum.

## Suggestions (not blocking)

* The PH gate deliberately sub-samples to 30k to reduce test power. Judge PH on effect size instead (the time-split
  HR shift is the substantive evidence) and say so; the gate result would then not depend on the chosen n.
* Cause-specific Cox models are not PH-checked, and the voluntary stops carry the anniversary spike. Add a window
  split or a caveat. Draw CIs on `10_cause_specific_hr.png`, or drop migration (853 events, mostly null CIs).
* `10_retention_value_at_stake`: the top 10 cells hold 61% of the value but need 64% of the window contacts, so ranking
  cells by total value brings no targeting efficiency. Rank by `value_per_contact` for the pilot design, or say this.
* The delayed-entry effect is not uniform. Metropolis shows a 5.6-point max gap, and Smallville's S(730) is *lower*
  under delayed entry (57.9% vs 59.3%). Qualify "understates survival beyond two years" as an overall statement.
* Use "15.7x" consistently: the anniversary figure title rounds to 16x.
* Heatmap: raise the white-text threshold (for example to 0.7 x max) or use dark text throughout, and drop the
  redundant "%" colourbar title.
* H8 cohorts differ in market, channel and plan mix (already caveated). A Cox model or RMST stratified on Market and
  Channel would show whether the May deficit survives adjustment before Marketing acts on it.
* Environment, not 09/10: `.venv` inherits the system site-packages, so library versions come from
  `C:\Python\Python312` (lifelines 0.30.3, pandas 2.3.3). Pin them or record them in `requirements.txt` for
  reproducibility.
