// ==============================================================================
// Mappers between Flask backend responses and the existing frontend models.
// They let the UI components stay unchanged while using real backend data.
// ==============================================================================

import type {
  ColumnDefinition,
  DatasetMeta,
  StoryBoardConfig,
  TrendPoint,
  BarItem,
  DonutSegment,
  BoxPlotData,
  ScatterPoint,
} from "@/lib/dataset-models"
import type { ValidationReport, CleaningDecisions, FormatOption } from "@/components/data-validation-modal"
import { cleanColumnKey } from "@/lib/api"

// ------------------------------------------------------------------------------
// Upload / validation
// ------------------------------------------------------------------------------

const ID_LIKE = /(^id$|_id$|^id_|\bid\b|uuid|sku|barcode|serial|code$|_code$|_code_|\bcode\b|number$)/i

function categoryOf(inspect: any, column: string): ColumnDefinition["dataType"] {
  const cats = inspect?.column_categories || {}
  const has = (list: string[] | undefined) => (list || []).some((k) => cleanColumnKey(k) === column)
  if (has(cats.datetime)) return "date"
  if (has(cats.boolean)) return "category"
  if (has(cats.numerical)) return ID_LIKE.test(column) ? "identifier" : "numeric"
  if (ID_LIKE.test(column)) return "identifier"
  return "category"
}

const REASONS: Record<ColumnDefinition["dataType"], string> = {
  date: "Detected chronological date/time field",
  numeric: "Continuous numeric metric",
  category: "Categorical grouping dimension",
  identifier: "Row identifier (usually not analysed)",
}

/** Build the DatasetMeta used across the workflow from POST /dataset/test-upload */
export function buildDatasetMetaFromBackend(
  file: { name: string; size: string; type: string },
  inspect: any,
  datasetId: number
): DatasetMeta {
  const names: string[] = inspect?.column_names || []
  const columns: ColumnDefinition[] = names.map((name) => {
    const dataType = categoryOf(inspect, name)
    return { name, dataType, isAiPick: false, reason: REASONS[dataType] }
  })

  // Default picks until the AI recommendation arrives: first date/category + numerics
  let picked = 0
  const firstGroup = columns.find((c) => c.dataType === "date") || columns.find((c) => c.dataType === "category")
  if (firstGroup) {
    firstGroup.isAiPick = true
    picked++
  }
  columns.forEach((c) => {
    if (c.dataType === "numeric" && picked < 3) {
      c.isAiPick = true
      picked++
    }
  })

  const hasDate = columns.some((c) => c.dataType === "date")
  const hasCat = columns.some((c) => c.dataType === "category")
  const numericCount = columns.filter((c) => c.dataType === "numeric").length
  const recommendedAnalysisId = hasDate && numericCount
    ? "trend"
    : hasCat && numericCount
    ? "comparison"
    : numericCount >= 2
    ? "correlation"
    : hasCat
    ? "desc_freq"
    : "desc_numeric"

  return {
    id: `backend_${datasetId}`,
    backendId: datasetId,
    name: file.name,
    size: file.size,
    type: file.type,
    rowCount: Number(inspect?.rows) || 0,
    colCount: columns.length,
    desc: `Uploaded dataset: ${file.name}`,
    recommendedAnalysisId,
    analysisReason: "Recommended from the detected column types of your dataset.",
    columns,
  }
}

/** Apply GET /dataset/:id/ai-recommend-columns result to the column picks */
export function applyAiColumnRecommendation(meta: DatasetMeta, response: any): DatasetMeta {
  const rec = response?.recommendation
  if (!rec || typeof rec !== "object") return meta
  const picks = new Set<string>(
    [rec.grouping_column, ...(Array.isArray(rec.measure_columns) ? rec.measure_columns : [])]
      .filter(Boolean)
      .map((c: string) => cleanColumnKey(c))
  )
  if (picks.size === 0) return meta
  return {
    ...meta,
    analysisReason: rec.reason || meta.analysisReason,
    columns: meta.columns.map((c) => ({
      ...c,
      isAiPick: picks.has(c.name),
      reason: picks.has(c.name) && rec.reason ? `AI: ${rec.reason}` : c.reason,
    })),
  }
}

/** Determine whether a column represents dates based on categories or column name */
export function isDateColumn(columnName: string, dateSet?: Set<string | any>, booleanSet?: Set<string | any>): boolean {
  if (booleanSet?.has(columnName)) return false
  if (dateSet?.has(columnName)) return true
  const lower = columnName.toLowerCase()
  return (
    lower.includes("date") ||
    lower.includes("time") ||
    lower.includes("year") ||
    lower.includes("month") ||
    lower.includes("day") ||
    lower.includes("stamp")
  )
}

