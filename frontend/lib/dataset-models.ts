// ==========================================
// Dataset Models & Narrative Configurations
// ==========================================

export interface ColumnDefinition {
  missingPercentage?: number
  originalIssuePercentage?: number
  qualityWarningThreshold?: number
  name: string
  isAiPick: boolean
  reason: string
  dataType: "date" | "category" | "numeric" | "identifier"
}

export interface MetricCard {
  label: string
  value: string
  badge: string
  isWarm?: boolean
}

export interface MetricGroup {
  id: string
  label: string
  columns: string[]
  cards: MetricCard[]
}

export interface TrendPoint {
  x: number // SVG coordinate
  y: number // svg coordinate
  label: string
  val: number
  displayVal: string
  isPeak?: boolean
  isLow?: boolean
  zeroY?: number
  time?: number
}

export interface BarItem {
  name: string
  val: number
  displayVal: string
  isWarm?: boolean
}

export interface DonutSegment {
  name: string
  count?: number
  share: number // e.g. 52
  color: string
  isPrimary?: boolean
  isWarm?: boolean
}

export interface BoxPlotData {
  column: string
  category?: string
  minimum: number
  q1: number
  median: number
  q3: number
  maximum: number
  outliers: number[]
}

export interface HistogramData {
  column: string
  bins: { start: number; end: number; count: number }[]
}

export interface DensityCurveData {
  column: string
  data: { x: number; density: number }[]
}

export interface ScatterChartData {
  xColumn: string
  yColumn: string
  sizeColumn?: string
  trendline?: { slope: number; intercept: number } | null
  points: { x: number; y: number; size?: number }[]
}

export interface StructuredInsight {
  title?: string
  stageLabel?: string
  stage_label?: string
  takeaway?: string
  finding?: string
  highlightMetric?: string
  highlight_metric?: string
  highlightSub?: string
  highlight_sub?: string
  iconType?: "activity" | "layers" | "pie" | "lightbulb"
  icon_type?: "activity" | "layers" | "pie" | "lightbulb"
}

export interface StoryBoardConfig {
  datasetTitle: string
  analysisTitle: string
  chartExplanation?: string
  takeawayMessage?: string
  actionRecommendation?: string
  explanationSource?: string
  primaryChart: string
  altChart: string
  swapRule: string
  metrics: MetricCard[]
  insights: (string | StructuredInsight | any)[]
  trendData?: TrendPoint[]
  trendInterval?: string
  trendCoverageNote?: string
  trendMeasureLabel?: string
  barData?: BarItem[]
  donutData?: DonutSegment[]
  boxPlots?: BoxPlotData[]
  scatterData?: ScatterChartData
  histograms?: HistogramData[]
  densityCurves?: DensityCurveData[]
}

export interface AnalyticalGoalBundle {
  label: string
  hint: string
  columns: string[]
  analysis_type?: string
  visualization_type?: "stacked_proportional_bar"
}

export interface ColumnCombinationInsight {
  analysisMethod: string
  headline: string
  explanation: string
  questionAnswered: string
  suitableCharts: string[]
  columnCount: number
}

export interface DatasetMeta {
  id: string
  backendId?: number // dataset_id in the Flask backend (set for real uploads)
  name: string
  size: string
  type: string
  rowCount: number
  colCount: number
  desc: string
  recommendedAnalysisId: string
  analysisReason: string
  columns: ColumnDefinition[]
  goalBundles?: AnalyticalGoalBundle[]
}

export const DATASET_REGISTRY: Record<string, DatasetMeta> = {}

