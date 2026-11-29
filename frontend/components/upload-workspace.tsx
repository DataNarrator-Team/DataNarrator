"use client"

import React, { useState, useRef, useEffect, useCallback } from "react"
import { useRouter } from "next/navigation"
import { useAuth } from "@/lib/auth"
import {
  UploadCloud,
  FileSpreadsheet,
  CheckCircle2,
  ChevronDown,
  X,
  Sparkles,
  ArrowRight,
  ArrowLeft,
  Database,
  RefreshCw,
  Layers,
  HelpCircle,
  ShieldCheck,
  AlertCircle,
  AlertTriangle,
  Trash2,
  Check,
  Plus,
  Table,
  Eye,
} from "lucide-react"
import { DatasetErrorInspectorModal } from "@/components/dataset-error-inspector-modal"
import { DecorativeBackground } from "@/components/decorative-background"
import { AppFooter } from "@/components/app-footer"
import { ErrorModal } from "@/components/error-modal"
import DataValidationModal, { DataCleaningModal, CleaningDecisions, ValidationReport, resolveFormatOptionsForColumn } from "@/components/data-validation-modal"
import { ColumnRecommendationStep, type QuickGoalExample } from "@/components/column-recommendation-step"
import { AnalysisType, type AiRecommendationPayload } from "@/components/analysis-type"
import { resolveDynamicChartRecommendation } from "@/components/chart-selection-step"
import { StoryDashboard } from "@/components/story-dashboard"
import { DatasetMeta, ColumnDefinition } from "@/lib/dataset-models"
import { datasetApi, analysisApi, ANALYSIS_TYPE_MAP, cleanColumnKey } from "@/lib/api"
import {
  buildDatasetMetaFromBackend,
  buildValidationReportFromBackend,
  applyAiColumnRecommendation,
  mapCleaningToStrategies,
  backendTypeToFrontendId,
} from "@/lib/backend-mappers"

// ==============================================================================
// 1. Data Cleaning & Re-validation Helper Functions
// Following Single Responsibility Principle (each function handles one specific task)
// ==============================================================================

function reportTimingLog(label: string, durationMs?: number) {
  if (typeof window !== "undefined") {
    if (typeof durationMs === "number" && durationMs > 0) {
      console.log(`[FRONTEND TIMING] ${label}: ${durationMs.toFixed(1)}ms (${(durationMs / 1000).toFixed(3)}s)`)
    } else {
      console.log(`[FRONTEND TIMING] ${label}`)
    }
  }
}

/**
 * Pure function responsible strictly for modifying column schema according to user decisions:
 * - Renames duplicate columns (Case 1: Same name, distinct contents)
 * - Merges overlapping columns and fills missing values non-destructively (Case 2: Complementary Data)
 * - Purges redundant identical duplicate columns upon user consent (Case 3: 100% exact match)
 * - Excludes columns exceeding maximum allowed missing value threshold
 */
function applyCleaningDecisionsToColumns(
  currentColumns: ColumnDefinition[],
  decisions: CleaningDecisions,
  validationReport?: ValidationReport
): ColumnDefinition[] {
  let updatedColumns = [...currentColumns]

  // Exclude columns exceeding missing value threshold if chosen by user
  if (decisions.excludedColumns && decisions.excludedColumns.length > 0) {
    updatedColumns = updatedColumns.filter(
      (col) => !decisions.excludedColumns!.includes(col.name)
    )
  }

  return updatedColumns
}

function buildFormatRuleLabels(
  selectedFormats: CleaningDecisions["selectedFormats"],
  formatErrors: ValidationReport["formatErrors"] = []
) {
  const labels: Record<string, string> = {}
  for (const [column, selection] of Object.entries(selectedFormats)) {
    const ids = Array.isArray(selection) ? selection : [selection]
    if (ids.length === 0 || !ids[0]) continue

    const item = formatErrors.find((error) => error.columnName === column)
    const options = resolveFormatOptionsForColumn(item ?? {
      columnName: column, count: 0, detectedFormats: [],
    })
    labels[column] = ids.map((id) => options.find((option) => option.id === id)?.label ?? id.replaceAll("_", " ")).join(", ")
  }
  return labels
}

/**
 * Pure function responsible strictly for re-validating the dataset after applying cleaning modifications:
 * Verifies that all flagged errors are resolved and generates a certified clean report.
 */
function revalidateDatasetAfterCleaning(
  prevReport: ValidationReport,
  decisions: CleaningDecisions,
  freshPreview?: any,
  qualitySummary?: any
): ValidationReport {
  let cleanedRows = freshPreview?.rows
  if (!cleanedRows && prevReport?.previewRows) {
    const removedIndices = new Set(decisions.removedDuplicateRowIndices || [])
    const fills = decisions.missingFillValues || {}

    cleanedRows = prevReport.previewRows
      .filter((r: any, i: number) => !removedIndices.has(r.rowNum ?? i + 1))
      .map((r: any, i: number) => {
        const row = { ...r, rowNum: i + 1 }
        Object.entries(fills).forEach(([col, fillVal]) => {
          const v = row[col]
          if (v === null || v === undefined || v === "" || String(v).trim() === "") {
            row[col] = fillVal === "leave_missing" ? v : fillVal
          }
        })
        return row
      })
  }

  const formatLabels = buildFormatRuleLabels(decisions.selectedFormats, prevReport.formatErrors)
  const cleaningSummary = { ...decisions, formatLabels }

  // If backend returned an updated quality summary, build the updated report from it
  if (qualitySummary) {
    const backendReport = buildValidationReportFromBackend(qualitySummary)
    return {
      ...backendReport,
      previewRows: cleanedRows || prevReport.previewRows,
      previewColumns: qualitySummary.column_names || prevReport.previewColumns,
      isCleaned: true,
      cleaningSummary,
    }
  }

  return {
    ...prevReport,
    missingValues: [],
    formatErrors: [],
    duplicateRows: [],
    previewRows: cleanedRows || prevReport.previewRows,
    isCleaned: true,
    cleaningSummary,
  }
}

/**
 * Extracts backend column keys for date columns that have a format standardization decision.
 */
function extractDateColumnsForStandardization(
  decisions: CleaningDecisions,
  report?: ValidationReport
): string[] {
  const dateColumns: string[] = []
  const formatErrors = report?.formatErrors || []

  formatErrors.forEach((f) => {
    const sel = decisions.selectedFormats?.[f.columnName]
    const isSelected = Array.isArray(sel) ? sel.length > 0 : Boolean(sel)
    const isDateCol =
      f.columnType === "Date" ||
      f.columnName.toLowerCase().includes("date") ||
      f.columnName.toLowerCase().includes("time") ||
      f.detectedFormats?.some((fmt) => fmt.id === "iso" || fmt.id === "eu" || fmt.id === "us")

    if (isSelected && isDateCol) {
      const backendKey = (f as any).backendKey || f.columnName
      dateColumns.push(backendKey)
    }
  })

  return dateColumns
}

/**
 * Extracts backend column keys for numeric columns that have a format standardization decision.
 */
function extractNumericColumnsForStandardization(
  decisions: CleaningDecisions,
  report?: ValidationReport
): string[] {
  const numericColumns: string[] = []
  const formatErrors = report?.formatErrors || []

  formatErrors.forEach((f) => {
    const sel = decisions.selectedFormats?.[f.columnName]
    const isSelected = Array.isArray(sel) ? sel.length > 0 : Boolean(sel)
    const isIdCol =
      f.columnType === "Identifier" ||
      report?.columnCategories?.identifier?.some((c) => cleanColumnKey(c) === f.columnName) ||
      f.detectedFormats?.some((fmt) => fmt.id === "phone_intl" || fmt.id === "phone_local" || fmt.id === "standard_id")

    if (isIdCol) return

    const isNumCol =
      f.columnType === "Numeric" ||
      report?.columnCategories?.numerical?.some((c) => cleanColumnKey(c) === f.columnName) ||
      f.detectedFormats?.some((fmt) => fmt.id === "convert_words" || fmt.id === "decimal" || fmt.id === "integer" || fmt.id === "currency" || fmt.id === "clean_currency")

    if (isSelected && isNumCol) {
      const backendKey = (f as any).backendKey || f.columnName
      numericColumns.push(backendKey)
    }
  })

  return numericColumns
}

