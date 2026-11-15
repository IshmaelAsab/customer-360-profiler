# Independent review: notebooks 06, 07, 08

Reviewer role: statistician and BI auditor. Scope: `nbsrc\06_timing_and_weekend.py`, `07_geography_and_census.py`,
`08_zip_trend_and_decline.py`, their executed notebooks, `outputs\06_*/07_*/08_*.csv`, `outputs\results\06-08.csv`,
`outputs\hypotheses\06-08.csv`, `images\06_*/07_*/08_*.png`, against `AGENT_BRIEF.md` and reference chapter 13
(Code Patterns 3, 7, 9, 10, 11, 12). I edited nothing except this file. Independent checks were run from scratch scripts
outside the project.

## Verdict: ACCEPT WITH FIXES

The three notebooks re-run cleanly. Every Power BI number reconciles exactly, and my independent recomputation matches
every key statistic. All four verdicts (H4 Supported, H5 Partly, H6 Partly, H7 Supported) follow from the decision rules,
and none changes under my re-analysis. The fixes below concern wording and over-claiming:
- One number in a recommendation is wrong (Jaccard "0.15").
- One hard-coded range in a conclusion is wrong ("all within 0.90-1.03").
- One figure title is inaccurate (the H7 chart says flagged ZIPs "rebounded").
- Two decision recommendations go further than the out-of-time evidence supports (the weekend-leaning segment, and "distance
  carries no repeat penalty").
- The H6 rule text was paraphrased more broadly than the rule that was specified.

## Checks

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | Reproducibility | PASS | `run_notebooks.py 06 07 08`: 06 97.7s, 07 47.9s, 08 run to completion (exit 0); "stderr outputs: 0" for all three. No error outputs and no `FIGURE CHECK:` lines in any notebook. The zmq/IPKernelApp warnings come from the runner's console, not from notebook outputs. |
| 2a | Weekend share | PASS | Own code, using `OrderDate.dt.dayofweek >= 5` on value>0 & units>0 orders: 0.21593103260721763, a difference of 0.0e+00 from Power BI. |
| 2b | Relative-year households (cutoff 2016-01-01) | PASS | Own Orders->Customers join, strict 5-digit ZIP, `HouseholdId != 0`: 27288, 39793, 26085, 18682, 24326, 17082, 7077, an exact match. Note: the literal reference SQL (Customers join without excluding household 0) gives +1 in every year, because household 0 counts as one distinct value. The author's exclusion is the Power BI convention and is correct. |
| 2c | Declining ZIPs = 5,754 | PASS | Own loop over the reference COALESCE rule (`year_k < year_k+1` consecutive from year1) on 13,047 ZIPs: 5,754. Distribution {0: 7293, 1: 5350, 2: 394, 3: 7, 4: 3}, identical to the notebook. With household 0 included the count would be 5,731, so the reconciliation depends on the hh0 exclusion. That is consistent with 2b. |
| 2d | Spearman income vs AOV | PASS | rho 0.05190 (n 141,306); education 0.06405 (n 140,968). Mean-AOV Q5/Q1 gap 29.96% and 58.05%; median gap 8.02% for both. All match the notebook. |
| 2e | H6 odds ratio | PASS | Own GLM (hand-built design): OR 0.9787186515, 95% CI 0.9577926440 to **1.0001018537**, p = 0.0511, n 118,923, 4,327 events. Matches `07_distance_logit.csv` (ci_hi 1.000102). |
| 2f | H7 Jaccard | PASS | Own polyfit slopes and own decline rule: 1,659 eligible ZIPs, k = 166, 42 shared, Jaccard 0.1448. No tie straddles the k = 166 boundary of the decline list (rows 165/166 have year1_index 0.525, then 0.538). |
| 3a | H4 verdict | PASS (rule), see fix 4 | Variance reduction 96.9% >= 50% and 5+ order rho 0.991 >= 0.90, so the rule gives Supported. The rule is close to tautological: for 1-order households, k = 5 shrinkage cuts variance by 1-(1/6)^2 = 97.2% by construction. The author says so. |
| 3b | H5 verdict | PASS | Both rho < 0.10 (fail); both mean gaps >= 10% (pass), so Partly. **Plain reading** (either measure may satisfy a criterion) also gives Partly, so the author's stricter "both measures" reading does not change the verdict. Is it fair? It is stated in the notebook's rule table and in the register, but it was not in the rule as specified. Because it is stricter and non-decisive here, it is acceptable once disclosed as an author operationalisation (fix 3). The decisive researcher choice is **mean vs median**: under the median gap (8.0%) the verdict would be **Rejected**. Mean is the natural reading of "AOV gap" and is robust. Own bootstrap 95% CI of the mean gap: income 24.9%-35.3%, education 52.3%-64.5%. Winsorised at the 99th percentile: 28.8% / 48.1%. So Partly stands, but the sensitivity must appear in the verdict line. |
| 3c | H6 verdict | PASS, see fix 2 | At full precision the CI upper is 1.0001019 > 1, so the CI includes 1 and OR < 1 gives **Partly supported**. This is correct under the specified rule. Robustness: HC1 robust CI upper 1.00017; bands re-cut as 2015's own quintiles give OR 0.97996 (0.95874-1.00165). Both give Partly. However, the register's rule text was rewritten as "Partly if OR < 1 but not meeting that". That is broader than the specified "direction right but CI includes 1", and the code (`elif or < 1`) does not test the CI at all. It is harmless here but is post-hoc wording. |
| 3d | H7 verdict | PASS | Jaccard 0.145 < 0.50, so Supported. |
| 4 | Leakage / cutoff discipline | PASS with notes | 06: signature inputs and the prior/EB fit use pre-cutoff data only; the 2016 orders are used only for Brier evaluation (k_oot is reported, not adopted). 07: the cutoff-aware window inherits the reference's inclusion of the cutoff day (28 orders, disclosed); household-specific penetration uses `< CutoffDate`. H6 band edges come from `signature_2016` and are applied to the 2015 model. That is a distribution-only look-ahead (no target information), but the two signatures have different centroids, so the "quintile" bands in the 2015 model are 23,570 / 37,258 / 13,393 / 20,815 / 23,887 households, not quintiles (fix 6). 08: `base` filters `OrderDate < CUT`; the watchlist is pre-cutoff; the 2016 window is evaluation only. |
| 5a | H4 out-of-time Brier | FAIL (interpretation), fix 4 | The printed Brier for k = 5 (0.16665) is **worse** than prior-only (0.16625). My bootstrap of (prior - k5) gives a 95% CI of -0.0031 to +0.0025, so the signature column has no forward value over a constant. Only k ≈ 10-13 beats the prior, by 0.0014 (95% CI 0.0001-0.0027, about 0.8%). The text says only that the prior is "almost as good as the best shrunk estimate". |
| 5b | Decision recommendations backed by numbers | FAIL, fixes 4, 5 | 06 "weekend-leaning segment" (shrunk >= 40%, 1,096 households): in 2016 only 36 of them ordered (39 orders), with a weekend share of 25.6% vs 21.0% for the rest. There is no usable out-of-time support. 07 "distance carries no repeat penalty": the farthest band's OR is 0.896 (0.812-0.987, CI excludes 1), with buy rates of 3.52% vs 3.91% in the nearest band. "No penalty" overstates; "small penalty, below the decision threshold" is what the numbers show. |
| 5c | Causal over-claiming | Minor | 06 Monday timing: the Monday peak holds in every channel group, including WEB (Mon 17.4%, weekend 23.8%), so it is not purely postal lag. But the order day is not response-to-arrival day; the recommendation correctly asks for a split test. 07 H5 upsell: the effect is ecological and the caveat is present. 08: "regression to the mean" is a plausible interpretation. The decline list selects ZIPs with low `year1_index`, so a low Jan-Sep 2015 base is built in and the "rebound" is partly mechanical. That should be said explicitly. |
| 6 | Numbers in text / titles match outputs | FAIL, fixes 1, 2, 3, 5 | Mismatches: (a) 08 Recommendations "overlap by Jaccard 0.15", but printed 0.145 (0.1448 rounds to 0.14) and the figure title says 14%. (b) 07 Conclusion "band odds ratios ... all within 0.90-1.03" is hard-coded, and the primary band 4 is 0.8955 with a CI excluding 1. (c) 06 day-of-week title "weekends hold 21.6% of orders" uses the positive-order base, while the bars use all orders (weekend share 21.3%). (d) 08 H7 title "flagged ZIPs rebounded in 2016 while the rest fell": slope-only ZIPs fell 3.0%. (e) 06 Introduction "86% of households have a single order" is hard-coded and never printed (true: 86.1% of signature households; 87.6% of positive-order households). (f) 07 chart and table call the 2015 bands "quintiles" (see 4). Everything else was checked and matches: 31% fall 2014-15, +3,850/yr, 5,754 of 13,047, 10 ZIPs / $535, tier A 98 ZIPs / $56,025, top-15 $30,578, 17.4% / 7.7% leakage, 30%-58% / rho 0.06, V 0.027 / 0.040, k 9.7 / 13, Dec 2.24 / Jul 0.65, 89% gappy ZIPs, 8% sign reversal. |
| 7 | Figures | PASS with minor issues | I opened all 16 PNGs. All are readable, with no clipping or overlap, a single value axis, and direct labels or a legend. Red is used only for alerts: the leakage bar in 07 and the 3+ year decline in 08. 08 decline/watchlist use a hard-coded amber `#EB9700` outside the palette (acceptable as a warning tier). Issues: titles (c), (d) above; 06 prior-tuning title omits that k = 5 does not beat "prior only"; 07 distance x-label "(quintile)" is wrong for the primary model; 08 relative-year x-label "relative year 7+ ... 1 read right to left" contradicts the axis, which reads 7+ -> 1 left to right. |
| 8 | Scope | PASS (code-level) | `_PythonNotebook` is untracked in git, so there is no VCS diff. The sources write only `outputs\NN_*.csv`, `images\NN_*.png`, `outputs\hypotheses\NN.csv` and `outputs\results\NN.csv` for their own NN. No new c360lib module was added. c360lib file timestamps (13:27-13:50) predate this re-run, and no source writes to c360lib. |
| 9 | Structure | PASS | All three: Introduction & Hypotheses (rule table) -> Review -> Methodology -> Analysis -> Conclusion (register + printed narrative) -> Recommendations (decision / owner / value) -> Data caveats paragraph. |

## Required fixes

1. **08 Recommendations, row 3**: replace the hard-coded "Jaccard 0.15" with the printed value (0.145, or "about 14%"
   to match the figure). Preferably, generate the sentence from `jac` and do the same for the hard-coded "89%" in row 4.
2. **07 H6 rule and code**:
   - Restore the register's decision-rule text verbatim: "Partly if direction right (OR < 1) but CI includes 1".
   - Make the code test it explicitly (`p["or_per_band"] < 1 and p["ci_hi"] >= 1`).
   - Add a stated, separate fallback for the gap case not covered by the rule (0.9 < OR < 1 with CI excluding 1).
   - Print the CI to 4 decimals everywhere it decides the verdict (conclusion, register evidence, figure title): "0.9787
     (0.9578-1.0001)". "0.958-1.000" reads as if the CI touches 1 exactly. The verdict stays **Partly supported**.
3. **07 H5 verdict line and register**:
   - State that "each criterion must hold for both measures" is the author's operationalisation, and that the plain reading
     gives the same verdict.
   - State that the verdict depends on mean vs median: Partly with the mean gap (30.0% / 58.0%), Rejected with the median
     gap (8.0% / 8.0%).
   - Report a bootstrap CI for the mean gap. `ci = stats.bootstrap_ci(...)` is computed in section 5 and never used: use it
     for the gap ratio, or delete it.
4. **06 H4 conclusion and Recommendations**:
   - Say explicitly that the k = 5 signature share scores worse out-of-time than the prior alone (Brier 0.16665 vs 0.16625),
     and print a bootstrap CI of the difference.
   - Recommend `wk_order_share_shrunk_eb` (k ≈ 9.7), the only estimate that beats the prior, as the scoring column.
   - Downgrade the "weekend-leaning segment" recommendation to "untested". Its out-of-time base is 36 households, and the
     export builds `weekend_leaning` from k = 5, not from the EB share.
   - Add one sentence to the H4 register caveat that the variance criterion is satisfied by construction.
5. **07 H6 conclusion and Recommendations**:
   - Replace "band odds ratios are flat (all within 0.90-1.03)" with values generated from `bands`. Report that the
     farthest band (880+ mi) has OR 0.896 (0.812-0.987) in the primary model.
   - Change "distance carries no repeat penalty" to "a small penalty (about 10% lower odds in the farthest fifth; buy rate
     3.5% vs 3.9%) that is below the 0.9-per-band threshold". The no-exclusion decision can stand.
