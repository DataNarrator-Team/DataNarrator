"use client"

import React, { useState, useEffect, useMemo, useRef } from "react"
import { useRouter } from "next/navigation"
import { projectsApi, type ProjectSnapshot } from "@/lib/projects"
import {
  Sparkles,
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Download,
  Share2,
  RefreshCw,
  Info,
  CheckCircle2,
  Database,
  Layers,
  BookOpen,
  Lightbulb,
  TrendingUp,
  BarChart3,
  PieChart,
  Activity,
  Sliders,
  GitFork,
  Columns3,
  UploadCloud,
  Plus,
  Check,
  Clock,
  FileText,
  Image as ImageIcon,
  ChevronDown,
  Loader2,
  Maximize2,
  X,
} from "lucide-react"
import {
  DatasetMeta,
  MetricCard,
  getDashboardStory,
  TrendPoint,
  BarItem,
  DonutSegment,
  BoxPlotData,
  HistogramData,
  DensityCurveData,
  ScatterChartData,
} from "@/lib/dataset-models"
import { analysisApi, ANALYSIS_TYPE_MAP, ApiError, StoryboardExport } from "@/lib/api"
import { buildUnifiedGoalKpis } from "@/lib/analysis-kpis"
import { applyAnalysisResultToStory, mergeVisualization, CHART_ID_TO_VISUALIZATION } from "@/lib/backend-mappers"
import { ChartWindow, FULL_CHART_WINDOW, findPointIndex, moveChartWindow, revealChartPosition, zoomChartWindow } from "@/lib/chart-window"
import {
  CHART_PALETTES,
  ChartPalette,
  ChartPaletteKey,
  categoryColors,
  getStoredPalette,
} from "@/lib/chart-palettes"


// Helper to map quick goal to compatible analysis type
function mapGoalToAnalysisType(goalLabel: string): "trend" | "comparison" | "desc_freq" | "correlation" {
  const lower = goalLabel.toLowerCase()
  if (lower.includes("growth") || lower.includes("time") || lower.includes("trend") || lower.includes("churn over time")) return "trend"
  if (lower.includes("product") || lower.includes("plan") || (lower.includes("channel") && !lower.includes("margin"))) return "comparison"
  if (lower.includes("leave") || lower.includes("why") || lower.includes("margin")) return "desc_freq"
  if (lower.includes("spend") || lower.includes("vs") || lower.includes("deal")) return "correlation"
  return "comparison"
}

// 1. Top Navigation Bar
function TopNavigation({
  datasetName,
  rowCount,
  onBack,
  backendExport,
  reportPending,
  pngExporting,
  onDownloadCharts,
  palette,
}: {
  datasetName?: string
  rowCount?: number
  onBack: () => void
  onNewProject?: () => void
  backendExport?: StoryboardExport | null
  reportPending: boolean
  pngExporting: boolean
  onDownloadCharts: () => void
  palette: ChartPalette
}) {
  const [exportOpen, setExportOpen] = useState(false)
  const [isExporting, setIsExporting] = useState(false)
  const [toastMessage, setToastMessage] = useState<string | null>(null)
  const dropdownRef = React.useRef<HTMLDivElement>(null)

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setExportOpen(false)
      }
    }
    if (exportOpen) {
      document.addEventListener("mousedown", handleClickOutside)
    }
    return () => {
      document.removeEventListener("mousedown", handleClickOutside)
    }
  }, [exportOpen])

  useEffect(() => {
    if (!toastMessage) return
    const timer = setTimeout(() => setToastMessage(null), 3500)
    return () => clearTimeout(timer)
  }, [toastMessage])

  async function exportPdf() {
    setExportOpen(false)
    if (!backendExport || reportPending || pngExporting) return
    const cleanName = (datasetName || "DataNarrator").replace(/\.[^/.]+$/, "")
    const { primary, secondary, donutColors } = palette
    const exportData = { ...backendExport, palette: { primary, secondary, series: donutColors } }
    setIsExporting(true)
    try {
      await analysisApi.exportPdf(exportData, cleanName + "-report.pdf")
      setToastMessage("PDF downloaded successfully.")
    } catch (error) {
      setToastMessage(error instanceof Error ? error.message : "Export failed.")
    } finally {
      setIsExporting(false)
    }
  }

  return (
    <div className="flex flex-wrap items-center justify-between border-b border-slate-100 dark:border-zinc-800 pb-5 mb-6 gap-3 relative z-50">
      <div className="flex items-center gap-2.5 flex-wrap">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200 dark:border-zinc-700 text-xs font-semibold text-slate-600 dark:text-zinc-300 hover:bg-slate-50 dark:hover:bg-zinc-800 cursor-pointer transition-colors"
        >
          <ArrowLeft className="size-3.5" />
          <span>Back to Analytical Approach</span>
        </button>

        {datasetName && (
          <div className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200/80 dark:border-zinc-700 bg-slate-50/80 dark:bg-zinc-800/80 px-3 py-1.5 text-xs font-medium text-slate-700 dark:text-zinc-300 shadow-2xs">
            <Database className="size-3.5 text-[#4a7ff7]" />
            <span className="font-semibold text-slate-800 dark:text-zinc-100">{datasetName}</span>
            {rowCount && (
              <span className="text-[11px] text-slate-400 dark:text-zinc-500">({rowCount.toLocaleString()} rows)</span>
            )}
          </div>
        )}
      </div>

      <div className="relative" ref={dropdownRef}>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation()
            setExportOpen((prev) => !prev)
          }}
          aria-expanded={exportOpen}
          aria-haspopup="true"
          disabled={!backendExport || isExporting || pngExporting}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#4a7ff7] hover:bg-[#3870ec] text-white text-xs font-semibold shadow-sm cursor-pointer transition-all active:scale-[0.98] disabled:opacity-50"
        >
          <Download className="size-3.5" />
          <span>{isExporting || pngExporting ? "Exporting…" : "Export"}</span>
          <ChevronDown className={`size-3.5 transition-transform duration-200 ${exportOpen ? "rotate-180" : ""}`} />
        </button>

        {exportOpen && (
          <div
            role="menu"
            onClick={(e) => e.stopPropagation()}
            className="absolute right-0 top-full mt-2 w-72 rounded-2xl border border-slate-200/90 dark:border-zinc-700 bg-white dark:bg-zinc-900 p-2 shadow-2xl shadow-slate-900/20 dark:shadow-black/60 z-50 animate-in fade-in zoom-in-95 duration-150"
          >
            <div className="px-3 py-2 border-b border-slate-100 dark:border-zinc-800 mb-1.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-zinc-500">
                Choose Export Format
              </p>
            </div>

            {/* Option 1: PDF Document */}
            <button
              type="button"
              role="menuitem"
              disabled={reportPending}
              onClick={exportPdf}
              className="w-full flex items-center justify-between gap-3 px-3 py-2.5 rounded-xl text-left hover:bg-slate-50 dark:hover:bg-zinc-800/80 cursor-pointer transition-colors group"
            >
              <div className="flex items-center gap-2.5">
                <div className="size-8 rounded-lg bg-red-50 dark:bg-red-950/40 text-red-600 dark:text-red-400 flex items-center justify-center shrink-0 group-hover:scale-105 transition-transform">
                  <FileText className="size-4" />
                </div>
                <div>
                  <div className="text-xs font-semibold text-slate-800 dark:text-zinc-100 group-hover:text-[#4a7ff7] dark:group-hover:text-blue-400 transition-colors">
                    PDF Document
                  </div>
                  <div className="text-[11px] text-slate-400 dark:text-zinc-500">
                    {reportPending ? "Waiting for the explanation" : "Full Storyboard report"}
                  </div>
                </div>
              </div>
              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-red-50 dark:bg-red-950/50 text-red-600 dark:text-red-400 uppercase">
                .pdf
              </span>
            </button>

            {/* Option 2: PNG Image */}
            <button
              type="button"
              role="menuitem"
              disabled={pngExporting}
              onClick={() => {
                setExportOpen(false)
                onDownloadCharts()
              }}
              className="w-full flex items-center justify-between gap-3 px-3 py-2.5 rounded-xl text-left hover:bg-slate-50 dark:hover:bg-zinc-800/80 cursor-pointer transition-colors group mt-1"
            >
              <div className="flex items-center gap-2.5">
                <div className="size-8 rounded-lg bg-blue-50 dark:bg-blue-950/40 text-blue-600 dark:text-blue-400 flex items-center justify-center shrink-0 group-hover:scale-105 transition-transform">
                  <ImageIcon className="size-4" />
                </div>
                <div>
                  <div className="text-xs font-semibold text-slate-800 dark:text-zinc-100 group-hover:text-[#4a7ff7] dark:group-hover:text-blue-400 transition-colors">
                    Download All Charts
                  </div>
                  <div className="text-[11px] text-slate-400 dark:text-zinc-500">
                    One high-resolution image
                  </div>
                </div>
              </div>
              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-blue-50 dark:bg-blue-950/50 text-blue-600 dark:text-blue-400 uppercase">
                .png
              </span>
            </button>
          </div>
        )}

        {toastMessage && (
          <div className="fixed bottom-6 right-6 z-50 flex items-center gap-2.5 px-4 py-3 rounded-xl bg-slate-900 text-white text-xs font-medium shadow-2xl animate-in slide-in-from-bottom-2 duration-200 border border-slate-800">
            <Check className="size-4 text-emerald-400 shrink-0" />
            <span>{toastMessage}</span>
          </div>
        )}
      </div>
    </div>
  )
}

function simplifyMetricLabel(label: string): string {
  const map: Record<string, string> = {
    "Active Cohort MRR": "Monthly Revenue",
    "Day-90 Churn Cliff": "Biggest Drop Month",
    "Top Tier Retention": "Most Loyal Plan",
    "Average Customer LTV": "Average Customer Spend",
    "Stabilized Retention": "Loyal Users Rate",
    "Primary Cancellation Reason": "Top Cancellation Reason",
    "Product Feature Gaps": "Missing Features Reported",
    "Recoverable Churn Rate": "Users You Can Win Back",
    "Median Monthly Fee": "Typical Monthly Charge",
    "Average Account Charge": "Average Customer Bill",
    "Top-Tier Account Range": "Enterprise Account Size",
    "Total Conversions Logged": "Total Customers Acquired",
    "Peak Acquisition Month": "Best Sales Month",
    "Blended Program ROAS": "Return on Ad Spend (ROAS)",
  }
  return map[label] || label
}

function simplifyMetricBadge(badge: string): string {
  const map: Record<string, string> = {
    "+8.6% MoM": "+8.6% Growth",
    "Critical Drop": "Needs Attention",
    "Benchmark": "Highest Loyalty",
    "Healthy Benchmark": "Loyal Users",
    "42% Churn": "42% Leave",
    "44% Share": "Top Reason (44%)",
    "Roadmap Priority": "Important",
    "High Opportunity": "Can Be Saved",
  }
  return map[badge] || badge
}

// 2. High-Level KPI & Summary Metrics Row
function StatsCardsRow({
  metrics,
  palette,
  isLoading,
}: {
  metrics: MetricCard[]
  palette?: ChartPalette
  isLoading?: boolean
}) {
  const pColor = palette?.primary || "#4a7ff7"
  const sColor = palette?.secondary || "#e99842"
  const tColor = palette?.textHighlight || "#b86b1c"

  if (isLoading) {
    return (
      <div className="grid gap-3 mb-5 grid-cols-2 md:grid-cols-4">
        {[1, 2, 3, 4].map((i) => (
          <div
            key={i}
            className="rounded-2xl border border-slate-200/80 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-3.5 shadow-2xs animate-pulse"
          >
            <div className="flex items-center justify-between mb-2">
              <div className="h-3 w-20 rounded bg-slate-200 dark:bg-zinc-700" />
              <div className="h-4 w-12 rounded-full bg-slate-100 dark:bg-zinc-800" />
            </div>
            <div className="h-6 w-28 rounded bg-slate-200 dark:bg-zinc-700 mt-1" />
          </div>
        ))}
      </div>
    )
  }

  if (metrics.length === 0) return null

  const columnCounts = [2, 3, 4].map((limit) =>
    Math.ceil(metrics.length / Math.ceil(metrics.length / limit))
  )
  const [smallColumns, mediumColumns, wideColumns] = columnCounts

  return (
    <div className="@container mb-5">
      <div
        className="storyboard-kpi-grid mx-auto grid auto-rows-fr gap-3"
        style={{
          "--small-tracks": smallColumns * 2,
          "--medium-tracks": mediumColumns * 2,
          "--wide-tracks": wideColumns * 2,
        } as React.CSSProperties}
      >
        {metrics.map((m, index) => {
          // Each card spans two tracks so the last row can start on a half-column.
          const [smallStart, mediumStart, wideStart] = columnCounts.map((columns) => {
            const remainder = metrics.length % columns
            return remainder && index === metrics.length - remainder ? columns - remainder + 1 : "auto"
          })
          return (
            <div
              key={index}
              style={{
                "--small-start": smallStart,
                "--medium-start": mediumStart,
                "--wide-start": wideStart,
                borderColor: m.isWarm ? `${sColor}55` : undefined,
              } as React.CSSProperties}
              className={`min-w-0 rounded-2xl border p-3.5 shadow-2xs transition-all ${
                m.isWarm
                  ? "border-[#e99842]/40 bg-gradient-to-br from-white via-orange-50/20 to-amber-50/40 dark:from-zinc-900 dark:via-orange-950/20 dark:to-amber-950/20"
                  : "border-slate-200/80 dark:border-zinc-800 bg-white dark:bg-zinc-900"
              }`}
            >
              <div className="mb-1.5 flex flex-wrap items-center justify-between gap-1">
                <span className="min-w-0 break-words text-[11px] font-semibold text-slate-400 dark:text-zinc-500">
                  {simplifyMetricLabel(m.label)}
                </span>
                <span
                  className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[9px] font-bold shrink-0"
                  style={{
                    backgroundColor: m.isWarm ? (palette?.lightShade || "rgba(233, 152, 66, 0.2)") : `${pColor}18`,
                    color: m.isWarm ? tColor : pColor,
                  }}
                >
                  {simplifyMetricBadge(m.badge)}
                </span>
              </div>
              <p className="wrap-anywhere text-lg font-bold text-slate-800 dark:text-zinc-100 tracking-tight">
                {m.value}
              </p>
            </div>
          )
        })}
      </div>
    </div>
  )
}

// Matrix of compatible visualization options mapped to analytical approaches
export interface CompatibleChartOption {
  id: string
  title: string
  icon: React.ComponentType<{ className?: string }>
  badge?: string
  ruleDescription: string
}

