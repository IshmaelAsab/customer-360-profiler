# 13 Building Customer Signatures for Further Analysis


## Chapter concepts carried over from the source

- Customer signatures are time-aware feature tables whose inputs must only use information known on or before a cutoff date; targets can come from a later time frame for prediction tasks.

- The chapter distinguishes identification, input, target, foreign-key, and cutoff-date columns because the role of a column determines how it should be created and how it can be used analytically.

- The design question is always 'what did we know, and when did we know it?'; every feature should respect the customer timeline rather than leaking future facts.

- Explicit calendar dates usually need to be converted into tenure-like measures so that signatures reflect customer life-cycle behavior instead of accidental seasonality on the calendar timeline.

- Seasonality is still valuable, but it should be added back deliberately through engineered features such as start season, weekend behavior, or holiday-window activity.

- The driving table defines both the population and the grain of the customer signature; different analytical questions can require subscriber-level or household-level drivers.

- Lookup tables come in two forms: fixed reference tables such as census ZIP attributes and dynamic summaries that describe historical customer behavior along a business dimension.

- Dynamic lookup summaries must honor the cutoff date; lifetime summaries can create serious leakage when the goal is predictive modeling.

- Initial-transaction fields, pivots, and higher-order summaries are central building blocks because they compress high-volume transaction histories into modeling-ready signals.

- Feature extraction extends beyond joins and pivots: geographic coordinates, calendar structure, string patterns, slopes, priors, and decline diagnostics all become candidate signature columns.

- Trend measures such as slopes are sensitive to the representation of missing time periods, so the chapter shows both pivot-based and row-based approaches.

- Prior information is useful when behavior metrics are unstable for customers with very little data; Bayesian-style shrinkage can stabilize ratios such as weekend-shopper scores.



## Source coverage map

- Code Pattern 1 covers: Designing Customer Signatures > Time Frames > Eliminating Seasonality; Designing Customer Signatures > Time Frames > Adding Seasonality Back In.

- Code Pattern 2 covers: Operations to Build Customer Signatures > Driving Table; Operations to Build Customer Signatures > Driving Table > Using an Existing Table as the Driving Table; Operations to Build Customer Signatures > Driving Table > Derived Table as the Driving Table.

- Code Pattern 3 covers: Operations to Build Customer Signatures > Looking Up Data > Fixed Lookup Tables; Operations to Build Customer Signatures > Looking Up Data > Customer Dimension Lookup Tables.

- Code Pattern 4 covers: Operations to Build Customer Signatures > Initial Transaction.

- Code Pattern 5 covers: Operations to Build Customer Signatures > Pivoting > Payment Type Pivot; Operations to Build Customer Signatures > Using Excel to Generate SQL Code; Operations to Build Customer Signatures > Pivoting > Channel Pivot; Operations to Build Customer Signatures > Pivoting > Year Pivot; Operations to Build Customer Signatures > Pivoting > Order Line Information Pivot.

- Code Pattern 6 covers: Operations to Build Customer Signatures > Summarizing > More Complex Summaries.

- Code Pattern 7 covers: Extracting Features > Geographic Location Information; Extracting Features > Date Time Columns.

- Code Pattern 8 covers: Extracting Features > Patterns in Strings > Email Addresses; Extracting Features > Patterns in Strings > Addresses; Extracting Features > Patterns in Strings > Product Descriptions.

- Code Pattern 9 covers: Summarizing Customer Behaviors > Calculating Slope for Time Series > Calculating Slope from Pivoted Time Series.

- Code Pattern 10 covers: Summarizing Customer Behaviors > Calculating Slope for Time Series > Calculating Slope for a Regular Time Series.

- Code Pattern 11 covers: Summarizing Customer Behaviors > Weekend Shoppers; Summarizing Customer Behaviors > Incorporating Prior Information.

- Code Pattern 12 covers: Summarizing Customer Behaviors > Declining Usage Behavior.




## Code Pattern 1: Seasonality-Aware Survival Signatures

### Research question

- How can customer start dates be converted into tenure-based survival curves so the analysis follows customer life-cycle time instead of raw calendar months?

- Do January, May, and August 2005 subscriber cohorts show different survival behavior once seasonality is added back in deliberately through start-month cohorts?

### Source-backed commentary

- The chapter argues that explicit dates should usually be transformed into tenures before they are modeled, because raw calendar dates can manufacture false seasonal stories.

- This executable pattern operationalizes Figure 13.2 by comparing January, May, and August start cohorts on a common tenure axis rather than on calendar stop dates.

- The SQL uses reverse cumulative at-risk counts and a cumulative-product trick to reproduce Kaplan-Meier style survival curves in SQL Server.

### Adaptation note

- The chapter discusses the idea conceptually rather than printing this exact SQL. This block is a faithful SQL Server implementation of the source chapter's tenure-versus-seasonality argument.

### Code block 1: Tenure-based survival curves for January, May, and August 2005 cohorts

Build cohort-specific hazards and survival curves while preserving the chapter's recommendation to analyze on the customer timeline first.

```sql

WITH s AS (
    SELECT
        Tenure,
        StartDate,
        Market,
        IsActive * 1.0 AS IsActive,
        CASE WHEN MONTH(StartDate) = 1 THEN 1.0 ELSE 0.0 END AS is1,
        CASE WHEN MONTH(StartDate) = 5 THEN 1.0 ELSE 0.0 END AS is5,
        CASE WHEN MONTH(StartDate) = 8 THEN 1.0 ELSE 0.0 END AS is8,
        CASE WHEN Market = 'Smallville' THEN CAST('2004-10-27' AS date)
             ELSE CAST('2004-01-01' AS date) END AS LeftTruncationDate
    FROM Subscribers
    WHERE YEAR(StartDate) = 2005
      AND MONTH(StartDate) IN (1, 5, 8)
),
h AS (
    SELECT
        Tenure,
        SUM(is1 * (1.0 - IsActive)) AS stop1,
        NULLIF(
            SUM(SUM(is1)) OVER (
                ORDER BY Tenure DESC
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ),
            0.0
        ) AS pop1,
        SUM(is5 * (1.0 - IsActive)) AS stop5,
        NULLIF(
            SUM(SUM(is5)) OVER (
                ORDER BY Tenure DESC
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ),
            0.0
        ) AS pop5,
        SUM(is8 * (1.0 - IsActive)) AS stop8,
        NULLIF(
            SUM(SUM(is8)) OVER (
                ORDER BY Tenure DESC
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ),
            0.0
        ) AS pop8
    FROM s
    WHERE StartDate >= LeftTruncationDate
      AND Tenure >= 0
    GROUP BY Tenure
)
SELECT
    Tenure,
    stop1,
    pop1,
    stop5,
    pop5,
    stop8,
    pop8,
    stop1 / NULLIF(pop1, 0.0) AS hazard_jan,
    stop5 / NULLIF(pop5, 0.0) AS hazard_may,
    stop8 / NULLIF(pop8, 0.0) AS hazard_aug,
    EXP(
        SUM(LOG(NULLIF(1.0 - stop1 / NULLIF(pop1, 0.0), 0.0))) OVER (
            ORDER BY Tenure
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        )
    ) / NULLIF(1.0 - stop1 / NULLIF(pop1, 0.0), 0.0) AS S_Jan,
    EXP(
        SUM(LOG(NULLIF(1.0 - stop5 / NULLIF(pop5, 0.0), 0.0))) OVER (
            ORDER BY Tenure
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        )
    ) / NULLIF(1.0 - stop5 / NULLIF(pop5, 0.0), 0.0) AS S_May,
    EXP(
        SUM(LOG(NULLIF(1.0 - stop8 / NULLIF(pop8, 0.0), 0.0))) OVER (
            ORDER BY Tenure
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        )
    ) / NULLIF(1.0 - stop8 / NULLIF(pop8, 0.0), 0.0) AS S_Aug
FROM h
ORDER BY Tenure;

```


