"use client"

import React, { useState, useEffect, useMemo, useRef } from "react"
import {
  AlertTriangle,
  X,
  FileSpreadsheet,
  Copy,
  CheckCircle2,
  Database,
  ArrowRight,
  Sparkles,
  Check,
  Split,
  Combine,
  Wand2,
  SlidersHorizontal,
  ArrowLeft,
  ShieldAlert,
  Trash2,
  AlertCircle,
  Table,
  Eye,
  ChevronDown,
  Plus,
  Edit3,
} from "lucide-react"
import {
  DatasetErrorInspectorModal,
  DatasetErrorInspectorContent,
  ActiveIssue,
  InspectorViewMode,
  getSampleRows,
  checkCellError,
} from "@/components/dataset-error-inspector-modal"

// ==========================================
// 1. Interfaces & Types
// ==========================================

export interface MissingValueItem {
  backendKey?: string
  columnName: string
  count: number
  dataType?: "text" | "numeric" | "date" | "identifier"
  defaultFill?: string
  percentage?: number
  hasCurrencyOrUnits?: boolean
  canConvertCurrency?: boolean
  isBoolean?: boolean
  meanRequiresConversion?: boolean
  modeAvailable?: boolean
  modeNumericConversions?: string[]
  isExceededLimit?: boolean
  limitThreshold?: number
}

export interface FormatOption {
  id: string
  label: string
  example: string
  frequency?: string
}

export interface FormatErrorItem {
  columnName: string
  backendKey?: string
  count: number
  detail?: string
  columnType?: string
  detectedFormats: FormatOption[]
  selectedFormat?: string
  preserveFormat?: boolean
}

export interface DuplicateRowItem {
  id: string
  rowIndex: number // 1-based index (e.g. Row 14)
  duplicateOfIndex: number // (e.g. matches Row 3)
  matchType: "exact" | "partial"
  matchRate: string // e.g. "100% Match"
  rowData: Record<string, string> // key cell previews
  reason?: string
  newlyCreated?: boolean
}

export interface ValidationReport {
  missingValues?: MissingValueItem[]
  formatErrors?: FormatErrorItem[]
  duplicateRows?: DuplicateRowItem[]
  isCleaned?: boolean
  cleaningSummary?: CleaningDecisions & {
    formatLabels?: Record<string, string>
    counts?: { columns: Record<string, { filled: number; format_changed: number }>; duplicates_removed: number }
  }
  datasetRevision?: string
  originalIssuePercentages?: Record<string, number>
  formatIssueRows?: Record<string, Record<number, "invalid" | "ambiguous" | "inconsistent">>
  dateMissingRows?: Record<string, number[]>
  previewRows?: any[]
  previewColumns?: string[]
  booleanColumns?: string[]
  columnCategories?: {
    numerical?: string[]
    categorical?: string[]
    datetime?: string[]
    boolean?: string[]
    identifier?: string[]
  }
  isPreviewLoading?: boolean
}

export interface CleaningDecisions {
  missingFillValues: Record<string, string>
  customFillColumns?: string[]
  selectedFormats: Record<string, string | string[]>
  removedDuplicateRowIndices?: number[]
  duplicateRowsAction?: "remove_duplicates" | "keep_all"
  excludedColumns?: string[]
}

export function isConversionOption(id: string): boolean {
  return id === "convert_words" || id === "clean_currency" || id === "clean_separators"
}

export interface PresetOption {
  value: string
  label: string
  tooltip: string
}

export function getColumnType(item: MissingValueItem): "text" | "numeric" | "date" | "identifier" {
  if (item.dataType) return item.dataType
  const name = item.columnName.toLowerCase()
  const idTerms = [
    "phone", "mobile", "telephone", "tel", "cellphone",
    "national_id", "nationalid", "identity", "iqama", "ssn",
    "passport", "postal_code", "zip_code", "zipcode",
    "customer_id", "employee_id", "user_id", "account_id"
  ]
  if (idTerms.some((term) => name.includes(term))) {
    return "identifier"
  }
  if (
    name.includes("date") ||
    name.includes("time") ||
    name.includes("year") ||
    name.includes("month") ||
    name.includes("day") ||
    name.includes("stamp")
  ) {
    return "date"
  }
  if (
    name.includes("rate") ||
    name.includes("discount") ||
    name.includes("price") ||
    name.includes("amount") ||
    name.includes("count") ||
    name.includes("subscribers") ||
    name.includes("sales") ||
    name.includes("revenue") ||
    name.includes("metric") ||
    name.includes("total") ||
    name.includes("cost") ||
    name.includes("profit") ||
    name.includes("score") ||
    name.includes("num") ||
    name.includes("qty") ||
    name.includes("quantity") ||
    name.includes("charges")
  ) {
    return "numeric"
  }
  return "text"
}

export const PRESETS_BY_TYPE: Record<"text" | "numeric" | "date" | "identifier", PresetOption[]> = {
  text: [
    { value: "mode", label: "mode", tooltip: "Fill missing values with Mode (Most Frequent Value for text/categorical columns)" },
    { value: "null", label: "null", tooltip: "Normalize to standardized null marker" },
    { value: "None", label: "None", tooltip: "General None representation" },
    { value: "N/A", label: "N/A", tooltip: "Not Available string representation" },
  ],
  numeric: [
    { value: "mean", label: "mean", tooltip: "Impute missing values with Mean (Average of numeric values in this column)" },
    { value: "mode", label: "mode", tooltip: "Fill missing values with the most frequent valid number" },
    { value: "NaN", label: "NaN", tooltip: "Not a Number (standard numeric missing value)" },
    { value: "null", label: "null", tooltip: "Standard null internal marker" },
    { value: "None", label: "None", tooltip: "General None marker" },
  ],
  date: [
    { value: "mode", label: "mode", tooltip: "Fill missing dates with Mode (Most Frequent Date in this column)" },
    { value: "NaT", label: "NaT", tooltip: "Not a Time (standard datetime missing marker)" },
    { value: "null", label: "null", tooltip: "Standard null internal marker" },
    { value: "None", label: "None", tooltip: "General None placeholder" },
  ],
  identifier: [
    { value: "null", label: "null", tooltip: "Keep missing identifiers as null" },
  ],
}

export function getDefaultFillForType(
  type: "text" | "numeric" | "date" | "identifier",
  defaultFill?: string,
): string {
  if (type === "numeric") return "mean"
  if (type === "text") return "mode"
  if (type === "identifier") return "null"

  const recommended = defaultFill?.toLowerCase()
  if (recommended === "leave_missing") return "NaT"
  return PRESETS_BY_TYPE.date.find((preset) => preset.value.toLowerCase() === recommended)?.value ?? "mode"
}

/** Returns the default choice for one column. Mean is never the default while currencies or units remain. */
export function getDefaultFillForColumn(item: MissingValueItem): string {
  const type = getColumnType(item)
  if (type === "numeric" && (item.hasCurrencyOrUnits || item.meanRequiresConversion)) return "NaN"
  const fill = getDefaultFillForType(type, item.defaultFill)
  return fill === "mode" && item.modeAvailable === false ? "" : fill
}

function canUseMode(item: MissingValueItem, formats: string[]): boolean {
  return item.modeAvailable !== false ||
    formats.some((format) => item.modeNumericConversions?.includes(format))
}

/** Returns the preset buttons for one column. Mean is hidden when the values cannot be converted safely. */
export function getPresetsForColumn(item: MissingValueItem): PresetOption[] {
  const presets = PRESETS_BY_TYPE[getColumnType(item)]
  if (item.hasCurrencyOrUnits && !item.canConvertCurrency) {
    return presets.filter((preset) => preset.value !== "mean")
  }
  return presets
}

function meanNeedsFormat(item: MissingValueItem, formats: string[]): boolean {
  if (item.hasCurrencyOrUnits) return !item.canConvertCurrency || !formats.includes("clean_currency")
  return Boolean(item.meanRequiresConversion && !formats.some(isConversionOption))
}

const PLAIN_NUMBER = /^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$/

function customFillProblem(item: MissingValueItem, value: string, wholeNumber: boolean): string | undefined {
  if (!value) return
  const type = getColumnType(item)
  const lower = value.toLowerCase()
  if (/^(?:null|none|na|n\/a|nan|nat|-|--|unknown|error|leave_missing)$/.test(lower)) {
    return "choose a missing-value preset to keep the cell missing."
  }
  if (type === "numeric" && (!PLAIN_NUMBER.test(value) || !Number.isFinite(Number(value)))) {
    return "enter a finite number, such as 25 or 12.5."
  }
  if (type === "numeric" && wholeNumber && !Number.isInteger(Number(value))) {
    return "enter a whole number."
  }
  if (type === "date") {
    const parsed = new Date(value + "T00:00:00Z")
    const year = Number(value.slice(0, 4))
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || year < 1900 || year > 2100 || !Number.isFinite(parsed.getTime()) ||
        parsed.toISOString().slice(0, 10) !== value) return "enter a valid date from 1900 to 2100 in YYYY-MM-DD format."
  }
  if (item.isBoolean && !/^(?:true|false|yes|no|0|1)$/.test(lower)) {
    return "enter True or False."
  }
  if (/^(?:#value!|#ref!|#num!|#n\/a|\?\?\??|null!|#div\/0!|#name\?)$/.test(lower)) {
    return "enter a value without an error marker."
  }
  if (type === "identifier") {
    const phone = /phone|mobile|telephone|tel|cell_phone|contact_no|contact_number|fax/.test(
      item.columnName.toLowerCase().replace(/[\s-]+/g, "_")
    )
    if (!/[\p{L}\p{N}]/u.test(value) || /[\r\n]/.test(value) || value.length > 120 ||
        value.split(/\s+/).length > 5 || (phone && (/[a-z\u0600-\u06ff]/i.test(value) || value.replace(/\D/g, "").length < 3))) {
      return "enter a valid identifier."
    }
  }
}

/**
 * Lists the selections that the server would reject, so the user can fix them
 * before pressing Apply. Messages only mention options that are visible on screen.
 */