export const COMPATIBLE_CHARTS_BY_ANALYSIS: Record<string, CompatibleChartOption[]> = {
  trend: [
    {
      id: "line",
      title: "Line Chart",
      icon: TrendingUp,
      badge: "AI Pick",
      ruleDescription: "Standard visual hierarchy for tracking rate of change, peaks, and period-over-period timeline progression.",
    },
    {
      id: "area",
      title: "Area Chart",
      icon: Activity,
      badge: "Cumulative Volume",
      ruleDescription: "Fills the space beneath the trendline to highlight cumulative volume magnitude over time.",
    },
    {
      id: "stepline",
      title: "Step Line",
      icon: TrendingUp,
      badge: "Milestones",
      ruleDescription: "Connects points with horizontal and vertical steps to highlight discrete cohort shifts and plateaus.",
    },
  ],
  comparison: [
    {
      id: "vertical_bar",
      title: "Vertical Bar",
      icon: BarChart3,
      badge: "AI Pick",
      ruleDescription: "Standard analytical convention for ranking discrete categories and contrasting heights clearly.",
    },
    {
      id: "horizontal_bar",
      title: "Horizontal Bar",
      icon: Columns3,
      badge: "Long Labels",
      ruleDescription: "Horizontal bar layout making lengthy category titles easily readable without truncation.",
    },
    {
      id: "lollipop",
      title: "Lollipop Chart",
      icon: Sliders,
      badge: "Minimalist",
      ruleDescription: "Slender stems with focal endpoint markers reducing visual ink while highlighting benchmarks.",
    },
    {
      id: "stacked",
      title: "Proportional Bar",
      icon: BarChart3,
      badge: "Share",
      ruleDescription: "Shows each category?s percentage contribution to the total.",
    },
  ],
  desc_freq: [
    {
      id: "donut",
      title: "Donut Chart",
      icon: PieChart,
      badge: "AI Pick",
      ruleDescription: "Circular ring visualizing relative market share and percentage breakdown of 100%.",
    },
    {
      id: "pie",
      title: "Pie Chart",
      icon: PieChart,
      badge: "Proportion",
      ruleDescription: "Classic circular wedge slice breakdown showing proportion of total 100%.",
    },
    {
      id: "bar",
      title: "Frequency Bar",
      icon: BarChart3,
      badge: "Counts",
      ruleDescription: "Straightforward bar heights representing exact occurrence counts across groups.",
    },
  ],
  desc_numeric: [
    {
      id: "histogram",
      title: "Histogram",
      icon: BarChart3,
      badge: "AI Pick",
      ruleDescription: "Groups numeric values into equal-width intervals to show their spread and shape.",
    },
    {
      id: "box",
      title: "Box Plot",
      icon: Sliders,
      badge: "IQR Spread",
      ruleDescription: "Five-number summary (Min, Q1, Median, Q3, Max) with detected statistical outliers.",
    },
    {
      id: "density",
      title: "Density Curve",
      icon: Activity,
      badge: "Probability Curve",
      ruleDescription: "Smooth continuous probability density curve modeling values without discrete bin lines.",
    },
  ],
  correlation: [
    {
      id: "scatter",
      title: "Scatter Plot",
      icon: GitFork,
      badge: "AI Pick",
      ruleDescription: "Plots two continuous variables with an overlaid linear regression trend fit line.",
    },
    {
      id: "bubble",
      title: "Bubble Chart",
      icon: PieChart,
      badge: "3D Magnitude",
      ruleDescription: "Encodes a third numeric variable into the bubble diameter radius.",
    },
  ],
}