6. **07 H6 bands**: either cut the primary model's bands from `signature_2015`'s own distances (verdict unchanged: OR
   0.980, CI 0.959-1.002) or relabel them "2016 distance-quintile cut points". In both the figure x-label and the
   methodology, note that the 2015 band sizes are unequal (13,393 to 37,258).
7. **08 H7 figure title**: "flagged ZIPs rebounded in 2016 while the rest fell" is false for the slope-only list (-3.0%).
   Use, for example, "decline-list ZIPs rebounded (+23.5%) while unflagged ZIPs fell 19.6%". In the conclusion, add that the
   decline list is selected on a low 2015 count, so part of the rebound is mechanical.
8. **06 day-of-week figure**: compute the bars and the title on the same base. Either use positive orders for both, or say
   "21.6% of positive-value orders" in the title (the bars on all orders give 21.3%).

## Suggestions (not blocking)

- 06: the bootstrap CI on the 1-2 order variance reduction (96.9%-96.9%) is degenerate because the ratio is mechanical.
  Drop it or replace it with the Brier-difference CI.
- 06: print the "86% single-order" figure from data, or remove it from the Introduction.
- 06: the "prior only" annotation sits on the k = 50-100 points in `06_prior_weight_tuning.png`. Move it and add "k = 5 is
  no better than the prior" to the title.
