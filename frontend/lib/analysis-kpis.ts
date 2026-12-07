import type { MetricCard, MetricGroup } from "./dataset-models"

interface NumericSummary {
  count?: number
  mean?: number | null
  median?: number | null
  std?: number | null
  iqr?: number | null
  outlier_count?: number | null
  outlier_pct?: number | null
}

interface CategorySummary {
  value_counts?: Record<string, number>
  top_category?: string | null
  top_count?: number | null
  top_share?: number | null
}

interface ComparisonGroup {
  name?: string
  mean?: number | null
  sum?: number | null
}

interface TrendSummary {
  net_change?: number | null
  pct_change?: number | null
  peak_period?: string
  peak_val?: number | null
  min_period?: string
  min_val?: number | null
}

interface GoalResult {
  goal_id: string
  label: string
  columns: string[]
  analysis_type: string
  result?: Statistics
}

interface Statistics {
  error?: string
  top_contributor?: { category: string; percentage: number }
  data?: { category: string; percentage: number }[]
  comparison?: Record<string, string | number>[]
  value_column?: string
  numerical_summary?: Record<string, NumericSummary>
  categorical_summary?: Record<string, CategorySummary>
  metrics?: Record<string, NumericSummary>
  outliers?: Record<string, NumericSummary>
  grouping_column?: string
  measure_column?: string
  is_temporal?: boolean
  aggregation_method?: "mean" | "sum"
  time_interval?: string
  aggregation_label?: string
  top_group?: ComparisonGroup
  bottom_group?: ComparisonGroup
  gap_value?: number | null
  gap_percent?: number | null
  temporal_trend?: TrendSummary
  correlation?: number | null
  strength?: string | null
  direction?: string | null
  x_column?: string
  y_column?: string
  goal_results?: GoalResult[]
}

interface AnalysisResponse {
  analysis_type?: string
  result?: Statistics
}

function isCalculated(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value)
}

export function displayDecimalPlaces(values: (number | null | undefined)[]): number {
  const sorted = [...new Set(values.filter(isCalculated))].sort((a, b) => a - b)
  let places = 2
  for (let i = 1; i < sorted.length; i++) {
    const gap = sorted[i] - sorted[i - 1]
    places = Math.max(places, -Math.floor(Math.log10(gap) + 1e-10))
  }
  return Math.min(places, 20)
}

export function formatNumber(value: number, minimumPrecision = 2): string {
  if (value === 0) return "0"
  const magnitude = Math.abs(value)
  if (magnitude > 0 && magnitude < 1e-18) return value.toExponential(1)
  const places = magnitude > 0 && magnitude < 0.01 ? 1 - Math.floor(Math.log10(magnitude)) : 2
  return value.toLocaleString("en-US", { maximumFractionDigits: Math.max(places, minimumPrecision) })
}

function addNumberCard(
  cards: MetricCard[],
  label: string,
  value: number | null | undefined,
  badge: string,
  isWarm = false,
  precision = 2
): void {
  if (isCalculated(value)) cards.push({ label, value: formatNumber(value, precision), badge, isWarm })
}

function numericCards(columns: Record<string, NumericSummary>, includeDistribution: boolean): MetricCard[] {
  const cards: MetricCard[] = []
  for (const [column, stats] of Object.entries(columns)) {
    const places = displayDecimalPlaces([stats.mean, stats.median])
    addNumberCard(cards, column + " mean", stats.mean, "Average", false, places)
    addNumberCard(cards, column + " median", stats.median, "Middle value", false, places)
    // A single observation has no sample standard deviation.
    if (isCalculated(stats.count) && stats.count > 1) {
      addNumberCard(cards, column + " standard deviation", stats.std, "Spread")
    }
    if (includeDistribution) {
      addNumberCard(cards, column + " IQR", stats.iqr, "Spread of middle 50%")
      addNumberCard(cards, column + " outlier count", stats.outlier_count, "Unusual values")
    }
  }
  return cards
}