export function getDashboardStory(
  datasetMeta: DatasetMeta | null,
  analysisTypeId: string,
  confirmedColumns?: string[]
): StoryBoardConfig {
  const fileName = datasetMeta?.name || "Uploaded Dataset"
  const colA = confirmedColumns?.[0] || "Dimension"
  const colB = confirmedColumns?.[1] || "Metric"

  return {
    datasetTitle: `${fileName}`,
    analysisTitle: `Analysis of ${colA}${confirmedColumns && confirmedColumns.length > 1 ? ` & ${colB}` : ""}`,
    chartExplanation: "Analyzing dataset patterns and statistical distributions across verified records.",
    takeawayMessage: "Awaiting execution insights from backend engine.",
    primaryChart: "Line Chart",
    altChart: "Bar Chart",
    swapRule: "Switch chart view to examine alternate perspectives.",
    metrics: [
      { label: "Observed Records", value: `${datasetMeta?.rowCount?.toLocaleString() || "0"} Rows`, badge: "Verified", isWarm: false },
      { label: "Primary Column", value: colA, badge: "Selected", isWarm: true },
      { label: "Secondary Column", value: colB, badge: "Metric", isWarm: false },
    ],
    insights: [],
    trendData: [],
    barData: [],
    donutData: [],
  }
}