/** Determine whether a column represents an identifier (phone, ID, mobile, code, etc.) */
export function isIdentifierColumn(
  columnName: string,
  identifierSet?: Set<string | any>,
  sampleRows?: any[]
): boolean {
  const clean = cleanColumnKey(columnName).toLowerCase().trim()
  if (identifierSet?.has(clean)) return true

  // Numeric measurements are not identifiers
  const measureTerms = [
    "salary", "salaries", "revenue", "spend", "spending", "price", "amount",
    "cost", "budget", "balance", "profit", "fee", "fees", "rate", "total",
    "discount", "margin", "income", "expense", "expenses", "tax", "wage",
    "quantity", "qty", "count", "score", "age", "weight", "height", "volume",
    "units", "hours", "days", "sales"
  ]
  const tokens = clean.split(/[_\s\-]+/)
  if (measureTerms.some((m) => tokens.includes(m) || clean === m)) {
    return false
  }

  if (
    tokens.includes("id") ||
    tokens.includes("code") ||
    tokens.includes("sku") ||
    tokens.includes("uuid") ||
    tokens.includes("barcode") ||
    clean.endsWith("_id") ||
    clean.startsWith("id_") ||
    clean.endsWith("_code") ||
    clean.startsWith("code_") ||
    clean === "id" ||
    clean === "code"
  ) {
    return true
  }
  if (
    clean.includes("phone") ||
    clean.includes("mobile") ||
    clean.includes("telephone") ||
    clean.includes("national_id") ||
    clean.includes("passport") ||
    clean.includes("postal") ||
    clean.includes("zip") ||
    clean.includes("ssn") ||
    clean.includes("iqama") ||
    clean.includes("serial") ||
    clean.includes("tracking")
  ) {
    return true
  }

  // Check 9+ digits in sample values
  if (sampleRows && sampleRows.length > 0) {
    let nonMissing = 0
    let longDigits = 0
    let hasNegOrDec = false
    for (const r of sampleRows.slice(0, 50)) {
      const v = r?.[clean] ?? r?.[columnName]
      if (v !== null && v !== undefined && String(v).trim() !== "") {
        nonMissing++
        const s = String(v).trim()
        if (s.startsWith("-") || /\.\d*[1-9]/.test(s)) {
          hasNegOrDec = true
          break
        }
        const digits = s.replace(/\D/g, "")
        if (digits.length >= 9) {
          longDigits++
        }
      }
    }
    if (!hasNegOrDec && nonMissing >= 2 && longDigits / nonMissing >= 0.6) {
      return true
    }
  }

  return false
}

/** Determine whether a column represents numeric values based on categories or column name */
export function isNumericColumn(columnName: string, numericSet?: Set<string | any>, booleanSet?: Set<string | any>): boolean {
  if (booleanSet?.has(columnName)) return false
  if (isIdentifierColumn(columnName)) return false
  if (numericSet?.has(columnName)) return true
  const lower = columnName.toLowerCase()
  return (
    lower.includes("rate") ||
    lower.includes("price") ||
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
    lower.includes("charges") ||
    lower.includes("spent")
  )
}

/** Determine whether a column represents monetary/currency values */
export function isCurrencyColumn(columnName: string): boolean {
  const lower = columnName.toLowerCase()
  return (
    lower.includes("price") ||
    lower.includes("spent") ||
    lower.includes("cost") ||
    lower.includes("charge") ||
    lower.includes("revenue") ||
    lower.includes("sales") ||
    lower.includes("fee") ||
    lower.includes("amount")
  )
}

/** Determine whether a column represents integer quantities */
export function isQuantityColumn(columnName: string): boolean {
  const lower = columnName.toLowerCase()
  return (
    lower.includes("quantity") ||
    lower.includes("qty") ||
    lower.includes("count") ||
    lower.includes("units") ||
    lower.includes("items")
  )
}

/** Find first valid sample value in a column from preview rows */
export function findColumnSample(columnName: string, previewRows: any[]): any {
  if (!Array.isArray(previewRows)) return undefined
  for (const row of previewRows) {
    const val = row?.[columnName]
    if (
      val !== null &&
      val !== undefined &&
      val !== "" &&
      String(val).toUpperCase() !== "ERROR" &&
      String(val).toUpperCase() !== "UNKNOWN"
    ) {
      return val
    }
  }
  return undefined
}

/** Format a Date object into YYYY-MM-DD */
export function formatDateIso(date: Date): string {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, "0")
  const d = String(date.getDate()).padStart(2, "0")
  return `${y}-${m}-${d}`
}

/** Format a Date object into DD/MM/YYYY */
export function formatDateEu(date: Date): string {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, "0")
  const d = String(date.getDate()).padStart(2, "0")
  return `${d}/${m}/${y}`
}

/** Format a Date object into MM/DD/YYYY */
export function formatDateUs(date: Date): string {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, "0")
  const d = String(date.getDate()).padStart(2, "0")
  return `${m}/${d}/${y}`
}

/** Build format choices for date columns */
export function buildDateFormatOptions(sample?: any): FormatOption[] {
  let iso = "2026-03-15"
  let eu = "15/03/2026"
  let us = "03/15/2026"

  if (sample) {
    const d = new Date(String(sample))
    if (!isNaN(d.getTime())) {
      iso = formatDateIso(d)
      eu = formatDateEu(d)
      us = formatDateUs(d)
    }
  }

  return [
    { id: "iso", label: "YYYY-MM-DD", example: iso, frequency: "82% rows" },
    { id: "eu", label: "DD/MM/YYYY", example: eu, frequency: "14% rows" },
    { id: "us", label: "MM/DD/YYYY", example: us, frequency: "4% rows" },
  ]
}