- 07: 514 signature households (866 ZCTAs) have `MedianHHInc = 0`, a census placeholder. They fall into income Q1 and
  should be set to NaN.
- 07: the "Customers live in richer ZIPs" profile compares customer households (first ZIP) with census households.
  Mention that ZIPs with no customers are included in the US base, which is correct but worth a line.
- 07 recommendations: the "value at stake" for the upsell row is not quantified. Compute (Q5 mean AOV - overall mean AOV)
  x Q5 orders as an upper bound.
- 08: report a null benchmark for Jaccard. Two random 10% lists of 1,659 ZIPs overlap with an expected Jaccard of about 0.05,
  so 0.145 is about 3x chance. The lists are different but not independent.
- 08: print a size comparison (median households) for the slope list vs the decline list, to back "the slope list holds
  big ZIPs".
- 08: "revenue at risk" is 2015 revenue in declining ZIPs, not expected loss. Rename it to "2015 revenue in flagged ZIPs"
  or add an expected-loss estimate. Most top-15 tier A ZIPs have `year1_index` > 1 (above their own 7-year average), which
  weakens the "watchlist" framing.
- 08: fix the relative-year x-label, and replace the hard-coded `#EB9700` with a palette or config constant.
- 08 Recommendation 1: the value at stake ("the whole 2015 revenue base") should be a number (valid-ZIP 2015 revenue is
  printed implicitly as $1,708,411 / 66.8%, so the base is about $2.56M).