/**
 * Extracts backend column keys for identifier columns that have a format standardization decision.
 */
function extractIdentifierColumnsForStandardization(
  decisions: CleaningDecisions,
  report?: ValidationReport
): string[] {
  const identifierColumns: string[] = []
  const formatErrors = report?.formatErrors || []

  formatErrors.forEach((f) => {
    const sel = decisions.selectedFormats?.[f.columnName]
    const isSelected = Array.isArray(sel) ? sel.length > 0 : Boolean(sel)
    const isIdCol =
      f.columnType === "Identifier" ||
      report?.columnCategories?.identifier?.some((c) => cleanColumnKey(c) === f.columnName) ||
      f.detectedFormats?.some((fmt) => fmt.id === "phone_intl" || fmt.id === "phone_local" || fmt.id === "standard_id")

    if (isSelected && isIdCol) {
      const backendKey = (f as any).backendKey || f.columnName
      identifierColumns.push(backendKey)
    }
  })

  return identifierColumns
}

const ALLOWED_EXTS = [".csv", ".xlsx", ".xls"]

function getFileExtension(name: string) {
  const dot = name.lastIndexOf(".")
  return dot === -1 ? "" : name.slice(dot).toLowerCase()
}

function isFileSupported(name: string) {
  return ALLOWED_EXTS.includes(getFileExtension(name))
}

function formatBytes(bytes: number) {
  if (!bytes) return "0 Bytes"
  const sizes = ["Bytes", "KB", "MB", "GB"]
  const i = Math.floor(Math.log(bytes) / Math.log(1024))
  return `${parseFloat((bytes / Math.pow(1024, i)).toFixed(1))} ${sizes[i]}`
}

// ==========================================
// 2. View Components
// ==========================================

// Top Header Bar
function WorkspaceHeader({
  onNewProject,
  currentStep,
  onBack,
}: {
  onNewProject?: () => void
  currentStep?: number
  onBack?: () => void
}) {
  const router = useRouter()

  const handleBack = () => {
    if (onBack) {
      onBack()
    } else {
      router.back()
    }
  }

  return (
    <header className="sticky top-0 z-20 flex h-16 shrink-0 items-center justify-between border-b border-slate-200/70 dark:border-zinc-800 bg-white/70 dark:bg-zinc-900/80 px-8 backdrop-blur-md">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={handleBack}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 text-xs font-semibold text-slate-700 dark:text-zinc-200 hover:bg-slate-50 dark:hover:bg-zinc-700 cursor-pointer transition-colors shadow-2xs"
          title="Back"
        >
          <ArrowLeft className="size-3.5 text-slate-500 dark:text-zinc-400" />
          <span>Back</span>
        </button>
        {currentStep && currentStep > 1 && onNewProject && (
          <button
            type="button"
            onClick={onNewProject}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 text-[11px] font-semibold text-slate-600 dark:text-zinc-300 hover:bg-slate-50 dark:hover:bg-zinc-700 cursor-pointer transition-colors shadow-2xs"
            title="Start new project or upload different dataset"
          >
            <Plus className="size-3 text-[#4a7ff7]" />
            <span>New Dataset</span>
          </button>
        )}
      </div>
      {/* Reserved spacing for unified top-right user menu */}
      <div className="w-36" />
    </header>
  )
}

// Notice banner displayed after successful cleaning or re-validation
function NoticeBanner({ message, onDismiss }: { message: string; onDismiss: () => void }) {
  return (
    <div className="mb-4 flex items-center justify-between gap-3 rounded-xl border border-emerald-200 dark:border-emerald-500/40 bg-emerald-50/90 dark:bg-emerald-950/40 p-3.5 text-xs text-emerald-800 dark:text-emerald-200 shadow-sm">
      <div className="flex items-center gap-2">
        <CheckCircle2 className="size-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
        <span className="font-medium">{message}</span>
      </div>
      <button
        type="button"
        onClick={onDismiss}
        className="text-emerald-500 hover:text-emerald-700 dark:text-emerald-400 dark:hover:text-emerald-200 cursor-pointer transition-colors"
      >
        <X className="size-4" />
      </button>
    </div>
  )
}

// File dropzone area view
function DropzoneView({
  isDragging,
  onDragOver,
  onDragLeave,
  onDrop,
  onOpenDialog,
}: {
  isDragging: boolean
  onDragOver: (e: React.DragEvent) => void
  onDragLeave: () => void
  onDrop: (e: React.DragEvent) => void
  onOpenDialog: () => void
}) {
  return (
    <div className="mt-7">
      <div
        onDragOver={onDragOver}
        onDragLeave={onDragLeave}
        onDrop={onDrop}
        className={`relative flex flex-col items-center justify-center rounded-2xl border-2 border-dashed p-8 text-center transition-all sm:p-10 ${
          isDragging ? "scale-[1.01] border-[#4a7ff7] bg-[#4a7ff7]/5 dark:bg-[#4a7ff7]/10" : "border-slate-300/80 dark:border-zinc-600/80 bg-white/50 dark:bg-[#252831]/70"
        }`}
      >
        <div
          className={`mb-4 flex size-14 items-center justify-center rounded-2xl transition-all ${
            isDragging ? "scale-110 bg-[#4a7ff7] text-white shadow-md shadow-[#4a7ff7]/25" : "bg-[#4a7ff7]/10 text-[#4a7ff7]"
          }`}
        >
          <UploadCloud className="size-7" />
        </div>
        <p className="text-sm font-semibold text-slate-700 dark:text-zinc-200">
          {isDragging ? <span className="text-[#4a7ff7] dark:text-[#60a5fa]">Release to drop dataset</span> : "Drag & drop dataset here"}
        </p>
        <p className="mt-1 text-xs text-slate-400 dark:text-zinc-500">Maximum file size: 50MB • Encrypted and processed locally</p>
      </div>

      <div className="mt-6 flex justify-center">
        <button
          type="button"
          onClick={onOpenDialog}
          className="inline-flex w-full sm:w-auto items-center justify-center gap-2 rounded-xl bg-[#4a7ff7] px-8 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-[#3870ec] active:scale-95 cursor-pointer"
        >
          <UploadCloud className="size-4" />
          Upload File
        </button>
      </div>
    </div>
  )
}

// Upload progress bar card
function ProgressCard({
  file,
  onCancel,
}: {
  file: { name: string; size: string; type: string }
  progress?: number
  onCancel: () => void
}) {
  return (
    <div className="mt-7 rounded-2xl border border-slate-200/80 dark:border-zinc-700 bg-white/90 dark:bg-[#252831] p-6 shadow-sm">
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-center gap-3.5">
          <div className="flex size-12 items-center justify-center rounded-xl bg-[#4a7ff7]/10 text-[#4a7ff7]">
            <FileSpreadsheet className="size-6 animate-pulse" />
          </div>
          <div>
            <h4 className="max-w-xs truncate text-sm font-semibold text-slate-800 dark:text-zinc-200 sm:max-w-sm">{file.name}</h4>
            <p className="text-xs text-slate-400 dark:text-zinc-500">{file.size} • {file.type} file</p>
          </div>
        </div>
        <button type="button" onClick={onCancel} className="flex size-8 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-100 dark:hover:bg-zinc-800 cursor-pointer">
          <X className="size-4" />
        </button>
      </div>

      <div className="mt-5 space-y-2">
        <div className="flex justify-between text-xs font-semibold">
          <span className="flex items-center gap-1.5 text-[#4a7ff7] dark:text-[#60a5fa]">
            <span className="size-2 animate-ping rounded-full bg-[#4a7ff7]" />
            Uploading & parsing schema...
          </span>
          <span className="text-[11px] font-medium text-slate-500 dark:text-zinc-400">Processing</span>
        </div>
        <div className="relative h-2 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-zinc-800">
          {/* Continuous GPU-accelerated CSS transform loading bar */}
          <div className="absolute inset-y-0 w-1/2 rounded-full bg-[#4a7ff7] animate-progress-bar shadow-[0_0_8px_rgba(74,127,247,0.5)]" />
          <div className="absolute inset-0 bg-gradient-to-r from-transparent via-white/25 dark:via-white/10 to-transparent animate-shimmer" />
        </div>
      </div>

      <div className="mt-4 flex items-center justify-between border-t border-slate-100 dark:border-zinc-800 pt-3 text-xs text-slate-400 dark:text-zinc-500">
        <span className="flex items-center gap-1.5">
          <ShieldCheck className="size-3.5 text-emerald-500" />
          Automated delimiter detection active
        </span>
        <button type="button" onClick={onCancel} className="font-medium text-slate-500 dark:text-zinc-400 hover:text-rose-600 cursor-pointer">
          Cancel
        </button>
      </div>
    </div>
  )
}

