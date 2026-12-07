# Verified facts and section-level fallback

These are complete backend display payloads from the live verification. The saved retail run reused session 214 as-is, including monthly grouping, its three selected goals, and the saved Trend option under the Comparative backend type. The original browser response is unavailable. The final local replay used the newest captured retail Gemini response and made no provider request. The five single-analysis live checks used the saved café dataset. Browser access was unavailable.

## Before the change — saved retail narrative

Total Spent reached 55,764.9 in January 2022. "Butchers" had the highest average per record for Total Spent, and "Milk Products" had the lowest. "Butchers" contributed the largest share of Total Spent.

- Total Spent reached a peak: Total Spent reached 55,764.9 in January 2022. The lowest value was 26,975.2 in January 2025.
- Average Total Spent varied by Category, with "Butchers" highest: "Butchers" had the highest average Total Spent at 138.68. "Milk Products" had the lowest at 119.52.
- Total Total Spent was distributed nearly evenly: Butchers accounted for 13.34% of total Total Spent.

Compare the result with and without records where missing "Total Spent" values were filled, if you have the original data, to see how much the result changes.

## Saved retail session 214

- Columns — Total Spent, Transaction Date, Category
- Quick Examples — Total Spent Trends Over Time · Average Total Spent by Category · Category's Share of Total Spent
- Selected analysis ID — `trend`
- Source — Mixed
- Gemini and local processing — 16.47 s
- Validation log — `Gemini explanation validation failed: insight.text: statistical interpretation` / `Gemini explanation validation failed: insight.text: numbers or dates`

### Primary Insight — Total Spent reached a peak

**PEAK VALUE** — 55,764.9 · Statistical Fallback

Total Spent reached 55,764.9 in January 2022. The lowest value was 26,975.2 in January 2025.

**What This Means** · Statistical Fallback

The highest and lowest totals show how much recorded periods can differ. Comparing only the first and last periods can miss that variation.

### Secondary Insight 1 — Average Total Spent varied by Category, with "Butchers" highest

**HIGHEST AVERAGE** — 138.68 · Statistical Fallback

"Butchers" had the highest average Total Spent at 138.68. "Milk Products" had the lowest at 119.52.

**What This Means** · Statistical Fallback

These figures describe the group averages. Individual records can differ within each group.

### Secondary Insight 2 — Distribution of Total Spent by Category

**SHARE OF TOTAL** — 13.34% · Gemini

Across 8 categories, "Butchers" held the largest share of total spent at 13.34%. By contrast, the category with the smallest contribution accounted for 11.61% of total spent. Overall, spending is distributed across categories with a balanced share structure.

**What This Means** · Gemini

"Butchers" accounts for the largest portion of overall spending, even though contributions remain broadly spread.

### Bottom Line · Gemini

Among product categories, "Butchers" recorded the highest average total spent while also holding the largest share of overall total spent. Over the recorded period, monthly total spent dropped from the start in January 2022 to the end in January 2025.

### Suggested Next Step · Gemini

Check whether filling missing values in total spent influenced the trend over transaction date.

## Saved retail session 214 — final validator replay

- Columns — Total Spent, Transaction Date, Category
- Quick Examples — Total Spent Trends Over Time · Average Total Spent by Category · Category's Share of Total Spent
- Selected analysis ID — `trend`
- Source — Gemini
- Local validation time — 0.03 s
- Validation log — No rejection

### Primary Insight — Overall Decline in Monthly Total Spent

**NET CHANGE** — -51.6% · Gemini

Monthly total spent dropped from 55,764.9 in January 2022 to 26,975.2 in January 2025. The highest monthly total spent was 55,764.9, recorded in January 2022. Overall, total spent ended lower at the finish of the measured timeframe than at the beginning.

**What This Means** · Gemini

The overall decrease shows that monthly spending totals ended lower over time than when the period began.

### Secondary Insight 1 — Highest and Lowest Category Average Spent

**HIGHEST AVERAGE** — 138.68 · Gemini

Among product groups, "Butchers" had the highest average total spent per record at 138.68, whereas "Milk Products" had the lowest average at 119.52. The gap between the top and bottom category averages was 19.16. This difference reflects overall spending patterns across 8 distinct categories.

**What This Means** · Gemini

Average total spent per record varies across categories, with "Butchers" leading all groups.

### Secondary Insight 2 — Distribution of Total Spent by Category

**SHARE OF TOTAL** — 13.34% · Gemini

Across 8 categories, "Butchers" held the largest share of total spent at 13.34%. By contrast, the category with the smallest contribution accounted for 11.61% of total spent. Overall, spending is distributed across categories with a balanced share structure.

**What This Means** · Gemini

"Butchers" accounts for the largest portion of overall spending, even though contributions remain broadly spread.

### Bottom Line · Gemini

Among product categories, "Butchers" recorded the highest average total spent while also holding the largest share of overall total spent. Over the recorded period, monthly total spent dropped from the start in January 2022 to the end in January 2025.

### Suggested Next Step · Gemini

Check whether filling missing values in total spent influenced the trend over transaction date.

## Relationship / Correlation

- Columns — Quantity, Price Per Unit
- Quick Examples — None
- Selected analysis ID — `correlation`
- Source — Mixed
- Gemini and local processing — 12.63 s
- Validation log — `Gemini explanation validation failed: insight.text: statistical interpretation`

### Primary Insight — Quantity and Price Per Unit showed little straight-line association

**LINEAR CORRELATION** — r = 0.006 · Statistical Fallback

The correlation between Quantity and Price Per Unit was 0.006.

**What This Means** · Statistical Fallback

