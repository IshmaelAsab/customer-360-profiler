# Review: notebooks 04_initial_transaction and 05_behavioural_pivots

Reviewer: independent statistician / BI auditor. Date: 2026-11-15.
Scope: `nbsrc/04_initial_transaction.py`, `nbsrc/05_behavioural_pivots.py`, executed notebooks, `outputs/04_*.csv`,
`outputs/05_*.csv`, `outputs/results/04.csv` + `05.csv`, `outputs/hypotheses/04.csv` + `05.csv`, `images/04_*.png`,
`images/05_*.png`, `c360lib/*.py`. Standards: `AGENT_BRIEF.md` and the decision rules in Solution Plan v0.4.

## Verdict: ACCEPT WITH FIXES

The core numbers are right. My own pandas code reproduces every key statistic to well within 1e-6 relative, and all
three verdicts (H1 Partly supported, H2 Supported, H12 Supported) follow their written rules. The rerun gives the same
outputs, nothing leaks across the cutoff, and both notebooks have the required structure. The fixes below are about
accuracy of wording: two figure titles and one conclusion sentence say more than the data shows, a post-hoc
ship-delay threshold drives a recommendation, one recommendation attaches the whole tier's value to a subset, there is
one wrong date in a caveat, and the H12 register row is internally inconsistent. No fix changes a verdict.