function categoryCards(columns: Record<string, CategorySummary>): MetricCard[] {
  const cards: MetricCard[] = []
  for (const [column, stats] of Object.entries(columns)) {
    if (typeof stats.top_category !== "string" || !isCalculated(stats.top_count) || stats.top_count <= 0) continue
    const count = formatNumber(stats.top_count) + (stats.top_count === 1 ? " row" : " rows")
    const share = isCalculated(stats.top_share) ? " \u00b7 " + formatNumber(stats.top_share) + "%" : ""
    const counts = Object.values(stats.value_counts ?? {})
    const leaders = counts.filter((value) => value === stats.top_count).length
    if (leaders > 1) {
      cards.push({ label: column + " frequency", value: leaders === counts.length ? "All tied" : leaders + " tied for most",
        badge: count + share + " each" })
    } else {
      cards.push({ label: "Most frequent " + column, value: stats.top_category, badge: count + share })
    }
  }
  return cards
}

function comparisonCards(stats: Statistics): MetricCard[] {
  const cards: MetricCard[] = []
  const aggregation = stats.aggregation_method
  const measure = stats.measure_column
  if (!aggregation || !measure) return cards

  const aggregationLabel = stats.aggregation_label || (aggregation === "sum" ? "Total" : "Average")
  const badge = measure.toLowerCase().startsWith(aggregationLabel.toLowerCase() + " ") ? measure : aggregationLabel + " " + measure
  const groupName = stats.grouping_column || "group"
  const topValue = stats.top_group?.[aggregation]
  const bottomValue = stats.bottom_group?.[aggregation]
  const topName = stats.top_group?.name
  const bottomName = stats.bottom_group?.name
  const places = displayDecimalPlaces([topValue, bottomValue])
  const groups = stats.comparison ?? []
  const highest = groups.filter((row) => row[aggregation] === topValue).length
  const lowest = groups.filter((row) => row[aggregation] === bottomValue).length
  if (topValue === bottomValue && isCalculated(topValue) && topName !== bottomName) {
    return [{ label: "Equal " + aggregationLabel.toLowerCase() + " by " + groupName,
      value: formatNumber(topValue, places), badge: badge + " · all groups" }]
  }

  if (typeof topName === "string" && isCalculated(topValue)) {
    cards.push({ label: "Highest " + groupName, value: (highest > 1 ? highest + " tied" : topName) + " (" + formatNumber(topValue, places) + ")", badge, isWarm: true })
  }
  if (typeof bottomName === "string" && bottomName !== topName && isCalculated(bottomValue)) {
    cards.push({ label: "Lowest " + groupName, value: (lowest > 1 ? lowest + " tied" : bottomName) + " (" + formatNumber(bottomValue, places) + ")", badge })
    if (isCalculated(topValue)) {
      const percent = isCalculated(stats.gap_percent) ? formatNumber(stats.gap_percent) + "%" : "Top to bottom"
      addNumberCard(cards, measure + " difference by " + groupName, stats.gap_value, percent)
    }
  }
  return cards
}

function trendCards(stats: Statistics): MetricCard[] {
  const cards: MetricCard[] = []
  const trend = stats.temporal_trend
  const column = stats.measure_column
  const aggregation = stats.aggregation_label
  const measure = column && aggregation && !column.replaceAll("_", " ").toLowerCase().startsWith(aggregation.toLowerCase() + " ")
    ? aggregation + " " + column : column
  if (!measure) return cards
  const interval = stats.time_interval ? stats.time_interval[0].toUpperCase() + stats.time_interval.slice(1) + " " : ""

  if (!trend) {
    const period = stats.top_group?.name
    const value = stats.aggregation_method ? stats.top_group?.[stats.aggregation_method] : undefined
    if (period) addNumberCard(cards, interval + measure + " period value", value, period.replace(/ 00:00:00$/, ""))
    return cards
  }

  const change = isCalculated(trend.pct_change) ? formatNumber(trend.pct_change) + "%" : "Start to finish"
  const places = displayDecimalPlaces([trend.peak_val, trend.min_val])
  addNumberCard(cards, interval + measure + " first-to-last change", trend.net_change, change)
  if (trend.peak_period) {
    addNumberCard(cards, "Peak " + interval.toLowerCase() + measure, trend.peak_val, trend.peak_period.replace(/ 00:00:00$/, ""), true, places)
  }
  if (trend.min_period && trend.min_period !== trend.peak_period) {
    addNumberCard(cards, "Lowest " + interval.toLowerCase() + measure, trend.min_val, trend.min_period.replace(/ 00:00:00$/, ""), false, places)
  }
  return cards
}