export function findCleaningSelectionProblems(
  missingValues: MissingValueItem[],
  missingFillValues: Record<string, string>,
  customModeCols: Record<string, boolean>,
  selectedFormats: Record<string, string[]>,
  formatErrors: FormatErrorItem[] = [],
): string[] {
  const problems: string[] = []
  for (const [column, formats] of Object.entries(selectedFormats)) {
    const item = formatErrors.find((error) => error.columnName === column)
    if (formats.length && (!item || formats.some((id) => !resolveFormatOptionsForColumn(item).some((option) => option.id === id)))) {
      problems.push(`${column}: deselect the unavailable format or reopen the Cleaning Studio.`)
    }
  }
  missingValues.forEach((item) => {
    const column = item.columnName
    const value = (missingFillValues[column] ?? getDefaultFillForColumn(item)).trim()
    if (value === "__EXCLUDE__") return

    // A custom value for a numeric column must be a plain number
    if (customModeCols[column]) {
      const wholeNumber = Boolean(selectedFormats[column]?.includes("integer"))
      const problem = customFillProblem(item, value, wholeNumber)
      if (problem) problems.push(`${column}: ${problem}`)
      return
    }

    // Mean needs the currency to be removed first
    const formats = selectedFormats[column] || []
    if (value === "mode" && !canUseMode(item, formats)) {
      problems.push(`${column}: Mode needs at least one valid value. Deselect it to skip replacement.`)
    }
    if (value === "mean" && meanNeedsFormat(item, formats)) {
      problems.push(
        item.canConvertCurrency
          ? `${column}: mean needs "Clean Currency & Separators" in the Wrong Format Errors tab. Select it, or choose NaN to keep these cells missing.`
          : item.hasCurrencyOrUnits
            ? `${column}: currencies or units cannot be safely combined. Choose NaN to keep these cells missing.`
            : `${column}: select a numeric conversion or choose NaN to keep these cells missing.`,
      )
    }
  })
  return problems
}

export function getMissingStats(item: MissingValueItem, totalRows: number = 350, threshold: number = 20, originalIssuePercentage?: number) {
  const percentage =
    item.percentage !== undefined
      ? item.percentage
      : totalRows > 0
      ? Math.round((item.count / totalRows) * 100)
      : 0
  const issuePercentage = originalIssuePercentage ?? (totalRows > 0 ? item.count * 100 / totalRows : percentage)
  const isExceeded = issuePercentage > threshold

  return {
    threshold,
    percentage,
    issuePercentage,
    isExceeded,
  }
}

/** Resolves format options for a column, providing fallback options if detectedFormats is empty */
export function resolveFormatOptionsForColumn(item: FormatErrorItem): FormatOption[] {
  if (item.preserveFormat) return []
  if (item.detectedFormats && item.detectedFormats.length > 0) {
    return item.detectedFormats
  }
  const colName = item.columnName.toLowerCase()
  const isDate = colName.includes("date") || colName.includes("time") || colName.includes("stamp")
  if (isDate) {
    return [
      { id: "iso", label: "YYYY-MM-DD", example: "2026-03-15", frequency: "82% rows" },
      { id: "eu", label: "DD/MM/YYYY", example: "15/03/2026", frequency: "14% rows" },
      { id: "us", label: "MM/DD/YYYY", example: "03/15/2026", frequency: "4% rows" },
    ]
  }
  if (colName.includes("price") || colName.includes("spent") || colName.includes("cost") || colName.includes("charge")) {
    return [
      { id: "decimal", label: "Standard Decimal", example: "18.50", frequency: "85% rows" },
      { id: "currency", label: "Currency Formatted", example: "$18.50", frequency: "12% rows" },
      { id: "integer", label: "Integer Rounded", example: "19", frequency: "3% rows" },
    ]
  }
  if (colName.includes("quantity") || colName.includes("qty") || colName.includes("count")) {
    return [
      { id: "integer", label: "Standard Integer", example: "10", frequency: "92% rows" },
      { id: "decimal", label: "Decimal Float", example: "10.00", frequency: "8% rows" },
    ]
  }
  return [
    { id: "decimal", label: "Standard Decimal", example: "124.50", frequency: "88% rows" },
    { id: "integer", label: "Integer Rounded", example: "125", frequency: "12% rows" },
  ]
}