### Python analytical workflows

- Plot Kaplan-Meier style survival curves for the three start-month cohorts over the first year of tenure.

- Compare average hazard levels in early-life windows such as 0-30, 31-90, 91-180, and 181-365 days.

- Estimate restricted mean survival time over the first 365 tenure days to summarize cohort differences with one interpretable metric.




## Code Pattern 2: Driving Tables And Grain Selection

### Research question

- What changes when the customer signature is driven from subscribers rather than from derived household histories?

- Which columns are valid at start time, and which columns introduce as-of-cutoff behavior that would matter differently for prediction versus profiling?

### Source-backed commentary

- The driving table defines both the signature grain and the analytic population, so the same source system can support very different downstream signatures.

- The first subscriber query keeps only start-time attributes, while the second adds as-of-cutoff tenure and stop information to show how time-aware columns differ from purely initial attributes.

- The derived household driver demonstrates the chapter's point that the customer unit itself may need to be built rather than copied directly from an existing table.

### Adaptation note

- The subscriber driving-table extracts use a deterministic 2% sample (`SubscriberId % 50 = 0`) so the notebook stays interactive while preserving the source logic.

### Code block 1: Subscriber driving table using attributes known at start time

This mirrors the source pattern that builds a subscriber-level signature from columns already available on the start date.

```sql

WITH params AS (
    SELECT CAST('2005-01-01' AS date) AS CutoffDate
)
SELECT
    s.SubscriberId,
    s.RatePlan AS initial_rate_plan,
    s.MonthlyFee AS initial_monthly_fee,
    s.Market AS initial_market,
    s.Channel AS initial_channel,
    DATEDIFF(day, s.StartDate, params.CutoffDate) AS days_ago_start,
    params.CutoffDate
FROM params
CROSS JOIN Subscribers s
WHERE s.StartDate < params.CutoffDate
  AND s.SubscriberId % 50 = 0
ORDER BY s.StartDate DESC, s.SubscriberId;

```

### Code block 2: Subscriber driving table as of the cutoff date

Adds tenure and stop behavior that are known as of the cutoff date rather than at start time, which is useful for profiling or for carefully defined as-of snapshots.

```sql

WITH params AS (
    SELECT CAST('2005-01-01' AS date) AS CutoffDate
)
SELECT
    s.SubscriberId,
    s.RatePlan AS initial_rate_plan,
    s.MonthlyFee AS initial_monthly_fee,
    s.Market AS initial_market,
    s.Channel AS initial_channel,
    DATEDIFF(day, s.StartDate, params.CutoffDate) AS days_ago_start,
    DATEDIFF(
        day,
        s.StartDate,
        CASE
            WHEN s.StopDate IS NOT NULL AND s.StopDate < params.CutoffDate
                THEN s.StopDate
            ELSE params.CutoffDate
        END
    ) AS tenure_at_cutoff,
    CASE
        WHEN s.StopDate IS NOT NULL AND s.StopDate < params.CutoffDate
            THEN s.StopType
    END AS stop_type_before_cutoff,
    CASE
        WHEN s.StopDate IS NOT NULL AND s.StopDate < params.CutoffDate
            THEN 1
        ELSE 0
    END AS stopped_before_cutoff,
    params.CutoffDate
FROM params
CROSS JOIN Subscribers s
WHERE s.StartDate < params.CutoffDate
  AND s.SubscriberId % 50 = 0
ORDER BY tenure_at_cutoff DESC, s.SubscriberId;

```

### Code block 3: Derived household driving table based on first-order history

Builds a household-level driver rather than assuming the source tables already contain the desired customer grain.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
first_orders AS (
    SELECT
        o.CustomerId,
        MIN(o.OrderDate) AS first_orderdate
    FROM Orders o
    GROUP BY o.CustomerId
)
SELECT
    c.HouseholdId,
    COUNT(DISTINCT c.CustomerId) AS numcustomers,
    SUM(CASE WHEN c.Gender = 'M' THEN 1 ELSE 0 END) AS nummales,
    SUM(CASE WHEN c.Gender = 'F' THEN 1 ELSE 0 END) AS numfemales,
    MIN(fo.first_orderdate) AS first_orderdate,
    DATEDIFF(day, MIN(fo.first_orderdate), params.CutoffDate) AS days_since_first_order,
    params.CutoffDate
FROM params
CROSS JOIN Customers c
JOIN first_orders fo
    ON c.CustomerId = fo.CustomerId
WHERE fo.first_orderdate < params.CutoffDate
GROUP BY c.HouseholdId, params.CutoffDate
ORDER BY days_since_first_order DESC, c.HouseholdId;

```

### Python analytical workflows

- Compare the row counts, grain, and distribution of core measures across start-time subscriber drivers, as-of-cutoff subscriber drivers, and derived household drivers.

- Quantify how much additional behavioral information appears only after the start event by comparing `days_ago_start`, `tenure_at_cutoff`, and stop-type fields.

- Profile household composition and age-since-first-order so the derived driver can be positioned for later enrichment steps.




## Code Pattern 3: Lookup Enrichment With ZIP And Census Context

### Research question

- How can valid household ZIP codes be extracted, joined to a fixed census lookup, and turned into neighborhood-level customer signature columns?

- How much leakage is introduced when neighborhood summaries are built from lifetime history instead of honoring the cutoff date or a household-specific analysis date?

### Source-backed commentary

- The chapter separates fixed lookups from dynamic customer-dimension lookups because one is static reference data and the other is a time-aware behavioral summary.

- ZIP validation matters before enrichment, and the source specifically warns that naïve ZIP filters and naïve lifetime neighborhood penetration summaries can both be misleading.

- The fourth block adds a household-specific cutoff date to show how local penetration can vary when the analysis window is personalized rather than fixed globally.

### Adaptation note

- The household-specific neighborhood lookup uses a deterministic 2% sample of households to keep the rolling one-year ZIP summary fast enough for notebook execution.

### Code block 1: ZIP validation diagnostics

Compare the chapter's simplistic `BETWEEN` test with a stricter five-digit pattern match before any enrichment is attempted.

```sql

SELECT
    COUNT(*) AS order_rows,
    SUM(CASE WHEN ZipCode BETWEEN '00000' AND '99999' THEN 1 ELSE 0 END) AS between_valid,
    SUM(CASE WHEN ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]' THEN 1 ELSE 0 END) AS like_valid,
    SUM(CASE WHEN LEN(ZipCode) = 5 THEN 1 ELSE 0 END) AS len5,
    COUNT(DISTINCT CASE WHEN ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]' THEN ZipCode END) AS distinct_valid_zips
FROM Orders;

```

### Code block 2: Household first valid ZIP joined to census attributes

Use the most recent valid ZIP before the cutoff date and then enrich it with a concise set of census fields that are useful for downstream analysis.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
household_first_zip AS (
    SELECT
        c.HouseholdId,
        o.ZipCode AS first_zip,
        o.OrderDate,
        ROW_NUMBER() OVER (
            PARTITION BY c.HouseholdId
            ORDER BY o.OrderDate, o.OrderId
        ) AS seqnum
    FROM params
    CROSS JOIN Customers c
    JOIN Orders o
        ON o.CustomerId = c.CustomerId
    WHERE o.ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]'
      AND o.OrderDate < params.CutoffDate
)
SELECT
    hfz.HouseholdId,
    hfz.first_zip,
    zc.MedianHHInc,
    zc.pctBachelorsormore,
    zc.pctNumHHPubAssist,
    zc.pctPoor,
    zc.Latitude,
    zc.Longitude
FROM household_first_zip hfz
LEFT JOIN ZipCensus zc
    ON hfz.first_zip = zc.zcta5
WHERE hfz.seqnum = 1
ORDER BY hfz.HouseholdId;

```