/** Build format choices for currency/price columns */
export function buildCurrencyFormatOptions(sample?: any): FormatOption[] {
  const num = typeof sample === "number" ? sample : parseFloat(String(sample || "18.5"))
  const baseNum = !isNaN(num) ? num : 18.5
  const decimalSample = baseNum.toFixed(2)
  const integerSample = Math.round(baseNum).toString()
  const currencySample = `$${decimalSample}`

  return [
    { id: "decimal", label: "Standard Decimal", example: decimalSample, frequency: "85% rows" },
    { id: "currency", label: "Currency Formatted", example: currencySample, frequency: "12% rows" },
    { id: "integer", label: "Integer Rounded", example: integerSample, frequency: "3% rows" },
  ]
}

/** Build format choices for integer/quantity columns */
export function buildQuantityFormatOptions(sample?: any): FormatOption[] {
  const num = typeof sample === "number" ? sample : parseFloat(String(sample || "10"))
  const baseNum = !isNaN(num) ? num : 10
  const integerSample = Math.round(baseNum).toString()
  const decimalSample = baseNum.toFixed(2)

  return [
    { id: "integer", label: "Standard Integer", example: integerSample, frequency: "92% rows" },
    { id: "decimal", label: "Decimal Float", example: decimalSample, frequency: "8% rows" },
  ]
}

const WORD_NUMBERS: Record<string, number> = {
  zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9,
  ten: 10, eleven: 11, twelve: 12, thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16,
  seventeen: 17, eighteen: 18, nineteen: 19, twenty: 20, thirty: 30, forty: 40, fifty: 50,
  sixty: 60, seventy: 70, eighty: 80, ninety: 90, hundred: 100, thousand: 1000,
}

export function parseWordToNumber(text: string): number | null {
  if (!text || typeof text !== "string") return null
  const cleaned = text.trim().toLowerCase().replace(/-/g, " ")
  const words = cleaned.split(/\s+/)
  let total = 0
  let current = 0
  let matched = false

  for (const w of words) {
    if (WORD_NUMBERS[w] !== undefined) {
      if (w === "hundred") {
        current = (current || 1) * 100
      } else if (w === "thousand") {
        total += (current || 1) * 1000
        current = 0
      } else {
        current += WORD_NUMBERS[w]
      }
      matched = true
    } else if (w === "and") {
      continue
    } else {
      return null
    }
  }

  return matched ? total + current : null
}

export function findCurrencyOrSeparatorSample(values: any[]): { original: string; cleaned: string } | null {
  if (!Array.isArray(values)) return null
  for (const v of values) {
    if (v === null || v === undefined) continue
    const s = String(v).trim()
    if (!s) continue
    if (/[\$€£¥₹]/.test(s) || /^\d{1,3}(,\d{3})+(\.\d+)?$/.test(s) || /^\d+,\d{2}$/.test(s)) {
      let cleaned = s.replace(/[\$€£¥₹\s]/g, "")
      if (/^\d+,\d{2}$/.test(cleaned)) {
        cleaned = cleaned.replace(",", ".")
      } else {
        cleaned = cleaned.replace(/,/g, "")
      }
      return { original: s, cleaned }
    }
  }
  return null
}