function relationshipCards(stats: Statistics): MetricCard[] {
  if (!isCalculated(stats.correlation) || !stats.x_column || !stats.y_column) return []
  const strength = stats.strength ? stats.strength[0].toUpperCase() + stats.strength.slice(1) : ""
  const direction = stats.direction === "neutral" ? "no clear direction" : stats.direction
  const badge = [strength, direction].filter(Boolean).join(" \u00b7 ") || "Pearson r"
  return [{
    label: stats.x_column + " & " + stats.y_column + " correlation",
    value: formatNumber(stats.correlation),
    badge,
  }]
}

function outlierCards(columns: Record<string, NumericSummary>): MetricCard[] {
  const cards: MetricCard[] = []
  for (const [column, stats] of Object.entries(columns)) {
    const badge = isCalculated(stats.outlier_pct) ? formatNumber(stats.outlier_pct) + "% of values" : "Unusual values"
    addNumberCard(cards, column + " outlier count", stats.outlier_count, badge, isCalculated(stats.outlier_count) && stats.outlier_count > 0)
    addNumberCard(cards, column + " IQR", stats.iqr, "Spread of middle 50%")
  }
  return cards
}

export function buildDynamicKpis(response: AnalysisResponse): MetricCard[] {
  const stats = response.result
  if (!stats || stats.error) return []

  switch (response.analysis_type) {
    case "descriptive":
      return [...numericCards(stats.numerical_summary ?? {}, false), ...categoryCards(stats.categorical_summary ?? {})]
    case "distribution":
      return numericCards(stats.metrics ?? {}, true)
    case "comparative":
      return stats.is_temporal || stats.temporal_trend ? trendCards(stats) : comparisonCards(stats)
    case "proportion": {
      const largest = stats.top_contributor
      if (!largest || !isCalculated(largest.percentage)) return []
      const ties = stats.data?.filter((row) => row.percentage === largest.percentage).length ?? 0
      if (ties > 1) {
        return [{ label: "Share of " + (stats.value_column ?? "total"), value: formatNumber(largest.percentage) + "% each",
          badge: ties === stats.data?.length ? "All tied" : ties + " tied for largest" }]
      }
      return [{
        label: `Largest share of ${stats.value_column ?? "total"}`,
        value: `${formatNumber(largest.percentage)}%`,
        badge: largest.category,
        isWarm: true,
      }]
    }
    case "trend":
      return trendCards(stats)
    case "relationship":
      return relationshipCards(stats)
    case "outlier":
      return outlierCards(stats.outliers ?? {})
    default:
      return []
  }
}

export function buildGoalKpis(goals: GoalResult[]): MetricGroup[] {
  return goals.map((goal) => ({
    id: goal.goal_id,
    label: goal.label,
    columns: goal.columns,
    cards: buildDynamicKpis(goal),
  })).filter((group) => group.cards.length > 0)
}

export function buildUnifiedGoalKpis(goals: GoalResult[], includeGroup = false): (MetricCard & { group?: number })[] {
  const seen = new Set<string>()
  return buildGoalKpis(goals).flatMap((group, index) => group.cards.filter((card) => {
    const key = JSON.stringify([[...group.columns].sort(), card.label, card.value])
    if (seen.has(key)) return false
    seen.add(key)
    return true
  }).map((card) => includeGroup ? { ...card, group: index } : card))
}