### Code block 3: Naïve lifetime versus cutoff-aware ZIP penetration

Reproduces the chapter warning that a lifetime neighborhood summary overstates the amount of information that would truly be known at cutoff time.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
naive AS (
    SELECT
        o.ZipCode,
        COUNT(DISTINCT c.HouseholdId) AS hh_all_time
    FROM Customers c
    JOIN Orders o
        ON c.CustomerId = o.CustomerId
    WHERE o.ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]'
    GROUP BY o.ZipCode
),
cutoff_aware AS (
    SELECT
        o.ZipCode,
        COUNT(DISTINCT c.HouseholdId) AS hh_last_365d
    FROM params
    CROSS JOIN Customers c
    JOIN Orders o
        ON c.CustomerId = o.CustomerId
    WHERE o.ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]'
      AND DATEDIFF(day, o.OrderDate, params.CutoffDate) BETWEEN 0 AND 365
    GROUP BY o.ZipCode
)
SELECT
    COALESCE(n.ZipCode, ca.ZipCode) AS ZipCode,
    COALESCE(n.hh_all_time, 0) AS hh_all_time,
    COALESCE(ca.hh_last_365d, 0) AS hh_last_365d,
    COALESCE(n.hh_all_time, 0) - COALESCE(ca.hh_last_365d, 0) AS leakage_gap,
    CAST(COALESCE(ca.hh_last_365d, 0) AS float) / NULLIF(COALESCE(n.hh_all_time, 0), 0) AS recent_share
FROM naive n
FULL OUTER JOIN cutoff_aware ca
    ON n.ZipCode = ca.ZipCode
ORDER BY leakage_gap DESC, ZipCode;

```

### Code block 4: Household-specific local penetration with varying cutoffs

Implements the source idea that neighborhood summaries can come from the driving table itself when the cutoff date varies by customer.

```sql

WITH base_driver AS (
    SELECT
        c.HouseholdId,
        MIN(o.OrderDate) AS first_orderdate,
        DATEADD(day, 365, MIN(o.OrderDate)) AS CutoffDate
    FROM Customers c
    JOIN Orders o
        ON c.CustomerId = o.CustomerId
    GROUP BY c.HouseholdId
),
sampled_driver AS (
    SELECT *
    FROM base_driver
    WHERE HouseholdId % 50 = 0
),
household_zip AS (
    SELECT
        sd.HouseholdId,
        sd.CutoffDate,
        o.ZipCode,
        ROW_NUMBER() OVER (
            PARTITION BY sd.HouseholdId
            ORDER BY o.OrderDate DESC, o.OrderId DESC
        ) AS seqnum
    FROM sampled_driver sd
    JOIN Customers c
        ON c.HouseholdId = sd.HouseholdId
    JOIN Orders o
        ON o.CustomerId = c.CustomerId
    WHERE o.ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]'
      AND o.OrderDate < sd.CutoffDate
),
zip_household_orders AS (
    SELECT
        o.ZipCode,
        c.HouseholdId,
        o.OrderDate
    FROM Orders o
    JOIN Customers c
        ON o.CustomerId = c.CustomerId
    WHERE o.ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]'
    GROUP BY o.ZipCode, c.HouseholdId, o.OrderDate
)
SELECT
    hz.HouseholdId,
    hz.ZipCode,
    hz.CutoffDate,
    COUNT(DISTINCT zho.HouseholdId) AS numhh_same_zip_prior_year
FROM household_zip hz
LEFT JOIN zip_household_orders zho
    ON hz.ZipCode = zho.ZipCode
   AND zho.OrderDate >= DATEADD(day, -365, hz.CutoffDate)
   AND zho.OrderDate < hz.CutoffDate
WHERE hz.seqnum = 1
GROUP BY hz.HouseholdId, hz.ZipCode, hz.CutoffDate
ORDER BY numhh_same_zip_prior_year DESC, hz.HouseholdId;

```

### Python analytical workflows

- Profile match coverage and neighborhood demographics after the fixed census lookup is attached to the household signature.

- Quantify how large the leakage gap is between lifetime ZIP penetration and the cutoff-aware version.

- Segment households by the intensity of household-specific local penetration to prepare for later modeling or targeting use cases.





## Code Pattern 4: Initial Transaction Features

### Research question

- What does the first observed household transaction reveal about the start of the customer relationship?

- How often do multiple orders occur on the same first-order date, and what deterministic rule should be used to select one representative order?

### Source-backed commentary

- The source chapter treats the initial transaction as a valuable event because it often anchors channel, payment, value, and geography features that persist later in the signature.

- The first query intentionally leaves same-day ties in place so the ambiguity becomes visible, and the second query resolves that ambiguity with a row-number rule.

### Code block 1: Join the driving table to first-order transactions

Matches household first-order dates to all orders on that date so the analyst can see where ties occur.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
first_orders AS (
    SELECT
        o.CustomerId,
        MIN(o.OrderDate) AS first_orderdate
    FROM Orders o
    GROUP BY o.CustomerId
),
driving_table AS (
    SELECT
        c.HouseholdId,
        MIN(fo.first_orderdate) AS first_orderdate
    FROM params
    CROSS JOIN Customers c
    JOIN first_orders fo
        ON c.CustomerId = fo.CustomerId
    WHERE fo.first_orderdate < params.CutoffDate
    GROUP BY c.HouseholdId
)
SELECT
    dt.HouseholdId,
    dt.first_orderdate,
    o.OrderId,
    o.CustomerId,
    o.CampaignId,
    o.PaymentType,
    o.TotalPrice,
    o.NumUnits,
    o.ZipCode
FROM driving_table dt
LEFT JOIN Customers c
    ON c.HouseholdId = dt.HouseholdId
LEFT JOIN Orders o
    ON o.CustomerId = c.CustomerId
   AND o.OrderDate = dt.first_orderdate
ORDER BY dt.HouseholdId, o.OrderId;

```

### Code block 2: Select one representative first order per household

Use `ROW_NUMBER()` to choose a single first order when the household has multiple orders on its first day.

```sql

WITH household_orders AS (
    SELECT
        c.HouseholdId,
        o.OrderId,
        o.CustomerId,
        o.OrderDate,
        o.CampaignId,
        o.PaymentType,
        o.TotalPrice,
        o.NumUnits,
        o.ZipCode,
        ROW_NUMBER() OVER (
            PARTITION BY c.HouseholdId
            ORDER BY o.OrderDate, o.OrderId
        ) AS seqnum
    FROM Customers c
    JOIN Orders o
        ON o.CustomerId = c.CustomerId
)
SELECT
    HouseholdId,
    OrderId,
    CustomerId,
    OrderDate AS first_orderdate,
    CampaignId,
    PaymentType,
    TotalPrice,
    NumUnits,
    ZipCode
FROM household_orders
WHERE seqnum = 1
ORDER BY HouseholdId;

```

### Python analytical workflows

- Measure the share of households with same-day first-order ties and inspect the tied orders that would need deterministic tie-breaking.

- Profile first-order payment type, ticket size, units, and ZIP patterns from the de-duplicated first-order table.

- Create spend bands on the first order so the signature can distinguish low-commitment and high-commitment starts.





## Code Pattern 5: Pivoted Behavioral Signatures