/** Build detected formats for a column based on its type and samples */
export function buildColumnDetectedFormats(
  columnName: string,
  isDate: boolean,
  isNumeric: boolean,
  sample?: any,
  isBool?: boolean,
  columnValues: any[] = [],
  isIdentifier?: boolean
): FormatOption[] {
  if (isBool) {
    return [
      { id: "titlecase", label: "True / False", example: "True", frequency: "Standard boolean" },
      { id: "lowercase", label: "true / false", example: "true", frequency: "Lowercase boolean" },
      { id: "uppercase", label: "TRUE / FALSE", example: "TRUE", frequency: "Uppercase boolean" },
    ]
  }
  if (isDate) {
    return buildDateFormatOptions(sample)
  }
  if (isIdentifier) {
    const options: FormatOption[] = []
    const digitLengths = new Set<number>()
    let sampleVal = ""
    for (const v of columnValues) {
      if (v === null || v === undefined) continue
      const s = String(v).trim()
      const d = s.replace(/\D/g, "")
      if (d.length >= 7) {
        digitLengths.add(d.length)
        if (!sampleVal) sampleVal = s
      }
    }

    const isPhone = columnName.toLowerCase().includes("phone") || columnName.toLowerCase().includes("mobile") ||
      Array.from(digitLengths).some((l) => l === 9 || l === 10 || l === 12)

    if (isPhone) {
      const sample9 = columnValues.find((v) => String(v).replace(/\D/g, "").length === 9)
      const sample12 = columnValues.find((v) => String(v).replace(/\D/g, "").length === 12)

      const s9 = sample9 ? String(sample9).replace(/\D/g, "") : "555876720"
      const s12 = sample12 ? String(sample12).replace(/\D/g, "") : "966530776478"

      options.push({
        id: "phone_intl",
        label: "Standard Phone (International)",
        example: `${s9} → 966${s9}`,
        frequency: "Add country code (966)",
      })
      options.push({
        id: "phone_local",
        label: "Standard Phone (Local Format)",
        example: `${s12} → 0${s12.startsWith("966") ? s12.slice(3) : s12}`,
        frequency: "Local 05... format",
      })
      options.push({
        id: "standard_id",
        label: "Standard Text (Preserve As-Is)",
        example: String(sampleVal || sample12 || s9),
        frequency: "Keep original values",
      })
    } else {
      const sampleLeadingZero = columnValues.find((v) => String(v).startsWith("0"))
      options.push({
        id: "standard_id",
        label: "Standard Identifier (Preserve)",
        example: String(sampleLeadingZero || sampleVal || sample || "1001"),
        frequency: "Preserve zeros & string format",
      })
    }

    return options
  }
  if (isNumeric) {
    const options: FormatOption[] = []

    // 1. Check for word-number issues ONLY in THIS column
    let wordSample: { original: string; num: number } | null = null
    for (const v of columnValues) {
      if (v === null || v === undefined) continue
      const parsed = parseWordToNumber(String(v))
      if (parsed !== null) {
        wordSample = { original: String(v).trim(), num: parsed }
        break
      }
    }

    if (wordSample) {
      options.push({
        id: "convert_words",
        label: "Convert Words to Numbers",
        example: `${wordSample.original} → ${wordSample.num}`,
        frequency: "Smart numeric conversion",
      })
    }

    // 2. Check for currency or separator issues ONLY in THIS column
    const currSample = findCurrencyOrSeparatorSample(columnValues)
    if (currSample) {
      options.push({
        id: "clean_currency",
        label: "Clean Currency & Separators",
        example: `${currSample.original} → ${currSample.cleaned}`,
        frequency: "Clean symbols & separators",
      })
    }

    // 3. Appropriate numeric standardization options
    let baseNum = 32
    for (const v of columnValues) {
      if (v === null || v === undefined) continue
      const cleanedStr = String(v).replace(/[\$€£¥₹\s]/g, "").replace(",", ".")
      const n = parseFloat(cleanedStr)
      if (!isNaN(n) && n > 0) {
        baseNum = n
        break
      }
    }
    const intSample = Math.round(baseNum).toString()
    const decSample = baseNum.toFixed(2)

    const hasDecimals = columnValues.some((v) => {
      const s = String(v || "")
      return s.includes(".") || /,\d{2}$/.test(s)
    })

    if (hasDecimals) {
      options.push({
        id: "decimal",
        label: "Standard Decimal",
        example: decSample,
        frequency: "Majority format",
      })
      options.push({
        id: "integer",
        label: "Standard Integer",
        example: intSample,
        frequency: "Integer rounded",
      })
    } else {
      options.push({
        id: "integer",
        label: "Standard Integer",
        example: intSample,
        frequency: "Majority format",
      })
      options.push({
        id: "decimal",
        label: "Standard Decimal",
        example: decSample,
        frequency: "Decimal float",
      })
    }

    return options
  }
  return [
    { id: "standard", label: "Standard Trimmed", example: String(sample || "Value"), frequency: "85% rows" },
    { id: "uppercase", label: "UPPERCASE", example: String(sample || "Value").toUpperCase(), frequency: "15% rows" },
  ]
}