// 3. Radio Button Switcher for Compatible Charts
function VisualizationSwitcher({
  compatibleOptions,
  activeChartId,
  onSelectChart,
  palette,
}: {
  compatibleOptions: CompatibleChartOption[]
  activeChartId: string
  onSelectChart: (chartId: string) => void
  palette?: ChartPalette
}) {
  if (!compatibleOptions || compatibleOptions.length <= 1) return null

  return (
    <div className="mb-4 flex flex-col sm:flex-row items-center justify-between gap-3 rounded-2xl border border-slate-200/80 dark:border-zinc-700 bg-white/90 dark:bg-[#252831] p-3 shadow-2xs backdrop-blur-sm">
      <div className="flex items-center gap-2 px-1 text-xs font-bold text-slate-700 dark:text-zinc-200">
        <Sliders className="size-4" style={{ color: palette?.primary || "#4a7ff7" }} />
        <span>Visualization Type:</span>
      </div>

      <div className="flex flex-wrap items-center justify-center gap-2 w-full sm:w-auto" role="radiogroup">
        {compatibleOptions.map((opt) => {
          const Icon = opt.icon
          const isSelected = activeChartId === opt.id
          return (
            <button
              key={opt.id}
              type="button"
              role="radio"
              aria-checked={isSelected}
              onClick={() => onSelectChart(opt.id)}
              style={isSelected ? { backgroundColor: palette?.primary || "#4a7ff7" } : undefined}
              className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-xl text-xs font-semibold transition-all cursor-pointer select-none ${
                isSelected
                  ? "text-white shadow-sm font-bold ring-2 ring-offset-1 ring-[#4a7ff7]/40 scale-[1.02]"
                  : "bg-slate-50 dark:bg-zinc-800 text-slate-600 dark:text-zinc-300 hover:bg-slate-100 dark:hover:bg-zinc-700 hover:text-slate-900 dark:hover:text-zinc-100 border border-slate-200/60 dark:border-zinc-700"
              }`}
              title={`Select ${opt.title}`}
            >
              {/* Radio Button Circular Indicator */}
              <div
                className={`size-3.5 rounded-full flex items-center justify-center border transition-all ${
                  isSelected
                    ? "border-white bg-white/20"
                    : "border-slate-300 dark:border-zinc-600 bg-white dark:bg-zinc-800"
                }`}
              >
                {isSelected && (
                  <div className="size-1.5 rounded-full bg-white shadow-xs" />
                )}
              </div>

              <Icon className={`size-3.5 ${isSelected ? "text-white" : "text-slate-400"}`} />
              <span>{opt.title}</span>

              {opt.badge && (
                <span
                  className={`text-[9px] px-1.5 py-0.5 rounded-full font-bold ${
                    isSelected
                      ? "bg-white/20 text-white"
                      : "bg-slate-200/70 dark:bg-zinc-700 text-slate-500 dark:text-zinc-400"
                  }`}
                >
                  {opt.badge}
                </span>
              )}
            </button>
          )
        })}
      </div>
    </div>
  )
}

// 4.1 Line, Area, and Step Line Visualization Graphic
function LineAreaGraphic({
  isArea,
  isStep,
  points,
  palette,
  interval,
  measureLabel,
  view,
  onViewChange,
}: {
  isArea: boolean
  isStep?: boolean
  points?: TrendPoint[]
  palette?: ChartPalette
  interval?: string
  measureLabel?: string
  view?: ChartWindow
  onViewChange?: (view: ChartWindow) => void
}) {
  const gradientId = React.useId()
  const clipId = React.useId()
  const [inspectedIndex, setInspectedIndex] = useState<number | null>(null)
  const pColor = palette?.primary || "#4a7ff7"
  const sColor = palette?.secondary || "#e99842"
  const gradStart = palette?.gradient.start || "#e99842"
  const gradEnd = palette?.gradient.end || "#4a7ff7"

  if (!points?.length) return <ChartDataUnavailable />

  const startX = 50 + 400 * (view?.start ?? 0)
  const endX = view ? startX + 400 * view.width : 450
  const startIndex = view ? findPointIndex(points, startX - 1e-8) : 0
  const endIndex = view ? findPointIndex(points, endX + 1e-8) : points.length
  const visiblePoints = points.slice(startIndex, endIndex)
  // Adjacent points let the actual line continue to the edge of the plot.
  const linePoints = visiblePoints.length ? points.slice(Math.max(0, startIndex - 1), endIndex + 1) : []
  const toX = (point: TrendPoint) => view ? 50 + (point.x - startX) / view.width : point.x
  const first = visiblePoints[0]
  const last = visiblePoints[visiblePoints.length - 1]
  const zeroY = points[0].zeroY ?? 170
  const path = linePoints.map((point, index) => {
    const x = toX(point)
    if (index === 0) return ["M", x, point.y].join(" ")
    return isStep ? ["H", x, "V", point.y].join(" ") : ["L", x, point.y].join(" ")
  }).join(" ")
  const area = linePoints.length ? [path, "L", toX(linePoints[linePoints.length - 1]), zeroY, "L", toX(linePoints[0]), zeroY, "Z"].join(" ") : ""
  const markers = visiblePoints.filter((point) => point === first || point === last || point.isPeak || point.isLow)
  const multipleYears = points[0].label.slice(0, 4) !== points[points.length - 1].label.slice(0, 4)
  const dateFormat = new Intl.DateTimeFormat(undefined, interval === "yearly"
    ? { year: "numeric", timeZone: "UTC" }
    : { month: "short", year: multipleYears || interval === "monthly" ? "numeric" : undefined,
        day: interval === "monthly" ? undefined : "numeric", timeZone: "UTC" })
  const ticks: TrendPoint[] = first ? [first] : []
  for (const point of visiblePoints) {
    if (toX(point) - toX(ticks[ticks.length - 1]) >= 100 && toX(last) - toX(point) >= 100) ticks.push(point)
  }
  if (first !== last && toX(last) - toX(ticks[ticks.length - 1]) >= 75) ticks.push(last)
  const selected = inspectedIndex !== null && inspectedIndex >= startIndex && inspectedIndex < endIndex
    ? points[inspectedIndex]
    : null

  function inspectAtPointer(event: React.PointerEvent<SVGRectElement>) {
    const matrix = event.currentTarget.getScreenCTM()
    if (!matrix || !visiblePoints.length) return
    const local = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse())
    const dataX = startX + (local.x - 50) * (view?.width ?? 1)
    const right = findPointIndex(visiblePoints, dataX)
    const before = visiblePoints[Math.max(0, right - 1)]
    const after = visiblePoints[right]
    const closest = after && Math.abs(after.x - dataX) < Math.abs(before.x - dataX) ? right : Math.max(0, right - 1)
    setInspectedIndex(startIndex + closest)
  }

  function navigatePoint(event: React.KeyboardEvent<SVGSVGElement>) {
    if (!view || !points?.length || (event.key !== "ArrowLeft" && event.key !== "ArrowRight")) return
    event.preventDefault()
    const direction = event.key === "ArrowRight" ? 1 : -1
    const next = inspectedIndex === null
      ? Math.min(startIndex, points.length - 1)
      : Math.max(0, Math.min(inspectedIndex + direction, points.length - 1))
    setInspectedIndex(next)
    const nextView = revealChartPosition(view, (points[next].x - 50) / 400)
    if (nextView !== view) onViewChange?.(nextView)
  }

  return (
    <>
    <svg role="img" aria-label={measureLabel ? measureLabel + " over time" : "Trend chart"}
      aria-keyshortcuts={view ? "ArrowLeft ArrowRight" : undefined} tabIndex={view ? 0 : undefined}
      onKeyDown={view ? navigatePoint : undefined}
      viewBox="0 0 500 210" className="w-full h-44 sm:h-48 overflow-visible focus-visible:outline-2 focus-visible:outline-purple-500">
      <defs><clipPath id={clipId}><rect x="50" y="28" width="400" height="150" /></clipPath></defs>
      {measureLabel && <text x="50" y="16" fontSize="11" className="fill-slate-600 dark:fill-zinc-300">{measureLabel}</text>}
      {[35, 80, 125, 170].map((y) => (
        <line key={y} x1="50" y1={y} x2="450" y2={y} stroke="currentColor" className="text-slate-100 dark:text-zinc-800" strokeDasharray="3 3" />
      ))}
      <line x1="50" y1={zeroY} x2="450" y2={zeroY} stroke="currentColor" className="text-slate-300 dark:text-zinc-600" />
      <text x="43" y={zeroY + 3} textAnchor="end" fontSize="9" fill="currentColor">0</text>
      {markers.filter((point) => (point.isPeak || point.isLow) && point.val !== 0 && Math.abs(point.y - zeroY) >= 12).map((point) => (
        <text key={point.label} x="43" y={point.y + 3} textAnchor="end" fontSize="9" fill="currentColor">{point.displayVal}</text>
      ))}

      {isArea && (
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={gradStart} stopOpacity="0.28" />
            <stop offset="100%" stopColor={gradEnd} stopOpacity="0.04" />
          </linearGradient>
        </defs>
      )}
      <g clipPath={`url(#${clipId})`}>
        {isArea && <path d={area} fill={"url(#" + gradientId + ")"} />}
        <path d={path} fill="none" stroke={pColor} strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinecap="round" strokeLinejoin="round" />
      </g>

      {markers.map((point) => (
        <g key={point.label}>
          <title>{point.label + " \u00b7 " + point.displayVal}</title>
          <circle cx={toX(point)} cy={point.y} r={point.isPeak ? 4 : 3} className="fill-white dark:fill-zinc-900" stroke={point.isPeak ? sColor : pColor} strokeWidth="2" vectorEffect="non-scaling-stroke" />
        </g>
      ))}
      {ticks.map((point) => (
        <text key={point.label} x={toX(point)} y="198" textAnchor={first === last ? "middle" : point === first ? "start" : point === last ? "end" : "middle"}
          fontSize="10" className="fill-slate-500 dark:fill-zinc-400">
          {point.time === undefined ? point.label : dateFormat.format(point.time)}
        </text>
      ))}
      {selected && (
        <g pointerEvents="none">
          <line x1={toX(selected)} x2={toX(selected)} y1="28" y2="178" stroke="currentColor"
            className="text-slate-400 dark:text-zinc-500" strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />
          <circle cx={toX(selected)} cy={selected.y} r="4" fill={sColor} />
        </g>
      )}
      {view && <rect x="50" y="28" width="400" height="150" fill="transparent" className="cursor-crosshair"
        onPointerEnter={(event) => {
          if (event.pointerType === "touch") return
          event.currentTarget.ownerSVGElement?.focus()
          inspectAtPointer(event)
        }}
        onPointerMove={(event) => { if (event.pointerType !== "touch") inspectAtPointer(event) }}
        onPointerDown={(event) => {
          event.currentTarget.ownerSVGElement?.focus()
          inspectAtPointer(event)
        }} />}
    </svg>
    {view && <p className="min-h-5 text-center text-xs text-slate-600 dark:text-zinc-300">
      {visiblePoints.length === 0 ? "No observations in this range." : selected
        ? [interval && interval !== "daily" ? "Period starting " + selected.label : selected.label, measureLabel, String(selected.val)].filter(Boolean).join(" · ")
        : "Hover, tap, or use the Left and Right arrow keys to inspect a value."}
    </p>}
    </>
  )
}

function ChartDataUnavailable() {
  return <p className="text-xs text-slate-500 dark:text-zinc-400">No valid data to display for this chart.</p>
}

function BarGraphic({
  isHorizontal,
  isLollipop = false,
  bars,
  palette,
  expanded = false,
}: {
  isHorizontal: boolean
  isLollipop?: boolean
  bars?: BarItem[]
  palette?: ChartPalette
  expanded?: boolean
}) {
  if (!bars?.length) return <ChartDataUnavailable />

  const primary = palette?.primary || "#4a7ff7"
  const secondary = palette?.secondary || "#e99842"
  const min = Math.min(0, ...bars.map((bar) => bar.val))
  const max = Math.max(0, ...bars.map((bar) => bar.val))
  const position = (value: number) => max === min ? 0 : (value - min) / (max - min)
  const zero = position(0)

  if (isHorizontal) {
    return (
      <div className={"w-full max-w-lg space-y-2 py-1" + (!expanded && bars.length > 6 ? " max-h-48 overflow-y-auto" : "")}>
        {bars.map((bar) => {
          const end = position(bar.val)
          return (
            <div key={bar.name} title={bar.name + ": " + bar.val} className="text-xs">
              <div className="mb-1 flex justify-between gap-3 font-semibold text-slate-700 dark:text-zinc-300">
                <span className="min-w-0 truncate">{bar.name}</span><span className="shrink-0 font-mono">{bar.displayVal}</span>
              </div>
              <div className="relative h-3 rounded-full bg-slate-100 dark:bg-zinc-800">
                <div className="absolute inset-y-0 rounded-full" style={{ left: Math.min(zero, end) * 100 + "%", width: Math.abs(end - zero) * 100 + "%", backgroundColor: bar.isWarm ? secondary : primary }} />
                <div aria-label="Zero baseline" className="absolute inset-y-0 border-l border-slate-500" style={{ left: zero * 100 + "%" }} />
              </div>
            </div>
          )
        })}
      </div>
    )
  }

  const baseline = 164 - zero * 130
  const plotWidth = Math.max(390, bars.length * 60)
  const slot = plotWidth / bars.length
  const labelLimit = bars.length >= 5 ? 10 : 16
  return (
    <div className={"w-full" + (!expanded && bars.length > 6 ? " overflow-x-auto" : "")}>
    <svg viewBox={`0 0 ${plotWidth + 70} 210`} className="w-full h-44 sm:h-48 overflow-visible"
      style={bars.length > 6 ? { minWidth: plotWidth + 70 } : undefined}>
      <line x1="35" y1={baseline} x2={35 + plotWidth} y2={baseline} stroke="currentColor" className="text-slate-400 dark:text-zinc-500" />
      <text x="29" y={baseline + 3} textAnchor="end" fontSize="9" fill="currentColor">0</text>
      {bars.map((bar, index) => {
        const x = 35 + (index + 0.5) * slot
        const y = 164 - position(bar.val) * 130
        const color = bar.isWarm ? secondary : primary
        return (
          <g key={bar.name}>
            <title>{bar.name + ": " + bar.val}</title>
            {isLollipop ? (
              <>
                <line x1={x} x2={x} y1={baseline} y2={y} stroke={color} strokeWidth="2.5" />
                <circle cx={x} cy={y} r="6" fill={color} />
              </>
            ) : (
              <rect x={x - slot * 0.28} y={Math.min(baseline, y)} width={slot * 0.56} height={Math.abs(baseline - y)} rx="5" fill={color} />
            )}
            <text x={x} y={y + (bar.val < 0 ? 14 : -9)} textAnchor="middle" fontSize="10" fontWeight="bold" className="fill-slate-700 dark:fill-zinc-200">{bar.displayVal}</text>
            <text x={x} y="195" textAnchor="middle" fontSize="10" fontWeight="600" className="fill-slate-500 dark:fill-zinc-400">
              {bar.name.length > labelLimit ? bar.name.slice(0, labelLimit - 1) + "\u2026" : bar.name}
            </text>
          </g>
        )
      })}
    </svg>
    </div>
  )
}

function ProportionGraphic({
  chart,
  segments,
  palette,
  zoom,
}: {
  chart: string
  segments?: DonutSegment[]
  palette?: ChartPalette
  zoom?: number
}) {
  if (!segments?.length) return <ChartDataUnavailable />

  const colors = categoryColors(palette?.donutColors || CHART_PALETTES.warm.donutColors, segments.length)
  const stacked = chart === "stacked"
  const donut = chart === "donut"
  const primaryShare = segments[0].share
  const formatShare = (share: number) =>
    share > 0 && share < 0.01 ? "<0.01%" : share.toLocaleString(undefined, { maximumFractionDigits: 2 }) + "%"
  const segmentLabel = (segment: DonutSegment) =>
    zoom && segment.count !== undefined
      ? `${segment.name} (${segment.count.toLocaleString()} · ${formatShare(segment.share)})`
      : `${segment.name} (${formatShare(segment.share)})`
  let offset = 0

  return (
    <div className={"flex w-full items-center justify-center gap-4 py-3 " + (stacked ? "flex-col" : "flex-col sm:flex-row")}>
      {stacked ? (
        <div className="flex h-5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-zinc-800">
          {segments.map((segment, index) => (
            <div key={index} title={segment.name + " " + formatShare(segment.share)} style={{ flex: "0 0 " + segment.share + "%", backgroundColor: colors[index % colors.length] }} />
          ))}
        </div>
      ) : (
        <svg viewBox="0 0 160 160" className="size-40 shrink-0"
          style={zoom ? { width: `min(${65 * zoom}vw, ${320 * zoom}px)`, height: "auto" } : undefined}>
          {segments.map((segment, index) => {
            const start = offset
            offset += segment.share
            const color = colors[index % colors.length]
            if (segment.share === 0) return null
            if (donut || segment.share === 100) {
              return (
                <circle key={index} cx="80" cy="80" r="54" pathLength="100"
                  fill={donut ? "none" : color} stroke={donut ? color : undefined} strokeWidth="20"
                  strokeDasharray={segment.share + " " + (100 - segment.share)}
                  strokeDashoffset={-start} transform="rotate(-90 80 80)">
                  <title>{segment.name + " \u00b7 " + formatShare(segment.share)}</title>
                </circle>
              )
            }

            const startAngle = start * Math.PI / 50 - Math.PI / 2
            const endAngle = offset * Math.PI / 50 - Math.PI / 2
            const path = ["M", 80, 80, "L", 80 + 65 * Math.cos(startAngle), 80 + 65 * Math.sin(startAngle),
              "A", 65, 65, 0, segment.share > 50 ? 1 : 0, 1,
              80 + 65 * Math.cos(endAngle), 80 + 65 * Math.sin(endAngle), "Z"].join(" ")
            return <path key={index} d={path} fill={color}><title>{segment.name + " \u00b7 " + formatShare(segment.share)}</title></path>
          })}
          {donut && <text x="80" y="85" textAnchor="middle" fontSize="16" fontWeight="bold" className="fill-slate-800 dark:fill-zinc-100">{formatShare(primaryShare)}</text>}
        </svg>
      )}
      <ul className={"space-y-2 text-xs " + (zoom ? "min-w-0 wrap-anywhere" : "max-h-36 overflow-y-auto")}>
        {segments.map((segment, index) => (
          <li key={index} className="flex items-center gap-2 font-semibold text-slate-700 dark:text-zinc-200">
            <span className="size-3 shrink-0 rounded-full" style={{ backgroundColor: colors[index % colors.length] }} />
            {segmentLabel(segment)}
          </li>
        ))}
      </ul>
    </div>
  )
}

// 4.3.3 Scatter and Bubble Chart Graphic
function ScatterGraphic({
  isBubble,
  palette,
  data,
  view,
}: {
  isBubble?: boolean
  palette?: ChartPalette
  data?: ScatterChartData
  view?: ChartWindow
}) {
  const [selectedPoint, setSelectedPoint] = useState<ScatterChartData["points"][number] | null>(null)
  if (!data?.points?.length || (isBubble && !data.sizeColumn)) {
    return <p className="px-4 text-center text-xs text-slate-500 dark:text-zinc-400">No valid observations to display.</p>
  }

  const primary = palette?.primary || "#4a7ff7"
  const accent = palette?.secondary || "#e99842"
  const { points, xColumn, yColumn, sizeColumn } = data
  const left = 66
  const right = 425
  const top = 25
  const bottom = 163

  let minX = points[0].x
  let maxX = minX
  let minY = points[0].y
  let maxY = minY
  let maxSize = 0
  for (const point of points) {
    minX = Math.min(minX, point.x)
    maxX = Math.max(maxX, point.x)
    minY = Math.min(minY, point.y)
    maxY = Math.max(maxY, point.y)
    maxSize = Math.max(maxSize, point.size ?? 0)
  }

  let fittedStart: number | undefined
  let fittedEnd: number | undefined
  if (!isBubble && data.trendline) {
    const { slope, intercept } = data.trendline
    const start = slope * minX + intercept
    const end = slope * maxX + intercept
    if (Number.isFinite(start) && Number.isFinite(end)) {
      fittedStart = start
      fittedEnd = end
      minY = Math.min(minY, start, end)
      maxY = Math.max(maxY, start, end)
    }
  }

  const viewMin = view && view.start > 0 ? minX + (maxX - minX) * view.start : minX
  const viewMax = view && view.start + view.width < 1 ? minX + (maxX - minX) * (view.start + view.width) : maxX
  const visiblePoints = view ? points.filter((point) => point.x >= viewMin && point.x <= viewMax) : points
  const toX = (value: number) => viewMin === viewMax ? (left + right) / 2 : left + (value - viewMin) / (viewMax - viewMin) * (right - left)
  const toY = (value: number) => minY === maxY ? (top + bottom) / 2 : bottom - (value - minY) / (maxY - minY) * (bottom - top)
  const xTicks = viewMin === viewMax ? [viewMin] : [viewMin, viewMin / 2 + viewMax / 2, viewMax]
  const yTicks = minY === maxY ? [minY] : [minY, minY / 2 + maxY / 2, maxY]
  const pointRadius = visiblePoints.length >= 2000 ? 1.3 : visiblePoints.length >= 300 ? 2.5 : 4.5
  const pointOpacity = visiblePoints.length >= 2000 ? 0.24 : visiblePoints.length >= 300 ? 0.48 : 0.85
  const label = isBubble ? `Bubble chart of ${xColumn} and ${yColumn}, sized by ${sizeColumn}` : `Scatter plot of ${xColumn} and ${yColumn}`
  const selected = selectedPoint && selectedPoint.x >= viewMin && selectedPoint.x <= viewMax ? selectedPoint : null

  return (
    <>
    <svg role="img" aria-label={label} viewBox="0 0 460 210" className="h-44 w-full text-slate-600 dark:text-zinc-300 sm:h-48">
      <path d="M 48 12 V 178 H 445" fill="none" stroke="currentColor" className="text-slate-300 dark:text-zinc-600" />
      {visiblePoints.map((point, index) => {
        const size = point.size ?? 0
        // Circle area is proportional to size, so the radius uses its square root.
        const radius = isBubble ? (maxSize > 0 ? 14 * Math.sqrt(size / maxSize) : 0) : pointRadius
        if (radius === 0) return null

        return (
          <circle key={index} cx={toX(point.x)} cy={toY(point.y)} r={radius} fill={primary} fillOpacity={isBubble ? 0.7 : pointOpacity}
            onClick={view ? () => setSelectedPoint(point) : undefined}>
            <title>{`${xColumn}: ${point.x}\n${yColumn}: ${point.y}${isBubble ? `\n${sizeColumn}: ${size}` : ""}`}</title>
          </circle>
        )
      })}
      {fittedStart !== undefined && fittedEnd !== undefined && data.trendline && (
        <line x1={toX(viewMin)} x2={toX(viewMax)}
          y1={toY(data.trendline.slope * viewMin + data.trendline.intercept)} y2={toY(data.trendline.slope * viewMax + data.trendline.intercept)}
          stroke={accent} strokeWidth="2" strokeDasharray="5 5" vectorEffect="non-scaling-stroke" pointerEvents="none" />
      )}
      {xTicks.map((value) => (
        <text key={value} x={toX(value)} y="190" textAnchor="middle" fontSize="9" fill="currentColor">{chartNumberLabel(value)}</text>
      ))}
      {yTicks.map((value) => (
        <text key={value} x="44" y={toY(value) + 3} textAnchor="end" fontSize="9" fill="currentColor">{chartNumberLabel(value)}</text>
      ))}
      <text x="248" y="205" textAnchor="middle" fontSize="11" fontWeight="600" fill="currentColor">{xColumn}</text>
      <text x="13" y="95" transform="rotate(-90 13 95)" textAnchor="middle" fontSize="11" fontWeight="600" fill="currentColor">{yColumn}</text>
      {isBubble && (
        <text x="248" y={maxSize === 0 ? 99 : 13} textAnchor="middle" fontSize="9" fill="currentColor">
          {maxSize === 0 ? `All valid ${sizeColumn} values are zero.` : `Bubble area: ${sizeColumn} (zero sizes are invisible)`}
        </text>
      )}
    </svg>
    {view && <p className="min-h-5 text-center text-xs text-slate-600 dark:text-zinc-300">
      {visiblePoints.length === 0 ? "No observations in this range." : selected
        ? `${xColumn}: ${selected.x} · ${yColumn}: ${selected.y}`
        : "Hover or tap a point to inspect its values."}
    </p>}
    </>
  )
}

// 4.4 Distribution chart graphics
function chartNumberLabel(value: number): string {
  // Keep axis labels compact. The tooltips show the exact backend values.
  return String(Number(value.toPrecision(5)))
}

function HistogramGraphic({ histogram, palette }: { histogram: HistogramData; palette?: ChartPalette }) {
  const { column, bins } = histogram
  const left = 48
  const right = 436
  const top = 16
  const bottom = 125
  const firstBoundary = bins[0].start
  const lastBoundary = bins[bins.length - 1].end
  const boundaries = [firstBoundary, ...bins.map((bin) => bin.end)]
  const maxCount = Math.max(1, ...bins.map((bin) => bin.count))
  const totalCount = bins.reduce((total, bin) => total + bin.count, 0)
  const toX = (value: number) => left + (value - firstBoundary) / (lastBoundary - firstBoundary) * (right - left)
  const primary = palette?.primary || "#4a7ff7"

  return (
    <svg role="img" aria-label={`Histogram of ${column}, ${totalCount} observations`} viewBox="0 0 460 174" className="h-44 w-full text-slate-600 dark:text-zinc-300 sm:h-48">
      <path d={`M ${left} ${top} V ${bottom} H ${right}`} fill="none" stroke="currentColor" className="text-slate-300 dark:text-zinc-600" />
      <text x="13" y="72" transform="rotate(-90 13 72)" textAnchor="middle" fontSize="10" fill="currentColor">Frequency</text>
      <text x={left - 5} y={top + 3} textAnchor="end" fontSize="9" fill="currentColor">{maxCount}</text>
      <text x={left - 5} y={bottom + 3} textAnchor="end" fontSize="9" fill="currentColor">0</text>
      {bins.map((bin, index) => {
        const x = toX(bin.start)
        const height = bin.count / maxCount * (bottom - top)
        const width = toX(bin.end) - x
        return (
          <g key={`${bin.start}-${bin.end}`}>
            <title>{`[${bin.start}, ${bin.end}${index === bins.length - 1 ? "]" : ")"}: ${bin.count} observations`}</title>
            <rect x={x} y={bottom - height} width={width} height={height} fill={primary} fillOpacity="0.75" stroke={primary} strokeWidth="0.5" />
            <text x={x + width / 2} y={bottom - height - 3} textAnchor="middle" fontSize="9" fill="currentColor">{bin.count}</text>
          </g>
        )
      })}
      {boundaries.map((value, index) => (
        <text key={index} x={toX(value)} y={138 + (index % 2) * 10} textAnchor="middle" fontSize="8" fill="currentColor">
          {chartNumberLabel(value)}
        </text>
      ))}
      <text x="242" y="168" textAnchor="middle" fontSize="11" fontWeight="600" fill="currentColor">{column}</text>
    </svg>
  )
}

function BoxPlotGraphic({ box, palette }: { box: BoxPlotData; palette?: ChartPalette }) {
  const primary = palette?.primary || "#4a7ff7"
  const accent = palette?.secondary || "#e99842"
  const label = box.category ? `${box.column} (${box.category})` : box.column
  let minimum = box.minimum
  let maximum = box.maximum
  for (const outlier of box.outliers) {
    minimum = Math.min(minimum, outlier)
    maximum = Math.max(maximum, outlier)
  }
  const toX = (value: number) => minimum === maximum ? 230 : 40 + (value - minimum) / (maximum - minimum) * 380
  const values = [
    { label: "Lower whisker", value: box.minimum },
    { label: "Q1", value: box.q1 },
    { label: "Median", value: box.median },
    { label: "Q3", value: box.q3 },
    { label: "Upper whisker", value: box.maximum },
  ]

  return (
    <svg role="img" aria-label={`Box plot of ${label}, ${box.outliers.length} outliers`} viewBox="0 0 460 174" className="h-44 w-full text-slate-600 dark:text-zinc-300 sm:h-48">
      <text x="230" y="25" textAnchor="middle" fontSize="11" fontWeight="600" fill="currentColor">{label}</text>
      <line x1={toX(box.minimum)} x2={toX(box.maximum)} y1="77" y2="77" stroke="currentColor" strokeDasharray="4 4" />
      {[box.minimum, box.maximum].map((value, index) => (
        <line key={index} x1={toX(value)} x2={toX(value)} y1="61" y2="93" stroke="currentColor" strokeWidth="2" />
      ))}
      <rect x={toX(box.q1)} y="52" width={toX(box.q3) - toX(box.q1)} height="50" rx="5" fill={primary} fillOpacity="0.12" stroke={primary} strokeWidth="2" />
      <line x1={toX(box.median)} x2={toX(box.median)} y1="52" y2="102" stroke={accent} strokeWidth="3.5" />
      {box.outliers.map((value, index) => (
        <circle key={index} cx={toX(value)} cy="77" r="4" fill={accent}>
          <title>{`Outlier: ${value}`}</title>
        </circle>
      ))}
      {values.map(({ label, value }, index) => (
        <text key={label} x={54 + index * 88} y="130" textAnchor="middle" fontSize="10" fill="currentColor">
          <title>{`${label}: ${value}`}</title>
          {label}
          <tspan x={54 + index * 88} dy="14" fontWeight="600">{chartNumberLabel(value)}</tspan>
        </text>
      ))}
      <text x="230" y="164" textAnchor="middle" fontSize="9" fill="currentColor">{box.outliers.length} outliers</text>
    </svg>
  )
}

function DensityCurveGraphic({ curve, palette }: { curve: DensityCurveData; palette?: ChartPalette }) {
  const { column, data } = curve
  const left = 48
  const right = 436
  const top = 16
  const bottom = 132
  const minX = data[0].x
  const maxX = data[data.length - 1].x
  const maxDensity = Math.max(...data.map((point) => point.density))
  const primary = palette?.primary || "#4a7ff7"

  if (minX === maxX || maxDensity <= 0) {
    return <p className="p-4 text-center text-xs text-slate-500 dark:text-zinc-400">A density curve is unavailable for {column}.</p>
  }

  const points = data.map(({ x, density }) => {
    const plotX = left + (x - minX) / (maxX - minX) * (right - left)
    const plotY = bottom - density / maxDensity * (bottom - top)
    return `${plotX},${plotY}`
  }).join(" ")

  return (
    <svg role="img" aria-label={`Density curve of ${column}`} viewBox="0 0 460 174" className="h-44 w-full text-slate-600 dark:text-zinc-300 sm:h-48">
      <path d={`M ${left} ${top} V ${bottom} H ${right}`} fill="none" stroke="currentColor" className="text-slate-300 dark:text-zinc-600" />
      <polygon points={`${left},${bottom} ${points} ${right},${bottom}`} fill={primary} fillOpacity="0.18" />
      <polyline points={points} fill="none" stroke={primary} strokeWidth="2.5" strokeLinejoin="round" />
      {data.map(({ x, density }) => {
        const plotX = left + (x - minX) / (maxX - minX) * (right - left)
        return (
          <circle key={x} cx={plotX} cy={bottom - density / maxDensity * (bottom - top)} r="4" fill="transparent">
            <title>{`${column}: ${x} · Estimated density: ${density}`}</title>
          </circle>
        )
      })}
      <text x="13" y="74" transform="rotate(-90 13 74)" textAnchor="middle" fontSize="10" fill="currentColor">Density</text>
      <text x={left - 5} y={top + 3} textAnchor="end" fontSize="8" fill="currentColor">{chartNumberLabel(maxDensity)}</text>
      <text x={left - 5} y={bottom + 3} textAnchor="end" fontSize="9" fill="currentColor">0</text>
      <text x={left} y="146" textAnchor="middle" fontSize="9" fill="currentColor">{chartNumberLabel(minX)}</text>
      <text x={right} y="146" textAnchor="middle" fontSize="9" fill="currentColor">{chartNumberLabel(maxX)}</text>
      <text x="242" y="168" textAnchor="middle" fontSize="11" fontWeight="600" fill="currentColor">{column}</text>
    </svg>
  )
}

function DistributionCharts({
  activeChartId,
  storyConfig,
  palette,
}: {
  activeChartId: string
  storyConfig: ReturnType<typeof getDashboardStory>
  palette?: ChartPalette
}) {
  const histograms = storyConfig.histograms?.filter((histogram) => histogram.bins.length > 0) || []
  const boxes = storyConfig.boxPlots || []
  const curves = storyConfig.densityCurves?.filter((curve) => curve.data.length >= 2) || []

  let charts: React.ReactNode[] = []
  let emptyMessage = "No valid numeric data to display."
  if (activeChartId === "histogram") {
    charts = histograms.map((histogram) => <HistogramGraphic key={histogram.column} histogram={histogram} palette={palette} />)
  } else if (activeChartId === "box") {
    charts = boxes.map((box) => <BoxPlotGraphic key={`${box.column}-${box.category ?? ""}`} box={box} palette={palette} />)
  } else if (activeChartId === "density") {
    charts = curves.map((curve) => <DensityCurveGraphic key={curve.column} curve={curve} palette={palette} />)
    emptyMessage = "A density curve needs at least two different numeric values."
  }

  if (!charts.length) {
    return <p className="px-4 text-center text-xs text-slate-500 dark:text-zinc-400">{emptyMessage}</p>
  }
  return <div className="h-full w-full overflow-y-auto">{charts}</div>
}

// 4.0 Standalone Compact Chart Canvas
const ChartCanvas = React.memo(function ChartCanvas({
  analysisTypeId,
  activeChartId,
  storyConfig,
  palette,
  view,
  onViewChange,
  categoryZoom,
}: {
  analysisTypeId: string
  activeChartId: string
  storyConfig: ReturnType<typeof getDashboardStory>
  palette?: ChartPalette
  view?: ChartWindow
  onViewChange?: (view: ChartWindow) => void
  categoryZoom?: number
}) {
  return (
    <div className="flex flex-col items-center justify-center min-h-44 w-full">
      {analysisTypeId === "trend" && (
        <LineAreaGraphic
          isArea={activeChartId === "area"}
          isStep={activeChartId === "stepline"}
          points={storyConfig.trendData}
          palette={palette}
          interval={storyConfig.trendInterval}
          measureLabel={storyConfig.trendMeasureLabel}
          view={view}
          onViewChange={onViewChange}
        />
      )}

      {analysisTypeId === "trend" && storyConfig.trendCoverageNote && (
        <p className="mt-2 text-xs text-slate-600 dark:text-zinc-300">{storyConfig.trendCoverageNote}</p>
      )}

      {(activeChartId === "stacked" || activeChartId === "pie" || activeChartId === "donut") && (
        <ProportionGraphic chart={activeChartId} segments={storyConfig.donutData} palette={palette} zoom={categoryZoom} />
      )}

      {((analysisTypeId === "comparison" && activeChartId !== "stacked") || activeChartId === "bar") && (
        <BarGraphic
          isHorizontal={activeChartId === "horizontal_bar"}
          isLollipop={activeChartId === "lollipop"}
          bars={storyConfig.barData}
          palette={palette}
          expanded={categoryZoom !== undefined}
        />
      )}

      {analysisTypeId === "desc_numeric" && (
        <DistributionCharts activeChartId={activeChartId} storyConfig={storyConfig} palette={palette} />
      )}

      {analysisTypeId === "correlation" && (
        <ScatterGraphic isBubble={activeChartId === "bubble"} palette={palette} data={storyConfig.scatterData} view={view} />
      )}
    </div>
  )
})

function ExpandedChartView(props: React.ComponentProps<typeof ChartCanvas>) {
  const [view, setView] = useState(FULL_CHART_WINDOW)
  const viewportRef = useRef<HTMLDivElement>(null)
  const [overflow, setOverflow] = useState({ horizontal: false, vertical: false })
  const { storyConfig, analysisTypeId, activeChartId } = props
  const trend = analysisTypeId === "trend" ? storyConfig.trendData : undefined
  const points = storyConfig.scatterData?.points
  const scatter = activeChartId === "scatter" || (activeChartId === "bubble" && (points?.length ?? 0) > 30)
    ? points : undefined
  const count = trend?.length ?? scatter?.length ?? 0
  const canPan = count > 2 && (trend ? trend[0].x !== trend[count - 1].x : !!scatter?.some((point) => point.x !== scatter[0].x))
  const bars = ["vertical_bar", "horizontal_bar", "lollipop", "bar"].includes(activeChartId) ? storyConfig.barData : undefined
  const segments = ["pie", "donut", "stacked"].includes(activeChartId) ? storyConfig.donutData : undefined
  const crowdedCategories = (bars?.length ?? 0) > 6 || (segments?.length ?? 0) > 5
  const minimumWidth = crowdedCategories ? 0.25 : Math.max(1 / 2048, 2 / Math.max(count, 2))
  const controlStyle = "rounded-md border border-slate-200 px-3 py-1.5 text-xs font-semibold hover:bg-slate-100 disabled:opacity-40 dark:border-zinc-600 dark:hover:bg-zinc-700"

  useEffect(() => {
    const viewport = viewportRef.current
    if (!viewport || !viewport.firstElementChild) return
    const updateOverflow = () => setOverflow({
      horizontal: viewport.scrollWidth > viewport.clientWidth + 1,
      vertical: viewport.scrollHeight > viewport.clientHeight + 1,
    })
    const observer = new ResizeObserver(updateOverflow)
    observer.observe(viewport)
    observer.observe(viewport.firstElementChild)
    updateOverflow()
    return () => observer.disconnect()
  }, [crowdedCategories])

  function panCategories(x: number, y: number) {
    const viewport = viewportRef.current
    if (viewport) viewport.scrollBy({ left: x * viewport.clientWidth / 2, top: y * viewport.clientHeight / 2 })
  }

  return (
    <>
      {(canPan || crowdedCategories) && (
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <button type="button" className={controlStyle} disabled={view.width <= minimumWidth}
            onClick={() => setView((current) => zoomChartWindow(current, 0.5, minimumWidth))}>Zoom In</button>
          <button type="button" className={controlStyle} disabled={view.width === 1}
            onClick={() => setView((current) => zoomChartWindow(current, 2, minimumWidth))}>Zoom Out</button>
          <button type="button" className={controlStyle} disabled={view.width === 1}
            onClick={() => {
              setView(FULL_CHART_WINDOW)
              viewportRef.current?.scrollTo(0, 0)
            }}>Reset Zoom</button>
          {crowdedCategories && overflow.horizontal && (
            <>
              <button type="button" className={controlStyle} aria-label="Pan left" onClick={() => panCategories(-1, 0)}><ArrowLeft className="size-4" /></button>
              <button type="button" className={controlStyle} aria-label="Pan right" onClick={() => panCategories(1, 0)}><ArrowRight className="size-4" /></button>
            </>
          )}
          {crowdedCategories && overflow.vertical && (
            <>
              <button type="button" className={controlStyle} aria-label="Pan up" onClick={() => panCategories(0, -1)}><ArrowUp className="size-4" /></button>
              <button type="button" className={controlStyle} aria-label="Pan down" onClick={() => panCategories(0, 1)}><ArrowDown className="size-4" /></button>
            </>
          )}
          {canPan && view.width < 1 && (
            <>
              <button type="button" className={controlStyle} aria-label="Pan left" disabled={view.start === 0}
                onClick={() => setView(moveChartWindow(view, view.start - view.width / 2))}><ArrowLeft className="size-4" /></button>
              <button type="button" className={controlStyle} aria-label="Pan right" disabled={view.start >= 1 - view.width}
                onClick={() => setView(moveChartWindow(view, view.start + view.width / 2))}><ArrowRight className="size-4" /></button>
              <label className="flex min-w-36 flex-1 items-center gap-2 text-xs text-slate-600 dark:text-zinc-300">
                Pan horizontally
                <input className="min-w-16 flex-1 accent-purple-600" type="range" min={0} max={1000}
                  value={Math.round(1000 * view.start / (1 - view.width))}
                  onChange={(event) => setView(moveChartWindow(view, event.target.valueAsNumber / 1000 * (1 - view.width)))} />
              </label>
            </>
          )}
        </div>
      )}
      {crowdedCategories ? (
        <div ref={viewportRef} tabIndex={0} aria-label="Scrollable chart" role="region" className="max-h-[60vh] overflow-auto">
          <div className="[&_.max-w-lg]:max-w-none [&_svg]:h-auto!" style={{ width: `${100 / view.width}%` }}>
            <ChartCanvas {...props} categoryZoom={1 / view.width} />
          </div>
        </div>
      ) : (
        <div className="[&_.max-w-lg]:max-w-none [&_svg]:h-auto! [&_svg]:max-h-[60vh] [&_svg.size-40]:w-[min(65vw,320px)]">
          <ChartCanvas {...props} view={trend || scatter ? view : undefined} onViewChange={trend ? setView : undefined} />
        </div>
      )}
      {!!bars?.length && (
        <details className="mt-3 border-t border-slate-200 pt-2 text-sm dark:border-zinc-700">
          <summary className="cursor-pointer font-medium">View category values</summary>
          <dl className="mt-2 space-y-1">
            {bars.map((bar) => (
              <div key={bar.name} className="flex justify-between gap-4">
                <dt className="min-w-0 break-words">{bar.name}</dt>
                <dd className="shrink-0 font-mono">{bar.val}</dd>
              </div>
            ))}
          </dl>
        </details>
      )}
    </>
  )
}

// 4.5 Main Chart Canvas Container
function ChartContainer({
  analysisTypeId,
  activeChartId,
  activeTitle,
  storyConfig,
  palette,
}: {
  analysisTypeId: string
  activeChartId: string
  activeTitle: string
  storyConfig: ReturnType<typeof getDashboardStory>
  palette?: ChartPalette
}) {
  const pColor = palette?.primary || "#4a7ff7"
  const sColor = palette?.secondary || "#e99842"

  return (
    <div className="rounded-2xl border border-slate-200/80 dark:border-zinc-700 bg-white dark:bg-[#22252c] p-4.5 shadow-2xs flex flex-col justify-between">
      <div className="mb-3 flex flex-wrap items-center justify-between border-b border-slate-100 dark:border-zinc-700/60 pb-2.5 gap-2">
        <div className="flex items-center gap-2">
          <span className="size-2 rounded-full" style={{ backgroundColor: sColor }} />
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-zinc-300">
            Active: <span style={{ color: pColor }}>{activeTitle}</span>
          </h3>
        </div>

        <div className="flex items-center gap-3 text-[10px] font-semibold text-slate-500 dark:text-zinc-400">
          <span className="flex items-center gap-1">
            <span className="size-2 rounded-full" style={{ backgroundColor: pColor }} /> Primary
          </span>
          <span className="flex items-center gap-1">
            <span className="size-2 rounded-full" style={{ backgroundColor: sColor }} /> Peak
          </span>
        </div>
      </div>

      <div className="flex-1 flex items-center justify-center">
        <ChartCanvas
          analysisTypeId={analysisTypeId}
          activeChartId={activeChartId}
          storyConfig={storyConfig}
          palette={palette}
        />
      </div>
    </div>
  )
}

// Helper to format narrative text with balanced Orange & Blue inline highlight badges
function FormattedNarrativeText({ text }: { text: string }) {
  if (!text) return null

  // Regex to match percentages, drops, currency, months, and key plan tiers
  const tokenRegex =
    /(\b\d+(?:\.\d+)?%|\(-?\d+(?:\.\d+)?%\)|\$\d[\d,]*(?:\.\d+)?|\bMonth \d+\b|\b(?:Enterprise|Pro Tier|Starter Plan|Starter|Free Trial)\b)/g

  const parts = text.split(tokenRegex)

  return (
    <span>
      {parts.map((part, i) => {
        if (!part) return null
        if (tokenRegex.test(part)) {
          tokenRegex.lastIndex = 0
          const isBlue =
            part.includes("91%") ||
            part.toLowerCase().includes("enterprise") ||
            part.includes("64%")
          return (
            <span
              key={i}
              className={`font-semibold px-1.5 py-0.5 rounded text-[11px] align-baseline inline-flex items-center mx-0.5 ${
                isBlue
                  ? "text-[#1d4ed8] dark:text-[#60a5fa] bg-blue-50 dark:bg-blue-950/50 border border-blue-200/60 dark:border-blue-900/40"
                  : "text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/50 border border-amber-200/60 dark:border-amber-900/40"
              }`}
            >
              {part}
            </span>
          )
        }
        return <span key={i}>{part}</span>
      })}
    </span>
  )
}

// 5. Plain-Language Story & What The Data Means
interface StoryStage {
  id: string
  goalId?: string
  stepNumber: string
  stageLabel: string
  title: string
  highlightMetric: string
  highlightSub: string
  iconType: "activity" | "layers" | "pie" | "lightbulb"
  accentColor: "amber" | "blue" | "rose" | "emerald"
  takeaway: string
  whatItMeans?: string
}

interface PipelineStoryData {
  title: string
  subtitle: string
  stages: StoryStage[]
  bottomLine: string
  actionRecommendation: string
}

function inferStageMeta(text: string, idx: number, confirmedCols?: string[]): {
  stageLabel: string
  title: string
  highlightMetric: string
  highlightSub: string
  iconType: "activity" | "layers" | "pie" | "lightbulb"
} {
  const lower = text.toLowerCase()
  const metricMatch = text.match(/\$?[+-]?\d+(?:,\d+)*(?:\.\d+)?%?|\br\s*=\s*[+-]?\d+(?:\.\d+)?/i)
  const highlightMetric = metricMatch ? metricMatch[0] : "Verified"
  const highlightSub = (confirmedCols && confirmedCols[idx % confirmedCols.length]) || "Calculated Metric"

  if (lower.includes("trajectory") || lower.includes("growth") || lower.includes("decline") || lower.includes("overall shift") || lower.includes("expansion")) {
    return {
      stageLabel: "OVERALL TREND",
      title: "Overall Metric Trend Shifted Over Time",
      highlightMetric,
      highlightSub,
      iconType: "activity",
    }
  }
  if (lower.includes("peak") || lower.includes("highest point") || lower.includes("surge")) {
    return {
      stageLabel: "PEAK VALUE",
      title: "Performance Reached Its Highest Level",
      highlightMetric,
      highlightSub,
      iconType: "activity",
    }
  }
  if (lower.includes("momentum") || lower.includes("shift") || lower.includes("jump") || lower.includes("movement")) {
    return {
      stageLabel: "BIGGEST SHIFT",
      title: "A Noticeable Single Shift Occurred",
      highlightMetric,
      highlightSub,
      iconType: "activity",
    }
  }
  if (lower.includes("lead") || lower.includes("top group") || lower.includes("outperform") || lower.includes("ranks highest")) {
    return {
      stageLabel: "HIGHEST AVERAGE",
      title: "Top Category Established a Clear Lead",
      highlightMetric,
      highlightSub,
      iconType: "layers",
    }
  }
  if (lower.includes("gap") || lower.includes("difference") || lower.includes("top vs") || lower.includes("separates")) {
    return {
      stageLabel: "WIDE GAP",
      title: "A Wide Gap Separates Top and Bottom Groups",
      highlightMetric,
      highlightSub,
      iconType: "layers",
    }
  }
  if (lower.includes("above avg") || lower.includes("benchmark") || lower.includes("group spread") || lower.includes("surpass")) {
    return {
      stageLabel: "ABOVE AVERAGE",
      title: "Categories Flank the Group Average",
      highlightMetric,
      highlightSub,
      iconType: "layers",
    }
  }
  if (lower.includes("dominant") || lower.includes("largest share") || lower.includes("largest category") || lower.includes("dominance")) {
    return {
      stageLabel: "LARGEST SHARE",
      title: "Leading Category Holds the Largest Share",
      highlightMetric,
      highlightSub,
      iconType: "pie",
    }
  }
  if (lower.includes("concentration") || lower.includes("top 2") || lower.includes("top two") || lower.includes("combined")) {
    return {
      stageLabel: "HIGH CONCENTRATION",
      title: "Top Two Categories Make Up Most Records",
      highlightMetric,
      highlightSub,
      iconType: "pie",
    }
  }
  if (lower.includes("smallest") || lower.includes("minority") || lower.includes("least")) {
    return {
      stageLabel: "SMALLEST SHARE",
      title: "Smallest Segment Holds a Limited Share",
      highlightMetric,
      highlightSub,
      iconType: "pie",
    }
  }
  if (lower.includes("correlation") || lower.includes("move together") || lower.includes("r =") || lower.includes("relationship")) {
    return {
      stageLabel: "POSITIVE RELATIONSHIP",
      title: "Variables Show a Clear Statistical Link",
      highlightMetric,
      highlightSub,
      iconType: "activity",
    }
  }
  if (lower.includes("r²") || lower.includes("r2") || lower.includes("variation") || lower.includes("explained")) {
    return {
      stageLabel: "EXPLAINED VARIANCE",
      title: "One Variable Explains Part of the Other's Movement",
      highlightMetric,
      highlightSub,
      iconType: "layers",
    }
  }
  if (lower.includes("causation") || lower.includes("limitation") || lower.includes("association only")) {
    return {
      stageLabel: "IMPORTANT CONTEXT",
      title: "Statistical Link Does Not Prove Direct Causation",
      highlightMetric,
      highlightSub,
      iconType: "lightbulb",
    }
  }
  if (lower.includes("median") || lower.includes("midpoint") || lower.includes("central")) {
    return {
      stageLabel: "TYPICAL VALUE",
      title: "The Typical Value Centers Around the Midpoint",
      highlightMetric,
      highlightSub,
      iconType: "activity",
    }
  }
  if (lower.includes("skew") || lower.includes("symmetric") || lower.includes("symmetry")) {
    return {
      stageLabel: "DISTRIBUTION SHAPE",
      title: "Data Distribution Shows an Asymmetric Spread",
      highlightMetric,
      highlightSub,
      iconType: "activity",
    }
  }
  if (lower.includes("iqr") || lower.includes("interquartile") || lower.includes("middle 50%")) {
    return {
      stageLabel: "CORE RANGE",
      title: "The Middle 50% of Records Fall in a Core Range",
      highlightMetric,
      highlightSub,
      iconType: "layers",
    }
  }
  if (lower.includes("outlier") || lower.includes("anomal") || lower.includes("extreme")) {
    return {
      stageLabel: "UNUSUAL VALUES",
      title: "Unusual Values Were Detected in the Data",
      highlightMetric,
      highlightSub,
      iconType: "lightbulb",
    }
  }

  return {
    stageLabel: "KEY PATTERN",
    title: "Distinct Data Pattern Discovered Across Dimensions",
    highlightMetric,
    highlightSub,
    iconType: "lightbulb",
  }
}

function getPipelineStoryData(
  datasetName?: string,
  takeawayMessage?: string,
  insights?: any[],
  confirmedColumns?: string[],
  chartExplanation?: string,
  actionRecommendation?: string
): PipelineStoryData {
  const stages: StoryStage[] = []
  const colors: Array<"amber" | "blue" | "rose" | "emerald"> = ["amber", "blue", "rose", "emerald"]

  if (insights && insights.length > 0) {
    insights.forEach((item, idx) => {
      if (typeof item === "object" && item !== null) {
        const fallbackMeta = inferStageMeta(item.takeaway || item.finding || "", idx, confirmedColumns)
        stages.push({
          id: `insight-${idx}`,
          goalId: item.goal_id,
          stepNumber: String(idx + 1).padStart(2, "0"),
          stageLabel: item.stageLabel || item.stage_label || item.label || fallbackMeta.stageLabel,
          title: item.title || fallbackMeta.title,
          highlightMetric: item.highlightMetric || item.highlight_metric || item.metric || fallbackMeta.highlightMetric,
          highlightSub: item.highlightSub || item.highlight_sub || (confirmedColumns && confirmedColumns[idx % confirmedColumns.length]) || "Calculated",
          iconType: item.iconType || item.icon_type || fallbackMeta.iconType,
          accentColor: colors[idx % colors.length],
          takeaway: item.takeaway || item.finding || item.explanation || String(item),
          whatItMeans: item.whatItMeans || item.what_it_means || item.meaning,
        })
      } else {
        const insightText = String(item)
        const meta = inferStageMeta(insightText, idx, confirmedColumns)
        stages.push({
          id: `insight-${idx}`,
          stepNumber: String(idx + 1).padStart(2, "0"),
          stageLabel: meta.stageLabel,
          title: meta.title,
          highlightMetric: meta.highlightMetric,
          highlightSub: meta.highlightSub,
          iconType: meta.iconType,
          accentColor: colors[idx % colors.length],
          takeaway: insightText,
        })
      }
    })
  } else if (chartExplanation && chartExplanation.length > 20) {
    const meta = inferStageMeta(chartExplanation, 0, confirmedColumns)
    stages.push({
      id: "chart-explanation",
      stepNumber: "01",
      stageLabel: meta.stageLabel,
      title: meta.title,
      highlightMetric: meta.highlightMetric,
      highlightSub: meta.highlightSub,
      iconType: meta.iconType,
      accentColor: "amber",
      takeaway: chartExplanation,
    })
  }

  const defaultBottomLine = "No explanation is available for this analysis yet."
  const defaultAction = "Review the calculated results in the charts and cards."

  return {
    title: "What Your Data Reveals",
    subtitle: "Clear insights to help you understand your results.",
    stages,
    bottomLine: takeawayMessage || defaultBottomLine,
    actionRecommendation: actionRecommendation || defaultAction,
  }
}

function getStageColorStyles(color: "amber" | "blue" | "rose" | "emerald", stepIndex: number = 0) {
  // Clean alternating Orange & Blue palette (Zero muddy color-mixing inside circles)
  const isOrange = stepIndex % 2 === 0

  if (isOrange) {
    return {
      badgeBg: "bg-gradient-to-br from-amber-500 to-orange-600 shadow-sm shadow-orange-500/25",
      pill: "text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/50 border-amber-200/80 dark:border-amber-800/60",
      metricBadge: "text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/50 border-amber-200/80 dark:border-amber-800/60",
    }
  }

  return {
    badgeBg: "bg-gradient-to-br from-[#4a7ff7] to-blue-600 shadow-sm shadow-blue-500/25",
    pill: "text-[#1d4ed8] dark:text-[#60a5fa] bg-blue-50 dark:bg-blue-950/50 border-blue-200/80 dark:border-blue-800/60",
    metricBadge: "text-[#1d4ed8] dark:text-[#60a5fa] bg-blue-50 dark:bg-blue-950/50 border-blue-200/80 dark:border-blue-800/60",
  }
}

// 5. Narrative, Plain-Language Explanation, and Actionable Insights
function InsightsBox({
  datasetName,
  chartExplanation,
  takeawayMessage,
  insights,
  confirmedColumns,
  actionRecommendation,
  isLoading,
  explanationSource,
}: {
  datasetName?: string
  chartExplanation?: string
  takeawayMessage?: string
  insights: (string | any)[]
  confirmedColumns?: string[]
  actionRecommendation?: string
  isLoading?: boolean
  explanationSource?: string
}) {
  // While loading, display a clean skeleton shimmer matching modern Insight Cards
  if (isLoading) {
    return (
      <div className="mt-8 pt-6 border-t border-slate-200/80 dark:border-zinc-800">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
          <div>
            <div className="flex items-center gap-2">
              <span className="size-2 rounded-full bg-[#7c3aed] animate-ping" />
              <h3 className="text-sm font-bold uppercase tracking-wider text-slate-800 dark:text-zinc-100">
                What Your Data Reveals
              </h3>
              <span role="status" className="rounded-full bg-purple-500/10 border border-purple-500/20 px-2.5 py-0.5 text-[10px] font-bold text-[#7c3aed] dark:text-purple-300 flex items-center gap-1.5">
                <Sparkles className="size-3 animate-spin text-[#7c3aed]" />
                Generating insights from your data...
              </span>
            </div>
            <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1">
              Analyzing verified dataset calculations and drafting plain English explanations...
            </p>
          </div>
        </div>

        {/* Skeleton Primary Featured Card */}
        <div className="rounded-2xl border border-slate-200/80 dark:border-zinc-800 bg-white/70 dark:bg-zinc-900/60 p-6 animate-pulse mb-4">
          <div className="flex items-center justify-between mb-4">
            <div className="h-5 w-28 rounded bg-slate-200 dark:bg-zinc-700" />
            <div className="h-6 w-24 rounded-full bg-slate-200 dark:bg-zinc-700" />
          </div>
          <div className="h-6 w-3/4 rounded bg-slate-200 dark:bg-zinc-700 mb-3" />
          <div className="space-y-2 mb-4">
            <div className="h-3.5 w-full rounded bg-slate-100 dark:bg-zinc-800" />
            <div className="h-3.5 w-5/6 rounded bg-slate-100 dark:bg-zinc-800" />
          </div>
          <div className="h-12 w-full rounded-xl bg-slate-100 dark:bg-zinc-800" />
        </div>

        {/* Skeleton Bottom Takeaway Box */}
        <div className="rounded-2xl border border-slate-200/80 dark:border-zinc-800 p-5 animate-pulse bg-slate-50/50 dark:bg-zinc-900/40">
          <div className="h-4 w-2/3 rounded bg-slate-200 dark:bg-zinc-700 mb-3" />
          <div className="h-10 w-full rounded-xl bg-slate-100 dark:bg-zinc-800" />
        </div>
      </div>
    )
  }

  const story = getPipelineStoryData(
    datasetName,
    takeawayMessage,
    insights,
    confirmedColumns,
    chartExplanation,
    actionRecommendation
  )

  const primaryStage = story.stages[0]
  const additionalStages = story.stages.slice(1)

  // Secondary Insight Card renderer
  const renderSecondaryStageCard = (stage: StoryStage) => (
    <div
      key={stage.id}
      className="rounded-2xl border border-slate-200/80 dark:border-zinc-800 bg-white/95 dark:bg-[#1a1d24] p-5 shadow-sm hover:shadow-md transition-all duration-200 flex flex-col justify-between h-full"
    >
      <div>
        {/* Top row: Stage badge + Metric */}
        <div className="flex items-center justify-between gap-2 mb-2.5">
          <span className="text-[10px] font-extrabold uppercase tracking-wider px-2 py-0.5 rounded-md bg-blue-500/10 border border-blue-500/20 text-[#1d4ed8] dark:text-[#60a5fa]">
            {stage.stageLabel}
          </span>
          <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-slate-100 dark:bg-zinc-800/80 border border-slate-200 dark:border-zinc-700 text-slate-800 dark:text-zinc-200">
            {stage.highlightMetric}
          </span>
        </div>

        {/* Headline */}
        <h4 className="text-xs sm:text-sm font-bold text-slate-900 dark:text-zinc-100 leading-snug mb-2">
          {stage.title}
        </h4>

        {/* Explanation */}
        <p className="text-xs text-slate-600 dark:text-zinc-300 leading-relaxed font-normal mb-3">
          <FormattedNarrativeText text={stage.takeaway} />
        </p>
      </div>

      {/* Compact "What This Means" Callout */}
      {stage.whatItMeans && (
        <div className="flex items-start gap-2 bg-slate-50 dark:bg-zinc-800/60 border border-slate-200/60 dark:border-zinc-700/60 rounded-xl p-2.5 mt-auto">
          <Lightbulb className="size-3.5 text-amber-500 shrink-0 mt-0.5" />
          <div className="text-[11px] leading-snug text-slate-700 dark:text-zinc-300">
            <strong className="font-semibold text-slate-900 dark:text-zinc-100 mr-1">
              Meaning:
            </strong>
            <span>{stage.whatItMeans}</span>
          </div>
        </div>
      )}
    </div>
  )

  // The Bottom Line & Action Recommendation card renderer
  const renderBottomLineCard = (isHalfWidth: boolean = false) => (
    <div
      className={`rounded-2xl border border-slate-200/80 dark:border-zinc-800 bg-gradient-to-br from-slate-50/90 via-white to-amber-50/30 dark:from-[#1a1d24] dark:via-[#1e222b] dark:to-[#22242b] p-5 shadow-sm flex flex-col justify-between ${
        isHalfWidth ? "h-full" : "sm:p-6"
      }`}
    >
      {/* Overall Takeaway */}
      <div className="flex items-start gap-3 mb-4">
        <div className="p-1.5 rounded-lg bg-purple-500/10 dark:bg-purple-500/20 text-[#7c3aed] dark:text-purple-300 shrink-0 mt-0.5">
          <Sparkles className="size-4" />
        </div>
        <div>
          <h4 className="text-xs font-bold uppercase tracking-wider text-purple-700 dark:text-purple-300 mb-1">
            The Bottom Line
          </h4>
          <p className="text-xs sm:text-sm text-slate-700 dark:text-zinc-200 leading-relaxed font-normal">
            <FormattedNarrativeText text={story.bottomLine} />
          </p>
        </div>
      </div>

      {/* Suggested Next Step */}
      <div className="mt-auto pt-3.5 border-t border-slate-200/60 dark:border-zinc-700/60 flex items-start gap-3 bg-amber-500/10 dark:bg-amber-950/20 border border-amber-500/20 rounded-xl p-3 sm:p-3.5">
        <Lightbulb className="size-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
        <div>
          <h5 className="text-[11px] font-bold uppercase tracking-wider text-amber-700 dark:text-amber-300 mb-0.5">
            Suggested Next Step
          </h5>
          <p className="text-xs text-amber-950 dark:text-amber-200 leading-relaxed font-medium">
            {story.actionRecommendation}
          </p>
        </div>
      </div>
    </div>
  )

  return (
    <div className="mt-8 pt-6 border-t border-slate-200/80 dark:border-zinc-800">
      {/* 1. Section Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
        <div>
          <div className="flex items-center gap-2.5">
            <span className="size-2.5 rounded-full bg-gradient-to-r from-orange-500 to-amber-500 shadow-sm shadow-orange-500/40" />
            <h3 className="text-base font-bold tracking-tight text-slate-900 dark:text-zinc-100">
              {story.title}
            </h3>
            {explanationSource === "AI" ? (
              <span className="rounded-full bg-purple-500/10 border border-purple-500/20 px-2.5 py-0.5 text-[10px] font-bold text-[#7c3aed] dark:text-purple-300 flex items-center gap-1">
                <Sparkles className="size-3 text-[#7c3aed] dark:text-purple-400" />
                AI Generated
              </span>
            ) : explanationSource === "Rule-Based Fallback" ? (
              <span className="rounded-full bg-slate-500/10 border border-slate-500/20 px-2 py-0.5 text-[10px] font-bold text-slate-600 dark:text-slate-400">
                Statistical Fallback
              </span>
            ) : (
              <span className="rounded-full bg-blue-500/10 border border-blue-500/20 px-2 py-0.5 text-[10px] font-bold text-blue-700 dark:text-blue-300">
                {explanationSource === "Mixed" ? "Mixed" : "Plain English"}
              </span>
            )}
          </div>
          <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1">
            {story.subtitle}
          </p>
        </div>
      </div>

      {/* 2. Modern Insight Cards */}
      <div className="space-y-4">
        {/* Featured Primary Insight Card (Spans full available width) */}
        {primaryStage && (
          <div className="rounded-2xl border border-slate-200/90 dark:border-zinc-800 bg-white/95 dark:bg-[#1a1d24] p-5 sm:p-6 shadow-sm hover:shadow-md transition-all duration-200">
            {/* Top row: Stage badge + Key Metric */}
            <div className="flex flex-wrap items-center justify-between gap-2.5 mb-3">
              <div className="flex items-center gap-2">
                <span className="text-[10px] font-extrabold uppercase tracking-wider px-2.5 py-0.5 rounded-md bg-amber-500/10 border border-amber-500/20 text-amber-700 dark:text-amber-300">
                  {primaryStage.stageLabel}
                </span>
                <span className="text-[10px] font-semibold text-slate-400 dark:text-zinc-500 uppercase tracking-wider">
                  Primary Insight
                </span>
              </div>

              <div className="flex items-center gap-1.5 px-3 py-1 rounded-full bg-slate-100 dark:bg-zinc-800/80 border border-slate-200 dark:border-zinc-700 text-xs font-bold text-slate-800 dark:text-zinc-200">
                <span>{primaryStage.highlightMetric}</span>
                {primaryStage.highlightSub && (
                  <span className="text-[10px] font-normal text-slate-500 dark:text-zinc-400 border-l border-slate-300 dark:border-zinc-600 pl-1.5 ml-0.5">
                    {primaryStage.highlightSub}
                  </span>
                )}
              </div>
            </div>

            {/* Headline */}
            <h4 className="text-base sm:text-lg font-bold text-slate-900 dark:text-zinc-100 leading-snug mb-2.5">
              {primaryStage.title}
            </h4>

            {/* Explanation Paragraph */}
            <p className="text-xs sm:text-sm text-slate-600 dark:text-zinc-300 leading-relaxed font-normal mb-4">
              <FormattedNarrativeText text={primaryStage.takeaway} />
            </p>

            {/* "What This Means" Callout Box */}
            {primaryStage.whatItMeans && (
              <div className="flex items-start gap-2.5 bg-blue-50/70 dark:bg-blue-950/25 border border-blue-200/70 dark:border-blue-900/40 rounded-xl p-3 sm:p-3.5">
                <Lightbulb className="size-4 text-blue-600 dark:text-blue-400 shrink-0 mt-0.5" />
                <div className="text-xs leading-relaxed">
                  <span className="font-bold text-blue-900 dark:text-blue-200 mr-1.5">
                    What This Means:
                  </span>
                  <span className="text-blue-800/90 dark:text-blue-300/90 font-normal">
                    {primaryStage.whatItMeans}
                  </span>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Layout Logic for Secondary Insights & The Bottom Line */}
        {additionalStages.length === 1 ? (
          /* One half-width Secondary Insight: Place Bottom Line beside it on md+ screens to fill empty space */
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-stretch">
            {renderSecondaryStageCard(additionalStages[0])}
            {renderBottomLineCard(true)}
          </div>
        ) : additionalStages.length >= 2 ? (
          /* Two or more Secondary Insights: Side-by-side grid, Bottom Line full-width below */
          <>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-stretch">
              {additionalStages.map((stage) => renderSecondaryStageCard(stage))}
            </div>
            {renderBottomLineCard(false)}
          </>
        ) : (
          /* No Secondary Insights: Display Bottom Line full-width below Primary Insight */
          renderBottomLineCard(false)
        )}
      </div>
    </div>
  )
}

// 6. Main Dashboard Container (StoryDashboard)
export type StoryboardRequest = {
  key: string
  execution: ReturnType<typeof analysisApi.execute>
  insights?: ReturnType<typeof analysisApi.generateInsights>
}

export function StoryDashboard({
  datasetMeta,
  analysisTypeId = "trend",
  selectedChartId,
  confirmedColumns = [],
  selectedGoals = [],
  savedRequest,
  projectId,
  cleaningSummary,
  restored,
  savedNotice = false,
  onBack,
  onNewProject,
}: {
  datasetMeta?: DatasetMeta | null
  analysisTypeId?: string
  selectedChartId?: string
  confirmedColumns?: string[]
  selectedGoals?: any[]
  savedRequest?: React.RefObject<StoryboardRequest | null>
  projectId?: string
  cleaningSummary?: unknown
  restored?: ProjectSnapshot
  savedNotice?: boolean
  onBack: () => void
  onNewProject?: () => void
}) {
  const router = useRouter()
  const compatibleList = useMemo(() => (
    COMPATIBLE_CHARTS_BY_ANALYSIS[analysisTypeId] || COMPATIBLE_CHARTS_BY_ANALYSIS.trend
  ).filter((option) => option.id !== "stacked"), [analysisTypeId])

  const initialChartId =
    selectedChartId && compatibleList.some((c) => c.id === selectedChartId)
      ? selectedChartId
      : compatibleList[0]?.id || "line"

  const [activeChartId, setActiveChartId] = useState<string>(initialChartId)
  const [paletteKey, setPaletteKey] = useState<ChartPaletteKey>(restored?.palette ?? "warm")

  useEffect(() => {
    if (!restored) setPaletteKey(getStoredPalette())
    const handlePaletteChange = () => {
      setPaletteKey(getStoredPalette())
    }
    window.addEventListener("datanarrator_palette_changed", handlePaletteChange)
    window.addEventListener("storage", handlePaletteChange)
    return () => {
      window.removeEventListener("datanarrator_palette_changed", handlePaletteChange)
      window.removeEventListener("storage", handlePaletteChange)
    }
  }, [restored])

  useEffect(() => {
    if (selectedChartId && compatibleList.some((c) => c.id === selectedChartId)) {
      setActiveChartId(selectedChartId)
    } else {
      setActiveChartId(compatibleList[0]?.id || "line")
    }
  }, [selectedChartId, analysisTypeId])

  // ==============================================================================
  // Backend analysis: POST /analysis/execute (+ /analysis/visualization on chart switch)
  // ==============================================================================
  const backendId = datasetMeta?.backendId
  const [backendResult, setBackendResult] = useState<any>(restored?.result ?? null)
  const [backendStatus, setBackendStatus] = useState<"idle" | "loading" | "error" | "done">(restored ? "done" : backendId ? "loading" : "idle")
  const [backendError, setBackendError] = useState<string | null>(null)
  const [isInsightsLoading, setIsInsightsLoading] = useState(Boolean(backendId && !restored))
  const [insightsResult, setInsightsResult] = useState<Awaited<ReturnType<typeof analysisApi.generateInsights>> | null>(restored?.insights ?? null)
  const [insightsError, setInsightsError] = useState(false)
  const [extraVisualizations, setExtraVisualizations] = useState<Record<string, any>>(restored?.visualizations ?? {})
  const [densityErrors, setDensityErrors] = useState<Record<string, string | null>>({})
  const [pendingCharts, setPendingCharts] = useState<Record<string, boolean>>({})
  const [runCounter, setRunCounter] = useState(0)
  const [trendOverride, setTrendOverride] = useState<{ scope: string; intervals: Record<string, string> }>({ scope: "", intervals: {} })
  const [isRegrouping, setIsRegrouping] = useState(false)
  const [expandedChartKey, setExpandedChartKey] = useState<string | null>(null)
  const [pngExporting, setPngExporting] = useState<string | null>(null)
  const [pngError, setPngError] = useState("")
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">(savedNotice ? "saved" : "idle")
  const [saveError, setSaveError] = useState("")
  const saveRequest = useRef(false)
  const pngRequest = React.useRef(false)
  const expandedDialog = useRef<HTMLDialogElement>(null)
  const analysisScope = JSON.stringify([backendId, analysisTypeId, confirmedColumns, selectedGoals])
  const trendIntervals = trendOverride.scope === analysisScope ? trendOverride.intervals : restored?.trendIntervals
  const previousScope = useRef<string | null>(restored ? analysisScope : null)

  useEffect(() => {
    if (expandedChartKey && !expandedDialog.current?.open) expandedDialog.current?.showModal()
  }, [expandedChartKey])

  // Responses are only displayed while their analysis is still active.
  const activeSessionIdRef = useRef<number | null>(restored?.result.analysis_session_id ?? null)
  const chartRequests = useRef<Record<string, symbol>>({})
  const chartPromises = useRef(new Map<string, ReturnType<typeof analysisApi.visualization>>())
  const localRequest = useRef<StoryboardRequest | null>(null)
  const executionRequest = savedRequest ?? localRequest

  useEffect(() => {
    if (!backendId || confirmedColumns.length === 0) return
    if (restored && !trendOverride.scope && runCounter === 0) return
    let cancelled = false
    const keepCharts = previousScope.current === analysisScope && activeSessionIdRef.current !== null
    previousScope.current = analysisScope

    setIsRegrouping(keepCharts)
    setIsInsightsLoading(true)
    setInsightsResult(null)
    setInsightsError(false)
    setBackendError(null)
    setPendingCharts({})
    if (!keepCharts) {
      activeSessionIdRef.current = null
      setBackendStatus("loading")
      setBackendResult(null)
      setExtraVisualizations({})
      setDensityErrors({})
      setCardSelections({})
    }

    const requested = ANALYSIS_TYPE_MAP[analysisTypeId] || "descriptive"
    const requestKey = JSON.stringify([analysisScope, trendIntervals, runCounter])
    if (executionRequest.current?.key !== requestKey) {
      const execution = analysisApi
        .execute(backendId, confirmedColumns, requested, selectedGoals, true, analysisTypeId, trendIntervals, restored ? projectId : undefined)
        .catch((err: any) => {
          const supported: string[] = err instanceof ApiError ? err.data?.supported_analysis_types || [] : []
          if (selectedGoals.length === 0 && supported.length && !supported.includes(requested)) {
            return analysisApi.execute(backendId, confirmedColumns, supported[0], selectedGoals, true, undefined, trendIntervals, restored ? projectId : undefined)
          }
          throw err
        })
      executionRequest.current = { key: requestKey, execution }
    }
    const request = executionRequest.current
    request.execution
      .then((result) => {
        if (cancelled) return
        // Display charts, KPIs, and statistical results as soon as they are ready
        setBackendResult(result)
        setBackendStatus("done")
        setIsRegrouping(false)

        const sessionId = result?.analysis_session_id
        if (sessionId) {
          activeSessionIdRef.current = sessionId
          setIsInsightsLoading(true)

          // Reuse the in-flight or completed insights when returning to this report.
          if (!request.insights) {
            const started = performance.now()
            request.insights = analysisApi.generateInsights(sessionId).finally(() => {
              performance.measure("DataNarrator explanation API round trip", { start: started })
            })
          }
          request.insights
            .then((insightsData) => {
              if (cancelled) return
              if (activeSessionIdRef.current !== sessionId) return // Prevent stale results

              setInsightsResult(insightsData)
              setIsInsightsLoading(false)
            })
            .catch(() => {
              request.insights = undefined
              if (cancelled) return
              if (activeSessionIdRef.current !== sessionId) return
              setInsightsError(true)
              setIsInsightsLoading(false)
            })
        } else {
          setIsInsightsLoading(false)
        }
      })
      .catch((err: any) => {
        if (executionRequest.current === request) executionRequest.current = null
        if (cancelled) return
        setBackendError(err?.message || "The analysis could not be completed.")
        setBackendStatus("error")
        setIsRegrouping(false)
        setIsInsightsLoading(false)
      })
    return () => {
      cancelled = true
      chartRequests.current = {}
      chartPromises.current.clear()
    }
  }, [analysisScope, trendIntervals, runCounter])

  // Helper to map a chart type id to its analytical family
  const getAnalysisTypeForChartId = (chartId: string, fallback: string): string => {
    if (["line", "area", "stepline"].includes(chartId)) return "trend"
    if (["vertical_bar", "horizontal_bar", "lollipop", "stacked"].includes(chartId)) return "comparison"
    if (["donut", "pie", "bar"].includes(chartId)) return "desc_freq"
    if (["histogram", "box", "density"].includes(chartId)) return "desc_numeric"
    if (["scatter", "bubble"].includes(chartId)) return "correlation"
    return fallback
  }

  const activePalette = CHART_PALETTES[paletteKey]

  // Per-card chart selection state
  const [cardSelections, setCardSelections] = useState<Record<string, string>>(restored?.chartSelections ?? {})

  const goalStories = useMemo(() => {
    const quickGoals = (datasetMeta?.goalBundles ?? []).filter(
      (goal) => goal.columns.length > 0 && goal.columns.every((column) => confirmedColumns.includes(column))
    )
    const goals = selectedGoals.length ? selectedGoals : quickGoals
    return goals.map((goal) => {
      const analysisType = mapGoalToAnalysisType(goal.label)
      return { goal, analysisType, story: getDashboardStory(datasetMeta || null, analysisType, goal.columns) }
    })
  }, [selectedGoals, confirmedColumns, datasetMeta])

  const storyConfig = useMemo(() => {
    const base = getDashboardStory(datasetMeta || null, analysisTypeId, confirmedColumns)
    return backendResult ? applyAnalysisResultToStory(base, backendResult, datasetMeta) : base
  }, [datasetMeta, analysisTypeId, confirmedColumns, backendResult])

  const narrative = insightsResult ? {
    chartExplanation: insightsResult.summary,
    takeawayMessage: insightsResult.summary,
    insights: insightsResult.insights,
    actionRecommendation: insightsResult.recommended_action,
    explanationSource: insightsResult.explanation_source,
  } : storyConfig
  const displayedMetrics = restored && backendResult === restored.result ? restored.metrics : storyConfig.metrics

  // Handle switching visualization on any chart card
  const handleSelectCardChart = async (card: StoryboardCard, optionId: string) => {
    const cardKey = card.key
    const cacheKey = `${cardKey}_${optionId}`
    const sessionId = backendResult?.analysis_session_id
    delete chartRequests.current[cardKey]
    if (densityErrors[cardKey]) setDensityErrors((prev) => ({ ...prev, [cardKey]: null }))

    // The original payload and cached charts can be displayed immediately.
    if (!card.backendChartId || card.analysisType === "trend" || optionId === card.originalChartId || extraVisualizations[cacheKey]) {
      setPendingCharts((prev) => prev[cardKey] ? { ...prev, [cardKey]: false } : prev)
      setCardSelections((prev) => ({ ...prev, [cardKey]: optionId }))
      return
    }

    const vizType = CHART_ID_TO_VISUALIZATION[optionId]
    if (!sessionId || !vizType) return

    // A later click on this card takes priority over any earlier response.
    const requestId = Symbol()
    chartRequests.current[cardKey] = requestId
    setPendingCharts((prev) => prev[cardKey] ? prev : { ...prev, [cardKey]: true })
    try {
      const requestKey = `${sessionId}:${cacheKey}`
      let pending = chartPromises.current.get(requestKey)
      if (!pending) {
        pending = analysisApi.visualization(sessionId, card.backendChartId, vizType)
          .finally(() => { chartPromises.current.delete(requestKey) })
        chartPromises.current.set(requestKey, pending)
      }
      const response: any = await pending
      if (chartRequests.current[cardKey] !== requestId || activeSessionIdRef.current !== sessionId) return
      if (response.visualization?.visualization_type !== vizType) return

      setExtraVisualizations((prev) => ({ ...prev, [cacheKey]: response.visualization }))
      setCardSelections((prev) => ({ ...prev, [cardKey]: optionId }))
    } catch (error) {
      // Keep the current chart and its selected option if generation fails.
      if (optionId === "density" && chartRequests.current[cardKey] === requestId && activeSessionIdRef.current === sessionId) {
        const message = error instanceof ApiError && typeof error.data?.details === "string"
          ? error.data.details
          : "The density curve could not be generated."
        setDensityErrors((prev) => ({ ...prev, [cardKey]: message }))
      }
    } finally {
      if (chartRequests.current[cardKey] === requestId) {
        delete chartRequests.current[cardKey]
        setPendingCharts((prev) => ({ ...prev, [cardKey]: false }))
      }
    }
  }

  // Flat lookup of all chart options
  const allOptionsLookup = useMemo(() => {
    const map: Record<string, CompatibleChartOption> = {}
    Object.values(COMPATIBLE_CHARTS_BY_ANALYSIS).forEach((list) => {
      list.forEach((opt) => {
        map[opt.id] = opt
      })
    })
    return map
  }, [])

  // Type definition for a storyboard card item
  interface StoryboardCard {
    key: string
    chartNumber: number
    title: string
    subtitle: string
    options: CompatibleChartOption[]
    activeChartId: string
    analysisType: string
    story: ReturnType<typeof getDashboardStory>
    backendChartId?: number
    originalChartId?: string
    trendKey?: string
    trendOptions?: string[]
  }

  // Build the storyboard cards dynamically: from backend charts or goal stories
  const storyboardCards: StoryboardCard[] = useMemo(() => {
    // 1. Real uploaded datasets with backend-generated charts
    if (backendResult?.charts && backendResult.charts.length > 0) {
      return backendResult.charts.map((c: any, idx: number) => {
        const cardKey = String(c.chart_id ?? idx + 1)
        const options: CompatibleChartOption[] = (c.visualization_options || [])
          .map((vizType: string) => {
            const chartId = Object.keys(CHART_ID_TO_VISUALIZATION).find(
              (k) => CHART_ID_TO_VISUALIZATION[k] === vizType
            )
            return chartId ? allOptionsLookup[chartId] : null
          })
          .filter(Boolean) as CompatibleChartOption[]

        const defaultOptId =
          Object.keys(CHART_ID_TO_VISUALIZATION).find(
            (k) => CHART_ID_TO_VISUALIZATION[k] === c.selected_visualization
          ) || options[0]?.id || "line"

        const activeOptId = cardSelections[cardKey] || defaultOptId
        const cardAnalysisType = getAnalysisTypeForChartId(activeOptId, analysisTypeId)

        const activeViz = activeOptId === defaultOptId || cardAnalysisType === "trend"
          ? c.visualization
          : extraVisualizations[`${cardKey}_${activeOptId}`]

        let cardStory = getDashboardStory(datasetMeta || null, cardAnalysisType, c.selected_columns ?? confirmedColumns)
        if (activeViz) {
          cardStory = mergeVisualization(cardStory, activeViz)
        }

        const numChartId =
          typeof c.chart_id === "number"
            ? c.chart_id
            : parseInt(String(c.chart_id).replace(/\D/g, "")) || idx + 1

        return {
          key: cardKey,
          chartNumber: idx + 1,
          title: c.purpose || `Insight #${idx + 1}`,
          subtitle: c.reason || "Analytical metric breakdown",
          options,
          activeChartId: activeOptId,
          analysisType: cardAnalysisType,
          story: cardStory,
          backendChartId: numChartId,
          originalChartId: defaultOptId,
          trendKey: c.visualization?.time_interval
            ? JSON.stringify([c.visualization.x_column, c.visualization.y_column])
            : undefined,
          trendOptions: c.visualization?.time_intervals,
        }
      })
    }

    // 2. Demo / Preview multi-goal mode
    if (goalStories.length >= 2) {
      return goalStories.map((item, idx) => {
        const cardKey = `goal_${idx}`
        const goalCompatible =
          (COMPATIBLE_CHARTS_BY_ANALYSIS[item.analysisType] || COMPATIBLE_CHARTS_BY_ANALYSIS.trend).filter((option) => option.id !== "stacked")
        const activeChart = cardSelections[cardKey] || goalCompatible[0]?.id || "line"
        const cardAnalysisType = getAnalysisTypeForChartId(activeChart, item.analysisType)

        return {
          key: cardKey,
          chartNumber: idx + 1,
          title: item.goal.label,
          subtitle: item.goal.hint,
          options: goalCompatible,
          activeChartId: activeChart,
          analysisType: cardAnalysisType,
          story: item.story,
        }
      })
    }

    // 3. Single chart fallback
    const singleOption = compatibleList.find((c) => c.id === activeChartId) || compatibleList[0]
    return [
      {
        key: "single_0",
        chartNumber: 1,
        title: singleOption?.title || "Analytical Visualization",
        subtitle: singleOption?.ruleDescription || "Calculated from verified dataset dimensions",
        options: compatibleList,
        activeChartId: activeChartId,
        analysisType: getAnalysisTypeForChartId(activeChartId, analysisTypeId),
        story: storyConfig,
      },
    ]
  }, [
    backendResult,
    cardSelections,
    extraVisualizations,
    datasetMeta,
    analysisTypeId,
    confirmedColumns,
    goalStories,
    activeChartId,
    storyConfig,
    compatibleList,
    allOptionsLookup,
  ])

  // Synergy message for multi-goal demo mode
  const expandedCard = storyboardCards.find((card) => card.key === expandedChartKey)

  function renderTrendInterval(card: StoryboardCard) {
    const { trendKey, trendOptions, story } = card
    if (!trendKey) return null
    return (
      <label className="inline-flex items-center gap-1.5 text-xs text-slate-600 dark:text-zinc-300">
        Group by
        <select value={story.trendInterval} disabled={isRegrouping || trendOptions?.length === 1}
          onChange={(event) => {
            setTrendOverride({ scope: analysisScope, intervals: { ...trendIntervals, [trendKey]: event.target.value } })
          }}
          className="rounded-md border border-slate-200 bg-white px-1.5 py-1 dark:border-zinc-600 dark:bg-zinc-800">
          {trendOptions?.map((interval) => (
            <option key={interval} value={interval}>{interval[0].toUpperCase() + interval.slice(1)}</option>
          ))}
        </select>
      </label>
    )
  }

  const exportCharts = storyboardCards.flatMap((card) => {
    const visualization = CHART_ID_TO_VISUALIZATION[card.activeChartId]
    return card.backendChartId && visualization ? [{ chart_id: card.backendChartId, visualization_type: visualization }] : []
  })
  const savedNarrative = restored && backendResult === restored.result ? restored : undefined
  const bottomLine = savedNarrative?.bottomLine ?? narrative.takeawayMessage
  const nextStep = savedNarrative?.nextStep ?? narrative.actionRecommendation
  const displayedNarrative = getPipelineStoryData(datasetMeta?.name, bottomLine, narrative.insights,
    confirmedColumns, narrative.chartExplanation, nextStep)
  const backendExport: StoryboardExport | null = backendResult?.analysis_session_id && exportCharts.length && !isRegrouping
    ? {
        analysis_session_id: backendResult.analysis_session_id,
        record_count: datasetMeta?.rowCount,
        charts: exportCharts,
        metrics: (backendResult.result?.goal_results?.length
          ? buildUnifiedGoalKpis(backendResult.result.goal_results, true)
          : displayedMetrics).map((metric) => ({
          label: simplifyMetricLabel(metric.label), value: metric.value, badge: simplifyMetricBadge(metric.badge),
          group: "group" in metric && typeof metric.group === "number" ? metric.group : undefined,
        })),
        narrative: {
          source: narrative.explanationSource,
          summary: displayedNarrative.bottomLine,
          next_step: displayedNarrative.actionRecommendation,
          findings: displayedNarrative.stages.map((stage, index) => ({
            title: stage.title, takeaway: stage.takeaway, meaning: stage.whatItMeans,
            scope: narrative.insights[index]?.highlight_sub,
            goal_id: stage.goalId,
          })),
        },
      }
    : null

  async function downloadCharts(card?: StoryboardCard) {
    if (!backendExport || pngRequest.current) return
    const charts = card
      ? backendExport.charts.filter((chart) => chart.chart_id === card.backendChartId)
      : backendExport.charts
    if (!charts.length) return
    const datasetName = (datasetMeta?.name || "DataNarrator").replace(/\.[^/.]+$/, "")
    const chartName = card?.title || "charts"
    const fileName = `${datasetName}-${chartName}`.replace(/[^\p{L}\p{N}._-]+/gu, "-").slice(0, 150) + ".png"
    const { primary, secondary, donutColors } = activePalette
    pngRequest.current = true
    setPngExporting(card?.key || "all")
    setPngError("")
    try {
      await analysisApi.exportPng({
        analysis_session_id: backendExport.analysis_session_id,
        charts,
        palette: { primary, secondary, series: donutColors },
      }, fileName, Boolean(card))
    } catch (error) {
      setPngError(error instanceof Error ? `Could not download PNG. ${error.message}` : "Could not download PNG. Please try again.")
    } finally {
      pngRequest.current = false
      setPngExporting(null)
    }
  }

  function renderChartDownload(card: StoryboardCard) {
    const busy = pngExporting === card.key
    return (
      <button type="button" title="Download Chart (.png)" aria-label={`Download chart as PNG: ${card.title}`}
        disabled={!backendExport || !card.backendChartId || pngExporting !== null} aria-busy={busy}
        onClick={() => downloadCharts(card)}
        className="shrink-0 rounded-md p-1.5 text-slate-600 hover:bg-slate-100 disabled:opacity-50 dark:text-zinc-300 dark:hover:bg-zinc-700">
        {busy ? <Loader2 className="size-4 animate-spin" /> : <Download className="size-4" />}
      </button>
    )
  }

  const canSave = Boolean(projectId && datasetMeta && backendExport && insightsResult
    && backendStatus === "done" && !isInsightsLoading && !Object.values(pendingCharts).some(Boolean))

  async function saveProject() {
    if (!canSave || !projectId || !datasetMeta || !insightsResult || saveRequest.current) return
    saveRequest.current = true
    setSaveState("saving")
    setSaveError("")
    try {
      await projectsApi.save(projectId, {
        version: 1,
        dataset: datasetMeta,
        cleaning: cleaningSummary ?? restored?.cleaning ?? null,
        columns: confirmedColumns,
        goals: selectedGoals,
        analysisType: analysisTypeId,
        chartId: activeChartId,
        palette: paletteKey,
        trendIntervals: trendIntervals ?? {},
        chartSelections: Object.fromEntries(storyboardCards.map((card) => [card.key, card.activeChartId])),
        visualizations: extraVisualizations,
        metrics: displayedMetrics,
        bottomLine: displayedNarrative.bottomLine,
        nextStep: displayedNarrative.actionRecommendation,
        result: backendResult,
        insights: insightsResult,
      })
      setSaveState("saved")
      if (!restored) router.replace(`/projects/${projectId}?saved=1`)
    } catch (error) {
      setSaveState("error")
      setSaveError(error instanceof Error ? error.message : "Could not save the project. Please try again.")
    } finally {
      saveRequest.current = false
    }
  }

  return (
    <div className="w-full rounded-2xl border border-slate-200/80 dark:border-zinc-700 bg-white/85 dark:bg-[#22252c]/90 backdrop-blur-md p-6 sm:p-8 lg:p-9 shadow-sm relative">
      <TopNavigation
        datasetName={datasetMeta?.name}
        rowCount={datasetMeta?.rowCount}
        onBack={onBack}
        onNewProject={onNewProject}
        backendExport={backendExport}
        reportPending={isInsightsLoading}
        pngExporting={pngExporting !== null}
        onDownloadCharts={() => downloadCharts()}
        palette={activePalette}
      />
      {pngError && !expandedCard && <p role="alert" className="mb-3 text-sm text-rose-700 dark:text-rose-300">{pngError}</p>}

      <div className="mb-6">
        <h2 className="text-2xl font-bold text-slate-800 dark:text-zinc-100 tracking-tight">
          Visual Storyboard
        </h2>
        {backendStatus === "loading" && (
          <p className="mt-2 text-sm text-[#7c3aed] font-medium animate-pulse">
            Calculating statistical results and preparing charts...
          </p>
        )}
        {isRegrouping && <p role="status" className="mt-2 text-sm text-purple-700 dark:text-purple-300">Updating trend grouping…</p>}
        {backendStatus === "error" && (
          <div className="mt-3 flex flex-wrap items-center gap-3 rounded-xl border border-rose-200 dark:border-rose-900/60 bg-rose-50 dark:bg-rose-950/40 px-4 py-2.5 text-sm text-rose-700 dark:text-rose-300">
            <span>{backendError}</span>
            <button
              type="button"
              onClick={() => setRunCounter((n) => n + 1)}
              className="rounded-lg bg-rose-600 px-3 py-1 text-xs font-semibold text-white hover:bg-rose-700 cursor-pointer"
            >
              Retry
            </button>
          </div>
        )}
      </div>

      <StatsCardsRow
        metrics={displayedMetrics}
        palette={activePalette}
        isLoading={backendStatus === "loading"}
      />

      {/* 2. Responsive Chart Cards Grid (1 to 3 charts, with pill selectors & purple/pink styling) */}
      <div
        className={`grid gap-4 my-5 items-stretch ${
          storyboardCards.length >= 3
            ? "grid-cols-1 md:grid-cols-2 xl:grid-cols-3"
            : storyboardCards.length === 2
            ? "grid-cols-1 md:grid-cols-2"
            : "mx-auto w-full max-w-4xl grid-cols-1"
        }`}
      >
        {storyboardCards.map((card) => (
          <div
            key={card.key}
            className="flex min-w-0 flex-col justify-between rounded-2xl border border-slate-200/90 bg-white p-3 shadow-2xs dark:border-zinc-700 dark:bg-[#22252c] sm:p-4"
          >
            <div>
              {/* Card Header: Number Badge, Title, and Subtitle */}
              <div className="flex items-start justify-between gap-2 border-b border-slate-100 dark:border-zinc-700/60 pb-2.5">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="flex size-5 items-center justify-center rounded-md bg-purple-50 dark:bg-purple-950/60 text-[#7c3aed] font-bold text-[11px] shrink-0">
                    #{card.chartNumber}
                  </span>
                  <div className="min-w-0">
                    <h3 className="text-xs font-bold text-slate-800 dark:text-zinc-100 truncate">
                      {card.title}
                    </h3>
                    <p className="text-[10px] text-slate-400 dark:text-zinc-500 truncate">
                      {card.subtitle}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-1">
                  {renderChartDownload(card)}
                  <button type="button" aria-label={`Expand ${card.title}`} title="Expand chart"
                    onClick={() => setExpandedChartKey(card.key)}
                    className="shrink-0 rounded-md p-1.5 text-slate-600 hover:bg-slate-100 dark:text-zinc-300 dark:hover:bg-zinc-700">
                    <Maximize2 className="size-4" />
                  </button>
                </div>
              </div>

              {/* Pill-shaped Chart Type Radio Selectors */}
              <div
                className="py-2.5 flex flex-wrap items-center gap-1.5 border-b border-slate-100 dark:border-zinc-700/60"
                role="radiogroup"
              >
                {card.options.map((opt) => {
                  const isSelected = card.activeChartId === opt.id
                  const Icon = opt.icon
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      role="radio"
                      aria-checked={isSelected}
                      onClick={() =>
                        handleSelectCardChart(card, opt.id)
                      }
                      style={isSelected ? { backgroundColor: activePalette.primary } : undefined}
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-all cursor-pointer ${
                        isSelected
                          ? "text-white shadow-xs font-bold scale-[1.02]"
                          : "bg-slate-50 dark:bg-zinc-800 text-slate-600 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-zinc-700 border border-slate-200/60 dark:border-zinc-700"
                      }`}
                      title={`Switch to ${opt.title}`}
                    >
                      <div
                        className={`size-3 rounded-full flex items-center justify-center border transition-all ${
                          isSelected
                            ? "border-white bg-white/20"
                            : "border-slate-300 dark:border-zinc-600 bg-white dark:bg-zinc-800"
                        }`}
                      >
                        {isSelected && <div className="size-1 rounded-full bg-white shadow-xs" />}
                      </div>

                      <Icon className={`size-3 ${isSelected ? "text-white" : "text-slate-400"}`} />
                      <span className="truncate">{opt.title.replace(" Chart", "")}</span>
                    </button>
                  )
                })}
                {card.trendKey && <div className="ml-auto">{renderTrendInterval(card)}</div>}
              </div>
            </div>

            {/* Chart Canvas & Legend */}
            <div className="pt-2 flex-1 flex flex-col justify-center">
              {pendingCharts[card.key] && (
                <p role="status" className="text-xs text-slate-600 dark:text-zinc-300">Preparing chart...</p>
              )}
              <div className="flex items-center justify-end gap-2.5 text-[9px] font-medium text-slate-400 dark:text-zinc-500 mb-1">
                <span className="flex items-center gap-1">
                  <span
                    className="size-1.5 rounded-full"
                    style={{ backgroundColor: activePalette.primary }}
                  />{" "}
                  Primary
                </span>
                <span className="flex items-center gap-1">
                  <span
                    className="size-1.5 rounded-full"
                    style={{ backgroundColor: activePalette.secondary }}
                  />{" "}
                  Highlight
                </span>
              </div>

              {backendStatus === "loading" ? (
                <div className="h-44 sm:h-48 w-full flex flex-col items-center justify-center gap-2 text-slate-400 dark:text-zinc-500 animate-pulse">
                  <Loader2 className="size-6 animate-spin text-[#7c3aed]" />
                  <span className="text-xs font-medium">Calculating visualization...</span>
                </div>
              ) : (
                <ChartCanvas
                  analysisTypeId={card.analysisType}
                  activeChartId={card.activeChartId}
                  storyConfig={card.story}
                  palette={activePalette}
                />
              )}
              {densityErrors[card.key] && (
                <p role="status" className="mt-2 text-xs text-slate-600 dark:text-zinc-300">{densityErrors[card.key]}</p>
              )}
            </div>
          </div>
        ))}
      </div>

      <dialog ref={expandedDialog} onClose={() => setExpandedChartKey(null)} aria-labelledby="expanded-chart-title"
        className="m-auto max-h-[94dvh] w-[94vw] max-w-6xl overflow-auto rounded-2xl border border-slate-200 bg-white p-5 text-slate-800 shadow-xl backdrop:bg-slate-950/60 dark:border-zinc-700 dark:bg-[#22252c] dark:text-zinc-100 sm:p-8">
        {expandedCard && (
          <>
            <div className="mb-4 flex items-start justify-between gap-3">
              <div>
                <h3 id="expanded-chart-title" className="wrap-anywhere text-lg font-bold">{expandedCard.title}</h3>
                <p className="text-sm text-slate-500 dark:text-zinc-400">
                  {expandedCard.options.find((option) => option.id === expandedCard.activeChartId)?.title}
                  {expandedCard.story.trendInterval && ` · ${expandedCard.story.trendInterval} grouping`}
                </p>
              </div>
              <div className="flex items-center gap-1">
                {renderChartDownload(expandedCard)}
                <button type="button" aria-label="Close expanded chart" onClick={() => expandedDialog.current?.close()}
                  className="rounded-md p-2 hover:bg-slate-100 dark:hover:bg-zinc-700">
                  <X className="size-5" />
                </button>
              </div>
            </div>
            {pngError && <p role="alert" className="mb-3 text-sm text-rose-700 dark:text-rose-300">{pngError}</p>}
            {expandedCard.trendKey && (
              <div className="mb-3 flex flex-wrap items-center gap-3">
                {renderTrendInterval(expandedCard)}
                {isRegrouping && <span role="status" className="text-xs text-slate-600 dark:text-zinc-300">Updating time grouping…</span>}
                {backendError && <span role="alert" className="text-xs text-rose-700 dark:text-rose-300">{backendError}</span>}
              </div>
            )}
            <ExpandedChartView key={JSON.stringify([analysisScope, expandedCard.key, expandedCard.activeChartId, expandedCard.story.trendInterval])}
              analysisTypeId={expandedCard.analysisType} activeChartId={expandedCard.activeChartId}
              storyConfig={expandedCard.story} palette={activePalette} />
          </>
        )}
      </dialog>

      {/* 3. Plain English Explanation, In Simple Words, and Recommended Next Step */}
      {insightsError ? (
        <p role="status" className="mt-6 text-sm text-rose-700 dark:text-rose-300">Insights could not be loaded. Your statistics and charts are available.</p>
      ) : backendStatus !== "error" && (
        <InsightsBox
          datasetName={datasetMeta?.name}
          chartExplanation={narrative.chartExplanation}
          takeawayMessage={bottomLine}
          insights={narrative.insights}
          confirmedColumns={confirmedColumns}
          actionRecommendation={nextStep}
          isLoading={backendStatus === "loading" || isInsightsLoading}
          explanationSource={narrative.explanationSource}
        />
      )}
      {projectId && (
        <div className="mt-6 flex flex-wrap items-center justify-end gap-3 border-t border-slate-200 pt-4 dark:border-zinc-700">
          {saveState === "error" && <p role="alert" className="text-sm text-rose-700 dark:text-rose-300">{saveError}</p>}
          {saveState === "saved" && <p role="status" className="text-sm text-emerald-700 dark:text-emerald-300">Project saved.</p>}
          <button type="button" disabled={!canSave || saveState === "saving"} onClick={saveProject}
            className="rounded-xl bg-[#4a7ff7] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#3870ec] disabled:opacity-50">
            {saveState === "saving" ? "Saving project..." : "Save Project"}
          </button>
        </div>
      )}
    </div>
  )
}

export default StoryDashboard
