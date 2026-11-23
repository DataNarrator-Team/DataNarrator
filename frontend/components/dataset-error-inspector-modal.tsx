"use client"

import React, { useState, useMemo, useRef, useEffect } from "react"
import {
  X,
  Table,
  ArrowUp,
  AlertTriangle,
  AlertCircle,
  Copy,
  ChevronLeft,
  ChevronRight,
  Sparkles,
  RotateCcw,
  Eye,
  CheckCircle2,
  Filter,
  Check,
  Edit3,
} from "lucide-react"
import { ValidationReport } from "@/components/data-validation-modal"

// ==========================================
// 1. Types & Interfaces
// ==========================================

export type InspectorViewMode = "all" | "missing" | "format" | "duplicates"

export interface ActiveIssue {
  type: "missing" | "format" | "duplicates" | string
  column: string
  targetRowIndex: number
}

export interface TableRow {
  rowNum: number
  [col: string]: any
}

export interface DatasetErrorInspectorProps {
  datasetName?: string
  initialTargetColumn?: string
  initialActiveIssue?: ActiveIssue | null
  initialViewMode?: InspectorViewMode
  report?: ValidationReport
  datasetMeta?: any
  onClose?: () => void
  onOpenCleaning?: () => void
  isSidePane?: boolean
  allowCellEditing?: boolean
}

export interface DatasetErrorInspectorModalProps extends DatasetErrorInspectorProps {
  isOpen: boolean
  onClose: () => void
}

// ==========================================
// 2. Helper Functions
// ==========================================

export function calculateTargetPage(targetRowIndex: number, rowsPerPage: number = 6): number {
  return Math.floor(targetRowIndex / rowsPerPage) + 1
}

export function getColumnMinWidth(colName: string): string {
  const name = colName.toLowerCase()
  if (name === "#" || name === "row" || name === "rownum") return "w-12 min-w-[48px] max-w-[48px]"
  if (
    name.includes("subscription") ||
    name.includes("subscriber") ||
    name.includes("reason") ||
    name.includes("postal") ||
    name.includes("charges") ||
    name.includes("revenue") ||
    name.includes("category")
  ) {
    return "min-w-[145px]"
  }
  if (
    name.includes("customer") ||
    name.includes("order") ||
    name.includes("discount") ||
    name.includes("status") ||
    name.includes("metric") ||
    name.includes("date")
  ) {
    return "min-w-[125px]"
  }
  if (name.length > 10) return "min-w-[130px]"
  return "min-w-[110px]"
}

/** Predefined missing value indicators consistent with backend MISSING_VALUES */
export const MISSING_VALUE_INDICATORS = new Set([
  "",
  "null",
  "none",
  "na",
  "n/a",
  "nan",
  "nat",
  "-",
  "--",
  "unknown",
  "error",
])

/** Checks if a cell value represents an empty or missing value */
export function isMissingCellValue(val: any, colName?: string): boolean {
  if (val === null || val === undefined) return true
  const strVal = String(val).trim().toLowerCase()
  if (MISSING_VALUE_INDICATORS.has(strVal)) {
    if (strVal === "n/a" && colName?.toLowerCase().includes("status")) {
      return false
    }
    return true
  }
  return false
}

/** Checks if a cell value is an explicit corruption or error string token */
export function isCorruptedOrErrorToken(val: any): boolean {
  if (val === null || val === undefined) return false
  const str = String(val).trim().toLowerCase()
  return (
    str === "#value!" ||
    str === "#ref!" ||
    str === "#num!" ||
    str === "??" ||
    str === "???"
  )
}

/** Determines whether a value represents a valid boolean */
export function isBooleanCellValue(val: any): boolean {
  if (typeof val === "boolean") return true
  if (val === null || val === undefined) return false
  const str = String(val).trim().toLowerCase()
  return str === "true" || str === "false"
}

/** Determines whether a column represents a boolean field */
export function isBooleanColumn(
  colName: string,
  report?: ValidationReport,
  sampleRows?: any[]
): boolean {
  const cleanName = colName.trim().toLowerCase()

  // 1. Check report booleanColumns or columnCategories
  if (report?.booleanColumns) {
    return report.booleanColumns.some((c) => c.trim().toLowerCase() === cleanName)
  }
  if (report?.columnCategories?.boolean) {
    return report.columnCategories.boolean.some(
      (c) => c.replace(/\s*\(column\s*\d+\)$/i, "").trim().toLowerCase() === cleanName
    )
  }

  // 2. Fallback only if report is completely absent: check up to 50 sample rows
  const rowsToCheck = sampleRows || report?.previewRows
  if (rowsToCheck && rowsToCheck.length > 0) {
    const sample = rowsToCheck.slice(0, 50)
    const nonMissingVals: any[] = []
    for (const r of sample) {
      const val = r?.[colName]
      if (!isMissingCellValue(val, colName)) {
        nonMissingVals.push(val)
      }
    }
    if (nonMissingVals.length >= 2) {
      const validCount = nonMissingVals.filter(isBooleanCellValue).length
      if (validCount >= 2 && (validCount / nonMissingVals.length) >= 0.9) {
        return true
      }
    }
  }

  return false
}

/** Determines whether a column represents a date or time field */
export function isDateColumnName(colName: string, report?: ValidationReport, sampleRows?: any[]): boolean {
  if (isBooleanColumn(colName, report, sampleRows)) {
    return false
  }
  const cleanName = colName.replace(/\s*\(column\s*\d+\)$/i, "").trim().toLowerCase()
  if (report?.columnCategories?.datetime) {
    if (
      report.columnCategories.datetime.some(
        (c) => c.replace(/\s*\(column\s*\d+\)$/i, "").trim().toLowerCase() === cleanName
      )
    ) {
      return true
    }
  }
  const matchInReport = report?.missingValues?.find((m) => m.columnName.toLowerCase() === cleanName)
  if (matchInReport?.dataType === "date") return true

  const lower = colName.toLowerCase()
  return (
    lower.includes("date") ||
    lower.includes("time") ||
    lower.includes("year") ||
    lower.includes("month") ||
    lower.includes("day") ||
    lower.includes("stamp")
  )
}