/** Build the ValidationReport shown in the quality modals */
export function buildValidationReportFromBackend(inspect: any, preview?: any): ValidationReport {
  const recByColumn: Record<string, any> = {}
  Object.entries(inspect?.missing_value_recommendations || {}).forEach(([k, v]) => {
    recByColumn[cleanColumnKey(k)] = v
  })
  const percentages: Record<string, number> = {}
  Object.entries(inspect?.missing_percentage?.columns || {}).forEach(([k, v]: [string, any]) => {
    const pct = typeof v === "number" ? v : v?.missing_percentage
    if (typeof pct === "number") percentages[cleanColumnKey(k)] = pct
  })
  const threshold = Number(inspect?.missing_percentage?.threshold) || 20

  const numeric = new Set((inspect?.column_categories?.numerical || []).map(cleanColumnKey))
  const dates = new Set((inspect?.column_categories?.datetime || []).map(cleanColumnKey))
  const booleans = new Set((inspect?.column_categories?.boolean || []).map(cleanColumnKey))
  const identifiers = new Set((inspect?.column_categories?.identifier || []).map(cleanColumnKey))

  const missingValues = Object.entries(inspect?.missing_values_by_column || {}).map(([key, count]) => {
    const columnName = cleanColumnKey(key)
    const isId = identifiers.has(columnName)
    const dataType: "text" | "numeric" | "date" | "identifier" = isId
      ? "identifier"
      : numeric.has(columnName)
      ? "numeric"
      : dates.has(columnName)
      ? "date"
      : "text"
    const percentage = percentages[columnName] !== undefined
      ? Math.round(percentages[columnName])
      : inspect?.rows ? Math.round((Number(count) / Number(inspect.rows)) * 100) : undefined
    return {
      columnName,
      backendKey: key, // e.g. "Revenue (column 4)" as expected by /clean-missing
      count: Number(count),
      dataType,
      defaultFill: isId
        ? ""
        : recByColumn[columnName]?.recommended_strategy === "leave_missing"
        ? (dataType === "numeric" ? "NaN" : dataType === "date" ? "NaT" : "null")
        : recByColumn[columnName]?.recommended_strategy || (dataType === "numeric" ? "mean" : "mode"),
      percentage,
      isExceededLimit: percentage !== undefined ? percentage > threshold : false,
      limitThreshold: threshold,
    }
  })

  const previewColumns: string[] = preview?.columns || inspect?.column_names || []
  const previewRows: any[] = preview?.rows || []

  const formatErrors = Object.entries(inspect?.invalid_formats?.columns || {}).map(([key, count]) => {
    const columnName = cleanColumnKey(key)
    const isBool = booleans.has(columnName)
    const isDate = !isBool && isDateColumn(columnName, dates, booleans)
    const isId = !isBool && !isDate && (identifiers.has(columnName) || isIdentifierColumn(columnName, identifiers, previewRows))
    const isNumeric = !isBool && !isDate && !isId && isNumericColumn(columnName, numeric, booleans)
    const columnValues = previewRows.map((r) => r?.[columnName]).filter((v) => v !== null && v !== undefined && v !== "")
    const sampleVal = findColumnSample(columnName, previewRows)
    const detectedFormats = buildColumnDetectedFormats(columnName, isDate, isNumeric, sampleVal, isBool, columnValues, isId)

    return {
      columnName,
      backendKey: key,
      count: Number(count),
      columnType: isId ? "Identifier" : isDate ? "Date" : isNumeric ? "Numeric" : isBool ? "Boolean" : "Text",
      detail: isId
        ? "Corrupted identifier values, invalid characters, or formatting errors detected"
        : isDate
        ? "Mixed date notations or inconsistent separators detected across rows"
        : isNumeric
        ? "Non-numeric values, currency symbols, or inconsistent numeric formats detected"
        : isBool
        ? "Invalid boolean values detected (expected True/False)"
        : "Values that do not match the column's expected data format",
      detectedFormats,
      selectedFormat: detectedFormats[0]?.id,
    }
  })
  const rawDupList = inspect?.duplicate_rows?.duplicate_rows || preview?.duplicate_rows?.duplicate_rows || []
  const rowSeenMap = new Map<string, number>()
  const duplicateRows = rawDupList.map((d: any) => {
    let original = d.row
    if (Array.isArray(d.values) && d.values.length > 0) {
      const key = d.values.join("|__SEP__|")
      const firstSeen = rowSeenMap.get(key)
      if (firstSeen !== undefined) {
        original = firstSeen
      } else {
        rowSeenMap.set(key, d.row)
      }
    }

    const rowData: Record<string, string> = {}
    ;(d.values || []).slice(0, 6).forEach((v: any, i: number) => {
      rowData[previewColumns[i] ?? `Column ${i + 1}`] = v === null || v === undefined ? "" : String(v)
    })
    return {
      id: `dup-row-${d.row}`,
      rowIndex: d.row,
      duplicateOfIndex: original,
      matchType: "exact" as const,
      matchRate: "100%",
      rowData,
      reason: `Row #${d.row} is an exact duplicate${original !== d.row ? ` of Row #${original}` : ""}`,
    }
  })

  const isClean = missingValues.length === 0 && formatErrors.length === 0 && duplicateRows.length === 0

  return {
    missingValues,
    formatErrors,
    duplicateRows,
    isCleaned: isClean,
    previewRows,
    previewColumns,
    booleanColumns: Array.from(booleans) as string[],
    columnCategories: inspect?.column_categories,
  }
}

/** Map the cleaning studio decisions to POST /dataset/:id/clean-missing strategies and custom values */
export function mapCleaningToStrategies(decisions: CleaningDecisions, report?: ValidationReport): {
  strategies: Record<string, string>
  custom_values: Record<string, string>
} {
  const strategies: Record<string, string> = {}
  const custom_values: Record<string, string> = {}

  ;(report?.missingValues || []).forEach((m) => {
    if (decisions.excludedColumns?.includes(m.columnName)) return
    const choice = decisions.missingFillValues?.[m.columnName] ?? m.defaultFill
    const key = (m as any).backendKey || m.columnName

    if (choice === "mean" && m.dataType === "numeric") {
      strategies[key] = "mean"
    } else if (choice === "median" && m.dataType === "numeric") {
      strategies[key] = "median"
    } else if (choice === "mode" && m.dataType !== "identifier") {
      strategies[key] = "mode"
    } else if (choice === "leave_missing" || choice === "__EXCLUDE__") {
      strategies[key] = "leave_missing"
    } else if (choice !== undefined && choice !== null && String(choice).trim() !== "") {
      // Separate strategy string ("constant") and custom replacement value
      strategies[key] = "constant"
      custom_values[key] = String(choice).trim()
    } else {
      strategies[key] = "leave_missing"
    }
  })

  return { strategies, custom_values }
}

/** Map backend analysis types back to the frontend analysis ids */
export function backendTypeToFrontendId(type: string): string | null {
  switch (type) {
    case "descriptive":
      return "desc_freq"
    case "comparative":
      return "comparison"
    case "relationship":
      return "correlation"
    case "distribution":
    case "outlier":
      return "desc_numeric"
    default:
      return null
  }
}

// ------------------------------------------------------------------------------
// Dashboard
// ------------------------------------------------------------------------------

/** Frontend chart switcher ids -> backend visualization types */
export const CHART_ID_TO_VISUALIZATION: Record<string, string> = {
  line: "line_chart",
  area: "area_chart",
  stepline: "step_line_chart",
  vertical_bar: "vertical_bar_chart",
  horizontal_bar: "horizontal_bar_chart",
  lollipop: "lollipop_chart",
  donut: "donut_chart",
  pie: "pie_chart",
  bar: "frequency_bar_chart",
  histogram: "frequency_histogram",
  box: "box_plot",
  density: "density_area_curve",
  scatter: "scatter_plot_with_trendline",
  bubble: "bubble_chart",
}