### Research question

- How can repetitive transaction history be pivoted into wide signature columns that summarize payment choice, acquisition channel, recency buckets, and product-group behavior?

- Once those pivots are built, what higher-order segments emerge when households are grouped by similar channel, payment, and product profiles?

### Source-backed commentary

- The chapter uses pivots heavily because they convert long behavioral histories into dense, model-ready columns.

- Excel is presented as a practical code-generation aid for repetitive SQL expressions; the executable notebook keeps the resulting SQL itself rather than the spreadsheet formula.

- The product-group pattern is shown in both line-count form and order-presence form because the choice of grain changes the meaning of the feature.

### Code block 1: Payment-type and campaign-channel pivots by household

Combines the chapter's payment and channel pivots into one household-level signature table.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
household_orders AS (
    SELECT
        c.HouseholdId,
        o.OrderId,
        o.PaymentType,
        COALESCE(ca.Channel, 'UNKNOWN') AS Channel
    FROM params
    CROSS JOIN Orders o
    JOIN Customers c
        ON o.CustomerId = c.CustomerId
    LEFT JOIN Campaigns ca
        ON o.CampaignId = ca.CampaignId
    WHERE o.OrderDate < params.CutoffDate
)
SELECT
    HouseholdId,
    SUM(CASE WHEN PaymentType = 'VI' THEN 1 ELSE 0 END) AS pt_vi,
    SUM(CASE WHEN PaymentType = 'MC' THEN 1 ELSE 0 END) AS pt_mc,
    SUM(CASE WHEN PaymentType = 'AE' THEN 1 ELSE 0 END) AS pt_ae,
    SUM(CASE WHEN PaymentType = 'DB' THEN 1 ELSE 0 END) AS pt_db,
    SUM(CASE WHEN PaymentType IN ('??', 'OC') THEN 1 ELSE 0 END) AS pt_other,
    SUM(CASE WHEN Channel = 'PARTNER' THEN 1 ELSE 0 END) AS ca_partner,
    SUM(CASE WHEN Channel = 'WEB' THEN 1 ELSE 0 END) AS ca_web,
    SUM(CASE WHEN Channel = 'AD' THEN 1 ELSE 0 END) AS ca_ad,
    SUM(CASE WHEN Channel = 'MAIL' THEN 1 ELSE 0 END) AS ca_mail,
    SUM(CASE WHEN Channel IN ('INSERT', 'EMAIL') THEN 1 ELSE 0 END) AS ca_insert_or_email,
    SUM(CASE WHEN Channel NOT IN ('PARTNER', 'WEB', 'AD', 'MAIL', 'INSERT', 'EMAIL') THEN 1 ELSE 0 END) AS ca_other
FROM household_orders
GROUP BY HouseholdId
ORDER BY HouseholdId;

```

### Code block 2: Relative-year pivot

Create recency buckets that count orders by relative year before the cutoff date rather than by raw calendar year labels.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
)
SELECT
    c.HouseholdId,
    SUM(CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 0 THEN 1 ELSE 0 END) AS yr_1,
    SUM(CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 1 THEN 1 ELSE 0 END) AS yr_2,
    SUM(CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 2 THEN 1 ELSE 0 END) AS yr_3,
    SUM(CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 3 THEN 1 ELSE 0 END) AS yr_4,
    SUM(CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 4 THEN 1 ELSE 0 END) AS yr_5,
    SUM(CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 5 THEN 1 ELSE 0 END) AS yr_6,
    SUM(CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) >= 6 THEN 1 ELSE 0 END) AS yr_7_plus
FROM params
CROSS JOIN Orders o
JOIN Customers c
    ON o.CustomerId = c.CustomerId
WHERE o.OrderDate < params.CutoffDate
GROUP BY c.HouseholdId
ORDER BY c.HouseholdId;

```

### Code block 3: Product-group line counts and order-presence rollup

Capture both the line-level intensity of each product group and the number of orders that contained that group.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
line_counts AS (
    SELECT
        o.OrderId,
        SUM(CASE WHEN p.GroupName = 'BOOK' THEN 1 ELSE 0 END) AS line_book,
        SUM(CASE WHEN p.GroupName = 'ARTWORK' THEN 1 ELSE 0 END) AS line_artwork,
        SUM(CASE WHEN p.GroupName = 'OCCASION' THEN 1 ELSE 0 END) AS line_occasion,
        SUM(CASE WHEN p.GroupName = 'FREEBIE' THEN 1 ELSE 0 END) AS line_freebie,
        SUM(CASE WHEN p.GroupName = 'GAME' THEN 1 ELSE 0 END) AS line_game,
        SUM(CASE WHEN p.GroupName = 'APPAREL' THEN 1 ELSE 0 END) AS line_apparel,
        SUM(CASE WHEN p.GroupName = 'CALENDAR' THEN 1 ELSE 0 END) AS line_calendar,
        SUM(CASE WHEN p.GroupName NOT IN ('BOOK', 'ARTWORK', 'OCCASION', 'FREEBIE', 'GAME', 'APPAREL', 'CALENDAR') THEN 1 ELSE 0 END) AS line_other
    FROM params
    CROSS JOIN OrderLines ol
    JOIN Products p
        ON ol.ProductId = p.ProductId
    JOIN Orders o
        ON ol.OrderId = o.OrderId
    WHERE o.OrderDate < params.CutoffDate
    GROUP BY o.OrderId
),
order_flags AS (
    SELECT
        OrderId,
        CASE WHEN line_book > 0 THEN 1 ELSE 0 END AS ord_book,
        CASE WHEN line_artwork > 0 THEN 1 ELSE 0 END AS ord_artwork,
        CASE WHEN line_occasion > 0 THEN 1 ELSE 0 END AS ord_occasion,
        CASE WHEN line_freebie > 0 THEN 1 ELSE 0 END AS ord_freebie,
        CASE WHEN line_game > 0 THEN 1 ELSE 0 END AS ord_game,
        CASE WHEN line_apparel > 0 THEN 1 ELSE 0 END AS ord_apparel,
        CASE WHEN line_calendar > 0 THEN 1 ELSE 0 END AS ord_calendar,
        CASE WHEN line_other > 0 THEN 1 ELSE 0 END AS ord_other
    FROM line_counts
)
SELECT
    c.HouseholdId,
    SUM(lc.line_book) AS line_book,
    SUM(lc.line_artwork) AS line_artwork,
    SUM(lc.line_occasion) AS line_occasion,
    SUM(lc.line_freebie) AS line_freebie,
    SUM(lc.line_game) AS line_game,
    SUM(lc.line_apparel) AS line_apparel,
    SUM(lc.line_calendar) AS line_calendar,
    SUM(lc.line_other) AS line_other,
    SUM(ofg.ord_book) AS orders_with_book,
    SUM(ofg.ord_artwork) AS orders_with_artwork,
    SUM(ofg.ord_occasion) AS orders_with_occasion,
    SUM(ofg.ord_freebie) AS orders_with_freebie,
    SUM(ofg.ord_game) AS orders_with_game,
    SUM(ofg.ord_apparel) AS orders_with_apparel,
    SUM(ofg.ord_calendar) AS orders_with_calendar,
    SUM(ofg.ord_other) AS orders_with_other
FROM params
CROSS JOIN Orders o
LEFT JOIN line_counts lc
    ON lc.OrderId = o.OrderId
LEFT JOIN order_flags ofg
    ON ofg.OrderId = o.OrderId
JOIN Customers c
    ON o.CustomerId = c.CustomerId
WHERE o.OrderDate < params.CutoffDate
GROUP BY c.HouseholdId
ORDER BY c.HouseholdId;