/** Determines whether a column represents an identifier field (phone, id, passport, etc.) */
export function isIdentifierColumnName(colName: string, report?: ValidationReport, sampleRows?: any[]): boolean {
  if (isBooleanColumn(colName, report, sampleRows)) {
    return false
  }
  const cleanName = colName.replace(/\s*\(column\s*\d+\)$/i, "").trim().toLowerCase()
  if (report?.columnCategories?.identifier) {
    if (
      report.columnCategories.identifier.some(
        (c) => c.replace(/\s*\(column\s*\d+\)$/i, "").trim().toLowerCase() === cleanName
      )
    ) {
      return true
    }
  }
  const matchInReport = report?.formatErrors?.find((f) => f.columnName.toLowerCase() === cleanName)
  if (matchInReport?.columnType === "Identifier") return true

  // Check identifier keywords
  const lower = colName.toLowerCase()
  const idTerms = [
    "phone", "mobile", "telephone", "tel", "cellphone",
    "national_id", "nationalid", "identity", "iqama", "ssn",
    "passport", "postal_code", "zip_code", "zipcode",
    "customer_id", "employee_id", "user_id", "account_id"
  ]
  return idTerms.some((term) => lower.includes(term))
}

/** Determines whether a column represents a numeric field */
export function isNumericColumnName(colName: string, report?: ValidationReport, sampleRows?: any[]): boolean {
  if (isBooleanColumn(colName, report, sampleRows) || isIdentifierColumnName(colName, report, sampleRows)) {
    return false
  }
  const cleanName = colName.replace(/\s*\(column\s*\d+\)$/i, "").trim().toLowerCase()
  if (report?.columnCategories?.numerical) {
    if (
      report.columnCategories.numerical.some(
        (c) => c.replace(/\s*\(column\s*\d+\)$/i, "").trim().toLowerCase() === cleanName
      )
    ) {
      return true
    }
  }
  const matchInReport = report?.missingValues?.find((m) => m.columnName.toLowerCase() === cleanName)
  if (matchInReport?.dataType === "numeric") return true

  // Dynamic value-based detection: check sample rows
  const rowsToCheck = sampleRows || report?.previewRows
  if (rowsToCheck && rowsToCheck.length > 0) {
    let nonMissingCount = 0
    let numericCount = 0
    for (const r of rowsToCheck.slice(0, 50)) {
      const v = r?.[colName]
      if (v !== null && v !== undefined && String(v).trim() !== "" && !isMissingCellValue(v, colName)) {
        nonMissingCount++
        const str = String(v).trim()
        if (/^-?\d+(\.\d+)?$/.test(str) || !isNaN(Number(str.replace(/[$,]/g, "")))) {
          numericCount++
        }
      }
    }
    if (nonMissingCount >= 2 && numericCount / nonMissingCount >= 0.5) {
      return true
    }
  }

  const lower = colName.toLowerCase()
  return (
    lower.includes("age") ||
    lower.includes("price") ||
    lower.includes("spent") ||
    lower.includes("rate") ||
    lower.includes("amount") ||
    lower.includes("count") ||
    lower.includes("subscribers") ||
    lower.includes("sales") ||
    lower.includes("revenue") ||
    lower.includes("metric") ||
    lower.includes("total") ||
    lower.includes("cost") ||
    lower.includes("profit") ||
    lower.includes("score") ||
    lower.includes("num") ||
    lower.includes("qty") ||
    lower.includes("quantity") ||
    lower.includes("charges")
  )
}

/** Checks if a value in a boolean column is invalid */
export function isFormatErrorInBooleanCell(val: any): boolean {
  if (typeof val === "boolean") return false
  if (val === null || val === undefined) return false
  const strVal = String(val).trim().toLowerCase()
  if (strVal === "true" || strVal === "false") return false
  return true
}

/** Checks if a value in a numeric column is invalid or formatted incorrectly */
export function isFormatErrorInNumericCell(val: any): boolean {
  if (typeof val === "number") return false
  if (val === null || val === undefined) return false
  const strVal = String(val).trim()
  if (strVal === "") return false

  // Standard clean integer, float, or negative number (e.g. "42", "-50.00", "1000000")
  if (/^-?\d+(\.\d+)?$/.test(strVal)) {
    return false
  }

  // Currency symbols, currency words, thousand commas, or letters are format errors
  return true
}

/** Checks if a value in a date column is invalid or formatted inconsistently */
export function isFormatErrorInDateCell(val: any): boolean {
  if (val === null || val === undefined) return false
  const strVal = String(val).trim()
  if (strVal === "") return false

  // Inconsistent separator check (e.g. slashes when dominant is ISO dashes)
  if (strVal.includes("/")) return true

  // Strict check for dominant standard ISO YYYY-MM-DD components
  const mYear = strVal.match(/^(\d{4})-(0?[1-9]|1[0-2])-(0?[1-9]|[12]\d|3[01])$/)
  if (mYear) {
    const y = parseInt(mYear[1], 10)
    const m = parseInt(mYear[2], 10)
    const d = parseInt(mYear[3], 10)
    const dateObj = new Date(y, m - 1, d)
    // Verify valid date without overflow (e.g. Feb 30)
    if (dateObj.getFullYear() !== y || dateObj.getMonth() !== m - 1 || dateObj.getDate() !== d) {
      return true
    }
    return false
  }

  // Any non-standard date notation (e.g. DD-MM-YYYY) or invalid date (e.g. 2026-14-01) is a format error
  return true
}

/** Checks if a value in an identifier column (phone, id) contains format errors */
export function isFormatErrorInIdentifierCell(val: any): boolean {
  if (val === null || val === undefined) return false
  const strVal = String(val).trim()
  if (strVal === "") return false

  // Format error if it contains letters, symbols (except leading +), or non-digit chars
  const cleanDigits = strVal.startsWith("+") ? strVal.substring(1) : strVal
  if (!/^\d+$/.test(cleanDigits)) {
    return true
  }
  return false
}

/** Determines whether a cell value contains a format error */
export function isCellFormatError(colName: string, val: any, report?: ValidationReport, sampleRows?: any[]): boolean {
  if (isMissingCellValue(val, colName)) {
    return false
  }

  // 1. Explicit error tokens (e.g. #VALUE!, #REF!)
  if (isCorruptedOrErrorToken(val)) {
    return true
  }

  // 2. Boolean column checks (BEFORE date or numeric)
  if (isBooleanColumn(colName, report, sampleRows)) {
    return isFormatErrorInBooleanCell(val)
  }

  // 3. Identifier column checks (BEFORE numeric to prevent classifying phones as numbers)
  if (isIdentifierColumnName(colName, report, sampleRows)) {
    return isFormatErrorInIdentifierCell(val)
  }

  // 4. Date column checks
  if (isDateColumnName(colName, report, sampleRows)) {
    return isFormatErrorInDateCell(val)
  }

  // 5. Numeric column checks
  if (isNumericColumnName(colName, report, sampleRows)) {
    return isFormatErrorInNumericCell(val)
  }

  // 5. Columns explicitly flagged with format errors in report
  const cleanName = colName.replace(/\s*\(column\s*\d+\)$/i, "").trim().toLowerCase()
  const flaggedIssue = report?.formatErrors?.find((f) => f.columnName.toLowerCase() === cleanName)
  if (flaggedIssue && typeof val === "string") {
    if (val.startsWith("$") || val.toLowerCase().includes("usd") || val.includes("/")) {
      return true
    }
  }

  return false
}