## Checks

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | Reproducibility | PASS | `run_notebooks.py 04 05`: 04 ran in 46.9 s, 05 in 58.8 s, `stderr outputs: 0` each, exit 0 (the kernel's TCP/zmq warnings are runner noise, not cell stderr). After the rerun, all four `outputs/04_*/05_*.csv`, `results/04.csv`, `results/05.csv`, `hypotheses/04.csv`, `hypotheses/05.csv` and all 9 PNGs are byte-identical to the pre-run snapshot. Notebook 05's text outputs are identical; 04 differs by one blank line in stream chunking. No `FIGURE CHECK:` lines anywhere. |
| 2a | H1 recompute | PASS | Using the orders layer (`HouseholdOrderSeq==1`, `RepeatWithin12M` in Yes/No, n = 134,865, `ChannelGroup`), my code gives chi2 = 169.311277 (5 df), p = 1.023395e-34, V = 0.03543181, gap = 5.292297 pp, expected-count gate 100% >= 5 (min 73.1). Rates OTHER 11.3914%, PARTNER 10.0498%, AD 9.4736%, WEB 8.4327%, INSERT/EMAIL 6.2369%, MAIL 6.0991%, all equal to the notebook's. The orders `ChannelGroup` and `SpendBand` agree 100% with `Households[FirstChannelGroup/FirstSpendBand]`. |
| 2b | H2 recompute | PASS | Spend-band rates 5.1052% / 7.9136% / 9.6268% / 12.7078% / 10.9245% / 14.1898%. Cochran-Armitage (scores 0..5) z = 23.53939220, p = 1.612e-122. Holm over the two primary tests gives 1.0234e-34 and 3.2245e-122, as recorded. Ratio $200+/$0 = 2.77949177. Follow-on 12M by band: $4.73 / $3.47 / $5.08 / $9.57 / $14.47 / $44.67; $82.74 per repeater. All match. The value window (<= 365 days) matches the label definition in `_DaxValidation/pipeline.py` (`sec <= fdate + 365`). |
| 2c | H12 recompute | PASS | Rebuilt from the raw `orders` and `order_lines` layers (OrderDate < 2016-01-01, ShipDate < cutoff, groups = 7 named + OTHER), not from the signature. Group sizes 111,378 / 26,979 / 5,765. Revenue/hh $71.505002 / $96.759398 / $188.284003, ratio 2.63315849. Buy rate 1.1026% / 2.2462% / 5.8283%. CA z = 28.756264, KW H = 14115.83. Single-order ratio 1.6099. My rebuild matches `signature_2016` `n_groups`, `revenue` and `target_buy` 100%. |
| 2d | Top-20% share | PASS | Lifetime with ties: k = 31,252 (31,255 with ties). Share 0.74764040566167 against Power BI 0.74764040566167, difference 1.1e-16. |
| 3 | Decision rules | PASS | H1: p_holm 1.0e-34 < 0.05, gap 5.29 >= 3 pp, but V 0.035 < 0.05, so the rule gives Partly supported. Recorded correctly. H2: trend p_holm 3.2e-122 and ratio 2.78 >= 1.3, so Supported. The code uses Holm p and also requires z > 0, which is stricter than the rule, not a bend. H12: revenue and buy rate are both monotonic and the ratio 2.63 >= 1.5, so Supported. The code also requires both Holm p < 0.05, again stricter. I found no post-hoc reinterpretation of any rule. Caveat: the H2 and H12 rule text does not name a value metric or window. The authors chose pre-cutoff revenue for H12 (see suggestion S1). |
| 4 | Leakage | PASS (minor notes) | 04 uses only first-order attributes as inputs; outcomes are post-first-order and the window matches the label. 05 inputs all come from `signature_2016`, and I verified that its revenue, n_groups and target agree with a raw rebuild using OrderDate/ShipDate < cutoff. Targets come from [2016-01-01, +365), truncated to 264 days. The value tier and RFM thresholds use pre-cutoff revenue. Notes: (a) `OUT_ID` is selected on lifetime orders (post-cutoff information), but it is used only to flag the outlier and run a sensitivity check (S6). (b) The ShipDate < cutoff filter drops slow-shipping December 2015 lines, which censors mean ship delay downward for recent buyers (S5). |
| 5 | Statistical soundness | PASS with issues | Assumption gates are printed (chi-square gate OK). Kruskal-Wallis is used for skewed revenue. Effect sizes (V, h, epsilon2, rho, ratios) are reported. Holm is applied to the primary pair, the pairwise channel tests, the offer/payment family, the ship-delay family and the H12 pair. RFM ties: in the export, 0 recency values and 0 revenue values are split across scores, R/M shares are 19.96-20.04%, and the fixed F breaks are documented. The 264-day window is labelled consistently and is never called a year. Issues: the ship-delay "> 30 days" split was chosen after looking at the bands, and its p = 3.7e-4 is not in the Holm family (Fix 4). Some recommendations read causally from observational odds ratios (S3). |
| 6 | Claims vs outputs | FAIL (minor) | I checked every number in both Conclusions, Recommendations and Caveats against the printed outputs, and almost all match. Mismatches or overstatements: 04 caveat date (Fix 2); 05 "book-only buyers" (it is any-book buyers) and the omitted top group OTHER at 3.34% (Fix 3); 05 "flat up to 30 days" (Fix 4); 05 tier value at stake (Fix 5). |
| 7 | Figures | FAIL (2 titles) | I opened all 9 PNGs. Labels are readable, nothing overlaps or is clipped, each panel has one value axis, red is not used, the palette is Okabe-Ito/Blues, and the highlight uses GOOD teal. Inaccurate titles: `04_repeat_channel_x_spend_band` (Fix 1), `05_pivot_buy_rates` (Fix 3), `05_buy_rate_by_ship_delay` (Fix 4). Lesser points are in S7. |
| 8 | Scope | PASS | The sources write only `images/04_*`, `images/05_*`, `outputs/04_*`, `outputs/05_*`, `results/04.csv`, `results/05.csv` and `hypotheses/04.csv`, `hypotheses/05.csv`. They added no c360lib module. The shared c360lib files are dated 13:27-13:33 and `survival.py` 13:50 (owned by 09/10); `_Data` files are dated 13:33-13:36, before these notebooks ran. I found no edits to other notebooks. |
| 9 | Structure | PASS | Both notebooks follow Introduction & Hypotheses (rule table), Review, Methodology, Analysis, Conclusion (register table), Recommendations (decision / owner / value), Data caveats. |

## Required fixes

1. **`nbsrc/04_initial_transaction.py` line 242 (heatmap title).** "Higher first-order spend lifts repeat in all four large
   channels" overstates the data. WEB's $0 cell (15.5%) is its highest. INSERT/EMAIL $200+ (8.8%) is below its $50-99
   (15.2%). PARTNER and AD dip at $100-199. Change it to something like "From under $25 to $200+, repeat rises in each
   large channel, but not steadily", and say in the markdown that cells with n < 100 (MAIL, WEB $0, INSERT/EMAIL $100+)
   are noisy.
2. **`nbsrc/04_initial_transaction.py` line 394 (Data caveats).** "Households whose first order is after 2015-09-20 are
   Not observable" is wrong by one day. First orders dated 2015-09-21 are observable (printed window 2009-10-04 to
   2015-09-21; the label rule is `first + 365 > 2016-09-20`). Change it to "after 2015-09-21".
