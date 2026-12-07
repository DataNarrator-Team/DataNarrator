# Storyboard validation review

These are the complete backend display payloads from the live Gemini tests. The retail test used saved session 215, with the Comparison option, the three selected Quick Examples, and monthly grouping. The other five tests used the saved café data. Time includes Gemini and local processing. The original unredacted browser response was unavailable.

## Retail Comparative session 215

- Columns — Total Spent, Transaction Date, Category
- Selected analysis ID — `comparison`
- Quick Examples — Total Spent Trends Over Time · Average Total Spent by Category · Category's Share of Total Spent
- Source — Gemini
- Generation time — 14.51 seconds
- Exact rejection messages — None

### Primary Insight — Monthly Total Spent Endpoint Change

**NET CHANGE** — -51.6% · Gemini

From January 2022 to January 2025, monthly total spent decreased from 55,764.9 to 26,975.2. The highest monthly total was recorded on January 2022 at 55,764.9.

**What This Means** · Gemini

Total spending per month was lower at the end of the recorded timeframe than at the start.

### Secondary Insight 1 — Average Total Spent by Category

**HIGHEST AVERAGE** — 138.68 · Gemini

Average total spent per record differed by category, led by "Butchers" at 138.68 and lowest for "Milk Products" at 119.52. This resulted in a gap of 19.16 between the highest and lowest group averages.

**What This Means** · Gemini

Individual purchase records in "Butchers" averaged higher amounts than records in "Milk Products".

### Secondary Insight 2 — Category Shares of Total Spent

**SHARE OF TOTAL** — 13.34% · Gemini

Total spent was balanced across all 8 categories, with "Butchers" contributing the largest portion at 13.34%. The lowest category share stood at 11.61%.

**What This Means** · Gemini

No single category dominated overall spending, as shares remained close across groups.

### Bottom Line · Gemini

Among product groups, "Butchers" recorded the highest average total spent per record at 138.68 while holding the largest share of overall total spent at 13.34%. Meanwhile, overall monthly total spent dropped from 55,764.9 on January 2022 to 26,975.2 on January 2025.

### Suggested Next Step · Gemini

Inspect whether filled values in Total Spent influenced the monthly trend over Transaction Date or affected the calculated average and share across Category.

## Distribution & Spread

- Columns — Quantity
- Selected analysis ID — `desc_numeric`
- Quick Examples — None
- Source — Gemini
- Generation time — 11.00 seconds
- Exact rejection messages — None

### Primary Insight — Typical Quantity per Record

**MIDDLE VALUE** — 3 · Gemini

Across 10,000 valid records, the median quantity is 3, while the average quantity per record is 3.03. These measures show that a central transaction typically contains 3 items.

**What This Means** · Gemini

The close match between the median and average shows that typical order sizes cluster symmetrically around 3 items.

### Secondary Insight 1 — Spread of the Middle Half

**MIDDLE HALF** — 2 · Gemini

The middle half of all quantity values sits between 2 and 4. This gives an interquartile range of 2 items across the dataset.

**What This Means** · Gemini

Most recorded orders fall within a compact span of 2 to 4 items.

### Secondary Insight 2 — Absence of Flagged Outliers

**OUTLIER COUNT** — 0 · Gemini

Out of 10,000 total records, 0 were identified as extreme values, representing 0% of the data. All measured quantities remain within standard baseline boundaries.

**What This Means** · Gemini

The absence of extreme values means no unusual order sizes distort the summary statistics.

### Bottom Line · Gemini

Examining the overall quantity across all 10,000 records reveals how purchase amounts are distributed across the dataset. The median quantity sits at 3, which closely aligns with the overall average of 3.03 per record.

### Suggested Next Step · Gemini

Compare quantity across different Item categories to clarify whether specific products are consistently bought in higher amounts per record.

## Relationship / Correlation

- Columns — Quantity, Price Per Unit
- Selected analysis ID — `correlation`
- Quick Examples — None
- Source — Mixed
- Generation time — 11.72 seconds
- Exact rejection messages — `Gemini explanation validation failed: summary.text: statistical interpretation`

### Primary Insight — Negligible Straight-Line Connection Between Quantity and Unit Price

**LINEAR CORRELATION** — r = 0.006 · Gemini