export function checkCellError(colName: string, val: any, report?: ValidationReport, sampleRows?: any[]) {
  const isMissing = isMissingCellValue(val, colName)
  const isFormat = isCellFormatError(colName, val, report, sampleRows)

  return {
    isMissing,
    isFormatError: isFormat,
    hasError: isMissing || isFormat,
  }
}

export function isColumnDuplicate(colName: string, report?: ValidationReport): boolean {
  return colName.toLowerCase().includes("alt") || colName.toLowerCase().includes("copy")
}

export function getRowIssues(row: TableRow, allColumns: string[], report?: ValidationReport) {
  const missingCols: string[] = []
  const formatCols: string[] = []

  allColumns.forEach((col) => {
    const val = row[col]
    const { isMissing, isFormatError } = checkCellError(col, val, report)
    if (isMissing) missingCols.push(col)
    if (isFormatError) formatCols.push(col)
  })

  const isDuplicateCopy = Boolean(
    report?.duplicateRows?.some((dr) => dr.rowIndex === row.rowNum)
  )
  const isDuplicateOriginal = Boolean(
    report?.duplicateRows?.some((dr) => dr.duplicateOfIndex === row.rowNum)
  )

  return {
    missingCols,
    formatCols,
    isDuplicateCopy,
    isDuplicateOriginal,
    hasMissing: missingCols.length > 0,
    hasFormat: formatCols.length > 0,
    hasDuplicate: isDuplicateCopy,
    hasAnyIssue: missingCols.length > 0 || formatCols.length > 0 || isDuplicateCopy,
  }
}

// ==============================================================================
export function getSampleRows(
  datasetName: string = "",
  columns: string[] = [],
  report?: ValidationReport
): TableRow[] {
  if (report?.previewRows && report.previewRows.length > 0) {
    return report.previewRows.map((r, i) => ({
      ...r,
      rowNum: r.rowNum ?? i + 1,
    }))
  }
  return []
}
// ==============================================================================

/**
 * Styling function:
 * When viewing a specific issue, ONLY that issue type is highlighted!
 * - viewMode === "missing": ONLY Missing values (Yellow)
 * - viewMode === "format": ONLY Format errors (Blue)
 * - viewMode === "duplicates": ONLY Duplicate columns (Pink)
 * - viewMode === "all": All issues highlighted
 */
export function getCellStyling({
  rowNum,
  columnName,
  cellValue,
  activeIssue,
  viewMode,
  isCellMissing,
  isCellFormatError,
  isDuplicateRow,
  isCleaned = false,
}: {
  rowNum: number
  columnName: string
  cellValue: any
  activeIssue: ActiveIssue | null
  viewMode: InspectorViewMode
  isCellMissing: boolean
  isCellFormatError: boolean
  isDuplicateRow: boolean
  isCleaned?: boolean
}) {
  // If the dataset is already cleaned and standardized, render clean cells without error highlights
  if (isCleaned) {
    return {
      tdClassName:
        "bg-white dark:bg-[#1a1c23] text-slate-700 dark:text-zinc-200 hover:bg-slate-50 dark:hover:bg-zinc-800/40",
      badge: (
        <span>
          {cellValue !== null && cellValue !== undefined && cellValue !== "" ? (
            String(cellValue)
          ) : (
            <span className="text-slate-400 dark:text-zinc-500 italic">—</span>
          )}
        </span>
      ),
    }
  }

  const isTargetCell =
    activeIssue !== null &&
    activeIssue.column === columnName &&
    (activeIssue.targetRowIndex === rowNum - 1 || activeIssue.targetRowIndex === rowNum)

  // 1. Missing Values: YELLOW HIGHLIGHT (STRICTLY when viewMode is "missing" or "all")
  const showMissing = (viewMode === "all" || viewMode === "missing") && isCellMissing

  if (showMissing) {
    const isTargetMissing = activeIssue?.type === "missing" && activeIssue.column === columnName
    return {
      tdClassName: `bg-[#fef08a] dark:bg-[#713f12]/85 text-[#713f12] dark:text-[#fef08a] border-2 ${
        isTargetCell || isTargetMissing ? "border-amber-600 ring-2 ring-amber-400 font-black" : "border-[#eab308]"
      } font-semibold transition-all`,
      badge: (
        <span className="inline-flex items-center gap-1 font-bold">
          {cellValue !== null && cellValue !== undefined && cellValue !== "" ? (
            <span>{String(cellValue)}</span>
          ) : (
            <span className="opacity-80 italic font-mono text-[11px]">[null]</span>
          )}
        </span>
      ),
    }
  }

  // 2. Wrong Format: BLUE HIGHLIGHT (STRICTLY when viewMode is "format" or "all")
  const showFormat = (viewMode === "all" || viewMode === "format") && isCellFormatError

  if (showFormat) {
    const isTargetFormat = activeIssue?.type === "format" && activeIssue.column === columnName
    return {
      tdClassName: `bg-[#bae6fd] dark:bg-[#075985]/85 text-[#0c4a6e] dark:text-[#bae6fd] border-2 ${
        isTargetCell || isTargetFormat ? "border-sky-600 ring-2 ring-sky-400 font-black" : "border-[#0284c7]"
      } font-bold transition-all`,
      badge: <span>{String(cellValue)}</span>,
    }
  }

  // 3. Duplicate Row: PINK HIGHLIGHT across all cells of the duplicate copy row
  const showDuplicate = (viewMode === "all" || viewMode === "duplicates") && isDuplicateRow

  if (showDuplicate) {
    return {
      tdClassName:
        "bg-[#fdf2f8] dark:bg-[#831843]/35 text-[#9d174d] dark:text-[#fbcfe8] border-b border-[#fbcfe8] dark:border-[#831843]/60 font-medium transition-all",
      badge: <span>{cellValue !== null && cellValue !== undefined ? String(cellValue) : "—"}</span>,
    }
  }

  // 4. Default clean cell (render standard text without colored background)
  return {
    tdClassName:
      "bg-white dark:bg-[#1a1c23] text-slate-700 dark:text-zinc-200 hover:bg-slate-50 dark:hover:bg-zinc-800/40",
    badge: (
      <span>
        {cellValue !== null && cellValue !== undefined && cellValue !== "" ? (
          String(cellValue)
        ) : (
          <span className="text-slate-400 dark:text-zinc-500 italic">—</span>
        )}
      </span>
    ),
  }
}