function fmt(n: number): string {
  if (!isFinite(n)) return String(n)
  const abs = Math.abs(n)
  if (abs >= 1e9) return `${(n / 1e9).toFixed(1)}B`
  if (abs >= 1e6) return `${(n / 1e6).toFixed(1)}M`
  if (abs >= 1e4) return `${(n / 1e3).toFixed(1)}K`
  return Number.isInteger(n) ? n.toLocaleString() : n.toFixed(2)
}

function sample<T>(items: T[], max: number): T[] {
  if (items.length <= max) return items
  const step = items.length / max
  return Array.from({ length: max }, (_, i) => items[Math.floor(i * step)])
}

function toTrend(viz: any): TrendPoint[] | undefined {
  const data = sample<any>(viz?.data || [], 8)
  if (!data.length) return undefined
  const vals = data.map((d) => Number(d.value) || 0)
  const max = Math.max(...vals)
  const min = Math.min(...vals)
  const peak = vals.indexOf(max)
  return data.map((d, i) => {
    const x = data.length === 1 ? 250 : 40 + (420 * i) / (data.length - 1)
    const y = max === min ? 100 : 170 - ((vals[i] - min) / (max - min)) * 135
    const label = String(d.date || d.label || i + 1).slice(0, 10)
    return { x, y, label, val: vals[i], displayVal: fmt(vals[i]), isPeak: i === peak }
  })
}

function toBars(viz: any): BarItem[] | undefined {
  let rows: { name: string; v: number }[] = []
  if (Array.isArray(viz?.data) && viz.category_column) {
    rows = viz.data.map((d: any) => ({ name: String(d[viz.category_column] ?? d.category), v: Number(d.value ?? d[viz.value_column]) || 0 }))
  } else if (Array.isArray(viz?.data)) {
    rows = viz.data.map((d: any) => ({ name: String(d.category ?? d.group ?? d.label), v: Number(d.value ?? d.count) || 0 }))
  } else if (Array.isArray(viz?.charts) && viz.charts[0]) {
    rows = viz.charts[0].data.map((d: any) => ({ name: String(d.category), v: Number(d.count) || 0 }))
  }
  rows = rows.sort((a, b) => b.v - a.v).slice(0, 6)
  if (!rows.length) return undefined
  const max = Math.max(...rows.map((r) => r.v)) || 1
  return rows.map((r, i) => ({ name: r.name, val: Math.round((r.v / max) * 100), displayVal: fmt(r.v), isWarm: i === 0 }))
}

const DONUT_COLORS = ["#e99842", "#4a7ff7", "#60a5fa", "#94a3b8", "#cbd5e1"]

function toDonut(viz: any): DonutSegment[] | undefined {
  const chart = Array.isArray(viz?.charts) ? viz.charts[0] : null
  const rows: { name: string; v: number }[] = chart
    ? chart.data.map((d: any) => ({ name: String(d.category), v: Number(d.count) || 0 }))
    : Array.isArray(viz?.data)
    ? viz.data.map((d: any) => ({ name: String(d.category ?? d[viz.category_column]), v: Number(d.count ?? d.value) || 0 }))
    : []
  if (!rows.length) return undefined
  rows.sort((a, b) => b.v - a.v)
  const top = rows.slice(0, 4)
  const rest = rows.slice(4).reduce((s, r) => s + r.v, 0)
  if (rest > 0) top.push({ name: "Other", v: rest })
  const total = top.reduce((s, r) => s + r.v, 0) || 1
  return top.map((r, i) => ({
    name: r.name,
    share: Math.round((r.v / total) * 100),
    color: DONUT_COLORS[i % DONUT_COLORS.length],
    isWarm: i === 0,
    isPrimary: i === 1,
  }))
}

function toBox(viz: any): BoxPlotData | undefined {
  const b = viz?.boxes?.[0]
  if (!b) return undefined
  const outliers: number[] = b.outliers || []
  const r = (n: number) => Number(Number(n).toFixed(2))
  return {
    min: r(b.minimum),
    q1: r(b.q1),
    median: r(b.median),
    q3: r(b.q3),
    max: r(b.maximum),
    outlierValue: outliers.length ? r(Math.max(...outliers)) : r(b.maximum),
    outlierLabel: outliers.length ? `${outliers.length} outlier(s) in ${b.column}` : `No outliers in ${b.column}`,
    unit: "",
  }
}

function toHistogram(viz: any): number[] | undefined {
  const bins = viz?.histograms?.[0]?.bins
  if (!Array.isArray(bins) || !bins.length) return undefined
  const counts = sample<any>(bins, 8).map((b) => Number(b.count) || 0)
  const max = Math.max(...counts) || 1
  return counts.map((c) => Math.round((c / max) * 100))
}

function toScatter(viz: any): ScatterPoint[] | undefined {
  const data = sample<any>(viz?.data || [], 40)
  if (!data.length) return undefined
  const xs = data.map((d) => Number(d.x))
  const ys = data.map((d) => Number(d.y))
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  return data.map((d, i) => ({
    x: x1 === x0 ? 50 : ((xs[i] - x0) / (x1 - x0)) * 100,
    y: y1 === y0 ? 50 : ((ys[i] - y0) / (y1 - y0)) * 100,
    name: `P${i + 1}`,
    xVal: fmt(xs[i]),
    yVal: fmt(ys[i]),
  }))
}