```

### Python analytical workflows

- Merge the wide payment, channel, year, and product pivots into one behavioral matrix ready for unsupervised segmentation.

- Use standardization plus k-means clustering to reveal distinct transaction signatures across households.

- Inspect cluster centers to see which pivots drive differences in channel mix, payment choice, recency, and product affinity.





## Code Pattern 6: More Complex Transaction Summaries

### Research question

- What higher-order household metrics can be derived from orders and order lines once simple counts are no longer expressive enough?

- How much future leakage appears when shipping and order summaries ignore the cutoff date?

### Source-backed commentary

- The chapter moves from straightforward pivots to denser summaries such as expensive-order counts, product diversity, and shipping-delay diagnostics.

- A naïve lifetime summary can look analytically rich but still be unsuitable for prediction if it includes information from after the cutoff date.

### Code block 1: Naïve lifetime household summary

Summarize large orders, product diversity, and shipping delays without honoring the cutoff date so the leakage problem is visible.

```sql

WITH order_products AS (
    SELECT
        ol.OrderId,
        COUNT(DISTINCT ol.ProductId) AS numproducts
    FROM OrderLines ol
    GROUP BY ol.OrderId
)
SELECT
    c.HouseholdId,
    COUNT(DISTINCT CASE WHEN o.TotalPrice > 200 THEN o.OrderId END) AS numgt200,
    COUNT(DISTINCT ol.ProductId) AS numhhprods,
    MAX(op.numproducts) AS maxnumordprods,
    MAX(DATEDIFF(day, o.OrderDate, ol.ShipDate)) AS maxshipdelay,
    COUNT(DISTINCT CASE WHEN DATEDIFF(day, o.OrderDate, ol.ShipDate) > 7 THEN o.OrderId END) AS numorders_shipdelay_gt7
FROM Customers c
JOIN Orders o
    ON c.CustomerId = o.CustomerId
JOIN OrderLines ol
    ON o.OrderId = ol.OrderId
JOIN order_products op
    ON o.OrderId = op.OrderId
GROUP BY c.HouseholdId
ORDER BY c.HouseholdId;

```

### Code block 2: Cutoff-aware household summary

Apply the same summary logic, but restrict both orders and shipments to the information truly available before the cutoff date.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
order_products AS (
    SELECT
        ol.OrderId,
        COUNT(DISTINCT ol.ProductId) AS numproducts
    FROM OrderLines ol
    GROUP BY ol.OrderId
)
SELECT
    c.HouseholdId,
    COUNT(DISTINCT CASE WHEN o.TotalPrice > 200 THEN o.OrderId END) AS numgt200,
    COUNT(DISTINCT ol.ProductId) AS numhhprods,
    MAX(op.numproducts) AS maxnumordprods,
    MAX(DATEDIFF(day, o.OrderDate, ol.ShipDate)) AS maxshipdelay,
    COUNT(DISTINCT CASE WHEN DATEDIFF(day, o.OrderDate, ol.ShipDate) > 7 THEN o.OrderId END) AS numorders_shipdelay_gt7
FROM params
CROSS JOIN Customers c
JOIN Orders o
    ON c.CustomerId = o.CustomerId
JOIN OrderLines ol
    ON o.OrderId = ol.OrderId
JOIN order_products op
    ON o.OrderId = op.OrderId
WHERE o.OrderDate < params.CutoffDate
  AND ol.ShipDate < params.CutoffDate
GROUP BY c.HouseholdId
ORDER BY c.HouseholdId;

```

### Python analytical workflows

- Compare naïve and cutoff-aware summaries directly to show how much each household's signature can change once future information is removed.

- Study heavy tails in large-order counts and shipping delays to identify households with unusually extreme transaction behavior.

- Assess how product diversity and shipping delay metrics relate to each other after the leakage-safe cutoff is enforced.





## Code Pattern 7: Geographic And Calendar Feature Extraction

### Research question

- How can latitude, longitude, and directional geometry be converted into signature features at the household level?

- What recurring calendar patterns, such as weekday preference or time-of-day buckets, can be engineered from date-like transaction attributes?

### Source-backed commentary

- The chapter highlights geographic coordinates as an opportunity to derive richer signals than raw ZIP codes alone.

- Calendar tables are useful because they turn raw dates into reusable day-of-week, holiday, and other temporal descriptors.

- The SQLBook order data stores dates without timestamps, so the hour-bucket example is demonstrated with an inline sample table rather than with the production order table.

### Adaptation note

- The hour-bucket block uses synthetic timestamps because `Orders.OrderDate` in SQLBook is a date rather than a datetime field.

### Code block 1: Household geography relative to the overall customer centroid

Convert household ZIP lookups into latitude, longitude, distance, and directional angle features.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
household_first_zip AS (
    SELECT
        c.HouseholdId,
        o.ZipCode AS first_zip,
        ROW_NUMBER() OVER (
            PARTITION BY c.HouseholdId
            ORDER BY o.OrderDate, o.OrderId
        ) AS seqnum
    FROM params
    CROSS JOIN Customers c
    JOIN Orders o
        ON o.CustomerId = c.CustomerId
    WHERE o.ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]'
      AND o.OrderDate < params.CutoffDate
),
centroid AS (
    SELECT
        AVG(CAST(zc.Latitude AS float)) AS center_lat,
        AVG(CAST(zc.Longitude AS float)) AS center_lon
    FROM household_first_zip hfz
    JOIN ZipCensus zc
        ON hfz.first_zip = zc.zcta5
    WHERE hfz.seqnum = 1
)
SELECT
    hfz.HouseholdId,
    hfz.first_zip,
    zc.Latitude,
    zc.Longitude,
    ROUND(
        69.0 * SQRT(
            POWER(zc.Latitude - c.center_lat, 2) +
            POWER((zc.Longitude - c.center_lon) * COS(RADIANS(c.center_lat)), 2)
        ),
        2
    ) AS miles_from_centroid,
    ROUND(
        CASE
            WHEN DEGREES(ATN2(zc.Latitude - c.center_lat, zc.Longitude - c.center_lon)) < 0
                THEN DEGREES(ATN2(zc.Latitude - c.center_lat, zc.Longitude - c.center_lon)) + 360
            ELSE DEGREES(ATN2(zc.Latitude - c.center_lat, zc.Longitude - c.center_lon))
        END,
        2
    ) AS direction_degrees
FROM household_first_zip hfz
JOIN ZipCensus zc
    ON hfz.first_zip = zc.zcta5
CROSS JOIN centroid c
WHERE hfz.seqnum = 1
ORDER BY hfz.HouseholdId;

```

### Code block 2: Day-of-week pivot

Pivot customer order activity by day of week through the shared calendar table.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
household_orders AS (
    SELECT
        c.HouseholdId,
        cal.DOW
    FROM params
    CROSS JOIN Orders o
    JOIN Calendar cal
        ON o.OrderDate = cal.Date
    JOIN Customers c
        ON o.CustomerId = c.CustomerId
    WHERE o.OrderDate < params.CutoffDate
)
SELECT
    HouseholdId,
    SUM(CASE WHEN DOW = 'Mon' THEN 1 ELSE 0 END) AS dw_mon,
    SUM(CASE WHEN DOW = 'Tue' THEN 1 ELSE 0 END) AS dw_tue,
    SUM(CASE WHEN DOW = 'Wed' THEN 1 ELSE 0 END) AS dw_wed,
    SUM(CASE WHEN DOW = 'Thu' THEN 1 ELSE 0 END) AS dw_thu,
    SUM(CASE WHEN DOW = 'Fri' THEN 1 ELSE 0 END) AS dw_fri,
    SUM(CASE WHEN DOW = 'Sat' THEN 1 ELSE 0 END) AS dw_sat,
    SUM(CASE WHEN DOW = 'Sun' THEN 1 ELSE 0 END) AS dw_sun,
    SUM(CASE WHEN DOW IN ('Sat', 'Sun') THEN 1 ELSE 0 END) AS weekend_orders
FROM household_orders
GROUP BY HouseholdId
ORDER BY HouseholdId;

```