// ==========================================
// 3. Main Inspector Content Component
// ==========================================

export function DatasetErrorInspectorContent({
  datasetName,
  initialTargetColumn,
  initialActiveIssue,
  initialViewMode = "all",
  report,
  datasetMeta,
  onClose,
  onOpenCleaning,
  allowCellEditing = false,
}: DatasetErrorInspectorProps) {
  const activeDatasetName = datasetName || datasetMeta?.name || "Uploaded Dataset"

  const [activeIssue, setActiveIssue] = useState<ActiveIssue | null>(null)
  const [viewMode, setViewMode] = useState<InspectorViewMode>(initialViewMode)

  // Missing Cell Quick-Edit State (Double Click per cell)
  const [editingCell, setEditingCell] = useState<{
    columnName: string
    rowNum: number
    currentValue: any
  } | null>(null)
  const [fillInputValue, setFillInputValue] = useState<string>("")
  const [customFills, setCustomFills] = useState<Record<string, string>>({})

  const handleSaveFill = () => {
    if (!editingCell) return
    const trimmedVal = fillInputValue.trim()
    setCustomFills((prev) => ({
      ...prev,
      [`cell_${editingCell.rowNum}_${editingCell.columnName}`]: trimmedVal,
    }))
    setEditingCell(null)
  }

  const tableContainerRef = useRef<HTMLDivElement>(null)
  const horizontalScrollRef = useRef<HTMLDivElement>(null)

  // Extract all columns
  const allColumns: string[] = useMemo(() => {
    if (report?.previewColumns && report.previewColumns.length > 0) {
      return report.previewColumns
    }
    if (datasetMeta?.columns && datasetMeta.columns.length > 0) {
      return datasetMeta.columns.map((c: any) => (typeof c === "string" ? c : c.name)) as string[]
    }
    if (report?.previewRows && report.previewRows.length > 0) {
      return Object.keys(report.previewRows[0]).filter((k) => k !== "rowNum")
    }
    return []
  }, [datasetMeta, report])

  // Get raw sample dataset rows with cleaning applied if dataset is cleaned
  const rawRows = useMemo(() => {
    let rows = getSampleRows(activeDatasetName, allColumns, report)

    if (report?.isCleaned) {
      const summary = report.cleaningSummary
      const removedIndices = summary?.removedDuplicateRowIndices || []
      const fills = summary?.missingFillValues || {}

      // 1. Filter out duplicate rows that were purged if rows still contain them
      if (removedIndices.length > 0 && (!datasetMeta?.rowCount || rows.length > datasetMeta.rowCount)) {
        rows = rows.filter((r) => !removedIndices.includes(r.rowNum))
      }

      // 2. Fill missing cells and standardize formats
      rows = rows.map((r) => {
        const row = { ...r }
        allColumns.forEach((col) => {
          const val = row[col]
          const { isMissing, isFormatError } = checkCellError(col, val, report)

          if (isMissing) {
           
            const fillType = fills[col] || (isIdentifierColumnName(col, report) ? "" : "mode")
            if (fillType === "mean") {
              row[col] = "0"
            } else if (fillType === "mode") {
              row[col] = "Standard"
            } else if (fillType === "null") {
              row[col] = "null"
            } else if (fillType === "NaN") {
              row[col] = "NaN"
            } else if (fillType === "NaT") {
              row[col] = "NaT"
            } else if (fillType && String(fillType).trim() !== "") {
              row[col] = fillType
            }
          }

          if (isFormatError && typeof val === "string") {
            if (isCorruptedOrErrorToken(val)) {
              if (isNumericColumnName(col, report)) {
                row[col] = "0.00"
              } else if (isDateColumnName(col, report)) {
                row[col] = "2024-01-01"
              } else {
                row[col] = "Standard"
              }
            } else if (val.includes("/")) {
              const parts = val.split("/")
              if (parts.length === 3) {
                row[col] = `${parts[2]}-${parts[1].padStart(2, "0")}-${parts[0].padStart(2, "0")}`
              }
            } else if (val.startsWith("$")) {
              row[col] = val.replace("$", "")
            } else if (val.toLowerCase().includes("usd")) {
              row[col] = val.replace(/usd/i, "").trim() + ".00"
            } else if (isBooleanColumn(col, report)) {
              row[col] = "True"
            }
          }
        })
        return row
      })
    }

    return rows
  }, [activeDatasetName, allColumns, report])

  // Keep original dataset column order strictly consistent at all times (never reorder columns)
  const displayedColumns = allColumns

  // Compute issue counts for top tabs
  const missingRowsCount = useMemo(() => {
    return rawRows.filter((r) =>
      allColumns.some((col) => checkCellError(col, r[col], report).isMissing)
    ).length
  }, [rawRows, allColumns, report])

  const formatRowsCount = useMemo(() => {
    return rawRows.filter((r) =>
      allColumns.some((col) => checkCellError(col, r[col], report).isFormatError)
    ).length
  }, [rawRows, allColumns, report])

  const duplicateRowsCount = useMemo(() => {
    return report?.duplicateRows?.length || 0
  }, [report])

  const allIssuesCount = useMemo(() => {
    return rawRows.filter((r) => getRowIssues(r, allColumns, report).hasAnyIssue).length
  }, [rawRows, allColumns, report])

  // Filter rows strictly based on the active viewMode
  const filteredRows = useMemo(() => {
    const matchedRows: TableRow[] = []
    const seenRowNums = new Set<number>()

    rawRows.forEach((row) => {
      const issues = getRowIssues(row, allColumns, report)
      let shouldInclude = false

      if (viewMode === "missing") {
        if (activeIssue?.column) {
          shouldInclude = checkCellError(activeIssue.column, row[activeIssue.column], report).isMissing
        } else {
          shouldInclude = displayedColumns.some((col) => checkCellError(col, row[col], report).isMissing)
        }
      } else if (viewMode === "format") {
        if (activeIssue?.column) {
          shouldInclude = checkCellError(activeIssue.column, row[activeIssue.column], report).isFormatError
        } else {
          shouldInclude = displayedColumns.some((col) => checkCellError(col, row[col], report).isFormatError)
        }
      } else if (viewMode === "duplicates") {
        // Show the duplicate copy row and its original row for direct comparison
        shouldInclude = Boolean(
          report?.duplicateRows?.some(
            (dr) => dr.rowIndex === row.rowNum || dr.duplicateOfIndex === row.rowNum
          )
        )
      } else {
        // "all" mode: display the complete dataset with all rows; issues remain highlighted
        shouldInclude = true
      }

      if (shouldInclude && !seenRowNums.has(row.rowNum)) {
        seenRowNums.add(row.rowNum)
        matchedRows.push(row)
      }
    })

    return matchedRows
  }, [rawRows, allColumns, displayedColumns, report, viewMode, activeIssue])

  // All matching rows count
  const totalRows = filteredRows.length

  // Progressive continuous scroll to render seamlessly without blocking UI on large datasets (10,000+ rows)
  const [visibleLimit, setVisibleLimit] = useState<number>(100)

  useEffect(() => {
    setVisibleLimit(100)
  }, [viewMode])

  useEffect(() => {
    if (activeIssue && typeof activeIssue.targetRowIndex === "number") {
      setVisibleLimit((prev) => Math.max(prev, activeIssue.targetRowIndex + 50))
    }
  }, [activeIssue])

  const handleTableScroll = (e: React.UIEvent<HTMLDivElement>) => {
    const { scrollTop, scrollHeight, clientHeight } = e.currentTarget
    if (scrollTop + clientHeight >= scrollHeight - 300) {
      setVisibleLimit((prev) => Math.min(prev + 100, filteredRows.length))
    }
  }

  const visibleRows = useMemo(() => {
    return filteredRows.slice(0, visibleLimit)
  }, [filteredRows, visibleLimit])

  // View dataset handler
  const handleViewDataset = (
    type: "missing" | "format" | "duplicates" | string,
    column: string,
    mode?: InspectorViewMode
  ) => {
    const newMode = (mode || type) as InspectorViewMode
    setViewMode(newMode)

    const targetIdx = filteredRows.findIndex((r) => {
      const val = r[column]
      const { isMissing, isFormatError } = checkCellError(column, val, report)
      if (type === "missing") return isMissing
      if (type === "format") return isFormatError
      if (type === "duplicates") return true
      return isMissing || isFormatError
    })

    const safeTargetIdx = targetIdx >= 0 ? targetIdx : 0

    setActiveIssue({
      type,
      column,
      targetRowIndex: safeTargetIdx,
    })

    setTimeout(() => {
      const rowTarget = filteredRows[safeTargetIdx]
      if (rowTarget) {
        const rowEl = document.getElementById(`dataset-inspector-row-${rowTarget.rowNum}`)
        if (rowEl) {
          rowEl.scrollIntoView({ behavior: "smooth", block: "center" })
        }
      }
    }, 80)
  }

  // Handle initialization when props change
  useEffect(() => {
    const mode = initialViewMode || "all"
    setViewMode(mode)

    if (initialActiveIssue) {
      handleViewDataset(
        initialActiveIssue.type,
        initialActiveIssue.column,
        mode
      )
    } else if (initialTargetColumn) {
      let type = "missing"
      if (report?.formatErrors?.some((f) => f.columnName === initialTargetColumn)) {
        type = "format"
      } else if (isColumnDuplicate(initialTargetColumn, report)) {
        type = "duplicates"
      }
      handleViewDataset(type, initialTargetColumn, mode)
    } else {
      setActiveIssue(null)
    }
  }, [initialTargetColumn, initialActiveIssue, initialViewMode])

// Removed pagination bounds effect since all rows render with continuous scroll

  // Smoothly scroll horizontally to the targeted column without changing column positions
  useEffect(() => {
    if (activeIssue?.column && horizontalScrollRef.current) {
      const colEl = horizontalScrollRef.current.querySelector(`[data-col-id="${activeIssue.column}"]`)
      if (colEl) {
        colEl.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "center" })
      }
    }
  }, [activeIssue])

  return (
    <div className="flex flex-col w-full bg-white dark:bg-[#1a1c23] select-text">
      {/* Header */}
      <div className="p-3.5 sm:p-4 pb-3 border-b border-slate-100 dark:border-zinc-800 flex items-center justify-between shrink-0 bg-slate-50/80 dark:bg-zinc-900/60">
        <div className="flex items-center gap-3">
          <div className="flex size-9 items-center justify-center rounded-xl bg-blue-50 dark:bg-blue-950/60 text-[#4a7ff7] dark:text-sky-400 border border-blue-200 dark:border-blue-900/60 shadow-2xs">
            <Table className="size-4.5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-bold text-slate-900 dark:text-zinc-100">
                {report?.isCleaned ? "Dataset Table • Cleaned & Standardized" : "Dataset Table • Detected Issues"}
              </h3>
              <span className="rounded-full bg-slate-200/80 dark:bg-zinc-800 text-slate-700 dark:text-zinc-300 text-[10px] font-bold px-2 py-0.5 border border-slate-300 dark:border-zinc-700">
                {activeDatasetName}
              </span>
              <span className={`rounded-full text-[10px] font-bold px-2.5 py-0.5 border ${
                report?.isCleaned
                  ? "bg-emerald-100/80 dark:bg-emerald-950 text-emerald-800 dark:text-emerald-300 border-emerald-300 dark:border-emerald-700"
                  : "bg-blue-100/80 dark:bg-blue-950 text-[#4a7ff7] dark:text-sky-300 border-blue-200 dark:border-blue-800"
              }`}>
                {report?.isCleaned ? `Cleaned (${filteredRows.length} Rows)` : `All ${filteredRows.length} Rows • Continuous Scroll`}
              </span>
            </div>
            <p className="text-[11px] text-slate-500 dark:text-zinc-400 mt-0.5">
              {allowCellEditing ? (
                <span>
                  Select a category below or <strong className="text-amber-600 dark:text-amber-400 font-semibold">double-click any empty cell</strong> to edit its value directly.
                </span>
              ) : (
                <span>
                  Select an issue category below to view and highlight only the relevant data.
                </span>
              )}
            </p>
          </div>
        </div>

        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 dark:hover:text-zinc-200 hover:bg-slate-100 dark:hover:bg-zinc-800 cursor-pointer transition-colors"
            title="Close Viewer"
          >
            <X className="size-4.5" />
          </button>
        )}
      </div>

      {/* Top Options Bar: Missing Data, Duplicated, Format, and All Issues */}
      <div className="px-3.5 sm:px-5 py-2.5 bg-slate-100/80 dark:bg-[#20222a] border-b border-slate-200 dark:border-zinc-800 flex flex-wrap items-center justify-between gap-2 text-xs shrink-0">
        {report?.isCleaned ? (
          <div className="flex items-center gap-2 py-0.5">
            <span className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-100 dark:bg-emerald-950/70 border border-emerald-300 dark:border-emerald-700 px-3 py-1 text-xs font-bold text-emerald-900 dark:text-emerald-200 shadow-2xs">
              <CheckCircle2 className="size-3.5 text-emerald-600 dark:text-emerald-400" />
              <span>Cleaned Dataset ({filteredRows.length} Rows)</span>
            </span>
            <span className="text-[11px] text-slate-500 dark:text-zinc-400">
              • All values imputed, formats standardized, and duplicate rows purged
            </span>
          </div>
        ) : (
          <div className="flex items-center gap-2 overflow-x-auto py-0.5">
          <span className="text-[11px] font-bold text-slate-500 dark:text-zinc-400 uppercase tracking-wider mr-1 shrink-0 flex items-center gap-1.5">
            <Filter className="size-3.5 text-slate-400" />
            <span>Category:</span>
          </span>

          {/* 1. Missing Data - Yellow */}
          <button
            type="button"
            onClick={() => {
              setViewMode("missing")
              setActiveIssue(null)
              }}
            className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-xl text-xs font-bold cursor-pointer transition-all border ${
              viewMode === "missing"
                ? "bg-[#fef08a] border-[#eab308] text-amber-950 shadow-xs ring-2 ring-amber-400/50"
                : "bg-white dark:bg-zinc-800 border-slate-200 dark:border-zinc-700 text-slate-700 dark:text-zinc-300 hover:bg-amber-50 dark:hover:bg-zinc-700 hover:border-amber-300"
            }`}
          >
            <span className="size-2.5 rounded-full bg-[#eab308]" />
            <span>Missing Data</span>
            {missingRowsCount > 0 && (
              <span className="rounded-full bg-amber-200/80 dark:bg-amber-900/60 text-amber-950 dark:text-amber-200 text-[10px] px-1.5 py-0.2 font-mono">
                {missingRowsCount}
              </span>
            )}
          </button>

          {/* 2. Duplicate Rows - Pink */}
          <button
            type="button"
            onClick={() => {
              setViewMode("duplicates")
              setActiveIssue(null)
              }}
            className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-xl text-xs font-bold cursor-pointer transition-all border ${
              viewMode === "duplicates"
                ? "bg-[#fbcfe8] border-[#db2777] text-pink-950 shadow-xs ring-2 ring-pink-400/50"
                : "bg-white dark:bg-zinc-800 border-slate-200 dark:border-zinc-700 text-slate-700 dark:text-zinc-300 hover:bg-rose-50 dark:hover:bg-zinc-700 hover:border-pink-300"
            }`}
          >
            <span className="size-2.5 rounded-full bg-[#db2777]" />
            <span>Duplicate Rows</span>
            {duplicateRowsCount > 0 && (
              <span className="rounded-full bg-pink-200/80 dark:bg-pink-900/60 text-pink-950 dark:text-pink-200 text-[10px] px-1.5 py-0.2 font-mono">
                {duplicateRowsCount}
              </span>
            )}
          </button>

          {/* 3. Inconsistent Format - Blue */}
          <button
            type="button"
            onClick={() => {
              setViewMode("format")
              setActiveIssue(null)
              }}
            className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-xl text-xs font-bold cursor-pointer transition-all border ${
              viewMode === "format"
                ? "bg-[#bae6fd] border-[#0284c7] text-sky-950 shadow-xs ring-2 ring-sky-400/50"
                : "bg-white dark:bg-zinc-800 border-slate-200 dark:border-zinc-700 text-slate-700 dark:text-zinc-300 hover:bg-sky-50 dark:hover:bg-zinc-700 hover:border-sky-300"
            }`}
          >
            <span className="size-2.5 rounded-full bg-[#0284c7]" />
            <span>Format</span>
            {formatRowsCount > 0 && (
              <span className="rounded-full bg-sky-200/80 dark:bg-sky-900/60 text-sky-950 dark:text-sky-200 text-[10px] px-1.5 py-0.2 font-mono">
                {formatRowsCount}
              </span>
            )}
          </button>

          {/* 4. All Issues */}
          <button
            type="button"
            onClick={() => {
              setViewMode("all")
              setActiveIssue(null)
              }}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold cursor-pointer transition-all ${
              viewMode === "all"
                ? "bg-[#4a7ff7] text-white shadow-xs"
                : "bg-white dark:bg-zinc-800 text-slate-700 dark:text-zinc-300 border border-slate-200 dark:border-zinc-700 hover:bg-slate-50"
            }`}
          >
            <Sparkles className="size-3.5" />
            <span>All Issues</span>
            {allIssuesCount > 0 && (
              <span className={`rounded-full text-[10px] px-1.5 py-0.2 font-mono ${viewMode === "all" ? "bg-white/30 text-white" : "bg-slate-200 dark:bg-zinc-700 text-slate-700"}`}>
                {allIssuesCount}
              </span>
            )}
          </button>
        </div>
        )}

        {activeIssue && !report?.isCleaned && (
          <button
            type="button"
            onClick={() => setActiveIssue(null)}
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-500 hover:text-slate-800 dark:hover:text-zinc-200 cursor-pointer"
          >
            <RotateCcw className="size-3" />
            <span>Reset Target Filter</span>
          </button>
        )}
      </div>

      {/* Table Container */}
      <div ref={tableContainerRef} className="p-3.5 sm:p-5 flex-1 min-h-0">
        {filteredRows.length === 0 ? (
          <div className="flex flex-col items-center justify-center p-8 text-center rounded-xl border border-dashed border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-900/40">
            <CheckCircle2 className="size-8 text-emerald-500 mb-2" />
            <div className="text-sm font-bold text-slate-800 dark:text-zinc-200">
              No Issues Found in this Category
            </div>
            <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1">
              All rows for this category are clean or within allowable limits.
            </p>
          </div>
        ) : (
          <div ref={horizontalScrollRef} onScroll={handleTableScroll} className="w-full overflow-auto max-h-[58vh] rounded-xl border border-slate-200 dark:border-zinc-700 bg-white dark:bg-[#1a1c22] shadow-xs">
            <table className="min-w-full text-left text-xs border-collapse font-sans table-auto">
              <thead className="sticky top-0 z-20 bg-slate-100 dark:bg-[#252831] shadow-2xs">
                <tr className="border-b border-slate-200 dark:border-zinc-700">
                  <th className="sticky left-0 top-0 z-30 py-2.5 px-2.5 font-mono font-bold text-slate-500 dark:text-zinc-400 border-r border-slate-200 dark:border-zinc-700 w-12 min-w-[48px] max-w-[48px] text-center select-none bg-slate-200 dark:bg-zinc-800 shrink-0">                    #
                  </th>
                  {displayedColumns.map((col: string) => {
                    const isDupCol = isColumnDuplicate(col, report)
                    const isMissingCol = report?.missingValues?.some((m) => m.columnName === col)
                    const isFormatCol = report?.formatErrors?.some((f) => f.columnName === col)
                    const isTargetCol = activeIssue?.column === col
                    const colWidthClass = getColumnMinWidth(col)

                    let headerColorStyle = "text-slate-700 dark:text-zinc-300"
                    let dotColor = null

                    if (isTargetCol) {
                      headerColorStyle = "bg-blue-100 text-[#1a3a5c] dark:bg-blue-950/60 dark:text-sky-200 border-b-2 border-b-blue-600"
                    // Duplicates are row-level issues rather than column-level else if ((viewMode === "missing" || viewMode === "all") && isMissingCol) {
                      headerColorStyle = "bg-[#fef08a]/80 dark:bg-amber-950/40 text-amber-950 dark:text-amber-200 border-b-2 border-b-amber-500 font-bold"
                      dotColor = "bg-[#eab308]"
                    } else if ((viewMode === "format" || viewMode === "all") && isFormatCol) {
                      headerColorStyle = "bg-[#bae6fd]/80 dark:bg-sky-950/40 text-sky-950 dark:text-sky-200 border-b-2 border-b-sky-500 font-bold"
                      dotColor = "bg-[#0284c7]"
                    }

                    return (
                      <th
                        key={col}
                        data-col-id={col}
                        className={`py-2 px-3 font-mono font-bold text-xs border-r border-slate-200/60 dark:border-zinc-700/60 last:border-r-0 ${colWidthClass} ${headerColorStyle}`}
                      >
                        <div className="flex items-start justify-between gap-1.5">
                          <span
                            className="whitespace-normal break-words leading-tight"
                            title={col}
                          >
                            {col.replace(/_/g, "_\u200B")}
                          </span>
                          {dotColor && (
                            <span className={`size-2 rounded-full ${dotColor} shrink-0 mt-0.5`} />
                          )}
                        </div>
                      </th>
                    )
                  })}
                </tr>
              </thead>

              {/* Body: Continuous scroll rows with progressive rendering */}
              <tbody className="divide-y divide-slate-100 dark:divide-zinc-800">
                {visibleRows.map((row) => {
                  const isRowTarget =
                    activeIssue !== null &&
                    (activeIssue.targetRowIndex === row.rowNum - 1 || activeIssue.targetRowIndex === row.rowNum)

                  const isDuplicatePair = Boolean(
                    report?.duplicateRows?.some(
                      (dr) => dr.rowIndex === row.rowNum || dr.duplicateOfIndex === row.rowNum
                    )
                  )

                  return (
                    <tr
                      key={row.rowNum}
                      id={`dataset-inspector-row-${row.rowNum}`}
                      className={`transition-colors ${
                        isRowTarget
                          ? "ring-2 ring-blue-500/60 z-10 relative bg-blue-50/70 dark:bg-blue-950/40"
                          : !report?.isCleaned && (viewMode === "duplicates" || viewMode === "all") && isDuplicatePair
                          ? "bg-rose-50/50 dark:bg-rose-950/25"
                          : "hover:bg-slate-50/60 dark:hover:bg-zinc-800/40"
                      }`}
                    >
                      {/* Row number column */}
                      <td className={`sticky left-0 z-10 py-2 px-2.5 text-center select-none font-mono text-[11px] font-bold border-r w-12 min-w-[48px] max-w-[48px] shrink-0 ${
                        !report?.isCleaned && (viewMode === "duplicates" || viewMode === "all") && isDuplicatePair
                          ? "bg-rose-100/90 dark:bg-rose-950/80 text-rose-900 dark:text-rose-200 border-rose-300 dark:border-rose-800"
                          : "bg-slate-100/95 dark:bg-[#20222a]/95 text-slate-500 dark:text-zinc-400 border-slate-200/80 dark:border-zinc-800"
                      }`}>
                        {row.rowNum}
                      </td>

                      {/* Cells */}
                      {displayedColumns.map((col: string) => {
                        const rawVal = row[col]
                        const { isMissing: isRawMissing, isFormatError } = checkCellError(col, rawVal, report)
                        const customVal = customFills[`cell_${row.rowNum}_${col}`]
                        const hasCustomFill = isRawMissing && customVal !== undefined && customVal !== ""
                        const val = hasCustomFill ? customVal : rawVal
                        const isMissing = hasCustomFill ? false : isRawMissing

                        const isDupCol = isColumnDuplicate(col, report)
                        const colWidthClass = getColumnMinWidth(col)
                        const canEditThisCell = Boolean(allowCellEditing && isRawMissing)

                        const cellStyle = getCellStyling({
                          rowNum: row.rowNum,
                          columnName: col,
                          cellValue: val,
                          activeIssue,
                          viewMode,
                          isCellMissing: isMissing,
                          isCellFormatError: isFormatError,
                          isDuplicateRow: isDuplicatePair,
                          isCleaned: Boolean(report?.isCleaned),
                        })

                        return (
                          <td
                            key={col}
                            onDoubleClick={() => {
                              if (canEditThisCell) {
                                setEditingCell({
                                  columnName: col,
                                  rowNum: row.rowNum,
                                  currentValue: val,
                                })
                                setFillInputValue(hasCustomFill ? customVal : "")
                              }
                            }}
                            title={canEditThisCell ? `Double-click to fill this cell (Row #${row.rowNum})` : undefined}
                            className={`py-2 px-3 text-xs font-mono border-r border-slate-100 dark:border-zinc-800/80 last:border-r-0 whitespace-nowrap ${colWidthClass} ${cellStyle.tdClassName} ${canEditThisCell ? "cursor-pointer select-none" : ""}`}
                          >
                            {hasCustomFill ? (
                              <span className="inline-flex items-center gap-1 font-bold text-emerald-800 dark:text-emerald-300 bg-emerald-100/90 dark:bg-emerald-950/70 border border-emerald-300 dark:border-emerald-700 px-2 py-0.5 rounded text-[11px] shadow-2xs">
                                <Check className="size-3 text-emerald-600" />
                                <span>{val}</span>
                              </span>
                            ) : (
                              cellStyle.badge
                            )}
                          </td>
                        )
                      })}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Continuous Scroll Status Footer */}
      <div className="p-3 sm:p-3.5 border-t border-slate-200 dark:border-zinc-800 bg-slate-50/90 dark:bg-[#15171d] flex items-center justify-between shrink-0">
        
        {/* Row count & current category summary */}
        <div className="text-xs font-semibold text-slate-600 dark:text-zinc-400 flex items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-slate-800 dark:text-zinc-200">
            <span className="size-2 rounded-full bg-emerald-500" />
            Showing <strong>{visibleRows.length.toLocaleString()}</strong> of <strong>{filteredRows.length.toLocaleString()}</strong> rows
          </span>
          <span className="text-slate-300 dark:text-zinc-700">&bull;</span>
          <span className="rounded bg-slate-200/80 dark:bg-zinc-800 px-2 py-0.5 text-[11px] font-bold text-slate-700 dark:text-zinc-300">
            {viewMode === "missing"
              ? `${filteredRows.length} rows with missing values`
              : viewMode === "format"
              ? `${filteredRows.length} rows with format errors`
              : viewMode === "duplicates"
              ? `${filteredRows.length} duplicate rows`
              : report?.isCleaned
              ? `Cleaned Dataset (${filteredRows.length} rows) • 100% Quality Verified`
              : `Full Dataset (${filteredRows.length} rows) • Continuous scroll`}
          </span>
        </div>

        {/* Scroll to Top Action */}
        <button
          type="button"
          onClick={() => {
            if (horizontalScrollRef.current) {
              horizontalScrollRef.current.scrollTo({ top: 0, behavior: "smooth" })
            }
          }}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-800 px-3 py-1.5 text-xs font-bold text-slate-700 dark:text-zinc-200 hover:bg-slate-100 dark:hover:bg-zinc-700 cursor-pointer transition-all shadow-2xs"
          title="Scroll back to top of dataset"
        >
          <ArrowUp className="size-3.5 text-slate-500 dark:text-zinc-400" />
          <span>Scroll to Top</span>
        </button>

      </div>

      {/* Mini Fill Missing Value Popup on Double Click (Only active in Data Cleaning) */}
      {allowCellEditing && editingCell && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-150">
          <div className="relative w-full max-w-sm rounded-2xl border border-slate-200 dark:border-zinc-700 bg-white dark:bg-[#1e2026] shadow-2xl p-5 space-y-4">
            {/* Header */}
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-2.5">
                <div className="flex size-9 items-center justify-center rounded-xl bg-amber-100 dark:bg-amber-950/50 text-[#e99842]">
                  <Edit3 className="size-4" />
                </div>
                <div>
                  <h4 className="text-sm font-bold text-slate-900 dark:text-zinc-100">
                    Edit Cell Value
                  </h4>
                  <p className="text-xs text-slate-500 dark:text-zinc-400">
                    Row <span className="font-mono font-bold text-slate-700 dark:text-zinc-200">#{editingCell.rowNum}</span> &bull; Column: <span className="font-mono font-bold text-[#4a7ff7]">{editingCell.columnName}</span>
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setEditingCell(null)}
                className="text-slate-400 hover:text-slate-600 dark:hover:text-zinc-200 p-1 rounded-lg cursor-pointer transition-colors"
              >
                <X className="size-4" />
              </button>
            </div>

            {/* Input Field */}
            <div className="space-y-1.5">
              <label className="block text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-zinc-400">
                Enter value for this specific cell
              </label>
              <input
                type="text"
                autoFocus
                placeholder="e.g. Unknown, None, 0, N/A..."
                value={fillInputValue}
                onChange={(e) => setFillInputValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    handleSaveFill()
                  }
                  if (e.key === "Escape") setEditingCell(null)
                }}
                className="w-full px-3 py-2 text-sm rounded-xl border border-slate-300 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-800 text-slate-900 dark:text-zinc-100 font-mono outline-none focus:border-[#4a7ff7] focus:ring-2 focus:ring-[#4a7ff7]/20 transition-all shadow-inner"
              />
            </div>

            {/* Footer Buttons */}
            <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100 dark:border-zinc-800">
              <button
                type="button"
                onClick={() => setEditingCell(null)}
                className="px-3.5 py-1.5 rounded-xl border border-slate-200 dark:border-zinc-700 text-xs font-semibold text-slate-600 dark:text-zinc-300 hover:bg-slate-100 dark:hover:bg-zinc-800 cursor-pointer transition-colors"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSaveFill}
                className="px-4 py-1.5 rounded-xl bg-[#4a7ff7] hover:bg-[#3870ec] active:scale-95 text-xs font-bold text-white shadow-sm cursor-pointer transition-all flex items-center gap-1.5"
              >
                <Check className="size-3.5" />
                <span>Save Cell Value</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

// ==========================================
// 4. Standalone Modal Wrapper (Dataset Table Popup)
// ==========================================

export function DatasetErrorInspectorModal({
  isOpen,
  onClose,
  ...props
}: DatasetErrorInspectorModalProps) {
  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-60 flex items-center justify-center p-3 sm:p-5 animate-in fade-in duration-200">
      <div className="fixed inset-0 bg-black/70 backdrop-blur-xs" onClick={onClose} />
      <div className="relative z-10 w-full max-w-5xl max-h-[85vh] flex flex-col rounded-2xl border border-slate-300 dark:border-zinc-700 bg-white dark:bg-[#1a1c23] shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-200">
        <DatasetErrorInspectorContent {...props} onClose={onClose} />
      </div>
    </div>
  )
}

export default DatasetErrorInspectorModal