/** Merge a single backend visualization result into a story config */
export function mergeVisualization(story: StoryBoardConfig, viz: any): StoryBoardConfig {
  if (!viz || typeof viz !== "object") return story
  const t = viz.visualization_type as string
  const next = { ...story }
  if (["line_chart", "area_chart", "step_line_chart"].includes(t)) next.trendData = toTrend(viz) || next.trendData
  if (["vertical_bar_chart", "horizontal_bar_chart", "lollipop_chart", "frequency_bar_chart", "stacked_proportional_bar"].includes(t)) {
    next.barData = toBars(viz) || next.barData
  }
  if (["pie_chart", "donut_chart", "frequency_bar_chart"].includes(t)) next.donutData = toDonut(viz) || next.donutData
  if (t === "box_plot") next.boxPlotData = toBox(viz) || next.boxPlotData
  if (t === "frequency_histogram") next.histogramBars = toHistogram(viz) || next.histogramBars
  if (t === "scatter_plot_with_trendline" || t === "bubble_chart") next.scatterData = toScatter(viz) || next.scatterData
  return next
}

/** Split the plain-text AI explanation into a short summary + insight bullets */
function splitExplanation(text: string): { summary: string; bullets: string[] } {
  const lines = text
    .split(/\n+/)
    .map((l) => l.replace(/^[#*\-\d.)\s]+/, "").replace(/\*\*/g, "").trim())
    .filter((l) => l.length > 25)
  return { summary: lines[0] || text.slice(0, 300), bullets: lines.slice(1, 6) }
}

/** Build dynamic, calculated KPI indicator cards based on the actual analysis results */
export function buildDynamicKpis(
  result: any,
  meta?: DatasetMeta | null
): Array<{ label: string; value: string; badge: string; isWarm?: boolean }> {
  const kpis: Array<{ label: string; value: string; badge: string; isWarm?: boolean }> = []
  if (!result || typeof result !== "object") return kpis

  const calc = result.result || {}
  const numSummary = calc.numerical_summary || {}
  const catSummary = calc.categorical_summary || {}
  const comparison = calc.comparison || {}

  // 1. Numerical indicators (Mean, Peak/Max)
  Object.entries(numSummary).forEach(([col, stats]: [string, any]) => {
    if (kpis.length >= 4) return
    if (!stats || typeof stats !== "object") return

    const mean = Number(stats.mean)
    if (Number.isFinite(mean)) {
      const isCurrency =
        col.toLowerCase().includes("revenue") ||
        col.toLowerCase().includes("sales") ||
        col.toLowerCase().includes("price") ||
        col.toLowerCase().includes("spend") ||
        col.toLowerCase().includes("cost") ||
        col.toLowerCase().includes("budget")
      const valStr = isCurrency ? `$${fmt(mean)}` : fmt(mean)
      kpis.push({
        label: `Avg ${col}`,
        value: valStr,
        badge: "Average",
        isWarm: false,
      })
    }

    const max = Number(stats.maximum ?? stats.max)
    if (Number.isFinite(max) && kpis.length < 4) {
      const isCurrency =
        col.toLowerCase().includes("revenue") ||
        col.toLowerCase().includes("sales") ||
        col.toLowerCase().includes("price") ||
        col.toLowerCase().includes("spend") ||
        col.toLowerCase().includes("cost") ||
        col.toLowerCase().includes("budget")
      const valStr = isCurrency ? `$${fmt(max)}` : fmt(max)
      kpis.push({
        label: `Peak ${col}`,
        value: valStr,
        badge: "Maximum",
        isWarm: true,
      })
    }
  })

  // 2. Comparative indicators (Top performing group, Lowest group, Temporal trend)
  if (kpis.length < 4 && calc.temporal_trend) {
    const tt = calc.temporal_trend
    if (tt.pct_change !== undefined) {
      kpis.push({
        label: "Timeline Trajectory",
        value: `${tt.pct_change > 0 ? "+" : ""}${tt.pct_change}%`,
        badge: tt.pct_change > 0 ? "Growth" : "Shift",
        isWarm: tt.pct_change > 0,
      })
    }
    if (kpis.length < 4 && tt.peak_period) {
      kpis.push({
        label: "Peak Period",
        value: `${tt.peak_period} (${fmt(tt.peak_val)})`,
        badge: "Peak Level",
        isWarm: true,
      })
    }
  } else if (kpis.length < 4 && calc.top_group) {
    kpis.push({
      label: `Top ${calc.grouping_column || "Group"}`,
      value: `${calc.top_group.name} (${fmt(calc.top_group.mean)})`,
      badge: "Leading",
      isWarm: false,
    })
    if (kpis.length < 4 && calc.gap_percent !== undefined) {
      kpis.push({
        label: "Performance Gap",
        value: `${calc.gap_percent}%`,
        badge: "Top vs Bottom",
        isWarm: true,
      })
    }
  } else if (kpis.length < 4 && comparison) {
    let validPairs: [string, number][] = []
    if (Array.isArray(comparison)) {
      const gCol = calc.grouping_column
      validPairs = comparison
        .filter((item: any) => item && typeof item === "object")
        .map((item: any) => {
          const cat = gCol ? item[gCol] : Object.keys(item).find((k) => k !== "mean")
          return [String(cat ?? "Group"), Number(item.mean)] as [string, number]
        })
        .filter(([_, v]) => Number.isFinite(v))
        .sort((a, b) => b[1] - a[1])
    } else if (typeof comparison === "object") {
      validPairs = (Object.entries(comparison) as [string, number][])
        .filter(([_, v]) => typeof v === "number" && Number.isFinite(v))
        .sort((a, b) => b[1] - a[1])
    }

    if (validPairs.length > 0) {
      const [topGroup, topVal] = validPairs[0]
      kpis.push({
        label: "Top Group",
        value: `${topGroup} (${fmt(topVal as number)})`,
        badge: "Leading",
        isWarm: false,
      })

      if (validPairs.length > 1 && kpis.length < 4) {
        const [lowGroup, lowVal] = validPairs[validPairs.length - 1]
        kpis.push({
          label: "Baseline Group",
          value: `${lowGroup} (${fmt(lowVal as number)})`,
          badge: "Baseline",
          isWarm: true,
        })
      }
    }
  }

  // 3. Categorical distribution indicators (Dominant category, share %)
  if (kpis.length < 4 && catSummary && typeof catSummary === "object") {
    Object.entries(catSummary).forEach(([col, counts]: [string, any]) => {
      if (kpis.length >= 4 || !counts || typeof counts !== "object") return
      const pairs = Object.entries(counts)
        .filter(([_, cnt]) => typeof cnt === "number")
        .sort((a: any, b: any) => b[1] - a[1])

      if (pairs.length > 0) {
        const total = pairs.reduce((sum, [_, cnt]) => sum + (cnt as number), 0)
        const [topCat, topCnt] = pairs[0]
        const sharePct = total > 0 ? Math.round(((topCnt as number) / total) * 100) : 0
        kpis.push({
          label: `Top ${col}`,
          value: String(topCat),
          badge: `${sharePct}% Share`,
          isWarm: false,
        })

        if (pairs.length > 1 && kpis.length < 4) {
          const [secCat, secCnt] = pairs[1]
          const secShare = total > 0 ? Math.round(((secCnt as number) / total) * 100) : 0
          kpis.push({
            label: `Runner-up ${col}`,
            value: String(secCat),
            badge: `${secShare}% Share`,
            isWarm: true,
          })
        }
      }
    })
  }

  // 4. Correlation indicator
  if (kpis.length < 4 && typeof calc.correlation === "number" && Number.isFinite(calc.correlation)) {
    const r = calc.correlation
    kpis.push({
      label: "Correlation (r)",
      value: `${r >= 0 ? "+" : ""}${r.toFixed(2)}`,
      badge: Math.abs(r) >= 0.7 ? "Strong" : Math.abs(r) >= 0.3 ? "Moderate" : "Weak",
      isWarm: r > 0,
    })
  }

  // 5. Outlier indicator
  if (kpis.length < 4 && typeof calc.outliers_count === "number" && calc.outliers_count > 0) {
    kpis.push({
      label: "Anomalies",
      value: `${calc.outliers_count} Records`,
      badge: "Detected",
      isWarm: true,
    })
  }

  // Fallback if no specific calculated stats were extractable
  if (kpis.length === 0) {
    kpis.push({
      label: "Verified Records",
      value: `${(meta?.rowCount || 0).toLocaleString()} Rows`,
      badge: "Dataset",
      isWarm: false,
    })
    const cols: string[] = result.selected_columns || []
    if (cols.length > 0) {
      kpis.push({
        label: "Analyzed Dimensions",
        value: cols.slice(0, 2).join(" & "),
        badge: `${cols.length} cols`,
        isWarm: true,
      })
    }
  }

  return kpis
}

/** Build the storyboard from POST /analysis/execute */
export function applyAnalysisResultToStory(
  base: StoryBoardConfig,
  result: any,
  meta?: DatasetMeta | null
): StoryBoardConfig {
  if (!result) return base
  let story: StoryBoardConfig = { ...base }
  ;(result.charts || []).forEach((c: any) => {
    story = mergeVisualization(story, c.visualization)
  })

  const cols: string[] = result.selected_columns || []
  story.datasetTitle = meta?.name || story.datasetTitle
  story.analysisTitle = `${String(result.analysis_type || "").replace(/^\w/, (c: string) => c.toUpperCase())} Analysis of ${cols.join(", ")}`

  // Dynamic KPI calculation
  story.metrics = buildDynamicKpis(result, meta)

  // Dynamic explanations, insights, and action recommendations from backend
  const chartReasons = (result.charts || []).map((c: any) => c.purpose || c.reason).filter(Boolean)

  const serverInsights = Array.isArray(result.insights) && result.insights.length > 0
    ? result.insights
    : typeof result.ai_explanation === "string" && result.ai_explanation.trim()
    ? splitExplanation(result.ai_explanation).bullets
    : chartReasons

  story.insights = serverInsights.length ? serverInsights : story.insights
  story.chartExplanation =
    result.summary ||
    (typeof result.ai_explanation === "string" ? splitExplanation(result.ai_explanation).summary : "") ||
    (result.charts?.[0]?.reason as string) ||
    story.chartExplanation
  story.takeawayMessage =
    result.summary ||
    (typeof result.ai_explanation === "string" ? splitExplanation(result.ai_explanation).summary : "") ||
    story.takeawayMessage
  story.actionRecommendation =
    result.recommended_action ||
    story.actionRecommendation ||
    "Review key trends across verified records to prioritize ongoing analytical follow-ups."
  story.explanationSource = result.explanation_source || (result.ai_explanation ? "AI" : undefined)

  return story
}