Correlation describes a straight-line pattern. Other patterns may still exist, and correlation does not establish cause and effect.

### Bottom Line · Gemini

Analyzing quantity and price per unit reveals how these numerical measures move together across the dataset. Overall, quantity and price per unit show little straight-line association in these records 0.006.

### Suggested Next Step · Gemini

Inspect whether filtering quantity and price per unit by specific product categories clarifies subgroup relationships.

## Distribution & Spread

- Columns — Quantity
- Quick Examples — None
- Selected analysis ID — `desc_numeric`
- Source — Mixed
- Gemini and local processing — 14.16 s
- Validation log — `Gemini next step replaced: unsupported interpretation`

### Primary Insight — Central Tendency and Middle Range

**MIDDLE HALF** — 2 · Gemini

Across all 10,000 records, quantity has an average of 3.03 per record and a median of 3. The middle half of the dataset falls between 2 and 4, covering a range of 2 units. This shows where the core concentration of recorded values sits.

**What This Means** · Gemini

Most recorded values fall within a narrow band around the median rather than spreading widely.

### Secondary Insight 1 — Outlier Detection in Recorded Values

**OUTLIER COUNT** — 0 · Gemini

Out of 10,000 total records, 0 values were flagged as outliers, representing 0%% of the entries. All measured quantities remain within standard bounds. Values can still occur outside the middle half without being flagged as extreme.

**What This Means** · Gemini

The absence of extreme outliers confirms that unusual values do not skew the overall average.

### Bottom Line · Gemini

Examining quantity across all 10,000 records reveals a central cluster with an average of 3.03 and a median of 3. The middle half of the recorded values spans from 2 to 4, showing no flagged outliers.

### Suggested Next Step · Statistical Fallback

Review the smallest and largest "Quantity" values in the original records to see whether they are valid or need correction.

## Temporal / Trend

- Columns — Transaction Date, Total Spent
- Quick Examples — None
- Selected analysis ID — `trend`
- Source — Mixed
- Gemini and local processing — 11.11 s
- Validation log — `Gemini explanation validation failed: insight.meaning: statistical interpretation` / `Gemini next step replaced: a declared column was not mentioned`

### Primary Insight — Start and End Totals Finished Very Close

**SMALL NET CHANGE** — 0.1% · Gemini

From the first period on Jan 1, 2023 to the last on Dec 31, 2023, total spent moved from 177.4 to 177.6. The first and last totals were close across the recorded time frame.

**What This Means** · Statistical Fallback

This compares the first and last periods. The values in between can follow a different pattern.

### Secondary Insight 1 — Highest Recorded Spending Occurred in February

**PEAK VALUE** — 4,500.1 · Gemini

The peak daily total spent was 4,500.1 on Feb 6, 2023. By comparison, the lowest daily total spent was 101.5 on Jul 22, 2023.

**What This Means** · Statistical Fallback

No separate meaning was provided.

### Bottom Line · Gemini

Examining total spent over transaction date reveals that the first and last recorded totals were close, changing from 177.4 on Jan 1, 2023 to 177.6 on Dec 31, 2023. Across the entire period, daily results reached a high of 4,500.1 on Feb 6, 2023.

### Suggested Next Step · Statistical Fallback

Compare neighboring periods in the "Transaction Date" and "Total Spent" chart to see whether large changes occurred once or more than once.

## Comparison

- Columns — Item, Total Spent
- Quick Examples — Average Total Spent by Item
- Selected analysis ID — `comparison`
- Source — Gemini
- Gemini and local processing — 12.34 s
- Validation log — No rejection

### Primary Insight — Salad Shows Highest Average Total Spent

**HIGHEST AVERAGE** — 14.87 · Gemini

Among the 8 item categories, "Salad" recorded the highest average total spent of 14.87. Meanwhile, "Cookie" registered the lowest average total spent at 3.28, creating a large gap of 11.59 across item groups.

**What This Means** · Gemini

Average total spent varies noticeably across item groups in these records, with higher typical amounts measured for salads than for cookies.

### Bottom Line · Gemini

Across 8 item groups, records for "Salad" reached the highest average total spent at 14.87, while records for "Cookie" recorded the lowest average total spent at 3.28.

### Suggested Next Step · Gemini

Compare transaction quantity and price per unit across item groups to see how they relate to the average total spent for "Salad" and "Cookie".

## Category Frequency

- Columns — Item
- Quick Examples — None
- Selected analysis ID — `desc_freq`
- Source — Mixed
- Gemini and local processing — 13.14 s
- Validation log — `Gemini explanation validation failed: summary.text: statistical interpretation` / `Gemini explanation validation failed: insight.meaning: statistical interpretation`

### Primary Insight — Juice Represents the Largest Share of Recorded Entries

**CATEGORY FREQUENCY** — 21.4% · Gemini

Across 10,000 total records, "Juice" is recorded 2,140 times. This accounts for 21.4% of all item entries, with "Coffee" following as the second most frequent entry. This count reflects how often each category label was logged in the dataset.

**What This Means** · Statistical Fallback

Other categories together account for most of the records with a value.

### Bottom Line · Statistical Fallback

Among the recorded categories for Item, "Juice" appeared most often.

### Suggested Next Step · Gemini

Compare Total Spent across Item categories to see how overall spending varies by product.

## Development diagnostics

For local verification with non-sensitive test data, both `FLASK_DEBUG=1` and `EXPLANATION_DEBUG=1` must be set to show redacted rejected clauses and evidence IDs. Routine logs retain rejection reasons. Neither the raw dataset nor provider credentials are needed for these diagnostics.