### Code block 3: Illustrative hour buckets on a sample transaction stream

Demonstrate the chapter's hour-bucket pattern with a synthetic datetime sample because the production table contains only dates.

```sql

WITH sample_orders AS (
    SELECT *
    FROM (
        VALUES
            (1, CAST('2016-01-01T00:15:00' AS datetime2)),
            (2, CAST('2016-01-01T02:45:00' AS datetime2)),
            (3, CAST('2016-01-01T06:30:00' AS datetime2)),
            (4, CAST('2016-01-01T09:10:00' AS datetime2)),
            (5, CAST('2016-01-01T13:55:00' AS datetime2)),
            (6, CAST('2016-01-01T17:20:00' AS datetime2)),
            (7, CAST('2016-01-01T20:05:00' AS datetime2)),
            (8, CAST('2016-01-01T23:40:00' AS datetime2))
    ) v(order_id, order_ts)
)
SELECT
    SUM(CASE WHEN DATEPART(hour, order_ts) BETWEEN 0 AND 3 THEN 1 ELSE 0 END) AS hh00_03,
    SUM(CASE WHEN DATEPART(hour, order_ts) BETWEEN 4 AND 7 THEN 1 ELSE 0 END) AS hh04_07,
    SUM(CASE WHEN DATEPART(hour, order_ts) BETWEEN 8 AND 11 THEN 1 ELSE 0 END) AS hh08_11,
    SUM(CASE WHEN DATEPART(hour, order_ts) BETWEEN 12 AND 15 THEN 1 ELSE 0 END) AS hh12_15,
    SUM(CASE WHEN DATEPART(hour, order_ts) BETWEEN 16 AND 19 THEN 1 ELSE 0 END) AS hh16_19,
    SUM(CASE WHEN DATEPART(hour, order_ts) BETWEEN 20 AND 23 THEN 1 ELSE 0 END) AS hh20_23
FROM sample_orders;

```

### Python analytical workflows

- Use the geographic coordinates to profile household spread, distance from the customer centroid, and directional concentration.

- Convert the weekday pivot into weekday-share and weekend-share metrics so recurring order rhythm becomes easy to compare.

- Visualize the synthetic hour buckets as a template for datetime-rich datasets where the underlying production table includes timestamps.





## Code Pattern 8: String Pattern Features

### Research question

- How can simple SQL string logic turn raw text into feature columns such as domains, apartment flags, and product-description tags?

- How can small QA tables be used to validate parsing assumptions before those rules are embedded in production customer signatures?

### Source-backed commentary

- The chapter emphasizes that even basic SQL string functions can generate useful features when combined carefully.

- SQLBook does not contain raw email or address columns, so the executable examples use inline sample data to preserve the feature-engineering logic from the source text.

- The product-description block combines keyword flags with first-word and last-word extraction so the parsing rules are easy to audit in both SQL and Python.

### Adaptation note

- These blocks use inline sample datasets because the SQLBook schema does not expose email, street-address, or description-text columns directly.

### Code block 1: Email parsing sample

Split an email into username, domain, and extension fields while surfacing malformed examples.

```sql

WITH sample_emails AS (
    SELECT *
    FROM (
        VALUES
            ('ava.smith@gmail.com'),
            ('brian+promo@yahoo.com'),
            ('charlie@school.edu'),
            ('invalid_email'),
            ('dana@sub.domain.co.uk')
    ) v(emailaddress)
)
SELECT
    emailaddress,
    CASE
        WHEN CHARINDEX('@', emailaddress) > 1
            THEN LEFT(emailaddress, CHARINDEX('@', emailaddress) - 1)
    END AS username,
    CASE
        WHEN CHARINDEX('@', emailaddress) > 1
            THEN SUBSTRING(emailaddress, CHARINDEX('@', emailaddress) + 1, 1000)
    END AS domain,
    CASE
        WHEN CHARINDEX('.', REVERSE(emailaddress)) > 0
            THEN RIGHT(emailaddress, CHARINDEX('.', REVERSE(emailaddress)) - 1)
    END AS extension
FROM sample_emails;

```

### Code block 2: Address flags sample

Detect apartment indicators and PO Box patterns with the style of logic shown in the chapter.

```sql

WITH sample_addresses AS (
    SELECT *
    FROM (
        VALUES
            ('123 Main St Apt. 4B'),
            ('PO Box 981'),
            ('88 Elm Street'),
            ('45 Oak Rd Unit 12'),
            ('910 Pine Ave #7')
    ) v(address)
)
SELECT
    address,
    CASE
        WHEN address LIKE '%#%'
          OR LOWER(address) LIKE '%apt.%'
          OR LOWER(address) LIKE '% apt %'
          OR LOWER(address) LIKE '% unit %'
            THEN 1
        ELSE 0
    END AS hasapt,
    CASE
        WHEN REPLACE(REPLACE(UPPER(address), '.', ''), ' ', '') LIKE 'POBOX%'
            THEN 1
        ELSE 0
    END AS haspobox
FROM sample_addresses;

```

### Code block 3: Product-description keyword and token parsing sample

Apply keyword flags plus first-word and last-word extraction to a small set of product descriptions.

```sql

WITH sample_products AS (
    SELECT *
    FROM (
        VALUES
            ('Organic Red Apple Juice'),
            ('Diet Cola 12 Pack'),
            ('Blue Ceramic Mug'),
            ('Organic Granola Family Size'),
            ('Red Wool Scarf')
    ) v(description)
)
SELECT
    description,
    CASE WHEN LOWER(description) LIKE '%diet%' THEN 1 ELSE 0 END AS is_diet,
    CASE WHEN LOWER(description) LIKE '%red%' THEN 1 ELSE 0 END AS is_red,
    CASE WHEN LOWER(description) LIKE '%organic%' THEN 1 ELSE 0 END AS is_org,
    LEFT(description, CHARINDEX(' ', description + ' ') - 1) AS first_word,
    RIGHT(description, CHARINDEX(' ', REVERSE(description) + ' ') - 1) AS last_word
FROM sample_products;

```

### Python analytical workflows

- Audit parse success rates and failure cases in the email sample so malformed strings are easy to spot.

- Cross-tab apartment and PO Box flags in the address sample to see whether the rule set overlaps or misses obvious cases.

- Summarize keyword-flag coverage and extracted tokens in the product-description sample as a lightweight QA loop.





## Code Pattern 9: Slope From Pivoted Time Series

### Research question

- How can ZIP-level household counts by relative year be pivoted and then converted into a slope feature that summarizes long-run trend?

- Does the expanded hand-written slope formula agree with the version built from intermediate sums?

### Source-backed commentary

- The chapter shows a pivot-based route to slope because wide year buckets are often already present in customer signatures.

- Both the intermediate-sum form and the fully expanded form are included so the SQL logic stays transparent and testable.

### Code block 1: ZIP-by-relative-year pivot counts