A linear correlation analysis between Quantity and Price Per Unit produces a neutral direction and negligible strength with an r of 0.006 across 10,000 records. Quantity and Price Per Unit show little straight-line association in these records. Higher quantity values occur alongside both higher and lower price per unit values without following a straight-line pattern.

**What This Means** · Gemini

This indicates that higher or lower quantities per record do not systematically align with higher or lower unit prices in this dataset.

### Bottom Line · Statistical Fallback

Quantity and Price Per Unit showed little straight-line association in the records where both had values.

### Suggested Next Step · Gemini

Inspect the relationship between Quantity and Price Per Unit within individual Item categories to check whether specific products display distinct pricing patterns.

## Comparison

- Columns — Item, Total Spent
- Selected analysis ID — `comparison`
- Quick Examples — Average Total Spent by Item
- Source — Mixed
- Generation time — 10.93 seconds
- Exact rejection messages — `Gemini explanation validation failed: insight.text: numbers or dates` / `Gemini next step replaced: analysis type incompatible with declared columns`

### Primary Insight — Average Total Spent varied by Item, with "Salad" highest

**HIGHEST AVERAGE** — 14.87 · Statistical Fallback

"Salad" had the highest average Total Spent at 14.87. "Cookie" had the lowest at 3.28.

**What This Means** · Statistical Fallback

The highest average was 353.4% above the lowest. Group totals also depend on how many records each group has.

### Bottom Line · Gemini

Across 8 item categories, records for "Salad" reached the highest average total spent at 14.87, while records for "Cookie" had the lowest average total spent at 3.28.

### Suggested Next Step · Statistical Fallback

Check how many records are in each group in the "Item" and "Total Spent" comparison to see whether the results represent similar amounts of data.

## Temporal / Trend

- Columns — Transaction Date, Total Spent
- Selected analysis ID — `trend`
- Quick Examples — None
- Source — Mixed
- Generation time — 14.10 seconds
- Exact rejection messages — `Gemini explanation validation failed: summary.text: peak or minimum value/date` / `Gemini explanation validation failed: insight.text: numbers or dates`

### Primary Insight — Total Spent rose from start to finish

**SMALL NET CHANGE** — 0.1% · Statistical Fallback

The net change in Total Spent was 0.2, from 177.4 to 177.6 between Jan 1, 2023 and Dec 31, 2023. That is a 0.1% change. Total Spent reached 4,500.1 on Feb 6, 2023. The lowest value was 101.5 on Jul 22, 2023.

**What This Means** · Statistical Fallback

This compares the first and last periods. The values in between can follow a different pattern.

### Secondary Insight 1 — Daily total spent peaked in early February

**PEAK VALUE** — 4,500.1 · Gemini

The highest recorded daily sum for total spent was 4,500.1, which occurred on Feb 6, 2023. By contrast, the lowest daily total was 101.5, recorded on Jul 22, 2023. These records show that while the start and end totals were close, daily spending experienced distinct highs and lows during the year.

**What This Means** · Gemini

Identifying specific extreme dates clarifies when spending reached its highest and lowest recorded levels.

### Bottom Line · Statistical Fallback

The first and last Total Spent values were close, even though the values between them may differ.

### Suggested Next Step · Gemini

Inspect total spent alongside item and payment method to determine which items or payment methods were involved during the peak on 2023-02-06.

## Category Frequency

- Columns — Item
- Selected analysis ID — `desc_freq`
- Quick Examples — None
- Source — Mixed
- Generation time — 11.15 seconds
- Exact rejection messages — `Gemini explanation validation failed: insight.meaning: statistical interpretation`

### Primary Insight — Juice Leads Category Frequency Across Recorded Entries

**CATEGORY FREQUENCY** — 21.4% · Gemini

Out of 10,000 total records, the item logged most often is "Juice", which represents 2,140 entries or 21.4% of the total count. The second most frequent entry recorded is "Coffee".

**What This Means** · Statistical Fallback

Other categories together account for most of the records with a value.

### Bottom Line · Gemini

Analyzing the item column reveals that "Juice" is the most frequently recorded entry, appearing 2,140 times. This frequency analysis shows how specific product names are distributed across all 10,000 logged transactions.

### Suggested Next Step · Gemini

Compare Total Spent across Item categories to determine whether frequently recorded items also account for higher overall spending.