// 1. Clean dataset notification alert
function CleanAlert({ onViewDataset }: { onViewDataset?: () => void }) {
  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-2xl border border-emerald-200 dark:border-emerald-500/40 bg-emerald-50/80 dark:bg-emerald-950/20 p-5 text-emerald-800 dark:text-zinc-100 shadow-sm">
        <div className="flex items-center gap-3">
          <div className="flex size-11 items-center justify-center rounded-xl bg-emerald-100 dark:bg-emerald-900/50 text-emerald-600 dark:text-emerald-400 shrink-0">
            <CheckCircle2 className="size-6" />
          </div>
          <div>
            <div className="text-sm font-bold text-emerald-900 dark:text-emerald-300">No remaining issues detected</div>
            <div className="text-xs text-emerald-700 dark:text-zinc-300 mt-0.5">
              Zero missing cells, uniform format data types, and unique column headers. Your data is ready for instant analysis.
            </div>
          </div>
        </div>

        {onViewDataset && (
          <button
            type="button"
            onClick={onViewDataset}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 px-4 py-2 text-xs font-bold text-white shadow-xs cursor-pointer transition-all active:scale-95 shrink-0"
          >
            <Table className="size-3.5" />
            <span>View Cleaned Dataset</span>
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="flex flex-col items-center justify-center rounded-xl border border-slate-200/80 dark:border-zinc-800 bg-slate-50/70 dark:bg-[#252831] p-3.5 text-center">
          <div className="flex size-7 items-center justify-center rounded-full bg-emerald-100 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-400 mb-1.5">
            <Check className="size-4" />
          </div>
          <span className="text-[11px] font-semibold text-slate-700 dark:text-zinc-200">Missing Values</span>
          <span className="text-xs font-bold text-emerald-600 dark:text-emerald-400 mt-0.5">0 Empty Cells</span>
        </div>

        <div className="flex flex-col items-center justify-center rounded-xl border border-slate-200/80 dark:border-zinc-800 bg-slate-50/70 dark:bg-[#252831] p-3.5 text-center">
          <div className="flex size-7 items-center justify-center rounded-full bg-emerald-100 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-400 mb-1.5">
            <Check className="size-4" />
          </div>
          <span className="text-[11px] font-semibold text-slate-700 dark:text-zinc-200">Format Consistency</span>
          <span className="text-xs font-bold text-emerald-600 dark:text-emerald-400 mt-0.5">Uniform Formats</span>
        </div>

        <div className="flex flex-col items-center justify-center rounded-xl border border-slate-200/80 dark:border-zinc-800 bg-slate-50/70 dark:bg-[#252831] p-3.5 text-center">
          <div className="flex size-7 items-center justify-center rounded-full bg-emerald-100 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-400 mb-1.5">
            <Check className="size-4" />
          </div>
          <span className="text-[11px] font-semibold text-slate-700 dark:text-zinc-200">Duplicate Rows</span>
          <span className="text-xs font-bold text-emerald-600 dark:text-emerald-400 mt-0.5">0 Duplicates</span>
        </div>
      </div>
    </div>
  )
}

// ==========================================
// 2. Data Quality Report Modal
// Supports Side-by-Side Popup
// ==========================================

export function DataValidationModal({
  isOpen,
  onClose,
  onProceed,
  onSkip,
  onCancel,
  onOpenCleaning,
  onInspect,
  report,
  datasetMeta,
  isPreviewLoading,
}: {
  isOpen: boolean
  onClose: () => void
  onProceed?: () => void
  onSkip?: () => void
  onCancel?: () => void
  onOpenCleaning?: () => void
  onInspect?: () => void
  report?: ValidationReport
  datasetMeta?: any
  isPreviewLoading?: boolean
}) {
  // Side-by-side Inspector State
  const [inspectorOpen, setInspectorOpen] = useState(false)
  const [inspectorTargetCol, setInspectorTargetCol] = useState<string | undefined>()
  const [inspectorActiveIssue, setInspectorActiveIssue] = useState<ActiveIssue | null>(null)
  const [inspectorViewMode, setInspectorViewMode] = useState<InspectorViewMode>("all")

  // Configurable Missing Data Threshold (Default: 20%)
  const [missingThreshold, setMissingThreshold] = useState<number>(20)
  const [customModeCols, setCustomModeCols] = useState<Record<string, boolean>>({})
  const [activeTab, setActiveTab] = useState<"missing" | "format" | "duplicates">("missing")

  useEffect(() => {
    if (!report) return
    if (report.missingValues && report.missingValues.length > 0) {
      setActiveTab("missing")
    } else if (report.formatErrors && report.formatErrors.length > 0) {
      setActiveTab("format")
    } else if (report.duplicateRows && report.duplicateRows.length > 0) {
      setActiveTab("duplicates")
    }
  }, [report])

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape" && isOpen && !inspectorOpen) onClose()
    }
    window.addEventListener("keydown", onKeyDown)
    return () => window.removeEventListener("keydown", onKeyDown)
  }, [isOpen, onClose, inspectorOpen])

  if (!isOpen) return null

  const rowCount = datasetMeta?.rowCount ?? 0
  const colCount = datasetMeta?.colCount ?? datasetMeta?.columns?.length ?? 0

  const hasMissing = Boolean(report?.missingValues && report.missingValues.length > 0)
  const hasFormat = Boolean(report?.formatErrors && report.formatErrors.length > 0)
  const hasDuplicates = Boolean(report?.duplicateRows && report.duplicateRows.length > 0)
  const hasIssues = hasMissing || hasFormat || hasDuplicates

  const totalMissing = report?.missingValues?.reduce((acc, curr) => acc + curr.count, 0) || 0
  const totalFormatErrors = report?.formatErrors?.reduce((acc, curr) => acc + curr.count, 0) || 0
  const totalDuplicates = report?.duplicateRows?.length || 0

  const missingCount = report?.missingValues?.length || 0
  const formatCount = report?.formatErrors?.length || 0
  const duplicateCount = report?.duplicateRows?.length || 0

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-2 sm:p-4 animate-in fade-in duration-200">
      <div className="fixed inset-0 bg-black/60 backdrop-blur-xs" onClick={onClose} />

      {/* Main Data Quality Report Window */}
      <div className="relative z-10 w-full max-w-5xl max-h-[94dvh] flex flex-col rounded-2xl border border-slate-200 dark:border-zinc-700 bg-white dark:bg-[#1e2026] shadow-2xl overflow-hidden">
          {/* Header */}
          <div className="p-4 sm:p-5 pb-3.5 border-b border-slate-100 dark:border-zinc-800 flex items-center justify-between shrink-0">
            <div className="flex items-center gap-3">
              <div
                className={`flex size-10 items-center justify-center rounded-xl shadow-2xs ${
                  hasIssues
                    ? "bg-amber-50 dark:bg-amber-950/40 text-[#e99842] border border-amber-200/80 dark:border-amber-800/50"
                    : "bg-emerald-50 dark:bg-emerald-950/40 text-emerald-600 dark:text-emerald-400 border border-emerald-200/80 dark:border-emerald-800/50"
                }`}
              >
                {hasIssues ? <AlertTriangle className="size-5" /> : <CheckCircle2 className="size-5" />}
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h3 className="text-base font-bold text-slate-800 dark:text-zinc-100">
                    {hasIssues ? "Data Quality Report" : "No remaining issues detected"}
                  </h3>
                  <span
                    className={`rounded-full text-[10px] font-bold px-2 py-0.5 ${
                      hasIssues
                        ? "bg-amber-100 dark:bg-amber-900/50 text-amber-800 dark:text-amber-300"
                        : "bg-emerald-100 dark:bg-emerald-900/50 text-emerald-800 dark:text-emerald-300"
                    }`}
                  >
                    {hasIssues ? "Inspection Report" : "All Checks Passed"}
                  </span>
                </div>
                <p className="text-xs text-slate-500 dark:text-zinc-400 mt-0.5">
                  {hasIssues
                    ? "Three main issue types detected. Inspect each or proceed directly."
                    : "Zero issues detected. All columns and rows have passed validation checks."}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="p-1 rounded-lg text-slate-400 hover:text-slate-600 dark:hover:text-zinc-200 cursor-pointer"
            >
              <X className="size-4" />
            </button>
          </div>

          {/* Dataset Summary & Header View Dataset button */}
          <div className="px-4 sm:px-5 py-2.5 bg-slate-50 dark:bg-[#252831] border-b border-slate-100 dark:border-zinc-800 flex items-center justify-between text-xs shrink-0">
            <div className="flex items-center gap-2 sm:gap-4 truncate">
              <div className="flex items-center gap-1.5 text-slate-700 dark:text-zinc-200 truncate">
                <Database className="size-3.5 text-[#4a7ff7] shrink-0" />
                <span className="font-semibold truncate">{datasetMeta?.name || "Uploaded Dataset"}</span>
              </div>
              <span className="text-slate-300 dark:text-zinc-600">&bull;</span>
              <span className="text-slate-500 dark:text-zinc-400 font-medium shrink-0">
                {rowCount.toLocaleString()} rows &bull; {colCount} cols
              </span>
            </div>

            <button
                type="button"
                onClick={() => {
                  setInspectorTargetCol(undefined)
                  setInspectorActiveIssue(null)
                  setInspectorViewMode("all")
                  onInspect?.()
                  setInspectorOpen(true)
                }}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-bold cursor-pointer transition-all shadow-2xs ${
                  inspectorOpen && inspectorViewMode === "all"
                    ? "bg-[#4a7ff7] text-white border-[#4a7ff7]"
                    : "border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-800 text-slate-800 dark:text-zinc-100 hover:bg-slate-50 hover:border-[#4a7ff7]"
                }`}
                title="View dataset table filtered to all detected issues"
              >
                <Table className="size-3.5 text-[#4a7ff7]" />
                <span>{report?.isCleaned ? "View Cleaned Dataset" : "View Dataset"}</span>
              </button>
          </div>

          {/* Tabs Navigation - Sticky under header */}
          <div className="px-4 sm:px-6 bg-white dark:bg-[#1e2026] border-b border-slate-200 dark:border-zinc-800 shrink-0">
            <div className="flex items-center gap-2 sm:gap-4 overflow-x-auto -mb-px">
              <button
                type="button"
                onClick={() => setActiveTab("missing")}
                className={`inline-flex items-center gap-2 py-3 px-1 border-b-2 font-medium text-xs sm:text-sm cursor-pointer transition-colors whitespace-nowrap ${
                  activeTab === "missing"
                    ? "border-[#4a7ff7] text-[#4a7ff7] dark:text-[#60a5fa] font-bold"
                    : "border-transparent text-slate-500 hover:text-slate-700 dark:text-zinc-400 dark:hover:text-zinc-200"
                }`}
              >
                <FileSpreadsheet className={`size-4 ${activeTab === "missing" ? "text-[#4a7ff7]" : "text-slate-400"}`} />
                <span>Missing Values</span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                    activeTab === "missing"
                      ? "bg-blue-100 text-[#1d4ed8] dark:bg-blue-900/50 dark:text-blue-300"
                      : missingCount > 0
                      ? "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
                      : "bg-slate-100 text-slate-500 dark:bg-zinc-800 dark:text-zinc-400"
                  }`}
                >
                  {missingCount}
                </span>
              </button>

              <button
                type="button"
                onClick={() => setActiveTab("format")}
                className={`inline-flex items-center gap-2 py-3 px-1 border-b-2 font-medium text-xs sm:text-sm cursor-pointer transition-colors whitespace-nowrap ${
                  activeTab === "format"
                    ? "border-[#4a7ff7] text-[#4a7ff7] dark:text-[#60a5fa] font-bold"
                    : "border-transparent text-slate-500 hover:text-slate-700 dark:text-zinc-400 dark:hover:text-zinc-200"
                }`}
              >
                <AlertTriangle className={`size-4 ${activeTab === "format" ? "text-[#4a7ff7]" : "text-slate-400"}`} />
                <span>Wrong Format Errors</span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                    activeTab === "format"
                      ? "bg-blue-100 text-[#1d4ed8] dark:bg-blue-900/50 dark:text-blue-300"
                      : formatCount > 0
                      ? "bg-blue-100 text-blue-800 dark:bg-blue-950/60 dark:text-blue-300"
                      : "bg-slate-100 text-slate-500 dark:bg-zinc-800 dark:text-zinc-400"
                  }`}
                >
                  {formatCount}
                </span>
              </button>

              <button
                type="button"
                onClick={() => setActiveTab("duplicates")}
                className={`inline-flex items-center gap-2 py-3 px-1 border-b-2 font-medium text-xs sm:text-sm cursor-pointer transition-colors whitespace-nowrap ${
                  activeTab === "duplicates"
                    ? "border-[#4a7ff7] text-[#4a7ff7] dark:text-[#60a5fa] font-bold"
                    : "border-transparent text-slate-500 hover:text-slate-700 dark:text-zinc-400 dark:hover:text-zinc-200"
                }`}
              >
                <Copy className={`size-4 ${activeTab === "duplicates" ? "text-[#4a7ff7]" : "text-slate-400"}`} />
                <span>Duplicate Rows</span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                    activeTab === "duplicates"
                      ? "bg-blue-100 text-[#1d4ed8] dark:bg-blue-900/50 dark:text-blue-300"
                      : duplicateCount > 0
                      ? "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300"
                      : "bg-slate-100 text-slate-500 dark:bg-zinc-800 dark:text-zinc-400"
                  }`}
                >
                  {duplicateCount}
                </span>
              </button>
            </div>
          </div>

          {/* Scrollable Error Sections */}
          <div className="min-h-0 flex-1 overflow-y-auto p-3 sm:p-5 space-y-4">
            {!hasIssues ? (
              <CleanAlert onViewDataset={() => {
                setInspectorTargetCol(undefined)
                setInspectorActiveIssue(null)
                setInspectorViewMode("all")
                onInspect?.()
                setInspectorOpen(true)
              }} />
            ) : (
              <>
                {/* 1. Missing Values Section */}
                {activeTab === "missing" && (
                  hasMissing ? (
                  <div className="rounded-xl border border-amber-200 dark:border-amber-500/40 bg-amber-50/50 dark:bg-amber-950/15 p-3.5 sm:p-4 text-xs space-y-3">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2 text-amber-900 dark:text-amber-300 font-bold">
                        <FileSpreadsheet className="size-4 text-[#e99842]" />
                        <span className="uppercase tracking-wider">Missing Values ({totalMissing} empty cells)</span>
                      </div>
                    </div>

                    {/* Columns List */}
                    <div className="space-y-1.5">
                      {report?.missingValues?.map((m) => {
                        const stats = getMissingStats(m, rowCount, missingThreshold, report.originalIssuePercentages?.[m.columnName])

                        return (
                          <div
                            key={m.columnName}
                            className="flex flex-col sm:flex-row sm:items-center justify-between rounded-lg border border-amber-200/80 dark:border-zinc-700 bg-white dark:bg-[#252831] px-3 py-2 text-slate-800 dark:text-zinc-100 gap-1.5"
                          >
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className={`size-2 rounded-full ${stats.isExceeded ? "bg-rose-500" : "bg-[#e99842]"}`} />
                              <span className="min-w-0 wrap-anywhere font-mono font-bold text-slate-900 dark:text-zinc-100">{m.columnName}</span>
                              {stats.isExceeded && (
                                <span className="inline-flex items-center gap-1 rounded bg-rose-100 dark:bg-rose-950/80 px-1.5 py-0.5 text-[9px] font-bold text-rose-800 dark:text-rose-300 border border-rose-300 dark:border-rose-800">
                                  <AlertTriangle className="size-2.5 text-rose-600" />
                                  Exceeds {missingThreshold}% Limit ({Number(stats.issuePercentage.toFixed(4))}%)
                                </span>
                              )}
                            </div>

                            <div className="flex items-center gap-2 shrink-0">
                              <span className="text-[11px] font-bold text-amber-800 dark:text-amber-400">
                                {m.count} empty cells
                              </span>
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  </div>
                  ) : (
                    <div className="flex flex-col items-center justify-center p-8 sm:p-12 text-center rounded-2xl border border-dashed border-emerald-200 dark:border-emerald-800/60 bg-emerald-50/40 dark:bg-emerald-950/15">
                      <div className="flex size-10 items-center justify-center rounded-xl bg-emerald-100 dark:bg-emerald-900/40 text-emerald-600 dark:text-emerald-300 mb-3">
                        <Check className="size-5 stroke-[2.5]" />
                      </div>
                      <div className="text-sm font-bold text-slate-800 dark:text-zinc-100">
                        No Missing Values Detected
                      </div>
                      <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1 max-w-sm">
                        All columns in this dataset are complete with no null or missing records.
                      </p>
                    </div>
                  )
                )}

                {/* 2. Wrong Format Section */}
                {activeTab === "format" && (
                  hasFormat ? (
                  <div className="rounded-xl border border-blue-200 dark:border-blue-500/40 bg-blue-50/50 dark:bg-blue-950/15 p-3.5 sm:p-4 text-xs space-y-3">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2 text-blue-900 dark:text-sky-300 font-bold">
                        <AlertTriangle className="size-4 text-[#4a7ff7]" />
                        <span className="uppercase tracking-wider">Wrong Format ({totalFormatErrors} rows)</span>
                      </div>
                    </div>

                    <div className="space-y-1.5">
                      {report?.formatErrors?.map((f) => (
                        <div
                          key={f.columnName}
                          className="flex flex-col sm:flex-row sm:items-center justify-between rounded-lg border border-blue-200/80 dark:border-zinc-700 bg-white dark:bg-[#252831] px-3 py-2 text-slate-800 dark:text-zinc-100 gap-1.5"
                        >
                          <div className="flex items-center gap-2">
                            <span className="size-2 rounded-full bg-[#4a7ff7]" />
                            <span className="min-w-0 wrap-anywhere font-mono font-bold text-slate-900 dark:text-zinc-100">{f.columnName}</span>
                            {(report.originalIssuePercentages?.[f.columnName] ?? 0) > missingThreshold && (
                              <span className="font-bold text-rose-700 dark:text-rose-300">Exceeds {missingThreshold}% threshold</span>
                            )}
                          </div>
                          <div className="flex items-center gap-2 shrink-0">
                            <span className="text-[11px] font-bold text-blue-700 dark:text-sky-400">
                              {f.count} format errors
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                  ) : (
                    <div className="flex flex-col items-center justify-center p-8 sm:p-12 text-center rounded-2xl border border-dashed border-emerald-200 dark:border-emerald-800/60 bg-emerald-50/40 dark:bg-emerald-950/15">
                      <div className="flex size-10 items-center justify-center rounded-xl bg-emerald-100 dark:bg-emerald-900/40 text-emerald-600 dark:text-emerald-300 mb-3">
                        <Check className="size-5 stroke-[2.5]" />
                      </div>
                      <div className="text-sm font-bold text-slate-800 dark:text-zinc-100">
                        No Format Errors Detected
                      </div>
                      <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1 max-w-sm">
                        All column values match their detected schema and standard data formats.
                      </p>
                    </div>
                  )
                )}

                {/* 3. Duplicate Rows Section */}
                {activeTab === "duplicates" && (
                  hasDuplicates ? (
                  <div className="rounded-xl border border-rose-200 dark:border-rose-500/40 bg-rose-50/40 dark:bg-rose-950/15 p-3.5 sm:p-4 text-xs space-y-3">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2 text-rose-900 dark:text-rose-300 font-bold">
                        <Copy className="size-4 text-rose-600" />
                        <span className="uppercase tracking-wider">Duplicate Rows ({totalDuplicates} detected)</span>
                      </div>
                      <span className="text-[11px] text-slate-500 font-medium">
                        Identical records skew sums &amp; averages
                      </span>
                    </div>

                    <div className="space-y-2">
                      {report?.duplicateRows?.slice(0, 50).map((rowItem) => (
                        <div
                          key={rowItem.id}
                          className="flex items-center justify-between rounded-lg border border-rose-200/80 dark:border-zinc-700 bg-white dark:bg-[#252831] px-3 py-2 text-slate-800 dark:text-zinc-100 gap-2"
                        >
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="size-2 rounded-full bg-rose-500" />
                            <span className="font-mono font-bold text-rose-700 dark:text-rose-400">
                              Row #{rowItem.rowIndex}
                            </span>
                            <span className="text-[11px] text-slate-400 font-sans">
                              (Duplicates Row #{rowItem.duplicateOfIndex})
                            </span>
                          </div>

                          <div className="flex items-center gap-2 shrink-0">
                            <span className="text-[11px] font-bold text-rose-700 dark:text-rose-400">
                              Duplicate row
                            </span>
                          </div>
                        </div>
                      ))}
                      {report?.duplicateRows && report.duplicateRows.length > 50 && (
                        <div className="p-2 text-center text-xs text-slate-500 dark:text-zinc-400 font-medium">
                          + {(report.duplicateRows.length - 50).toLocaleString()} more duplicate rows detected. Open &quot;View Dataset&quot; to inspect all.
                        </div>
                      )}
                    </div>
                  </div>
                  ) : (
                    <div className="flex flex-col items-center justify-center p-8 sm:p-12 text-center rounded-2xl border border-dashed border-emerald-200 dark:border-emerald-800/60 bg-emerald-50/40 dark:bg-emerald-950/15">
                      <div className="flex size-10 items-center justify-center rounded-xl bg-emerald-100 dark:bg-emerald-900/40 text-emerald-600 dark:text-emerald-300 mb-3">
                        <Check className="size-5 stroke-[2.5]" />
                      </div>
                      <div className="text-sm font-bold text-slate-800 dark:text-zinc-100">
                        No Duplicate Rows Detected
                      </div>
                      <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1 max-w-sm">
                        All rows in this dataset are distinct and unique.
                      </p>
                    </div>
                  )
                )}
              </>
            )}
          </div>

          {/* Footer Actions & Fixed Summary Across All Tabs */}
          <div className="p-4 sm:px-6 sm:py-4 border-t border-slate-100 dark:border-zinc-800 bg-slate-50/70 dark:bg-[#1a1c22] shrink-0 space-y-3">
            {/* Issue Summary Across Tabs */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-semibold text-slate-600 dark:text-zinc-300 text-xs">
                  Total Issues Detected:
                </span>
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="inline-flex items-center gap-1.5 rounded-lg border border-amber-200 dark:border-amber-800/60 bg-amber-50 dark:bg-amber-950/30 px-2.5 py-1 font-mono text-[11px] text-amber-900 dark:text-amber-200">
                    <span className="size-1.5 rounded-full bg-amber-500" />
                    <span>
                      Missing: <strong>{totalMissing > 0 ? `${totalMissing.toLocaleString()} cells (${missingCount} cols)` : "0"}</strong>
                    </span>
                  </span>

                  <span className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200 dark:border-blue-800/60 bg-blue-50 dark:bg-blue-950/30 px-2.5 py-1 font-mono text-[11px] text-blue-900 dark:text-sky-300">
                    <span className="size-1.5 rounded-full bg-[#4a7ff7]" />
                    <span>
                      Formats: <strong>{totalFormatErrors > 0 ? `${totalFormatErrors.toLocaleString()} rows (${formatCount} cols)` : "0"}</strong>
                    </span>
                  </span>

                  <span className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 dark:border-rose-800/60 bg-rose-50 dark:bg-rose-950/30 px-2.5 py-1 font-mono text-[11px] text-rose-900 dark:text-rose-300">
                    <span className="size-1.5 rounded-full bg-rose-500" />
                    <span>
                      Duplicates: <strong>{totalDuplicates > 0 ? `${totalDuplicates.toLocaleString()} rows` : "0"}</strong>
                    </span>
                  </span>
                </div>
              </div>

              {hasIssues && (
                <span className="text-[11px] text-slate-400 dark:text-zinc-500 hidden md:inline">
                  Review issues above or proceed with cleaning
                </span>
              )}
            </div>

            {/* Existing Action Buttons */}
            <div className="flex items-center justify-between pt-1">
              <button
                type="button"
                onClick={onCancel || onClose}
                className="rounded-xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-800 px-4 py-2 text-xs font-semibold text-slate-700 dark:text-zinc-200 hover:bg-slate-50 cursor-pointer transition-colors shadow-2xs"
              >
                Close
              </button>

              <div className="flex items-center gap-2.5">
                {hasIssues ? (
                  <>
                    <button
                      type="button"
                      onClick={onSkip || onClose}
                      title="Proceed with warnings and skip cleaning"
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-800 px-4 py-2 text-xs font-semibold text-slate-700 dark:text-zinc-200 hover:bg-slate-50 dark:hover:bg-zinc-700 cursor-pointer transition-all shadow-2xs"
                    >
                      <span>Proceed with Warnings (Skip Cleaning)</span>
                    </button>

                    {onOpenCleaning && (
                      <button
                        type="button"
                        onClick={onOpenCleaning}
                        className="inline-flex items-center gap-2 rounded-xl bg-[#4a7ff7] hover:bg-[#3870ec] px-5 py-2 text-xs font-semibold text-white shadow-sm cursor-pointer transition-all active:scale-[0.98]"
                      >
                        <Sparkles className="size-3.5 text-[#e99842]" />
                        <span>Clean Data</span>
                        <ArrowRight className="size-3.5" />
                      </button>
                    )}
                  </>
                ) : (
                  <button
                    type="button"
                    onClick={onProceed || onClose}
                    className="inline-flex items-center gap-2 rounded-xl bg-[#4a7ff7] hover:bg-[#3870ec] px-5 py-2 text-xs font-semibold text-white shadow-sm cursor-pointer transition-all active:scale-[0.98]"
                  >
                    <span>Continue</span>
                    <ArrowRight className="size-3.5" />
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>

      {/* Dataset Popup Window - Read-only inspection in Data Quality Report */}
      <DatasetErrorInspectorModal
        isOpen={inspectorOpen}
        onClose={() => {
          setInspectorOpen(false)
          setInspectorActiveIssue(null)
        }}
        datasetName={datasetMeta?.name}
        initialTargetColumn={inspectorTargetCol}
        initialActiveIssue={inspectorActiveIssue}
        initialViewMode={inspectorViewMode}
        report={report}
        datasetMeta={datasetMeta}
        allowCellEditing={false}
        isLoading={Boolean(isPreviewLoading || report?.isPreviewLoading)}
        onOpenCleaning={() => {
          setInspectorOpen(false)
          if (onOpenCleaning) onOpenCleaning()
        }}
      />
    </div>
  )
}

// ==========================================
// 3. Data Cleaning Studio Modal
// ==========================================

const cleaningTabs = ["duplicates", "format", "missing"] as const
type CleaningTab = (typeof cleaningTabs)[number]

export function DataCleaningModal({
  isOpen,
  onClose,
  onBack,
  onApplyCleaning,
  onInspect,
  report,
  datasetMeta,
  isApplying = false,
}: {
  isOpen: boolean
  onClose: () => void
  onBack?: () => void
  onApplyCleaning?: (decisions: CleaningDecisions) => void
  onInspect?: () => void
  report?: ValidationReport
  datasetMeta?: any
  isApplying?: boolean
}) {
  const [missingFillValues, setMissingFillValues] = useState<Record<string, string>>({})
  const [selectedFormats, setSelectedFormats] = useState<Record<string, string[]>>({})
  const [removedDuplicateRowIndices, setRemovedDuplicateRowIndices] = useState<number[]>([])
  const [duplicateRowsAction, setDuplicateRowsAction] = useState<"remove_duplicates" | "keep_all">("remove_duplicates")
  const [missingThreshold, setMissingThreshold] = useState<number>(20)
  const [customModeCols, setCustomModeCols] = useState<Record<string, boolean>>({})
  const [activeTab, setActiveTab] = useState<CleaningTab>("duplicates")
  const [reviewedTabs, setReviewedTabs] = useState<CleaningTab[]>([])
  const initialized = useRef(false)

  const missingCount = report?.missingValues?.length || 0
  const formatCount = report?.formatErrors?.length || 0
  const duplicateCount = report?.duplicateRows?.length || 0
  const issueCounts = { missing: missingCount, format: formatCount, duplicates: duplicateCount }
  const applicableTabs = cleaningTabs.filter((tab) => issueCounts[tab] > 0)
  const firstTab = applicableTabs[0]
  const activeTabIndex = cleaningTabs.indexOf(activeTab)
  const previousTab = applicableTabs.filter((tab) => cleaningTabs.indexOf(tab) < activeTabIndex).at(-1)
  const nextTab = applicableTabs.find((tab) => cleaningTabs.indexOf(tab) > activeTabIndex)
  const isLastTab = activeTab === applicableTabs.at(-1)
  const canApply = isLastTab && applicableTabs.every((tab) => reviewedTabs.includes(tab))

  const reviewTab = (tab: CleaningTab) => {
    setActiveTab(tab)
    if (issueCounts[tab] > 0) {
      setReviewedTabs((prev) => prev.includes(tab) ? prev : [...prev, tab])
    }
  }

  // Side-by-side Inspector State
  const [inspectorOpen, setInspectorOpen] = useState(false)
  const [inspectorTargetCol, setInspectorTargetCol] = useState<string | undefined>()
  const [inspectorActiveIssue, setInspectorActiveIssue] = useState<ActiveIssue | null>(null)
  const [inspectorViewMode, setInspectorViewMode] = useState<InspectorViewMode>("all")
  const rowCount = datasetMeta?.rowCount ?? 0

  useEffect(() => {
    if (!isOpen) {
      initialized.current = false
      return
    }
    if (!report || initialized.current) return
    initialized.current = true

    const initialFills: Record<string, string> = {}
    report.missingValues?.forEach((item) => {
      initialFills[item.columnName] = report.cleaningSummary?.excludedColumns?.includes(item.columnName)
        ? "__EXCLUDE__"
        : getDefaultFillForColumn(item)
    })
    setMissingFillValues(initialFills)
    setCustomModeCols({})

    const initialFormats: Record<string, string[]> = {}
    report.formatErrors?.forEach((item) => {
      // Decimal preserves numeric precision. Other formats can change how values are interpreted.
      const recommended = item.columnType === "Numeric"
        ? resolveFormatOptionsForColumn(item).find((format) => format.id === "decimal")
        : undefined
      if (recommended) {
        initialFormats[item.columnName] = [recommended.id]
      }
    })
    // Preserve explicit deselections when the studio is reopened for this dataset.
    setSelectedFormats((previous) => {
      const selections = { ...initialFormats }
      for (const item of report.formatErrors || []) {
        const prior = previous[item.columnName]
        if (!prior) continue
        const options = resolveFormatOptionsForColumn(item)
        selections[item.columnName] = prior.filter((id) => options.some((option) => option.id === id))
      }
      return selections
    })

    const defaultRemovals = report.cleaningSummary ? [] : report.duplicateRows?.map((row) => row.rowIndex) ?? []
    setRemovedDuplicateRowIndices(defaultRemovals)
    setDuplicateRowsAction(defaultRemovals.length ? "remove_duplicates" : "keep_all")

    setActiveTab(firstTab ?? "missing")
    setReviewedTabs(firstTab ? [firstTab] : [])
  }, [report, isOpen, firstTab])

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape" && isOpen && !inspectorOpen) onClose()
    }
    window.addEventListener("keydown", onKeyDown)
    return () => window.removeEventListener("keydown", onKeyDown)
  }, [isOpen, onClose, inspectorOpen])

  if (!isOpen) return null

  const colCount = datasetMeta?.colCount ?? datasetMeta?.columns?.length ?? 0

  const hasIssues = Boolean(
    report?.missingValues?.length ||
    report?.formatErrors?.length ||
    report?.duplicateRows?.length
  )

  const missingConfiguredCount = (report?.missingValues || []).filter((item) => {
    const currentVal = missingFillValues[item.columnName] ?? getDefaultFillForColumn(item)
    return currentVal !== undefined && currentVal !== ""
  }).length

  const formatConfiguredCount = (report?.formatErrors || []).filter((item) => {
    const active = selectedFormats[item.columnName]
    return Array.isArray(active) ? active.length > 0 : Boolean(active)
  }).length

  const duplicatesToRemoveCount = removedDuplicateRowIndices.length

  // Selections the server would reject; Apply stays disabled until they are fixed
  const selectionProblems = findCleaningSelectionProblems(
    report?.missingValues || [], missingFillValues, customModeCols, selectedFormats, report?.formatErrors || [],
  )

  const handleToggleFormat = (columnName: string, formatId: string) => {
    setSelectedFormats((prev) => {
      const current = prev[columnName] || []
      if (current.includes(formatId)) {
        return { ...prev, [columnName]: current.filter((id) => id !== formatId) }
      }
      const isConversion = isConversionOption(formatId)
      const otherOptions = current.filter((id) => isConversionOption(id) !== isConversion)
      const selection = isConversion ? [formatId, ...otherOptions] : [...otherOptions, formatId]
      return { ...prev, [columnName]: selection }
    })
  }

  const handleApplyClean = () => {
    if (!canApply || isApplying || selectionProblems.length > 0) return
    const normalizedFills: Record<string, string> = {}
    const excludedCols: string[] = []
    Object.entries(missingFillValues).forEach(([col, val]) => {
      if (val === "__EXCLUDE__") {
        excludedCols.push(col)
      } else {
        const value = val.trim()
        normalizedFills[col] = value || "leave_missing"
      }
    })
    const decisions: CleaningDecisions = {
      missingFillValues: normalizedFills,
      customFillColumns: Object.keys(normalizedFills).filter((col) => customModeCols[col] && missingFillValues[col].trim()),
      selectedFormats,
      removedDuplicateRowIndices,
      duplicateRowsAction,
      excludedColumns: excludedCols,
    }
    if (onApplyCleaning) {
      onApplyCleaning(decisions)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-2 sm:p-4 animate-in fade-in duration-200">
      <div className="fixed inset-0 bg-black/60 backdrop-blur-xs" onClick={!isApplying ? onClose : undefined} />

      {/* Main Data Cleaning Modal */}
      <div className="relative z-10 w-full max-w-5xl max-h-[94dvh] flex flex-col rounded-2xl border border-slate-200 dark:border-zinc-700 bg-white dark:bg-[#1e2026] shadow-2xl overflow-hidden">
          {/* Applying Changes Loading Overlay */}
          {isApplying && (
            <div className="absolute inset-0 z-50 flex flex-col items-center justify-center bg-white/90 dark:bg-[#1e2026]/90 backdrop-blur-xs p-8 text-center animate-in fade-in duration-150">
              <div className="flex flex-col items-center justify-center p-8 sm:p-12 text-center rounded-2xl border border-dashed border-slate-200 dark:border-zinc-700 bg-slate-50/70 dark:bg-zinc-900/50 shadow-sm max-w-md w-full">
                <div className="relative mb-4">
                  <div className="size-12 rounded-full border-3 border-slate-200 dark:border-zinc-700 border-t-[#4a7ff7] animate-spin" />
                  <Sparkles className="size-5 text-[#e99842] absolute inset-0 m-auto animate-pulse" />
                </div>
                <div className="text-base font-bold text-slate-800 dark:text-zinc-100">
                  Applying changes...
                </div>
                <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1.5 max-w-xs leading-relaxed">
                  Cleaning your data and checking for remaining issues.
                </p>
              </div>
            </div>
          )}
          {/* Header */}
          <div className="p-4 sm:p-5 pb-3.5 border-b border-slate-100 dark:border-zinc-800 flex items-center justify-between shrink-0">
            <div className="flex items-center gap-3">
              <div className="flex size-10 items-center justify-center rounded-xl bg-blue-50 dark:bg-zinc-800 text-[#4a7ff7] dark:text-[#60a5fa] border border-blue-100 dark:border-zinc-700 shadow-2xs">
                <Sparkles className="size-5 text-[#e99842]" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h3 className="text-base font-bold text-slate-900 dark:text-zinc-100">
                    Data Cleaning Studio
                  </h3>
                  <span className="rounded-full bg-emerald-100 dark:bg-emerald-900/50 text-emerald-700 dark:text-emerald-300 text-[10px] font-bold px-2 py-0.5">
                    Review &amp; Apply
                  </span>
                </div>
                <p className="text-xs text-slate-500 dark:text-zinc-400 mt-0.5">
                  Review duplicate rows, fix formats, then choose how to handle missing values.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="p-1 rounded-lg text-slate-400 hover:text-slate-600 dark:hover:text-zinc-200 cursor-pointer"
            >
              <X className="size-4" />
            </button>
          </div>

          {/* Dataset Summary */}
          <div className="px-4 sm:px-5 py-2.5 bg-slate-50 dark:bg-[#252831] border-b border-slate-100 dark:border-zinc-800 flex items-center justify-between text-xs shrink-0">
            <div className="flex items-center gap-2 sm:gap-4 truncate">
              <div className="flex items-center gap-1.5 text-slate-600 dark:text-zinc-300 truncate">
                <Database className="size-3.5 text-[#4a7ff7] shrink-0" />
                <span className="font-semibold truncate">{datasetMeta?.name || "Uploaded Dataset"}</span>
              </div>
              <span className="text-slate-300 dark:text-zinc-600">&bull;</span>
              <span className="text-slate-500 dark:text-zinc-400 font-medium shrink-0">
                {rowCount.toLocaleString()} rows &bull; {colCount} cols
              </span>
            </div>

            <button
              type="button"
              onClick={() => {
                setInspectorTargetCol(undefined)
                setInspectorActiveIssue(null)
                setInspectorViewMode("all")
                onInspect?.()
                setInspectorOpen(true)
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-800 px-2.5 py-1 text-xs font-bold text-slate-800 dark:text-zinc-100 hover:bg-slate-50 hover:border-[#4a7ff7] shadow-2xs cursor-pointer transition-all"
            >
              <Table className="size-3.5 text-[#4a7ff7]" />
              <span>Inspect Table</span>
            </button>
          </div>

          {/* Tabs Navigation - Sticky under header */}
          <div className="px-4 sm:px-6 bg-white dark:bg-[#1e2026] border-b border-slate-200 dark:border-zinc-800 shrink-0">
            <div className="flex items-center gap-2 sm:gap-4 overflow-x-auto -mb-px">
              <button
                type="button"
                onClick={() => reviewTab("duplicates")}
                className={`inline-flex items-center gap-2 py-3 px-1 border-b-2 font-medium text-xs sm:text-sm cursor-pointer transition-colors whitespace-nowrap ${
                  activeTab === "duplicates"
                    ? "border-[#4a7ff7] text-[#4a7ff7] dark:text-[#60a5fa] font-bold"
                    : "border-transparent text-slate-500 hover:text-slate-700 dark:text-zinc-400 dark:hover:text-zinc-200"
                }`}
              >
                <Copy className={`size-4 ${activeTab === "duplicates" ? "text-[#4a7ff7]" : "text-slate-400"}`} />
                <span>Duplicate Rows</span>
                {reviewedTabs.includes("duplicates") && <Check className="size-3.5 text-emerald-600 dark:text-emerald-400" aria-label="Reviewed" />}
                <span
                  className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                    activeTab === "duplicates"
                      ? "bg-blue-100 text-[#1d4ed8] dark:bg-blue-900/50 dark:text-blue-300"
                      : duplicateCount > 0
                      ? "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300"
                      : "bg-slate-100 text-slate-500 dark:bg-zinc-800 dark:text-zinc-400"
                  }`}
                >
                  {duplicateCount}
                </span>
              </button>

              <button
                type="button"
                onClick={() => reviewTab("format")}
                className={`inline-flex items-center gap-2 py-3 px-1 border-b-2 font-medium text-xs sm:text-sm cursor-pointer transition-colors whitespace-nowrap ${
                  activeTab === "format"
                    ? "border-[#4a7ff7] text-[#4a7ff7] dark:text-[#60a5fa] font-bold"
                    : "border-transparent text-slate-500 hover:text-slate-700 dark:text-zinc-400 dark:hover:text-zinc-200"
                }`}
              >
                <AlertTriangle className={`size-4 ${activeTab === "format" ? "text-[#4a7ff7]" : "text-slate-400"}`} />
                <span>Wrong Format Errors</span>
                {reviewedTabs.includes("format") && <Check className="size-3.5 text-emerald-600 dark:text-emerald-400" aria-label="Reviewed" />}
                <span
                  className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                    activeTab === "format"
                      ? "bg-blue-100 text-[#1d4ed8] dark:bg-blue-900/50 dark:text-blue-300"
                      : formatCount > 0
                      ? "bg-blue-100 text-blue-800 dark:bg-blue-950/60 dark:text-blue-300"
                      : "bg-slate-100 text-slate-500 dark:bg-zinc-800 dark:text-zinc-400"
                  }`}
                >
                  {formatCount}
                </span>
              </button>

              <button
                type="button"
                onClick={() => reviewTab("missing")}
                className={`inline-flex items-center gap-2 py-3 px-1 border-b-2 font-medium text-xs sm:text-sm cursor-pointer transition-colors whitespace-nowrap ${
                  activeTab === "missing"
                    ? "border-[#4a7ff7] text-[#4a7ff7] dark:text-[#60a5fa] font-bold"
                    : "border-transparent text-slate-500 hover:text-slate-700 dark:text-zinc-400 dark:hover:text-zinc-200"
                }`}
              >
                <FileSpreadsheet className={`size-4 ${activeTab === "missing" ? "text-[#4a7ff7]" : "text-slate-400"}`} />
                <span>Missing Values</span>
                {reviewedTabs.includes("missing") && <Check className="size-3.5 text-emerald-600 dark:text-emerald-400" aria-label="Reviewed" />}
                <span
                  className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${
                    activeTab === "missing"
                      ? "bg-blue-100 text-[#1d4ed8] dark:bg-blue-900/50 dark:text-blue-300"
                      : missingCount > 0
                      ? "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
                      : "bg-slate-100 text-slate-500 dark:bg-zinc-800 dark:text-zinc-400"
                  }`}
                >
                  {missingCount}
                </span>
              </button>
            </div>
          </div>

          {/* Scrollable Content: Render ONLY selected tab */}
          <div className="min-h-0 flex-1 overflow-y-auto p-3 sm:p-5 space-y-4">
            {!hasIssues ? (
              <CleanAlert />
            ) : (
              <>
                {/* 1. Missing Values Cleaning Section */}
                {activeTab === "missing" && (
                  Boolean(report?.missingValues?.length) ? (
                  <div className="rounded-2xl border border-amber-200 dark:border-amber-500/40 bg-amber-50/50 dark:bg-amber-950/15 p-4 text-xs space-y-3">
                    <div className="flex items-center gap-2">
                      <div className="flex size-7 items-center justify-center rounded-lg bg-amber-100 dark:bg-amber-500/20 text-[#e99842]">
                        <FileSpreadsheet className="size-4" />
                      </div>
                      <div>
                        <h4 className="text-xs font-bold uppercase tracking-wider text-amber-900 dark:text-amber-300">
                          Missing Values Normalization
                        </h4>
                      </div>
                    </div>

                    <div className="space-y-2.5">
                      {report?.missingValues?.map((item) => {
                        const colType = getColumnType(item)
                        const presets = getPresetsForColumn(item)
                        const stats = getMissingStats(item, rowCount, missingThreshold, report.originalIssuePercentages?.[item.columnName])
                        const defaultFill = getDefaultFillForColumn(item)
                        const currentVal = missingFillValues[item.columnName] ?? defaultFill
                        const isExcluded = currentVal === "__EXCLUDE__"

                        return (
                          <div
                            key={item.columnName}
                            className={`rounded-xl border p-3 text-xs shadow-2xs transition-all ${
                              isExcluded
                                ? "border-rose-300 bg-rose-50/40 dark:bg-rose-950/20 opacity-80"
                                : stats.isExceeded
                                ? "border-amber-300 bg-white dark:bg-[#252831]"
                                : "border-amber-200/90 bg-white dark:bg-[#252831]"
                            }`}
                          >
                            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1.5 mb-2">
                              <div className="flex items-center gap-2 flex-wrap">
                                <span className={`size-2 rounded-full ${isExcluded ? "bg-rose-500" : stats.isExceeded ? "bg-rose-500" : "bg-[#e99842]"}`} />
                                <span className={`min-w-0 wrap-anywhere font-mono font-bold ${isExcluded ? "line-through text-slate-400" : "text-slate-900 dark:text-zinc-100"}`}>
                                  {item.columnName}
                                </span>
                                <span className="rounded px-1.5 py-0.5 text-[9px] font-mono font-bold uppercase bg-slate-100 text-slate-700 dark:bg-zinc-800 dark:text-zinc-300">
                                  {colType}
                                </span>
                                <span className="rounded bg-amber-100/80 dark:bg-amber-950/60 px-2 py-0.5 text-[10px] font-bold text-amber-900 dark:text-amber-200 border border-amber-200 dark:border-amber-800/50">
                                  {item.count} missing ({stats.percentage}%)
                                </span>
                                {stats.isExceeded && (
                                  <span className="inline-flex items-center gap-1 rounded bg-rose-100 dark:bg-rose-950/80 px-1.5 py-0.5 text-[9px] font-bold text-rose-800 dark:text-rose-300 border border-rose-300 dark:border-rose-800">
                                    <AlertTriangle className="size-2.5 text-rose-600" />
                                    Exceeds {missingThreshold}% threshold
                                  </span>
                                )}
                              </div>

                              <button
                                type="button"
                                onClick={() => {
                                  setInspectorTargetCol(item.columnName)
                                  setInspectorViewMode("missing")
                                  setInspectorActiveIssue({
                                    type: "missing",
                                    column: item.columnName,
                                    targetRowIndex: 0,
                                  })
                                  onInspect?.()
                                  setInspectorOpen(true)
                                }}
                                className="inline-flex items-center gap-1 rounded-md border border-amber-300 dark:border-amber-600/60 bg-amber-50 dark:bg-amber-950/50 px-2 py-0.5 text-[10px] font-bold text-amber-900 dark:text-amber-200 hover:bg-amber-100 dark:hover:bg-amber-900/60 cursor-pointer shadow-2xs"
                              >
                                <Table className="size-3 text-amber-600 dark:text-amber-400" />
                                <span>Inspect Rows</span>
                              </button>
                            </div>

                            {/* Preset Selection */}
                            <div className="flex flex-wrap items-center gap-1.5 pt-1">
                              <span className="text-[10px] uppercase font-bold text-slate-500 dark:text-zinc-400 mr-1">Normalize To:</span>
                              {presets.map((preset) => {
                                const needsCurrencyCorrection = preset.value === "mean" &&
                                  meanNeedsFormat(item, selectedFormats[item.columnName] || [])
                                const modeUnavailable = preset.value === "mode" &&
                                  !canUseMode(item, selectedFormats[item.columnName] || [])
                                const isPresetMatch = preset.value.toLowerCase() === (currentVal || "").toLowerCase()
                                const isSelected = !isExcluded && !customModeCols[item.columnName] && isPresetMatch
                                return (
                                  <button
                                    key={preset.value}
                                    type="button"
                                    disabled={needsCurrencyCorrection || (modeUnavailable && !isSelected)}
                                    aria-pressed={isSelected}
                                    title={modeUnavailable ? "No valid values are available for Mode" : preset.tooltip}
                                    onClick={() => {
                                      setCustomModeCols((prev) => ({ ...prev, [item.columnName]: false }))
                                      setMissingFillValues((prev) => ({ ...prev, [item.columnName]: isSelected ? "" : preset.value }))
                                    }}
                                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg font-mono text-xs font-semibold cursor-pointer transition-all disabled:opacity-50 disabled:cursor-not-allowed ${
                                      isSelected
                                        ? "bg-[#4a7ff7] text-white shadow-xs"
                                        : "border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-800 text-slate-700 dark:text-zinc-200 hover:bg-slate-100 dark:hover:bg-zinc-700"
                                    }`}
                                  >
                                    {isSelected && <Check className="size-3" />}
                                    <span>{preset.label}</span>
                                  </button>
                                )
                              })}

                              {(stats.isExceeded || isExcluded) && (
                                <button
                                  type="button"
                                  aria-pressed={isExcluded}
                                  onClick={() => {
                                    setCustomModeCols((prev) => ({ ...prev, [item.columnName]: false }))
                                    setMissingFillValues((prev) => ({
                                      ...prev,
                                      [item.columnName]: isExcluded ? defaultFill : "__EXCLUDE__",
                                    }))
                                  }}
                                  className={`rounded-lg border px-2.5 py-1 font-semibold ${
                                    isExcluded
                                      ? "border-rose-700 bg-rose-700 text-white"
                                      : "border-rose-300 text-rose-700 dark:border-rose-800 dark:text-rose-300"
                                  }`}
                                >
                                  {isExcluded && <Check aria-hidden="true" className="mr-1 inline-block size-3 align-middle" />}
                                  {isExcluded ? "Include in analysis" : "Exclude from analysis"}
                                </button>
                              )}

                              {/* Custom Value Option */}
                              {customModeCols[item.columnName] ? (
                                <div className="inline-flex items-center gap-1.5 rounded-lg border border-[#4a7ff7] bg-white dark:bg-zinc-800 px-2 py-0.5 shadow-xs">
                                  <Edit3 className="size-3 text-[#4a7ff7]" />
                                  <input
                                    type="text"
                                    placeholder={colType === "identifier" ? "" : "Type value..."}
                                    value={currentVal ?? ""}
                                    autoFocus={false}
                                    onChange={(e) =>
                                      setMissingFillValues((prev) => ({ ...prev, [item.columnName]: e.target.value }))
                                    }
                                    className="bg-transparent font-mono text-xs text-slate-800 dark:text-zinc-100 outline-none w-28 sm:w-32"
                                  />
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setCustomModeCols((prev) => ({ ...prev, [item.columnName]: false }))
                                      if (colType === "identifier") {
                                        setMissingFillValues((prev) => ({ ...prev, [item.columnName]: defaultFill }))
                                      }
                                    }}
                                    className="text-slate-400 hover:text-slate-600 dark:hover:text-zinc-200 cursor-pointer p-0.5"
                                    title="Close custom input"
                                  >
                                    <X className="size-3" />
                                  </button>
                                </div>
                              ) : (
                                (() => {
                                  const isCustomVal = !isExcluded &&
                                    !presets.some((p) => p.value.toLowerCase() === (currentVal || "").toLowerCase()) &&
                                    currentVal !== undefined &&
                                    currentVal !== ""
                                  return (
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setCustomModeCols((prev) => ({ ...prev, [item.columnName]: true }))
                                        if (isExcluded || presets.some((p) => p.value.toLowerCase() === currentVal.toLowerCase())) {
                                          setMissingFillValues((prev) => ({ ...prev, [item.columnName]: "" }))
                                        }
                                      }}
                                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg font-mono text-xs font-semibold cursor-pointer transition-all ${
                                        isCustomVal
                                          ? "bg-[#4a7ff7] text-white shadow-xs"
                                          : "border border-dashed border-slate-300 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-800/60 text-slate-600 dark:text-zinc-300 hover:bg-slate-100 hover:border-[#4a7ff7]"
                                      }`}
                                      title={colType === "identifier" ? "Enter custom placeholder or data" : "Enter a custom placeholder value"}
                                    >
                                      {isCustomVal ? (
                                        <>
                                          <Check className="size-3" />
                                          <span>&ldquo;{currentVal}&rdquo;</span>
                                        </>
                                      ) : (
                                        <>
                                          <Plus className="size-3" />
                                          <span>{colType === "identifier" ? "Custom Data" : "Custom Value"}</span>
                                        </>
                                      )}
                                    </button>
                                  )
                                })()
                              )}
                            </div>

                            {/* Explain why Mean is limited for columns that still contain currencies or units */}
                            {item.hasCurrencyOrUnits && colType === "numeric" && !isExcluded && (
                              <p className="mt-2 text-[11px] leading-relaxed text-slate-600 dark:text-zinc-300">
                                {item.canConvertCurrency
                                  ? "These values include a currency label. To use mean, also select “Clean Currency & Separators” in the Wrong Format Errors tab. Otherwise choose NaN to keep these cells missing."
                                  : "These values contain currencies or units that cannot be safely combined. Mean is unavailable. Choose NaN, null or None to keep these cells missing."}
                              </p>
                            )}
                            {item.meanRequiresConversion && !item.hasCurrencyOrUnits && !isExcluded && (
                              <p className="mt-2 text-[11px] text-slate-600 dark:text-zinc-300">
                                Mean needs usable numbers. Select an available numeric conversion or keep the cells missing.
                              </p>
                            )}
                          </div>
                        )
                      })}
                    </div>
                  </div>
                  ) : (
                    <div className="flex flex-col items-center justify-center p-8 sm:p-12 text-center rounded-2xl border border-dashed border-emerald-200 dark:border-emerald-800/60 bg-emerald-50/40 dark:bg-emerald-950/15">
                      <div className="flex size-10 items-center justify-center rounded-xl bg-emerald-100 dark:bg-emerald-900/40 text-emerald-600 dark:text-emerald-300 mb-3">
                        <Check className="size-5 stroke-[2.5]" />
                      </div>
                      <div className="text-sm font-bold text-slate-800 dark:text-zinc-100">
                        No Missing Values Detected
                      </div>
                      <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1 max-w-sm">
                        All columns in this dataset are complete with no null or missing records.
                      </p>
                    </div>
                  )
                )}

                {/* 2. Wrong Format with Live Conversion Preview */}
                {activeTab === "format" && (
                  Boolean(report?.formatErrors?.length) ? (
                  <div className="rounded-2xl border border-blue-200 dark:border-blue-500/40 bg-blue-50/50 dark:bg-blue-950/15 p-4 text-xs space-y-3">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <div className="flex size-7 items-center justify-center rounded-lg bg-blue-100 text-[#4a7ff7]">
                          <AlertTriangle className="size-4" />
                        </div>
                        <div>
                          <h4 className="text-xs font-bold uppercase tracking-wider text-blue-900 dark:text-sky-300">
                            Format Standardization &amp; Conversion Preview
                          </h4>
                        </div>
                      </div>
                    </div>

                    <div className="space-y-3">
                      {report?.formatErrors?.map((item) => {
                        const formats = resolveFormatOptionsForColumn(item)
                        const activeSelections = selectedFormats[item.columnName] || []

                        return (
                          <div
                            key={item.columnName}
                            className="rounded-xl border border-blue-200/90 dark:border-zinc-700 bg-white dark:bg-[#252831] p-3 text-xs shadow-2xs space-y-2.5"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <div className="flex items-center gap-2">
                                <span className="size-2 rounded-full bg-[#4a7ff7]" />
                                <span className="min-w-0 wrap-anywhere font-mono font-bold text-slate-900 dark:text-zinc-100">{item.columnName}</span>
                                {(report.originalIssuePercentages?.[item.columnName] ?? 0) > missingThreshold && (
                                  <span className="font-bold text-rose-700 dark:text-rose-300">Exceeds {missingThreshold}% threshold</span>
                                )}
                              </div>

                              <button
                                type="button"
                                onClick={() => {
                                  setInspectorTargetCol(item.columnName)
                                  setInspectorViewMode("format")
                                  setInspectorActiveIssue({
                                    type: "format",
                                    column: item.columnName,
                                    targetRowIndex: 0,
                                  })
                                  onInspect?.()
                                  setInspectorOpen(true)
                                }}
                                className="inline-flex items-center gap-1 rounded-md border border-blue-200 dark:border-blue-700/60 bg-blue-50/70 dark:bg-blue-950/40 px-2 py-0.5 text-[10px] font-bold text-blue-800 dark:text-sky-300 hover:bg-blue-100 dark:hover:bg-blue-900/60 cursor-pointer shadow-2xs"
                              >
                                <Table className="size-3 text-[#4a7ff7]" />
                                <span>Inspect in Dataset</span>
                              </button>
                            </div>

                            {item.detail && (
                              <p className="text-[11px] text-slate-600 dark:text-zinc-300">{item.detail}</p>
                            )}
                            {/* Selectable Target Formats */}
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                              {formats.map((format) => {
                                const isSelected = Array.isArray(activeSelections)
                                  ? activeSelections.includes(format.id)
                                  : activeSelections === format.id

                                return (
                                  <button
                                    key={format.id}
                                    type="button"
                                    aria-pressed={isSelected}
                                    onClick={() => handleToggleFormat(item.columnName, format.id)}
                                    className={`flex flex-col items-start p-3 rounded-xl border text-left cursor-pointer transition-all ${
                                      isSelected
                                        ? "border-[#4a7ff7] bg-blue-50/90 dark:bg-[#4a7ff7]/15 ring-2 ring-[#4a7ff7]/60 shadow-xs"
                                        : "border-slate-200 dark:border-zinc-700 bg-slate-50/70 dark:bg-zinc-800/70 hover:bg-slate-100 dark:hover:bg-zinc-800 hover:border-slate-300 dark:hover:border-zinc-600"
                                    }`}
                                  >
                                    <div className="flex items-center justify-between w-full mb-2">
                                      <div className="flex items-center gap-2">
                                        <span
                                          className={`flex size-4 items-center justify-center rounded-full border shrink-0 transition-colors ${
                                            isSelected
                                              ? "border-[#4a7ff7] bg-[#4a7ff7] text-white"
                                              : "border-slate-300 dark:border-zinc-600 bg-white dark:bg-zinc-700"
                                          }`}
                                        >
                                          {isSelected && <Check className="size-2.5 stroke-[3]" />}
                                        </span>
                                        <span className={`font-mono text-xs font-bold ${
                                          isSelected
                                            ? "text-[#1d4ed8] dark:text-[#60a5fa]"
                                            : "text-slate-800 dark:text-zinc-100"
                                        }`}>
                                          {format.label}
                                        </span>
                                      </div>
                                      {format.frequency && (
                                        <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${
                                          isSelected
                                            ? "bg-[#4a7ff7]/15 text-[#2563eb] dark:text-[#93c5fd]"
                                            : "bg-slate-200/70 dark:bg-zinc-700/80 text-slate-600 dark:text-zinc-300"
                                        }`}>
                                          {format.frequency}
                                        </span>
                                      )}
                                    </div>
                                    <div className="text-[11px] font-mono pl-6 flex items-center gap-1.5 flex-wrap">
                                      <span className={isSelected ? "text-slate-600 dark:text-zinc-400 font-medium" : "text-slate-500 dark:text-zinc-400 font-medium"}>
                                        Sample:
                                      </span>
                                      <strong className={`px-2 py-0.5 rounded font-mono text-[11px] font-bold ${
                                        isSelected
                                          ? "bg-white/90 dark:bg-zinc-900/90 text-[#1d4ed8] dark:text-[#93c5fd] border border-blue-200 dark:border-blue-800/80"
                                          : "bg-white dark:bg-zinc-900 text-slate-800 dark:text-zinc-200 border border-slate-200 dark:border-zinc-700"
                                      }`}>
                                        {format.example}
                                      </strong>
                                    </div>
                                    {format.id === "integer" && isSelected && (
                                      <span className="pl-6 text-[11px] text-red-700 dark:text-red-300">
                                        Fractional values will be rounded to whole numbers.
                                      </span>
                                    )}
                                  </button>
                                )
                              })}
                            </div>
                            {item.columnType !== "Date" && activeSelections.length === 0 && (
                              <p role="status" className="text-[11px] text-amber-800 dark:text-amber-300">
                                No format selected. Original values will remain unchanged.
                              </p>
                            )}
                          </div>
                        )
                      })}
                    </div>
                  </div>
                  ) : (
                    <div className="flex flex-col items-center justify-center p-8 sm:p-12 text-center rounded-2xl border border-dashed border-emerald-200 dark:border-emerald-800/60 bg-emerald-50/40 dark:bg-emerald-950/15">
                      <div className="flex size-10 items-center justify-center rounded-xl bg-emerald-100 dark:bg-emerald-900/40 text-emerald-600 dark:text-emerald-300 mb-3">
                        <Check className="size-5 stroke-[2.5]" />
                      </div>
                      <div className="text-sm font-bold text-slate-800 dark:text-zinc-100">
                        No Format Errors Detected
                      </div>
                      <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1 max-w-sm">
                        All column values match their detected schema and standard data formats.
                      </p>
                    </div>
                  )
                )}

                {/* 3. Duplicate Rows Resolution */}
                {activeTab === "duplicates" && (
                  Boolean(report?.duplicateRows?.length) ? (
                  <div className="rounded-xl border border-rose-200 dark:border-rose-500/40 bg-rose-50/40 dark:bg-rose-950/15 p-3.5 sm:p-4 text-xs space-y-3">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2 text-rose-900 dark:text-rose-300 font-bold">
                        <Copy className="size-4 text-rose-600" />
                        <span className="uppercase tracking-wider">Duplicate Rows ({report?.duplicateRows?.length || 0})</span>
                      </div>

                      {(report?.duplicateRows?.length || 0) > 1 && (
                        <button
                          type="button"
                          onClick={() => {
                            const allIndices = report?.duplicateRows?.map((r) => r.rowIndex) || []
                            const allSelected = removedDuplicateRowIndices.length === allIndices.length
                            if (allSelected) {
                              setRemovedDuplicateRowIndices([])
                              setDuplicateRowsAction("keep_all")
                            } else {
                              setRemovedDuplicateRowIndices(allIndices)
                              setDuplicateRowsAction("remove_duplicates")
                            }
                          }}
                          className="text-[11px] font-semibold text-rose-700 dark:text-rose-400 hover:underline cursor-pointer"
                        >
                          {removedDuplicateRowIndices.length === (report?.duplicateRows?.length || 0)
                            ? "Keep All"
                            : "Delete All"}
                        </button>
                      )}
                    </div>

                    <p className="text-[11px] text-slate-500 dark:text-zinc-400">
                      {report?.cleaningSummary
                        ? "Review remaining duplicate copies before selecting any to remove."
                        : "Existing duplicate copies are selected by default. You can keep any copy."}
                    </p>

                    {/* Simple list: just show the duplicate row and the option to delete it */}
                    <div className="space-y-2">
                      {report?.duplicateRows?.slice(0, 50).map((rowItem) => {
                        const isSelectedForRemoval = removedDuplicateRowIndices.includes(rowItem.rowIndex)

                        return (
                          <div
                            key={rowItem.id}
                            className={`flex items-center justify-between rounded-lg border px-3.5 py-2.5 text-xs transition-all ${
                              isSelectedForRemoval
                                ? "border-rose-200 dark:border-rose-900/60 bg-white dark:bg-[#252831]"
                                : "border-slate-200 dark:border-zinc-700 bg-slate-50/70 dark:bg-zinc-800/40 opacity-80"
                            }`}
                          >
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="size-2 rounded-full bg-rose-500" />
                              <span className="font-mono font-bold text-rose-700 dark:text-rose-400">
                                Row #{rowItem.rowIndex}
                              </span>
                              <span className="text-slate-400 text-[11px]">
                                (Duplicates Row #{rowItem.duplicateOfIndex})
                              </span>
                              {rowItem.newlyCreated && <span>Created by cleaning</span>}
                            </div>

                            <div className="inline-flex items-center rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-100 dark:bg-zinc-800 p-0.5">
                              <button
                                type="button"
                                onClick={() => {
                                  if (!isSelectedForRemoval) {
                                    setRemovedDuplicateRowIndices((prev) => [...prev, rowItem.rowIndex])
                                    setDuplicateRowsAction("remove_duplicates")
                                  }
                                }}
                                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-bold transition-all cursor-pointer ${
                                  isSelectedForRemoval
                                    ? "bg-rose-600 text-white shadow-2xs"
                                    : "text-slate-500 dark:text-zinc-400 hover:text-rose-600"
                                }`}
                              >
                                <Trash2 className="size-3" />
                                <span>Delete</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  if (isSelectedForRemoval) {
                                    setRemovedDuplicateRowIndices((prev) =>
                                      prev.filter((idx) => idx !== rowItem.rowIndex)
                                    )
                                  }
                                }}
                                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-bold transition-all cursor-pointer ${
                                  !isSelectedForRemoval
                                    ? "bg-slate-700 text-white shadow-2xs"
                                    : "text-slate-500 dark:text-zinc-400 hover:text-slate-700 dark:hover:text-zinc-200"
                                }`}
                              >
                                <span>Keep</span>
                              </button>
                            </div>
                          </div>
                        )
                      })}
                      {report?.duplicateRows && report.duplicateRows.length > 50 && (
                        <div className="p-2 text-center text-xs text-slate-500 dark:text-zinc-400 font-medium">
                          Showing first 50 of {report.duplicateRows.length.toLocaleString()} duplicate rows. &quot;Delete All&quot; applies to all {report.duplicateRows.length.toLocaleString()} duplicates.
                        </div>
                      )}
                    </div>
                  </div>
                  ) : (
                    <div className="flex flex-col items-center justify-center p-8 sm:p-12 text-center rounded-2xl border border-dashed border-emerald-200 dark:border-emerald-800/60 bg-emerald-50/40 dark:bg-emerald-950/15">
                      <div className="flex size-10 items-center justify-center rounded-xl bg-emerald-100 dark:bg-emerald-900/40 text-emerald-600 dark:text-emerald-300 mb-3">
                        <Check className="size-5 stroke-[2.5]" />
                      </div>
                      <div className="text-sm font-bold text-slate-800 dark:text-zinc-100">
                        No Duplicate Rows Detected
                      </div>
                      <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1 max-w-sm">
                        All rows in this dataset are distinct and unique.
                      </p>
                    </div>
                  )
                )}


              </>
            )}
          </div>

          {/* Footer Actions & Fixed Summary Across All Tabs */}
          <div className="p-4 sm:px-6 sm:py-4 border-t border-slate-100 dark:border-zinc-800 bg-slate-50/70 dark:bg-[#1a1c22] shrink-0 space-y-3">
            {/* Summary Across Tabs */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-semibold text-slate-600 dark:text-zinc-300 text-xs">
                  Selected Actions:
                </span>
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="inline-flex items-center gap-1.5 rounded-lg border border-amber-200 dark:border-amber-800/60 bg-amber-50 dark:bg-amber-950/30 px-2.5 py-1 font-mono text-[11px] text-amber-900 dark:text-amber-200">
                    <span className="size-1.5 rounded-full bg-amber-500" />
                    <span>
                      Missing: <strong>{missingCount > 0 ? `${missingConfiguredCount}/${missingCount} cols` : "0"}</strong>
                    </span>
                  </span>

                  <span className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200 dark:border-blue-800/60 bg-blue-50 dark:bg-blue-950/30 px-2.5 py-1 font-mono text-[11px] text-blue-900 dark:text-sky-300">
                    <span className="size-1.5 rounded-full bg-[#4a7ff7]" />
                    <span>
                      Formats: <strong>{formatCount > 0 ? `${formatConfiguredCount}/${formatCount} cols` : "0"}</strong>
                    </span>
                  </span>

                  <span className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 dark:border-rose-800/60 bg-rose-50 dark:bg-rose-950/30 px-2.5 py-1 font-mono text-[11px] text-rose-900 dark:text-rose-300">
                    <span className="size-1.5 rounded-full bg-rose-500" />
                    <span>
                      Duplicates: <strong>{duplicateCount > 0 ? `${duplicatesToRemoveCount} to delete` : "0"}</strong>
                    </span>
                  </span>
                </div>
              </div>

              <span className="text-[11px] text-slate-400 dark:text-zinc-500 hidden md:inline">
                Applies all selected actions across all tabs
              </span>
            </div>

            {/* Selections that must be changed before Apply */}
            {selectionProblems.length > 0 && (
              <ul className="space-y-1 rounded-lg border border-rose-200 dark:border-rose-800/60 bg-rose-50 dark:bg-rose-950/30 px-3 py-2 text-[11px] text-rose-800 dark:text-rose-300">
                {selectionProblems.map((problem) => (
                  <li key={problem} className="flex items-start gap-1.5">
                    <AlertCircle className="size-3.5 shrink-0 mt-px" />
                    <span>{problem}</span>
                  </li>
                ))}
              </ul>
            )}

            {/* Existing Action Buttons */}
            <div className="flex items-center justify-between pt-1">
              <button
                type="button"
                disabled={isApplying}
                onClick={previousTab ? () => reviewTab(previousTab) : onBack || onClose}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-800 px-4 py-2 text-xs font-semibold text-slate-700 dark:text-zinc-200 hover:bg-slate-50 cursor-pointer transition-colors shadow-2xs disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {(previousTab || onBack) && <ArrowLeft className="size-3.5" />}
                <span>{previousTab ? "Back" : onBack ? "Back to Issues" : "Cancel"}</span>
              </button>

              {(nextTab || isLastTab) && <button
                type="button"
                disabled={isApplying || (!nextTab && (!canApply || selectionProblems.length > 0))}
                onClick={nextTab ? () => reviewTab(nextTab) : handleApplyClean}
                className="inline-flex items-center gap-2 rounded-xl bg-[#4a7ff7] hover:bg-[#3870ec] px-5 py-2 text-xs font-semibold text-white shadow-sm cursor-pointer transition-all active:scale-[0.98] disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {!nextTab && <Sparkles className="size-3.5 text-[#e99842]" />}
                <span>{nextTab ? "Next" : isApplying ? "Applying changes..." : "Apply Cleaning & Continue"}</span>
                <ArrowRight className="size-3.5" />
              </button>}
            </div>
          </div>
        </div>

      {/* Dataset Popup Window - Editable table in Data Cleaning */}
      <DatasetErrorInspectorModal
        isOpen={inspectorOpen}
        onClose={() => {
          setInspectorOpen(false)
          setInspectorActiveIssue(null)
        }}
        datasetName={datasetMeta?.name}
        initialTargetColumn={inspectorTargetCol}
        initialActiveIssue={inspectorActiveIssue}
        initialViewMode={inspectorViewMode}
        report={report}
        datasetMeta={datasetMeta}
        allowCellEditing={true}
        isLoading={Boolean(report?.isPreviewLoading)}
      />
    </div>
  )
}

export default DataValidationModal