Build the yearly counts that become the inputs to slope calculations.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
)
SELECT
    o.ZipCode,
    COUNT(*) AS cnt,
    DATEDIFF(year, '2009-01-01', params.CutoffDate) AS numyears,
    COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 1 THEN c.HouseholdId END) AS year1,
    COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 2 THEN c.HouseholdId END) AS year2,
    COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 3 THEN c.HouseholdId END) AS year3,
    COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 4 THEN c.HouseholdId END) AS year4,
    COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 5 THEN c.HouseholdId END) AS year5,
    COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 6 THEN c.HouseholdId END) AS year6,
    COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) >= 7 THEN c.HouseholdId END) AS year7
FROM params
CROSS JOIN Orders o
JOIN Customers c
    ON o.CustomerId = c.CustomerId
WHERE o.OrderDate < params.CutoffDate
  AND o.ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]'
GROUP BY o.ZipCode, params.CutoffDate
ORDER BY cnt DESC, o.ZipCode;

```

### Code block 2: Slope from intermediate sums and from the expanded formula

Compute the trend metric two different ways so the notebook can verify that the formulas align numerically.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
zsum AS (
    SELECT
        o.ZipCode,
        COUNT(*) AS cnt,
        DATEDIFF(year, '2009-01-01', params.CutoffDate) AS numyears,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 1 THEN c.HouseholdId END) AS year1,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 2 THEN c.HouseholdId END) AS year2,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 3 THEN c.HouseholdId END) AS year3,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 4 THEN c.HouseholdId END) AS year4,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 5 THEN c.HouseholdId END) AS year5,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 6 THEN c.HouseholdId END) AS year6,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) >= 7 THEN c.HouseholdId END) AS year7
    FROM params
    CROSS JOIN Orders o
    JOIN Customers c
        ON o.CustomerId = c.CustomerId
    WHERE o.OrderDate < params.CutoffDate
      AND o.ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]'
    GROUP BY o.ZipCode, params.CutoffDate
),
calc AS (
    SELECT
        ZipCode,
        cnt,
        numyears,
        year1,
        year2,
        year3,
        year4,
        year5,
        year6,
        year7,
        numyears * 1.0 AS n,
        numyears * (numyears + 1) / 2.0 AS Sx,
        numyears * (numyears + 1) * (2 * numyears + 1) / 6.0 AS Sxx,
        (year7 + year6 + year5 + year4 + year3 + year2 + year1) * 1.0 AS Sy,
        (1.0 * year7 + 2.0 * year6 + 3.0 * year5 + 4.0 * year4 + 5.0 * year3 + 6.0 * year2 + 7.0 * year1) AS Sxy
    FROM zsum
)
SELECT
    ZipCode,
    cnt,
    numyears,
    year1,
    year2,
    year3,
    year4,
    year5,
    year6,
    year7,
    CASE
        WHEN (n * Sxx - Sx * Sx) = 0 THEN NULL
        ELSE (n * Sxy - Sx * Sy) / (n * Sxx - Sx * Sx)
    END AS slope_intermediate,
    (
        numyears * (1.0 * year7 + 2.0 * year6 + 3.0 * year5 + 4.0 * year4 + 5.0 * year3 + 6.0 * year2 + 7.0 * year1)
        - (numyears * (numyears + 1) / 2.0) * (year7 + year6 + year5 + year4 + year3 + year2 + year1)
    ) / NULLIF(
        1.0 * numyears * (numyears * (numyears + 1) * (2 * numyears + 1) / 6.0)
        - POWER(numyears * (numyears + 1) / 2.0, 2),
        0
    ) AS slope_expanded
FROM calc
ORDER BY slope_intermediate DESC, ZipCode;

```

### Python analytical workflows

- Inspect the distribution of pivot-based slopes across ZIP codes and surface the fastest-growing and fastest-declining areas.

- Verify numerically that the intermediate-sum and expanded-form slope calculations agree.

- Relate slope to total activity so extreme trends can be separated from tiny low-volume ZIPs.





## Code Pattern 10: Slope From Regular Time Series Rows

### Research question

- What changes when the time series is represented as one row per ZIP-year rather than as a pivoted wide table?

- Which ZIPs are most sensitive to the choice between pivot-based and row-based slope calculations?

### Source-backed commentary

- The row-based formulation is often easier to extend because it preserves time as data rather than as column names.

- Comparing this slope to the pivot-based version highlights the chapter's warning that missing-year conventions change the estimated trend.

### Code block 1: ZIP-year rows with explicit x and y values

Represent the yearly household counts in long form so a regular time-series slope can be estimated directly from row data.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
)
SELECT
    o.ZipCode,
    DATEDIFF(year, o.OrderDate, params.CutoffDate) AS yearsago,
    DATEDIFF(year, '2009-01-01', params.CutoffDate) AS numyears,
    DATEDIFF(year, '2009-01-01', params.CutoffDate) - DATEDIFF(year, o.OrderDate, params.CutoffDate) AS x,
    COUNT(DISTINCT c.HouseholdId) AS y
FROM params
CROSS JOIN Orders o
JOIN Customers c
    ON o.CustomerId = c.CustomerId
WHERE o.OrderDate < params.CutoffDate
  AND o.ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]'
GROUP BY
    o.ZipCode,
    DATEDIFF(year, o.OrderDate, params.CutoffDate),
    params.CutoffDate
ORDER BY o.ZipCode, yearsago;

```

### Code block 2: Slope from the regular time-series rows

Aggregate the row-based time series into a slope measure using the same least-squares formula but without a pivoted layout.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
zysum AS (
    SELECT
        o.ZipCode,
        DATEDIFF(year, o.OrderDate, params.CutoffDate) AS yearsago,
        DATEDIFF(year, '2009-01-01', params.CutoffDate) AS numyears,
        DATEDIFF(year, '2009-01-01', params.CutoffDate) - DATEDIFF(year, o.OrderDate, params.CutoffDate) AS x,
        COUNT(DISTINCT c.HouseholdId) AS y
    FROM params
    CROSS JOIN Orders o
    JOIN Customers c
        ON o.CustomerId = c.CustomerId
    WHERE o.OrderDate < params.CutoffDate
      AND o.ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]'
    GROUP BY
        o.ZipCode,
        DATEDIFF(year, o.OrderDate, params.CutoffDate),
        params.CutoffDate
)
SELECT
    ZipCode,
    MAX(numyears) AS numyears,
    COUNT(*) * 1.0 AS n,
    SUM(x) AS Sx,
    SUM(x * x) AS Sxx,
    SUM(x * y) AS Sxy,
    SUM(y) AS Sy,
    CASE
        WHEN COUNT(*) = 1 THEN 0
        WHEN COUNT(*) * 1.0 * SUM(x * x) - SUM(x) * SUM(x) = 0 THEN 0
        ELSE (
            COUNT(*) * 1.0 * SUM(x * y) - SUM(x) * SUM(y)
        ) / (
            COUNT(*) * 1.0 * SUM(x * x) - SUM(x) * SUM(x)
        )
    END AS slope_regular
FROM zysum
GROUP BY ZipCode
ORDER BY n DESC, ZipCode;

```

### Python analytical workflows

- Compare row-based slopes to pivot-based slopes so the most missing-data-sensitive ZIP codes become visible.

- Quantify the absolute slope disagreement and inspect where the disagreement is largest.

- Use scatter plots and ranked exception tables to show when two mathematically related formulations still behave differently in practice.





## Code Pattern 11: Weekend Shopper Scores And Prior Shrinkage

### Research question

- How can weekend-order, weekend-unit, and weekend-dollar shares be combined into a weekend-shopper signature score?

- How much should small-sample weekend behavior be shrunk toward the overall prior so a household with one weekend order does not look identical to a household with one hundred?

### Source-backed commentary

- The weekend-shopper metric is a compound odds-like score built from transaction, unit, and dollar shares on weekends.

- The source chapter then argues that raw proportions are unstable for customers with little history and recommends incorporating a prior, which is implemented in Python here.