3. **`nbsrc/05_behavioural_pivots.py` line 209 (suptitle), line 414 (Conclusion) and line 432 (Recommendation).**
   - The suptitle "calendar, freebie and game buyers come next" leaves out the OTHER product group, which has the
     highest product-group buy rate (3.34%, lift 2.22, n = 4,219). Name it, or say why it is excluded.
   - The conclusion says "book-only buyers (book 1.54%)", but 1.54% is the rate for households with any book order
     (`orders_with_book > 0`), not book-only households. Change "book-only" to "book".
   - The recommendation "starting with calendars, freebies and games after a book or artwork first purchase" claims a
     purchase sequence the notebook never analyses. Remove the "after a book or artwork first purchase" sequence claim,
     or add the sequence analysis that supports it.
4. **`nbsrc/05_behavioural_pivots.py` line 262 (figure title), line 417 (Conclusion), lines 245-251 and 433 (ship-delay test and recommendation).**
   - The title "Buy rate falls only when mean ship delay exceeds 30 days" and the conclusion "the rate is flat up to 30
     days" both contradict the 2015 line: 0-3 days is 2.95%, against 4.23-4.50% for 4-30 days. Retitle, for example to
     "Among 2015 buyers, households averaging 31+ day shipping buy least (1.9%)", and remove "flat".
   - The 30-day cut was chosen after looking at the bands. Label the <= 30 vs > 30 test as exploratory, and either put
     its p-value into the ship-delay Holm family (3 tests) or report it as unadjusted and post hoc.
   - Reword the Operations recommendation from a firm service target to a candidate threshold to test, since the
     result is observational and era-confounded (which the caveat already says).
5. **`nbsrc/05_behavioural_pivots.py` section 7 (around line 347) and line 430 (Recommendation 1).** The value at stake
   given for the retention contact to the 9,226 lapsing (R1-R2) top-tier households is the whole tier's 62.95%
   ($168,404). My computation for the lapsing subset itself gives $30,202 of target-window revenue (11.3%) and a 1.28%
   buy rate. Add a print of this subset's target revenue, share and buy rate, and cite those numbers in the
   recommendation. The 62.95% can stay for the "protect the tier" part.
6. **`nbsrc/05_behavioural_pivots.py` lines 395 (H12 `reg.record`).** The register row pairs the Kruskal-Wallis
   statistic and p_value (0.0 after underflow) with `p_holm = max(p12)`, which is the Cochran-Armitage Holm p
   (7.56e-182). The result is p_holm > p_value for the same test. Record one consistent pair: for example CA z with its
   p and Holm p, with the KW figures in `evidence`. Alternatively, record the KW p_holm and store it as a floored value
   such as "< 1e-300" in the evidence text.

## Optional suggestions

- S1 (H12 metric). "Revenue per household" is pre-cutoff revenue, so it is concurrent with n_groups and partly
  mechanical. The forward-looking target-window revenue ratio (4.91) is computed but not reported. Add it to the
  register `evidence` and the conclusion. Also disclose that among single-order households the target-window revenue
  per household is not monotonic ($1.16 / $1.59 / $1.31).
- S2 (H2 "worth more"). Follow-on value differs between bands mainly in the tails: KW epsilon2 is 0.0031 and Spearman
  rho is 0.054. Say so next to the $44.67 figure.
- S3 (causal tone). In 04, "Keep the first-order discount" rests on an observational MH odds ratio, and discounts are
  90.5% PARTNER. Phrase it as "keep while running a hold-out test". In 05, the cross-sell "+127 buyers" is an
  associational estimate. Two-group households had 29% prior repeat against 7% for one-group, so "upper bound" is
  more accurate than "ceiling".
- S4 (04 figure 1 title). "First channel matters" is strong wording for V = 0.035 (Partly supported). Consider
  "Repeat differs modestly by first channel: 6.1% to 11.4%".
- S5 (ship-delay censoring). Add a caveat that `ShipDate < cutoff` drops December 2015 lines that shipped late, which
  biases mean delay downward for the 2015 group.
- S6 (outlier selection). Select `OUT_ID` on pre-cutoff `n_orders` (same household, 688) to keep cutoff discipline
  visible.
- S7 (figures). In `05_pareto_curve`, the two lines nearly coincide; use direct labels (2 series) rather than a legend,
  per the brief. The right-panel title of `05_value_repeat_by_groups` ("Buy rate after the cutoff") states no insight;
  for example use "Buy rate rises 5x from 1 to 3+ groups". In the offer panel of `04_repeat_by_offer_and_payment`, the
  base-rate line has no label.
- S8 (04 printing). Line 133 rounds the chi-square p to 0.0 in the printed dict, and `famdf` shows p_value 0.0. Print
  p-values in scientific notation so they can be audited.