// ----------------------------------------------------
// COLUMN COMBINATION EXPLAINER (DYNAMIC ANALYZER)
// ----------------------------------------------------
export function explainColumnCombination(
  allColumns: ColumnDefinition[],
  selectedNames: string[]
): ColumnCombinationInsight {
  if (!selectedNames || selectedNames.length === 0) {
    return {
      analysisMethod: "Awaiting Selection",
      headline: "No Columns Selected",
      explanation: "Please select at least 1 column, or choose one of the suggested analytical goals above.",
      questionAnswered: "Select columns to discover the business insight they uncover.",
      suitableCharts: [],
      columnCount: 0,
    }
  }

  const selectedCols = allColumns.filter((c) => selectedNames.includes(c.name))
  const dateCols = selectedCols.filter((c) => c.dataType === "date")
  const catCols = selectedCols.filter((c) => c.dataType === "category")
  const numCols = selectedCols.filter((c) => c.dataType === "numeric")

  // 1 column selected
  if (selectedCols.length === 1) {
    const col = selectedCols[0]
    if (col.dataType === "numeric") {
      return {
        analysisMethod: "Univariate Distribution & Spread Analysis",
        headline: `Distribution Benchmark: ${col.name}`,
        explanation: `Measures median center, variance spread, standard IQR boundaries, and detects anomalous extremes in ${col.name}.`,
        questionAnswered: `What is the normal benchmark and spread for ${col.name}?`,
        suitableCharts: ["Histogram", "Box Plot", "Density Curve"],
        columnCount: 1,
      }
    }
    if (col.dataType === "category") {
      return {
        analysisMethod: "Frequency & Proportional Share Analysis",
        headline: `Composition & Share: ${col.name}`,
        explanation: `Calculates occurrence volume, dominant segments, and proportional percentage share of the total 100%.`,
        questionAnswered: `Which ${col.name} segments dominate and what is each group's relative share?`,
        suitableCharts: ["Donut Chart", "Frequency Bar Chart", "Stacked Bar"],
        columnCount: 1,
      }
    }
    if (col.dataType === "date") {
      return {
        analysisMethod: "Chronological Occurrence Frequency",
        headline: `Timeline Occurrence: ${col.name}`,
        explanation: `Tracks the frequency of logged events across chronological date intervals.`,
        questionAnswered: `When did recorded events occur and how are they dispersed over time?`,
        suitableCharts: ["Timeline Bar", "Line Chart"],
        columnCount: 1,
      }
    }
    return {
      analysisMethod: "Entity Cardinality Verification",
      headline: `Unique Identifier Count: ${col.name}`,
      explanation: `Checks row-level uniqueness and distinct record counts.`,
      questionAnswered: `How many unique entities exist in this dataset?`,
      suitableCharts: ["Metric Summary Card"],
      columnCount: 1,
    }
  }

  // 2 columns selected
  if (selectedCols.length === 2) {
    if (dateCols.length === 1 && numCols.length === 1) {
      return {
        analysisMethod: "Time-Series & Growth Trajectory Analysis",
        headline: `Growth Trajectory: ${dateCols[0].name} × ${numCols[0].name}`,
        explanation: `Tracks how ${numCols[0].name} progresses across ${dateCols[0].name}, pinpointing growth velocity, acceleration, and peak periods.`,
        questionAnswered: `How is ${numCols[0].name} trending over time and where are the highest surge points?`,
        suitableCharts: ["Line Chart", "Area Chart", "Step Line Chart"],
        columnCount: 2,
      }
    }

    if (catCols.length === 1 && numCols.length === 1) {
      return {
        analysisMethod: "Comparative Segment Ranking",
        headline: `Performance Ranking: ${catCols[0].name} × ${numCols[0].name}`,
        explanation: `Compares and ranks ${numCols[0].name} across distinct ${catCols[0].name} groups to identify top performers and laggards.`,
        questionAnswered: `Which ${catCols[0].name} delivers the highest ${numCols[0].name} and how do tiers compare?`,
        suitableCharts: ["Vertical Bar Chart", "Horizontal Bar Chart", "Lollipop Chart"],
        columnCount: 2,
      }
    }

    if (numCols.length === 2) {
      return {
        analysisMethod: "Bivariate Relationship & Correlation",
        headline: `Metric Dependency: ${numCols[0].name} × ${numCols[1].name}`,
        explanation: `Evaluates mathematical covariance, linear fit, and correlation strength between both continuous metrics.`,
        questionAnswered: `Does an increase in ${numCols[0].name} correlate with higher or lower ${numCols[1].name}?`,
        suitableCharts: ["Scatter Plot with Trendline", "Bubble Chart"],
        columnCount: 2,
      }
    }

    if (catCols.length === 2) {
      return {
        analysisMethod: "Cross-Tabulation Matrix Analysis",
        headline: `Interaction Matrix: ${catCols[0].name} × ${catCols[1].name}`,
        explanation: `Analyzes segment overlap and contingency distributions between two discrete categorical dimensions.`,
        questionAnswered: `How do sub-groups of ${catCols[0].name} distribute across categories of ${catCols[1].name}?`,
        suitableCharts: ["Grouped Bar Chart", "Stacked Bar Chart"],
        columnCount: 2,
      }
    }
  }

  // 3 or more columns selected
  if (catCols.length >= 1 && numCols.length >= 2) {
    const numNames = numCols.map((c) => c.name).join(" & ")
    return {
      analysisMethod: "Multi-Metric Segment Evaluation",
      headline: `Multi-Indicator Comparison: ${catCols[0].name} × (${numNames})`,
      explanation: `Simultaneously evaluates multiple performance indicators across ${catCols[0].name} to contrast volume, monetary return, and unit efficiency.`,
      questionAnswered: `How do ${catCols[0].name} segments balance ${numNames} against each other?`,
      suitableCharts: ["Grouped Bar Chart", "Horizontal Bar Chart", "Scatter Plot"],
      columnCount: selectedCols.length,
    }
  }

  if (dateCols.length >= 1 && catCols.length >= 1 && numCols.length >= 1) {
    return {
      analysisMethod: "Segmented Time-Series Progression",
      headline: `Multi-Tier Trajectory: ${dateCols[0].name} × ${catCols[0].name} × ${numCols[0].name}`,
      explanation: `Tracks ${numCols[0].name} over ${dateCols[0].name} segmented by ${catCols[0].name} for cohort and channel drill-downs.`,
      questionAnswered: `How does each individual ${catCols[0].name} segment perform over time?`,
      suitableCharts: ["Line Chart", "Area Chart", "Grouped Bar Chart"],
      columnCount: selectedCols.length,
    }
  }

  return {
    analysisMethod: "Comprehensive Multi-Dimensional Analysis",
    headline: `Multi-Attribute Exploration (${selectedCols.length} Columns Selected)`,
    explanation: `Combines multiple dimensions and metrics for automated holistic dashboard narration and executive storyboarding.`,
    questionAnswered: `What multi-faceted insights and cross-attribute trends exist across the chosen fields?`,
    suitableCharts: ["Storyboard Dashboard", "Grouped Bar Chart", "Line Chart"],
    columnCount: selectedCols.length,
  }
}