### Code block 1: Base weekend counts and proportions

Collect the counts needed for both the chapter's raw weekend ratios and the later prior-shrinkage step.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
base AS (
    SELECT
        c.HouseholdId,
        COUNT(*) AS total_orders,
        SUM(CASE WHEN cal.DOW IN ('Sat', 'Sun') THEN 1 ELSE 0 END) AS weekend_order_count,
        SUM(o.NumUnits) AS total_units,
        SUM(CASE WHEN cal.DOW IN ('Sat', 'Sun') THEN o.NumUnits ELSE 0 END) AS weekend_unit_count,
        SUM(CAST(o.TotalPrice AS float)) AS total_dollars,
        SUM(CASE WHEN cal.DOW IN ('Sat', 'Sun') THEN CAST(o.TotalPrice AS float) ELSE 0 END) AS weekend_dollars
    FROM params
    CROSS JOIN Orders o
    JOIN Calendar cal
        ON o.OrderDate = cal.Date
    JOIN Customers c
        ON o.CustomerId = c.CustomerId
    WHERE o.OrderDate < params.CutoffDate
      AND o.NumUnits > 0
      AND o.TotalPrice > 0
    GROUP BY c.HouseholdId
)
SELECT
    HouseholdId,
    total_orders,
    weekend_order_count,
    CAST(weekend_order_count AS float) / NULLIF(total_orders, 0) AS weekend_orders,
    total_units,
    weekend_unit_count,
    CAST(weekend_unit_count AS float) / NULLIF(total_units, 0) AS weekend_units,
    total_dollars,
    weekend_dollars,
    weekend_dollars / NULLIF(total_dollars, 0) AS weekend_dollars_pct
FROM base
ORDER BY HouseholdId;

```

### Code block 2: Compound weekend-shopper score

Apply the chapter's multiplicative odds-style combination of weekend order, unit, and dollar shares.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
base AS (
    SELECT
        c.HouseholdId,
        COUNT(*) AS total_orders,
        SUM(CASE WHEN cal.DOW IN ('Sat', 'Sun') THEN 1 ELSE 0 END) * 1.0 / COUNT(*) AS weekend_orders,
        SUM(CASE WHEN cal.DOW IN ('Sat', 'Sun') THEN o.NumUnits * 1.0 ELSE 0 END) / SUM(o.NumUnits) AS weekend_units,
        SUM(CASE WHEN cal.DOW IN ('Sat', 'Sun') THEN CAST(o.TotalPrice AS float) ELSE 0 END) / SUM(CAST(o.TotalPrice AS float)) AS weekend_dollars_pct
    FROM params
    CROSS JOIN Orders o
    JOIN Calendar cal
        ON o.OrderDate = cal.Date
    JOIN Customers c
        ON o.CustomerId = c.CustomerId
    WHERE o.OrderDate < params.CutoffDate
      AND o.NumUnits > 0
      AND o.TotalPrice > 0
    GROUP BY c.HouseholdId
)
SELECT
    HouseholdId,
    total_orders,
    weekend_orders,
    weekend_units,
    weekend_dollars_pct,
    CASE
        WHEN weekend_orders = 1 OR weekend_units = 1 OR weekend_dollars_pct = 1 THEN 1
        ELSE
            (weekend_orders / NULLIF(1 - weekend_orders, 0)) *
            (weekend_units / NULLIF(1 - weekend_units, 0)) *
            (weekend_dollars_pct / NULLIF(1 - weekend_dollars_pct, 0))
    END AS weekendp
FROM base
ORDER BY HouseholdId;

```

### Python analytical workflows

- Compute the overall weekend-order prior and shrink each household's raw weekend proportion toward that prior using the weighted-average logic from the chapter.

- Compare raw and shrunken scores by transaction count so the notebook makes small-sample instability visible.

- Contrast the shrunken weekend-order estimate with the chapter's compound weekend-shopper score to see where the two rank households differently.





## Code Pattern 12: Declining Usage Diagnostics

### Research question

- Which ZIP codes show signs of recent decline that may not be fully captured by a long-run slope alone?

- How do growth ratios, recent-versus-average indices, and consecutive years of decline complement the slope feature from the earlier patterns?

### Source-backed commentary

- The chapter notes that slope is only one view of decline and can miss recent deterioration when the earlier history was comparatively stable.

- This pattern keeps the same yearly ZIP summary but adds recency-sensitive decline diagnostics that are easier to interpret operationally.

### Code block 1: ZIP-level decline metrics from yearly counts

Add recent-growth, recent-index, and consecutive-decline features on top of the yearly ZIP summary.

```sql

WITH params AS (
    SELECT CAST('2016-01-01' AS date) AS CutoffDate
),
zsum AS (
    SELECT
        o.ZipCode,
        COUNT(*) AS cnt,
        DATEDIFF(year, '2009-01-01', params.CutoffDate) AS numyears,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 1 THEN c.HouseholdId END) AS year1,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 2 THEN c.HouseholdId END) AS year2,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 3 THEN c.HouseholdId END) AS year3,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 4 THEN c.HouseholdId END) AS year4,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 5 THEN c.HouseholdId END) AS year5,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) = 6 THEN c.HouseholdId END) AS year6,
        COUNT(DISTINCT CASE WHEN DATEDIFF(year, o.OrderDate, params.CutoffDate) >= 7 THEN c.HouseholdId END) AS year7
    FROM params
    CROSS JOIN Orders o
    JOIN Customers c
        ON o.CustomerId = c.CustomerId
    WHERE o.OrderDate < params.CutoffDate
      AND o.ZipCode LIKE '[0-9][0-9][0-9][0-9][0-9]'
    GROUP BY o.ZipCode, params.CutoffDate
)
SELECT
    ZipCode,
    cnt,
    numyears,
    year1,
    year2,
    year3,
    year4,
    year5,
    year6,
    year7,
    CAST(year1 AS float) / NULLIF(year2, 0) AS year1_2_growth,
    CASE
        WHEN (
            COALESCE(year1, 0) + COALESCE(year2, 0) + COALESCE(year3, 0) +
            COALESCE(year4, 0) + COALESCE(year5, 0) + COALESCE(year6, 0) +
            COALESCE(year7, 0)
        ) = 0 THEN 1
        ELSE year1 / (
            (
                COALESCE(year1, 0) + COALESCE(year2, 0) + COALESCE(year3, 0) +
                COALESCE(year4, 0) + COALESCE(year5, 0) + COALESCE(year6, 0) +
                COALESCE(year7, 0)
            ) / 7.0
        )
    END AS year1_index,
    COALESCE(
        CASE WHEN numyears < 2 OR year1 >= year2 THEN 0 END,
        CASE WHEN numyears < 3 OR year2 >= year3 THEN 1 END,
        CASE WHEN numyears < 4 OR year3 >= year4 THEN 2 END,
        CASE WHEN numyears < 5 OR year4 >= year5 THEN 3 END,
        CASE WHEN numyears < 6 OR year5 >= year6 THEN 4 END,
        CASE WHEN numyears < 7 OR year6 >= year7 THEN 5 END,
        6
    ) AS years_of_declining_sales
FROM zsum
ORDER BY years_of_declining_sales DESC, year1_index ASC, ZipCode;

```

### Python analytical workflows

- Rank ZIP codes by decline severity and compare those rankings to the earlier slope feature so recent deterioration is easy to spot.

- Study the relationship among `year1_2_growth`, `year1_index`, and `years_of_declining_sales` to see whether they identify the same declining areas.

- Highlight ZIPs where recent decline is strong even when the long-run slope looks only mildly negative.