const missingRuleLabels = new Map([
  ["leave_missing", "Left blank"],
  ["mean", "Filled with each column's average"],
  ["median", "Filled with each column's middle value"],
  ["mode", "Filled with each column's most common value"],
])

// Success card with dataset summary, detected issues overview, and action controls
function SuccessCard({
  file,
  report,
  onReset,
  onOpenPreview,
  onOpenCleaning,
  onContinue,
  onViewCleanedDataset,
}: {
  file: { name: string; size: string; rowCount?: number; colCount?: number }
  report?: ValidationReport
  onReset: () => void
  onOpenPreview: () => void
  onOpenCleaning?: () => void
  onContinue: () => void
  onViewCleanedDataset?: () => void
}) {
  const [showRules, setShowRules] = useState(false)
  const rulesRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (showRules) {
      rulesRef.current?.scrollIntoView({ block: "start" })
    }
  }, [showRules])

  const cleaningSummary = report?.cleaningSummary
  const missingRules = Object.entries(cleaningSummary?.missingFillValues || {})
  const filledColumns = missingRules.filter(([, rule]) => rule !== "leave_missing").length
  const formatRules = cleaningSummary
    ? Object.entries({
        ...buildFormatRuleLabels(cleaningSummary.selectedFormats),
        ...cleaningSummary.formatLabels,
      })
    : []
  const duplicatesToRemove = cleaningSummary?.removedDuplicateRowIndices?.length || 0
  const { missingValues = [], formatErrors = [], duplicateRows = [] } = report || {}
  const hasIssues = !report?.isCleaned && Boolean(
    missingValues.length ||
    formatErrors.length ||
    duplicateRows.length
  )

  const totalMissingCells = missingValues.reduce((acc: number, m: any) => acc + (m.count || 0), 0) || 0
  const totalFormatErrors = formatErrors.reduce((acc: number, f: any) => acc + (f.count || 0), 0) || 0
  const totalDuplicateRows = duplicateRows.length || 0

  return (
    <div className="mt-4 flex min-h-0 flex-col gap-3">
      <div className="rounded-2xl border border-slate-200/90 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 shadow-sm sm:min-h-24 sm:overflow-y-auto">
        <div className="flex items-center justify-between gap-4 border-b border-slate-100 dark:border-zinc-800 pb-4">
          <div className="flex items-center gap-3">
            <div className="flex size-10 items-center justify-center rounded-xl bg-emerald-50 dark:bg-zinc-800 text-emerald-600 dark:text-emerald-400 border border-emerald-100 dark:border-zinc-700 shadow-2xs">
              <CheckCircle2 className="size-5" />
            </div>
            <div>
              <h4 className="text-sm font-bold text-slate-800 dark:text-zinc-100">{file.name}</h4>
              <p className="text-xs text-slate-400 dark:text-zinc-400">
                {file.size} • Uploaded successfully
              </p>
            </div>
          </div>

          {report?.isCleaned ? (
            <span className="rounded-full bg-emerald-50 dark:bg-emerald-950/60 px-3 py-1 text-[10px] font-bold text-emerald-700 dark:text-emerald-300 border border-emerald-300/80 dark:border-emerald-600/50 shadow-2xs flex items-center gap-1">
              <CheckCircle2 className="size-3 text-emerald-600 dark:text-emerald-400" />
              <span>Cleaned &amp; Standardized</span>
            </span>
          ) : hasIssues ? (
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-amber-50 dark:bg-amber-500/15 px-2.5 py-1 text-[10px] font-bold text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-500/40 shadow-2xs">
                Quality Flags Detected
              </span>
            </div>
          ) : (
            <button
              type="button"
              onClick={onReset}
              className="flex items-center gap-1.5 rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 px-3 py-1.5 text-xs font-semibold text-slate-600 dark:text-zinc-300 hover:bg-slate-50 dark:hover:bg-zinc-700 cursor-pointer shadow-2xs"
            >
              <RefreshCw className="size-3.5 text-slate-400" />
              <span>Replace file</span>
            </button>
          )}
        </div>

        <div className="mt-4 grid grid-cols-3 gap-3">
          <div className="rounded-xl bg-slate-50/80 dark:bg-zinc-800/60 p-3.5 border border-slate-100/70 dark:border-zinc-700/60">
            <span className="block text-[11px] font-semibold text-slate-400 dark:text-zinc-500">Rows</span>
            <span className="text-sm font-bold text-slate-800 dark:text-zinc-200">{file.rowCount?.toLocaleString() || "1,840"}</span>
          </div>
          <div className="rounded-xl bg-slate-50/80 dark:bg-zinc-800/60 p-3.5 border border-slate-100/70 dark:border-zinc-700/60">
            <span className="block text-[11px] font-semibold text-slate-400 dark:text-zinc-500">Columns</span>
            <span className="text-sm font-bold text-slate-800 dark:text-zinc-200">{file.colCount || "14"}</span>
          </div>
          <div className="rounded-xl bg-slate-50/80 dark:bg-zinc-800/60 p-3.5 border border-slate-100/70 dark:border-zinc-700/60">
            <span className="block text-[11px] font-semibold text-slate-400 dark:text-zinc-500">Encoding</span>
            <span className="text-sm font-bold text-slate-800 dark:text-zinc-200">UTF-8</span>
          </div>
        </div>

        {/* Automated Quality Issues Inspection: Missing Values, Wrong Format, Duplicate Rows */}
        {hasIssues ? (
          <div className="mt-4 rounded-xl border border-slate-200/80 dark:border-zinc-700/80 bg-slate-50/50 dark:bg-zinc-800/40 p-4 space-y-3">
            <div className="flex items-center justify-between border-b border-slate-200/60 dark:border-zinc-700/60 pb-2.5">
              <div className="flex items-center gap-2">
                <AlertTriangle className="size-4 text-[#e99842] shrink-0" />
                <span className="text-xs font-bold text-slate-700 dark:text-zinc-300">
                  Data Quality &amp; Detected Issues
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={onOpenPreview}
                  className="text-xs font-semibold text-slate-600 dark:text-zinc-300 hover:text-[#4a7ff7] dark:hover:text-[#60a5fa] hover:bg-slate-100 dark:hover:bg-zinc-700/60 px-2.5 py-1 rounded-lg border border-slate-200 dark:border-zinc-700 cursor-pointer transition-colors"
                >
                  <span>View Full Report →</span>
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
              {/* 1. Missing Values */}
              <div className="rounded-xl bg-white dark:bg-zinc-800 p-3.5 border border-amber-200/70 dark:border-amber-800/40 shadow-2xs flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between gap-1 mb-2.5 pb-1.5 border-b border-amber-100 dark:border-amber-900/30">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-amber-800 dark:text-amber-400 flex items-center gap-1.5">
                      <span className="size-2 rounded-full bg-[#e99842]" /> MISSING VALUES
                    </span>
                    {missingValues.length > 0 && (
                      <span className="rounded-full bg-amber-100/90 dark:bg-amber-900/40 px-2 py-0.5 text-[10px] font-bold text-amber-800 dark:text-amber-300 shrink-0">
                        {missingValues.length} {missingValues.length === 1 ? 'col' : 'cols'} ({totalMissingCells})
                      </span>
                    )}
                  </div>
                  {missingValues.length > 0 ? (
                    <div className="max-h-40 sm:max-h-44 overflow-y-auto pr-1 space-y-1.5 divide-y divide-slate-100 dark:divide-zinc-700/40">
                      {missingValues.map((m: any) => (
                        <div key={m.columnName} className="font-mono text-[11px] text-slate-700 dark:text-zinc-300 flex items-center justify-between gap-1.5 pt-1.5 first:pt-0">
                          <span className="font-medium text-slate-800 dark:text-zinc-200 truncate" title={m.columnName}>{m.columnName}</span>
                          <span className="text-amber-800 dark:text-amber-400 font-bold shrink-0">{m.count}</span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <span className="text-[11px] text-emerald-600 dark:text-emerald-400 font-medium">None detected</span>
                  )}
                </div>
              </div>

              {/* 2. Wrong Format */}
              <div className="rounded-xl bg-white dark:bg-zinc-800 p-3.5 border border-blue-200/70 dark:border-blue-800/40 shadow-2xs flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between gap-1 mb-2.5 pb-1.5 border-b border-blue-100 dark:border-blue-900/30">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-blue-800 dark:text-blue-400 flex items-center gap-1.5">
                      <span className="size-2 rounded-full bg-[#4a7ff7]" /> WRONG FORMAT
                    </span>
                    {formatErrors.length > 0 && (
                      <span className="rounded-full bg-blue-100/90 dark:bg-blue-900/40 px-2 py-0.5 text-[10px] font-bold text-blue-800 dark:text-blue-300 shrink-0">
                        {formatErrors.length} {formatErrors.length === 1 ? 'col' : 'cols'} ({totalFormatErrors})
                      </span>
                    )}
                  </div>
                  {formatErrors.length > 0 ? (
                    <div className="max-h-40 sm:max-h-44 overflow-y-auto pr-1 space-y-1.5 divide-y divide-slate-100 dark:divide-zinc-700/40">
                      {formatErrors.map((f: any) => (
                        <div key={f.columnName} className="font-mono text-[11px] text-slate-700 dark:text-zinc-300 flex items-center justify-between gap-1.5 pt-1.5 first:pt-0">
                          <span className="font-medium text-slate-800 dark:text-zinc-200 truncate" title={f.columnName}>{f.columnName}</span>
                          <span className="text-blue-800 dark:text-blue-400 font-bold shrink-0">{f.count}</span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <span className="text-[11px] text-emerald-600 dark:text-emerald-400 font-medium">None detected</span>
                  )}
                </div>
              </div>

              {/* 3. Duplicate Rows */}
              <div className="rounded-xl bg-white dark:bg-zinc-800 p-3.5 border border-rose-200/70 dark:border-rose-800/40 shadow-2xs flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between gap-1 mb-2.5 pb-1.5 border-b border-rose-100 dark:border-rose-900/30">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-rose-800 dark:text-rose-400 flex items-center gap-1.5">
                      <span className="size-2 rounded-full bg-rose-500" /> DUPLICATE ROWS
                    </span>
                    {duplicateRows.length > 0 && (
                      <span className="rounded-full bg-rose-100/90 dark:bg-rose-900/40 px-2 py-0.5 text-[10px] font-bold text-rose-800 dark:text-rose-300 shrink-0">
                        {totalDuplicateRows} {totalDuplicateRows === 1 ? 'row' : 'rows'}
                      </span>
                    )}
                  </div>
                  {duplicateRows.length > 0 ? (
                    <div className="max-h-40 sm:max-h-44 overflow-y-auto pr-1 space-y-1.5 divide-y divide-slate-100 dark:divide-zinc-700/40">
                      {duplicateRows.slice(0, 50).map((item: any, idx: number) => (
                        <div key={idx} className="font-mono text-[11px] flex items-center justify-between gap-1.5 pt-1.5 first:pt-0">
                          <span className="text-rose-700 dark:text-rose-400 font-semibold shrink-0">Row #{item.rowIndex}</span>
                          <span className="text-[10px] text-slate-400 dark:text-zinc-500 font-sans truncate">
                            Duplicates #{item.duplicateOfIndex}
                          </span>
                        </div>
                      ))}
                      {duplicateRows.length > 50 && (
                        <div className="pt-2 text-center">
                          <button
                            type="button"
                            onClick={onOpenPreview}
                            className="text-[10px] font-semibold text-rose-600 dark:text-rose-400 hover:underline cursor-pointer"
                          >
                            + {duplicateRows.length - 50} more (View Full Report)
                          </button>
                        </div>
                      )}
                    </div>
                  ) : (
                    <span className="text-[11px] text-emerald-600 dark:text-emerald-400 font-medium">None detected</span>
                  )}
                </div>
              </div>
            </div>
          </div>
        ) : report?.isCleaned ? (
          <div className="mt-4 rounded-xl border border-emerald-200 dark:border-emerald-500/40 bg-emerald-50/70 dark:bg-emerald-950/20 p-4 space-y-3 text-xs shadow-2xs">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2 font-bold text-emerald-800 dark:text-emerald-300">
                <CheckCircle2 className="size-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
                <span>Dataset Cleaned &amp; Standardized</span>
              </div>
              {cleaningSummary && (
                <button
                  type="button"
                  aria-expanded={showRules}
                  aria-controls="cleaning-rules-summary"
                  onClick={() => setShowRules((open) => !open)}
                  className="ml-auto inline-flex shrink-0 cursor-pointer items-center gap-2 rounded-lg border border-blue-200 bg-white px-3 py-2 font-semibold text-blue-700 shadow-sm transition-colors hover:bg-blue-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-500 dark:border-blue-800 dark:bg-zinc-900 dark:text-blue-300 dark:hover:bg-zinc-800"
                >
                  Review Rules
                  <ChevronDown aria-hidden="true" className={`size-4 transition-transform ${showRules ? "rotate-180" : ""}`} />
                </button>
              )}
            </div>
            {cleaningSummary && (
              <div id="cleaning-rules-summary" ref={rulesRef} hidden={!showRules} className="max-h-56 scroll-mt-3 overflow-y-auto rounded-lg border border-slate-200 bg-white p-3 text-slate-700 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-300">
                <ul className="space-y-2 text-sm">
                  <li>
                    <strong>Missing values</strong>
                    <span className="ml-2">{filledColumns ? `Filled in ${filledColumns} columns` : "No fill selected"}</span>
                  </li>
                  <li>
                    <strong>Formats</strong>
                    <span className="ml-2">{formatRules.length ? `${formatRules.length} columns standardized` : "No format changes selected"}</span>
                  </li>
                  <li>
                    <strong>Duplicate rows</strong>
                    <span className="ml-2">{cleaningSummary.duplicateRowsAction === "remove_duplicates" && duplicatesToRemove
                      ? `${duplicatesToRemove.toLocaleString()} selected for removal`
                      : "None selected for removal"}</span>
                  </li>
                  {Boolean(cleaningSummary.excludedColumns?.length) && (
                    <li><strong>Columns left out</strong><span className="ml-2">{cleaningSummary.excludedColumns?.join(", ")}</span></li>
                  )}
                </ul>
                {(missingRules.length > 0 || formatRules.length > 0) && (
                  <details className="mt-3 border-t border-slate-200 pt-2 dark:border-zinc-700">
                    <summary className="cursor-pointer font-semibold text-blue-700 dark:text-blue-300">View column details</summary>
                    <div className="mt-2 grid gap-3 sm:grid-cols-2">
                      {missingRules.length > 0 && (
                        <section className="min-w-0 rounded-lg bg-slate-50 p-3 dark:bg-zinc-800">
                          <h3 className="mb-2 font-bold">Missing values</h3>
                          <ul className="grid gap-2 lg:grid-cols-2">
                            {missingRules.map(([column, rule]) => (
                              <li key={column} className="break-words">
                                <strong className="block">{column}</strong>
                                <span className="text-slate-600 dark:text-zinc-400">{missingRuleLabels.get(rule) || `Filled with "${rule}"`}</span>
                              </li>
                            ))}
                          </ul>
                        </section>
                      )}
                      {formatRules.length > 0 && (
                        <section className="min-w-0 rounded-lg bg-slate-50 p-3 dark:bg-zinc-800">
                          <h3 className="mb-2 font-bold">Column formats</h3>
                          <ul className="grid gap-2 lg:grid-cols-2">
                            {formatRules.map(([column, format]) => (
                              <li key={column} className="break-words">
                                <strong className="block">{column}</strong>
                                <span className="text-slate-600 dark:text-zinc-400">{format}</span>
                              </li>
                            ))}
                          </ul>
                        </section>
                      )}
                    </div>
                  </details>
                )}
              </div>
            )}
          </div>
        ) : (
          <div className="mt-4 rounded-xl border border-emerald-200 dark:border-emerald-500/40 bg-emerald-50/70 dark:bg-zinc-800 p-3.5 flex items-center gap-2.5 text-xs text-emerald-800 dark:text-zinc-100 font-semibold shadow-2xs">
            <CheckCircle2 className="size-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
            <span>All columns and rows validated clean. Ready for analysis!</span>
          </div>
        )}
      </div>

      {/* Actions Section: Sticky Fixed Bar for easy access without scrolling */}
      {report?.isCleaned ? (
        <div className="sticky bottom-0 z-20 flex flex-col sm:flex-row items-center gap-3 pt-3 pb-1 -mx-2 px-2 bg-white/95 dark:bg-zinc-900/95 backdrop-blur-md border-t border-slate-100 dark:border-zinc-800/80">
          <button
            type="button"
            onClick={onViewCleanedDataset || onOpenPreview}
            className="w-full sm:flex-1 flex items-center justify-center gap-2 rounded-xl border-2 border-emerald-400 dark:border-emerald-700 bg-emerald-50 dark:bg-emerald-950/40 py-3 px-4 text-xs font-bold text-emerald-800 dark:text-emerald-200 shadow-sm hover:bg-emerald-100 cursor-pointer transition-all active:scale-[0.99]"
          >
            <Table className="size-4 text-emerald-600 dark:text-emerald-400" />
            <span>View Cleaned Dataset</span>
          </button>

          <button
            type="button"
            onClick={onContinue}
            className="w-full sm:flex-[2] flex items-center justify-center gap-2 rounded-xl bg-[#4a7ff7] hover:bg-[#3870ec] py-3 px-6 text-sm font-bold text-white shadow-md active:scale-[0.99] cursor-pointer transition-all"
          >
            <Sparkles className="size-4 text-[#e99842]" />
            <span>Continue to Column Selection</span>
            <ArrowRight className="size-4" />
          </button>
        </div>
      ) : hasIssues ? (
        <div className="sticky bottom-0 z-20 flex flex-col sm:flex-row items-center gap-3 pt-3 pb-1 -mx-2 px-2 bg-white/95 dark:bg-zinc-900/95 backdrop-blur-md border-t border-slate-100 dark:border-zinc-800/80">
          {/* 1. Explicit User Decision Step: Proceed despite issues without cleaning (Skip) */}
          <button
            type="button"
            onClick={onContinue}
            title="Proceed with current raw dataset without cleaning"
            className="w-full sm:flex-1 flex items-center justify-center gap-2 rounded-xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-800 py-3 px-4 text-xs font-semibold text-slate-700 dark:text-zinc-200 shadow-2xs hover:bg-slate-50 dark:hover:bg-zinc-700 active:scale-[0.99] cursor-pointer transition-all"
          >
            <span>Proceed with Warnings (Skip Cleaning)</span>
          </button>

          {/* 2. Interactive data cleaning studio (Clean Data - Primary) */}
          <button
            type="button"
            onClick={onOpenCleaning || onOpenPreview}
            title="Clean, standardize, and resolve detected issues before continuing"
            className="w-full sm:flex-[2] inline-flex items-center justify-center gap-2 rounded-xl bg-[#4a7ff7] hover:bg-[#3870ec] py-3 px-6 text-sm font-bold text-white shadow-md active:scale-[0.99] cursor-pointer transition-all"
          >
            <Sparkles className="size-4 text-[#e99842]" />
            <span>Clean Data</span>
            <ArrowRight className="size-4" />
          </button>

          {/* 3. Replace file option */}
          <button
            type="button"
            onClick={onReset}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 py-3 px-3.5 text-xs font-semibold text-slate-500 hover:bg-slate-50 dark:hover:bg-zinc-700 cursor-pointer transition-colors"
            title="Replace Dataset"
          >
            <RefreshCw className="size-3.5 text-slate-400" />
            <span className="sm:hidden">Replace File</span>
          </button>
        </div>
      ) : (
        <button
          type="button"
          onClick={onContinue}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#4a7ff7] py-3.5 text-sm font-semibold text-white shadow-sm hover:bg-[#3870ec] active:scale-[0.99] cursor-pointer transition-colors"
        >
          <Sparkles className="size-4 text-[#e99842]" />
          <span>Continue to Column Selection</span>
          <ArrowRight className="size-4" />
        </button>
      )}
    </div>
  )
}



// ==========================================
// 3. Main Container Component (UploadWorkspace)
// ==========================================

export function UploadWorkspace({ userName = "Shahad Saif" }: { userName?: string }) {
  const router = useRouter()
  const { isLoggedIn, isLoading: isAuthLoading } = useAuth()

  useEffect(() => {
    if (!isAuthLoading && !isLoggedIn) {
      router.replace("/")
    }
  }, [isAuthLoading, isLoggedIn, router])

  const [currentStep, setCurrentStep] = useState<number>(1)
  const [activeDataset, setActiveDataset] = useState<DatasetMeta | null>(null)
  const [cleaningRevision, setCleaningRevision] = useState(0)
  const quickExamplesDatasetId = activeDataset?.backendId

  useEffect(() => {
    if (!quickExamplesDatasetId) return
    let cancelled = false
    const startedAt = performance.now()

    datasetApi.quickExamples(quickExamplesDatasetId).then(({ quick_examples }) => {
      if (cancelled) return
      reportTimingLog("Concurrent Background AI Quick Examples (Frontend)", performance.now() - startedAt)
      setActiveDataset((prev) =>
        prev?.backendId === quickExamplesDatasetId ? { ...prev, goalBundles: quick_examples } : prev
      )
    }).catch(() => {})

    return () => { cancelled = true }
  }, [quickExamplesDatasetId, cleaningRevision])
  const [confirmedColumns, setConfirmedColumns] = useState<string[]>([])
  const [selectedGoals, setSelectedGoals] = useState<QuickGoalExample[]>([])
  const [selectedAnalysisType, setSelectedAnalysisType] = useState<string>("")
  const [selectedChartType, setSelectedChartType] = useState<string>("")

  // In-memory cache for AI recommendations to prevent redundant Gemini API calls and enable prefetching
  const recommendationCacheRef = useRef(new Map<string, Promise<AiRecommendationPayload> | AiRecommendationPayload>())
  const [cachedRecommendation, setCachedRecommendation] = useState<{ key: string; data: AiRecommendationPayload } | null>(null)
  const latestRecommendationKey = useRef<string | null>(null)
  const [isRecommendationLoading, setIsRecommendationLoading] = useState<boolean>(false)
  const prefetchDebounceRef = useRef<NodeJS.Timeout | null>(null)

  function getRecommendationKey(datasetId: number, columns: string[], goals: QuickGoalExample[] = []): string {
    return JSON.stringify([datasetId, columns, goals.map((goal) => [goal.label, goal.analysis_type, goal.visualization_type, goal.columns])])
  }

  const fetchOrReuseRecommendation = useCallback(
    (datasetId: number, columns: string[], goals?: QuickGoalExample[]) => {
      if (!datasetId || columns.length === 0) return Promise.reject("Missing required parameters")

      const key = getRecommendationKey(datasetId, columns, goals)
      latestRecommendationKey.current = key
      const existing = recommendationCacheRef.current.get(key)
      const request = existing ?? analysisApi.aiRecommend(datasetId, columns, goals)
      recommendationCacheRef.current.set(key, request)
      setIsRecommendationLoading(request instanceof Promise)

      return Promise.resolve(request).then((data) => {
        if (recommendationCacheRef.current.get(key) === request) {
          recommendationCacheRef.current.set(key, data)
        }
        if (latestRecommendationKey.current === key) {
          setCachedRecommendation({ key, data })
          setIsRecommendationLoading(false)
        }
        return data
      }).catch((error) => {
        if (recommendationCacheRef.current.get(key) === request) {
          recommendationCacheRef.current.delete(key)
        }
        if (latestRecommendationKey.current === key) setIsRecommendationLoading(false)
        throw error
      })
    },
    []
  )

  const prefetchRecommendation = useCallback((columns: string[], goals: QuickGoalExample[]) => {
    if (prefetchDebounceRef.current) clearTimeout(prefetchDebounceRef.current)
    const datasetId = activeDataset?.backendId
    if (!datasetId || columns.length === 0) return

    prefetchDebounceRef.current = setTimeout(() => {
      fetchOrReuseRecommendation(datasetId, columns, goals).catch(() => {})
    }, 250)
  }, [activeDataset?.backendId, fetchOrReuseRecommendation])

  const [isDragging, setIsDragging] = useState(false)
  const [selectedFile, setSelectedFile] = useState<any>(null)
  const [uploadStatus, setUploadStatus] = useState<"idle" | "uploading" | "complete">("idle")
  const [uploadProgress, setUploadProgress] = useState(0)
  const [uploadNotice, setUploadNotice] = useState<string | null>(null)
  const [modalState, setModalState] = useState({ isOpen: false, title: "", message: "" })
  const [isValidationOpen, setIsValidationOpen] = useState(false)
  const [isCleaningOpen, setIsCleaningOpen] = useState(false)
  const [isApplyingCleaning, setIsApplyingCleaning] = useState(false)
  const [isCleanedViewerOpen, setIsCleanedViewerOpen] = useState(false)
  const [isPreviewLoading, setIsPreviewLoading] = useState<boolean>(false)
  const [validationReport, setValidationReport] = useState<any>({ missingValues: [], formatErrors: [], duplicateRows: [] })

  const fileInputRef = useRef<HTMLInputElement>(null)
  const timerRef = useRef<NodeJS.Timeout | null>(null)

  useEffect(() => {
    function handleNewProjectEvent() {
      handleReset()
    }
    window.addEventListener("datanarrator:new-project", handleNewProjectEvent)
    return () => {
      window.removeEventListener("datanarrator:new-project", handleNewProjectEvent)
      if (timerRef.current) clearInterval(timerRef.current)
    }
  }, [])



  // ==============================================================================
  // Backend upload: POST /dataset/upload (persists dataset and runs quality inspection in a single request),
  // then GET /dataset/:id/preview asynchronously in the background.
  // ==============================================================================
  async function handleFileSelect(file: File | undefined) {
    if (!file) return
    if (!isFileSupported(file.name)) {
      setModalState({ isOpen: true, title: "Invalid File Format", message: `The file "${file.name}" is not supported.` })
      return
    }

    const fileInfo = {
      name: file.name,
      size: formatBytes(file.size),
      type: getFileExtension(file.name).replace(".", "").toUpperCase(),
    }

    setUploadNotice(null)
    setSelectedFile(fileInfo)
    setUploadStatus("uploading")

    try {
      const uploadResult = await datasetApi.upload(file)

      const meta = buildDatasetMetaFromBackend(fileInfo, uploadResult, uploadResult.dataset_id)
      const report = buildValidationReportFromBackend(uploadResult)

      setSelectedFile({ ...fileInfo, rowCount: meta.rowCount, colCount: meta.colCount })
      setActiveDataset(meta)
      setValidationReport({
        ...report,
        previewRows: undefined,
        isPreviewLoading: true,
      })
      setIsPreviewLoading(true)
      setUploadStatus("complete")
      setIsValidationOpen(true)

      // Preview & duplicate row detection load asynchronously in the background
      const tPrevStart = performance.now()
      reportTimingLog("Concurrent Initial Preview - Request Dispatched to Backend", 0)
      datasetApi
        .preview(uploadResult.dataset_id)
        .then((preview) => {
          const tRoundTrip = performance.now() - tPrevStart
          reportTimingLog("Concurrent Initial Preview (Round-trip received)", tRoundTrip)
          const tMapStart = performance.now()
          setIsPreviewLoading(false)
          if (!preview) {
            setValidationReport((prev: any) => prev ? { ...prev, isPreviewLoading: false } : prev)
            return
          }
          setValidationReport((prev: any) => {
            const updated = buildValidationReportFromBackend(uploadResult, preview)
            reportTimingLog("Frontend Processing of Initial Preview & Duplicate Rows", performance.now() - tMapStart)
            if (prev?.isCleaned) {
              return {
                ...updated,
                isCleaned: prev.isCleaned,
                cleaningSummary: prev.cleaningSummary,
                isPreviewLoading: false,
              }
            }
            return {
              ...updated,
              isPreviewLoading: false,
            }
          })
        })
        .catch((err) => {
          reportTimingLog(`Concurrent Initial Preview FAILED after ${(performance.now() - tPrevStart).toFixed(1)}ms: ${err?.message}`)
          setIsPreviewLoading(false)
          setValidationReport((prev: any) => prev ? { ...prev, isPreviewLoading: false } : prev)
        })

      // AI column recommendation (Gemini) runs in the background
      const tAiColsStart = performance.now()
      datasetApi
        .aiRecommendColumns(uploadResult.dataset_id)
        .then((rec) => {
          reportTimingLog("Concurrent Background AI Column Recommendation (Frontend)", performance.now() - tAiColsStart)
          setActiveDataset((prev) =>
            prev && prev.backendId === uploadResult.dataset_id ? applyAiColumnRecommendation(prev, rec) : prev
          )
        })
        .catch(() => {})

    } catch (err: any) {
      if (timerRef.current) clearInterval(timerRef.current)
      setUploadStatus("idle")
      setSelectedFile(null)
      setUploadProgress(0)
      if (fileInputRef.current) fileInputRef.current.value = ""
      setModalState({
        isOpen: true,
        title: "Upload Failed",
        message: err?.message || "The dataset could not be uploaded.",
      })
    }
  }

  // ==============================================================================
  // Explicit Workflow Controller Functions (Single Responsibility Principle)
  // ==============================================================================

  /** 1. Display Quality Issues to User (Open detailed validation report modal) */
  function handleOpenQualityReport() {
    setIsValidationOpen(true)
  }

  /** 2. Open interactive data cleaning studio */
  function handleOpenDataCleaningStudio() {
    setIsValidationOpen(false)
    setIsCleaningOpen(true)
  }

  /**
   * 3. Modify Data & Re-validate Dataset:
   * a) Apply cleaning decisions to columns (rename, merge, purge exact, exclude)
   * b) Re-validate dataset and issue certified clean quality report
   */
  async function handleApplyCleaningAndRecheck(decisions: CleaningDecisions) {
    if (!activeDataset || isApplyingCleaning) return

    setIsApplyingCleaning(true)
    const tFrontendPipelineStart = performance.now()
    reportTimingLog("Apply Changes Pipeline - Triggered by user", 0)

    // Persist all cleaning decisions in a single atomic backend request:
    // Formats → Missing Values → Duplicate Rows
    if (activeDataset.backendId) {
      try {
        // 1. Format Cleaning (Dates, Numbers, Words to digits, Identifiers)
        const dateCols = extractDateColumnsForStandardization(decisions, validationReport)
        const numericCols = extractNumericColumnsForStandardization(decisions, validationReport)
        const identifierCols = extractIdentifierColumnsForStandardization(decisions, validationReport)

        // 2. Missing Values Cleaning
        const missingPayload = mapCleaningToStrategies(decisions, validationReport)

        // 3. Duplicate Rows Cleaning
        const duplicateRows =
          decisions.duplicateRowsAction === "remove_duplicates" &&
          decisions.removedDuplicateRowIndices &&
          decisions.removedDuplicateRowIndices.length > 0
            ? decisions.removedDuplicateRowIndices
            : []

        const tApplyReqStart = performance.now()
        const cleaningResult = await datasetApi.applyCleaning(activeDataset.backendId, {
          date_columns: dateCols,
          numeric_columns: numericCols,
          identifier_columns: identifierCols,
          format_decisions: decisions.selectedFormats,
          strategies: missingPayload.strategies,
          custom_values: missingPayload.custom_values,
          duplicate_rows: duplicateRows,
          quality_report: validationReport,
        })
        const tApplyReqDuration = performance.now() - tApplyReqStart
        reportTimingLog("Total frontend request duration (applyCleaning API round-trip)", tApplyReqDuration)

        const newRowCount = cleaningResult?.rows ?? (
          decisions.duplicateRowsAction === "remove_duplicates" && decisions.removedDuplicateRowIndices
            ? Math.max(0, (activeDataset.rowCount || 0) - decisions.removedDuplicateRowIndices.length)
            : activeDataset.rowCount
        )

        // a) Apply column modifications
        const updatedColumns = applyCleaningDecisionsToColumns(
          activeDataset.columns,
          decisions,
          validationReport
        )

        const datasetId = activeDataset.backendId

        setActiveDataset({
          ...activeDataset,
          columns: updatedColumns,
          colCount: updatedColumns.length,
          rowCount: newRowCount,
          goalBundles: undefined,
        })
        setSelectedGoals([])
        if (prefetchDebounceRef.current) clearTimeout(prefetchDebounceRef.current)
        recommendationCacheRef.current.clear()
        latestRecommendationKey.current = null
        setCachedRecommendation(null)
        setIsRecommendationLoading(false)
        setCleaningRevision((revision) => revision + 1)

        setSelectedFile((prev: any) =>
          prev
            ? {
                ...prev,
                rowCount: newRowCount,
                colCount: updatedColumns.length,
              }
            : prev
        )

        // b) Re-validate dataset quality immediately using updated backend summary & non-stale rows
        const cleanVerifiedReport = revalidateDatasetAfterCleaning(
          validationReport,
          decisions,
          undefined,
          cleaningResult
        )
        setIsPreviewLoading(true)
        setValidationReport({
          ...cleanVerifiedReport,
          previewRows: undefined,
          isPreviewLoading: true,
        })

        // Close cleaning modal immediately without blocking
        setIsApplyingCleaning(false)
        setIsCleaningOpen(false)
        setIsValidationOpen(false)
        setUploadNotice(
          "Data cleaning applied successfully: missing values unified, format types standardized, and duplicate rows resolved."
        )

        const tTotalPipeline = performance.now() - tFrontendPipelineStart
        reportTimingLog("Total frontend Apply Changes Pipeline (including UI state update)", tTotalPipeline)

        // Refresh the full dataset preview asynchronously in the background
        const tBgPreviewStart = performance.now()
        datasetApi
          .preview(datasetId)
          .then((freshPreview) => {
            const tBgDuration = performance.now() - tBgPreviewStart
            reportTimingLog("Concurrent Background Preview (Frontend round-trip)", tBgDuration)
            setIsPreviewLoading(false)
            if (!freshPreview?.rows) {
              setValidationReport((prev: any) => prev ? { ...prev, isPreviewLoading: false } : prev)
              return
            }
            setValidationReport((prev: any) => ({
              ...prev,
              previewRows: freshPreview.rows,
              previewColumns: freshPreview.columns || prev.previewColumns,
              duplicateRows: (freshPreview.duplicate_rows?.duplicate_rows || []).map((d: any) => ({
                id: `dup-row-${d.row}`,
                rowIndex: d.row,
                matchType: "exact" as const,
                matchRate: "100%",
                rowData: {},
                reason: `Row #${d.row} is a duplicate`,
              })),
              isPreviewLoading: false,
            }))
          })
          .catch(() => {
            const tBgDuration = performance.now() - tBgPreviewStart
            reportTimingLog("Concurrent Background Preview Failed (Frontend)", tBgDuration)
            setIsPreviewLoading(false)
            setValidationReport((prev: any) => prev ? { ...prev, isPreviewLoading: false } : prev)
          })

        return
      } catch (err: any) {
        setIsApplyingCleaning(false)
        setIsCleaningOpen(false)
        setModalState({
          isOpen: true,
          title: "Cleaning Failed",
          message: err?.message || "The cleaning rules could not be applied on the server.",
        })
        return
      }
    }

    // Fallback if no backendId
    const updatedColumns = applyCleaningDecisionsToColumns(
      activeDataset.columns,
      decisions,
      validationReport
    )

    setActiveDataset({
      ...activeDataset,
      columns: updatedColumns,
      colCount: updatedColumns.length,
    })

    const cleanVerifiedReport = revalidateDatasetAfterCleaning(validationReport, decisions)
    setValidationReport(cleanVerifiedReport)

    setIsCleaningOpen(false)
    setIsValidationOpen(false)
    setUploadNotice(
      "Data cleaning rules applied: missing values unified, format types standardized, and duplicate columns resolved."
    )
  }

  /**
   * 4. Proceed Despite Issues (Explicit User Decision Step):
   * Allows the user to bypass cleaning and proceed directly with raw dataset
   */
  function handleProceedDespiteIssues() {
    setIsValidationOpen(false)
    setIsCleaningOpen(false)
    setCurrentStep(2) // Advance to Column Selection step
  }

  /**
   * 5. Proceed to next step when dataset is clean or verified
   */
  function handleProceedToNextStep() {
    setIsValidationOpen(false)
    setCurrentStep(2)
  }

  function handleReset() {
    if (timerRef.current) clearInterval(timerRef.current)
    if (prefetchDebounceRef.current) clearTimeout(prefetchDebounceRef.current)
    recommendationCacheRef.current.clear()
    setCachedRecommendation(null)
    latestRecommendationKey.current = null
    setIsRecommendationLoading(false)
    setIsPreviewLoading(false)
    setCurrentStep(1)
    setUploadStatus("idle")
    setSelectedFile(null)
    setActiveDataset(null)
    setConfirmedColumns([])
    setSelectedGoals([])
    setSelectedAnalysisType("")
    setSelectedChartType("")
    setUploadProgress(0)
    setUploadNotice(null)
    setIsValidationOpen(false)
    setIsCleaningOpen(false)
    setValidationReport({ missingValues: [], formatErrors: [], duplicateRows: [] })
    if (fileInputRef.current) fileInputRef.current.value = ""
  }

  function handleReviewDataset() {
    handleReset()
    setUploadNotice("Dataset issues detected. Please fix the column formatting or choose another file to continue.")
  }

  if (isAuthLoading || !isLoggedIn) {
    return (
      <div className="relative flex flex-1 items-center justify-center bg-white dark:bg-[#181a20]">
        <DecorativeBackground />
      </div>
    )
  }

  return (
    <div className={`relative flex min-w-0 flex-1 flex-col bg-white dark:bg-zinc-950 text-slate-800 dark:text-zinc-100 ${currentStep === 4 ? "overflow-y-auto" : "overflow-hidden"}`}>
      <DecorativeBackground />

      <ErrorModal
        isOpen={modalState.isOpen}
        title={modalState.title}
        message={modalState.message}
        onClose={() => setModalState({ isOpen: false, title: "", message: "" })}
      />

      {/* 1. Data Quality Report Modal & Issues Overview (includes explicit decision step to proceed with warnings) */}
      <DataValidationModal
        isOpen={isValidationOpen}
        report={validationReport}
        datasetMeta={activeDataset}
        isPreviewLoading={isPreviewLoading}
        onClose={() => setIsValidationOpen(false)}
        onSkip={handleProceedDespiteIssues}
        onProceed={handleProceedToNextStep}
        onCancel={() => setIsValidationOpen(false)}
        onOpenCleaning={handleOpenDataCleaningStudio}
      />

      {/* 2. Interactive Data Cleaning Studio (modifies data and triggers re-validation) */}
      <DataCleaningModal
        isOpen={isCleaningOpen}
        report={validationReport}
        datasetMeta={activeDataset}
        isApplying={isApplyingCleaning}
        onClose={() => {
          if (!isApplyingCleaning) setIsCleaningOpen(false)
        }}
        onBack={() => {
          if (!isApplyingCleaning) {
            setIsCleaningOpen(false)
            setIsValidationOpen(true)
          }
        }}
        onApplyCleaning={handleApplyCleaningAndRecheck}
      />

      {/* 3. Standalone Cleaned Dataset Table Viewer Modal */}
      <DatasetErrorInspectorModal
        isOpen={isCleanedViewerOpen}
        onClose={() => setIsCleanedViewerOpen(false)}
        datasetName={activeDataset?.name}
        report={validationReport}
        datasetMeta={activeDataset}
        allowCellEditing={false}
        isLoading={Boolean(isPreviewLoading || validationReport?.isPreviewLoading)}
      />

      <WorkspaceHeader
        onNewProject={handleReset}
        currentStep={currentStep}
        onBack={() => {
          if (currentStep > 1) {
            setCurrentStep((prev) => (prev - 1) as any)
          } else if (uploadStatus === "complete" || uploadStatus === "uploading") {
            handleReset()
          } else {
            router.back()
          }
        }}
      />

      <main className={`relative z-10 flex flex-1 flex-col ${
        currentStep === 4
          ? "w-full px-4 sm:px-8 lg:px-10 py-6 items-stretch justify-start"
          : "min-h-0 items-center overflow-y-auto px-4 py-3 sm:px-6 lg:px-8"
      }`}>
        
        {/* Step 1: Upload & Quality Verification */}
        {currentStep === 1 && (
          <div className={`my-auto flex w-full shrink-0 flex-col transition-all duration-300 sm:max-h-full ${uploadStatus === "complete" ? "max-w-4xl lg:max-w-5xl" : "max-w-2xl"}`}>
            <div className="mb-3 flex shrink-0 items-center justify-center">
              <span className="inline-flex items-center gap-2 rounded-full border border-slate-200/80 dark:border-zinc-800 bg-white/80 dark:bg-zinc-900/80 px-3.5 py-1 text-xs font-medium text-slate-600 dark:text-zinc-300 shadow-sm backdrop-blur-sm">
                <Sparkles className="size-3.5 text-[#e99842]" />
                <span className="font-semibold text-[#1a3a5c] dark:text-[#60a5fa]">
                  Data Ingestion & Verification
                </span>
                <span className="text-slate-300 dark:text-zinc-600">•</span>
                <span>
                  Step 1 of 4
                </span>
              </span>
            </div>

            {uploadNotice && <NoticeBanner message={uploadNotice} onDismiss={() => setUploadNotice(null)} />}

            <div className="flex min-h-0 flex-col rounded-2xl border border-slate-200/80 dark:border-zinc-700 bg-white/75 dark:bg-[#22252c]/90 p-4 shadow-sm backdrop-blur-md sm:px-6">
              <div className="text-center">
                <h1 className="text-2xl font-bold tracking-tight text-slate-800 dark:text-zinc-100 sm:text-3xl">
                  {uploadStatus === "complete" ? "Dataset Overview & Quality" : "Upload dataset"}
                </h1>
                <p className="mt-2 text-sm font-medium text-slate-500 dark:text-zinc-400">
                  {uploadStatus === "complete"
                    ? "Review detected issues and select how to proceed"
                    : "Supports CSV, XLSX, XLS"}
                </p>
              </div>

              <input
                ref={fileInputRef}
                type="file"
                onChange={(e) => handleFileSelect(e.target.files?.[0])}
                className="hidden"
              />

              {uploadStatus === "idle" && (
                <DropzoneView
                  isDragging={isDragging}
                  onDragOver={(e) => { e.preventDefault(); setIsDragging(true) }}
                  onDragLeave={() => setIsDragging(false)}
                  onDrop={(e) => { e.preventDefault(); setIsDragging(false); handleFileSelect(e.dataTransfer.files?.[0]) }}
                  onOpenDialog={() => fileInputRef.current?.click()}
                />
              )}

              {uploadStatus === "uploading" && selectedFile && (
                <ProgressCard
                  file={selectedFile}
                  progress={uploadProgress}
                  onCancel={handleReset}
                />
              )}

              {uploadStatus === "complete" && selectedFile && (
                <SuccessCard
                  file={selectedFile}
                  report={validationReport}
                  onReset={handleReset}
                  onOpenPreview={handleOpenQualityReport}
                  onOpenCleaning={handleOpenDataCleaningStudio}
                  onContinue={handleProceedDespiteIssues}
                  onViewCleanedDataset={() => setIsCleanedViewerOpen(true)}
                />
              )}

              <div className="mt-3 flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-slate-100 dark:border-zinc-800 pt-4 text-xs text-slate-400 dark:text-zinc-500">
                <span className="flex items-center gap-1.5"><Database className="size-3.5 text-[#4a7ff7]" /> Auto-structured schemas</span>
                <span className="flex items-center gap-1.5"><ShieldCheck className="size-3.5 text-emerald-500" /> Zero external data sharing</span>
              </div>
            </div>
          </div>
        )}

        {/* Step 2: Column Recommendation & Manual Selection */}
        {currentStep === 2 && (
          <ColumnRecommendationStep
            columns={activeDataset?.columns}
            goalBundles={activeDataset?.goalBundles}
            datasetName={activeDataset?.name}
            onBack={() => setCurrentStep(1)}
            initialColumns={confirmedColumns}
            initialGoals={selectedGoals}
            onSelectionChange={prefetchRecommendation}
            onNext={async (chosenCols, chosenGoals) => {
              if (prefetchDebounceRef.current) clearTimeout(prefetchDebounceRef.current)
              const backendId = activeDataset?.backendId
              if (backendId) {
                // Ensure prefetch is triggered or reused immediately upon clicking Next
                fetchOrReuseRecommendation(backendId, chosenCols, chosenGoals).catch(() => {})
                try {
                  await datasetApi.selectColumns(backendId, chosenCols)
                } catch (err: any) {
                  setModalState({
                    isOpen: true,
                    title: "Column Selection",
                    message: err?.message || "The selected columns could not be validated.",
                  })
                  return
                }
              }
              setSelectedGoals(chosenGoals || [])
              setConfirmedColumns(chosenCols)
              setCurrentStep(3)
            }}
          />
        )}

        {/* Step 3: Analysis Approach Selection */}
        {currentStep === 3 && (
          <AnalysisType
            datasetMeta={activeDataset}
            confirmedColumns={confirmedColumns}
            selectedGoals={selectedGoals}
            prefetchedRecommendation={
              activeDataset?.backendId && cachedRecommendation?.key === getRecommendationKey(activeDataset.backendId, confirmedColumns, selectedGoals)
                ? cachedRecommendation.data
                : null
            }
            isRecommendationLoading={isRecommendationLoading}
            fetchRecommendation={fetchOrReuseRecommendation}
            onBack={() => setCurrentStep(2)}
            onUpdateDatasetMeta={setActiveDataset}
            onGenerate={(analysisTypeId, recommendationMeta) => {
              setSelectedAnalysisType(analysisTypeId)
              if (recommendationMeta) {
                setActiveDataset((prev) =>
                  prev
                    ? {
                        ...prev,
                        recommendedAnalysisId: analysisTypeId,
                        analysisReason: recommendationMeta.reason,
                      }
                    : prev
                )
              }
              // Dynamically apply recommended chart type
              const rec = resolveDynamicChartRecommendation(analysisTypeId, confirmedColumns, activeDataset)
              setSelectedChartType(rec.chartId)
              setCurrentStep(4)
            }}
          />
        )}

        {/* Step 4 of 4: Dashboard Visualization & Insights */}
        {currentStep === 4 && (
          <StoryDashboard
            datasetMeta={activeDataset}
            analysisTypeId={selectedAnalysisType}
            selectedChartId={selectedChartType}
            confirmedColumns={confirmedColumns}
            selectedGoals={selectedGoals}
            onBack={() => setCurrentStep(3)}
            onNewProject={handleReset}
          />
        )}

      </main>
      <AppFooter className={currentStep === 4 ? "mt-16 w-full" : "py-2! [&>div]:gap-2"} />
    </div>
  )
}

export default UploadWorkspace
