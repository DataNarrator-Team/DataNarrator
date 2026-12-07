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
} from "@/lib/dataset-models"
import type { ValidationReport, CleaningDecisions, FormatOption } from "@/components/data-validation-modal"
import { cleanColumnKey } from "@/lib/api"
import { buildDynamicKpis, buildUnifiedGoalKpis, displayDecimalPlaces, formatNumber } from "@/lib/analysis-kpis"

// ------------------------------------------------------------------------------
// Upload / validation
// ------------------------------------------------------------------------------

function categoryOf(inspect: any, column: string): ColumnDefinition["dataType"] {
  const cats = inspect?.column_categories || {}
  const has = (list: string[] | undefined) => (list || []).some((k) => cleanColumnKey(k) === column)
  if (has(cats.datetime)) return "date"
  if (has(cats.boolean)) return "category"
  if (has(cats.identifier)) return "identifier"
  if (has(cats.numerical)) return "numeric"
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
  const blocked = new Set<string>([...(inspect?.analysis_blocked_columns || []), ...(inspect?.excluded_columns || [])])
  const columns: ColumnDefinition[] = names.flatMap((name, index) => {
    if (blocked.has(name)) return []
    const dataType = categoryOf(inspect, name)
    const key = `${name} (column ${index + 1})`
    return [{
      name, dataType, isAiPick: false, reason: REASONS[dataType],
      missingPercentage: inspect?.rows > 0 ? ((inspect.missing_values_by_column?.[key] ?? 0) / inspect.rows) * 100 : undefined,
      originalIssuePercentage: inspect?.issue_percentages?.[key],
      qualityWarningThreshold: inspect?.missing_percentage?.threshold,
    }]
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
    colCount: names.length,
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
export function buildDateFormatOptions(): FormatOption[] {
  return [
    { id: "iso", label: "YYYY-MM-DD", example: "2026-03-15" },
    { id: "eu", label: "DD/MM/YYYY", example: "15/03/2026" },
    { id: "us", label: "MM/DD/YYYY", example: "03/15/2026" },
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
    return buildDateFormatOptions()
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
        label: "Standard Integer (Rounds Fractions)",
        example: intSample,
        frequency: "Rounds every numeric value in this column to a whole number",
      })
    } else {
      options.push({
        id: "integer",
        label: "Standard Integer (Rounds Fractions)",
        example: intSample,
        frequency: "Rounds every numeric value in this column to a whole number",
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
    const isId = identifiers.has(columnName) || recByColumn[columnName]?.recommended_strategy === "custom"
    const dataType: "text" | "numeric" | "date" | "identifier" = isId
      ? "identifier"
      : numeric.has(columnName)
      ? "numeric"
      : dates.has(columnName)
      ? "date"
      : "text"
    const percentage = percentages[columnName] !== undefined
      ? percentages[columnName]
      : inspect?.rows ? Math.round((Number(count) / Number(inspect.rows)) * 100) : undefined
    return {
      columnName,
      backendKey: key, // e.g. "Revenue (column 4)" as expected by /clean-missing
      count: Number(count),
      dataType,
      defaultFill: inspect?.date_missing_rows?.[key]?.length
        ? "leave_missing"
        : isId
        ? ""
        : recByColumn[columnName]?.recommended_strategy === "leave_missing"
        ? "leave_missing"
        : recByColumn[columnName]?.recommended_strategy || (dataType === "numeric" ? "mean" : "mode"),
      percentage,
      isBoolean: booleans.has(columnName),
      meanRequiresConversion: Boolean(recByColumn[columnName]?.mean_requires_conversion),
      modeAvailable: recByColumn[columnName]?.mode_available,
      modeNumericConversions: recByColumn[columnName]?.mode_numeric_conversions,
      // Values still contain currency symbols or units (the backend blocks Mean for these)
      hasCurrencyOrUnits: Boolean(inspect?.analysis_blocked_columns?.includes(columnName)),
      // The backend confirmed one consistent currency that can be removed safely
      canConvertCurrency: Boolean(inspect?.safe_currency_columns?.includes(columnName)),
      isExceededLimit: percentage !== undefined ? percentage > threshold : false,
      limitThreshold: threshold,
    }
  })

  const previewColumns: string[] = preview?.columns || inspect?.column_names || []
  const previewRows: any[] = preview?.rows || []

  const formatErrors = Object.entries(inspect?.invalid_formats?.columns || {}).map(([key, count]) => {
    const columnName = cleanColumnKey(key)
    const isBool = booleans.has(columnName)
    const isDate = dates.has(columnName)
    const isId = identifiers.has(columnName)
    const isNumeric = numeric.has(columnName)
    const columnValues = previewRows.map((r) => r?.[columnName]).filter((v) => v !== null && v !== undefined && v !== "")
    const sampleVal = findColumnSample(columnName, previewRows)
    let detectedFormats = buildColumnDetectedFormats(columnName, isDate, isNumeric, sampleVal, isBool, columnValues, isId)
    if (isDate) {
      const allowed: string[] = inspect?.date_output_formats?.[key] ?? ["iso"]
      detectedFormats = detectedFormats.filter((format) => allowed.includes(format.id))
    }
    // The backend checks every row for numbers written as words (the preview may not include them)
    const wordSample = inspect?.word_number_columns?.[columnName]
    if (isNumeric && wordSample && !detectedFormats.some((format) => format.id === "convert_words")) {
      detectedFormats = [
        {
          id: "convert_words",
          label: "Convert Words to Numbers",
          example: `${wordSample.original} → ${wordSample.number}`,
          frequency: "Smart numeric conversion",
        },
        ...detectedFormats,
      ]
    }
    if (inspect?.analysis_blocked_columns?.includes(columnName)) {
      detectedFormats = inspect?.safe_currency_columns?.includes(columnName)
        ? [{ id: "clean_currency", label: "Clean Currency & Separators", example: "1250.50" }]
        : []
    }

    return {
      columnName,
      backendKey: key,
      count: Number(count),
      columnType: isId ? "Identifier" : isDate ? "Date" : isNumeric ? "Numeric" : isBool ? "Boolean" : "Text",
      preserveFormat: (isDate && !detectedFormats.length) || (!isDate && !isId && !isNumeric && !isBool) ||
        (inspect?.analysis_blocked_columns?.includes(columnName) && !detectedFormats.length),
      detail: inspect?.analysis_blocked_columns?.includes(columnName)
        ? detectedFormats.length
          ? "All amounts use the same currency label. Choose Clean Currency & Separators to use this column in analysis."
          : "Mixed currencies, units, or amounts without a currency label cannot be safely combined. You can still clean other columns."
        : isId
        ? "Corrupted identifier values, invalid characters, or formatting errors detected"
        : isDate
        ? "Choose your preferred date format."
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
  const duplicateRows = rawDupList.map((d: any) => {
    const original = d.original_row
    const rowData: Record<string, string> = {}
    ;(d.values || []).slice(0, 6).forEach((v: any, i: number) => {
      rowData[previewColumns[i] ?? `Column ${i + 1}`] = v === null || v === undefined ? "" : String(v)
    })
    return {
      id: `dup-row-${d.row}`,
      rowIndex: d.row,
      duplicateOfIndex: original,
      newlyCreated: d.newly_created === true,
      matchType: "exact" as const,
      matchRate: "100%",
      rowData,
      reason: `Row #${d.row} duplicates Row #${original}${d.newly_created ? " after cleaning" : ""}`,
    }
  })

  const isClean = missingValues.length === 0 && formatErrors.length === 0 && duplicateRows.length === 0

  return {
    missingValues,
    formatErrors,
    duplicateRows,
    isCleaned: isClean,
    datasetRevision: inspect?.dataset_revision,
    originalIssuePercentages: Object.fromEntries(
      Object.entries(inspect?.issue_percentages || {}).map(([key, value]) => [cleanColumnKey(key), Number(value)])
    ),
    formatIssueRows: inspect?.invalid_formats?.issue_rows,
    dateMissingRows: inspect?.date_missing_rows,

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

    if (choice === "leave_missing") {
      strategies[key] = "leave_missing"
    } else if (decisions.customFillColumns?.includes(m.columnName)) {
      strategies[key] = "constant"
      custom_values[key] = choice
    } else if (["NaN", "null", "None", "N/A", "NaT"].includes(choice)) {
      strategies[key] = "normalize"
      custom_values[key] = choice
    } else if (m.dataType === "identifier") {
      strategies[key] = "leave_missing"
    } else if (choice === "mean" && m.dataType === "numeric") {
      strategies[key] = "mean"
    } else if (choice === "median" && m.dataType === "numeric") {
      strategies[key] = "median"
    } else if (choice === "mode") {
      strategies[key] = "mode"
    } else if (choice === "__EXCLUDE__") {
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
  stacked: "stacked_proportional_bar",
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

function toTrend(viz: any): TrendPoint[] {
  const rows = (viz.data || []).map((row: { date: string; value: number }) => ({
    ...row,
    time: Date.parse(/T.*(Z|[+-]\d{2}:\d{2})$/.test(row.date) ? row.date : row.date + "Z"),
  })).filter((row: { time: number; value: number }) =>
    Number.isFinite(row.time) && Number.isFinite(row.value)
  ).sort((a: { time: number }, b: { time: number }) => a.time - b.time) as Array<{ date: string; value: number; time: number }>

  if (!rows.length) return []
  const first = rows[0].time
  const last = rows[rows.length - 1].time
  let min = 0
  let max = 0
  let peak = rows[0]
  let low = rows[0]
  for (const row of rows) {
    min = Math.min(min, row.value)
    max = Math.max(max, row.value)
    if (row.value > peak.value) peak = row
    if (row.value < low.value) low = row
  }
  const y = (value: number) => max === min ? 170 : 170 - (value - min) / (max - min) * 135
  const places = displayDecimalPlaces(rows.map((row) => row.value))
  return rows.map((row) => ({
    x: last === first ? 250 : 50 + (400 * (row.time - first)) / (last - first),
    y: y(row.value),
    zeroY: y(0),
    time: row.time,
    label: row.date.replace(/T00:00:00$/, "").replace("T", " "),
    val: row.value,
    displayVal: formatNumber(row.value, places),
    isPeak: row === peak,
    isLow: row === low,
  }))
}

function toBars(viz: any): BarItem[] {
  const data: Array<{ category: string; value?: number; count?: number }> = viz.data ?? viz.charts?.[0]?.data ?? []
  const places = displayDecimalPlaces(data.map((row) => row.value ?? row.count))
  return data.flatMap((row) => {
    const value = row.value ?? row.count
    if (typeof value !== "number" || !Number.isFinite(value)) return []
    return [{ name: String(row.category), val: value, displayVal: formatNumber(value, places) }]
  }).sort((a, b) => b.val - a.val)
}

const DONUT_COLORS = ["#e99842", "#4a7ff7", "#60a5fa", "#94a3b8", "#cbd5e1"]

function toDonut(viz: any): DonutSegment[] {
  const chart = viz.charts?.[0]
  const data: Array<{ category: string; count?: number; percentage?: number }> = chart?.data ?? viz.data ?? []
  const totalCount = data.reduce((sum, row) => sum + (row.count ?? 0), 0)
  const rows = data.map((row) => ({
    name: String(row.category),
    count: row.count,
    share: row.percentage ?? (totalCount > 0 ? (row.count ?? 0) / totalCount * 100 : NaN),
  }))
  if (rows.some((row) => !Number.isFinite(row.share) || row.share < 0)) return []
  const totalShare = rows.reduce((sum, row) => sum + row.share, 0)
  if (Math.abs(totalShare - 100) > 0.000001) return []

  const ranked = rows.sort((a, b) => b.share - a.share)
  return ranked.map((row, index) => ({
    ...row,
    color: DONUT_COLORS[index % DONUT_COLORS.length],
    isPrimary: index === 0,
  }))
}

/** Merge a single backend visualization result into a story config */
export function mergeVisualization(story: StoryBoardConfig, viz: any): StoryBoardConfig {
  if (!viz || typeof viz !== "object") return story
  const t = viz.visualization_type as string
  const next = { ...story }
  if (["line_chart", "area_chart", "step_line_chart"].includes(t)) {
    next.trendData = toTrend(viz)
    next.trendInterval = viz.time_interval
    next.trendCoverageNote = viz.coverage_note
    const measure = viz.y_column
    const aggregation = viz.aggregation_label
    next.trendMeasureLabel = measure && aggregation && !measure.replaceAll("_", " ").toLowerCase().startsWith(aggregation.toLowerCase() + " ")
      ? aggregation + " " + measure
      : measure
  }
  if (["vertical_bar_chart", "horizontal_bar_chart", "lollipop_chart", "frequency_bar_chart"].includes(t)) {
    const bars = toBars(viz)
    next.barData = bars.map((bar, index) => ({ ...bar, isWarm: index === 0 }))
  }
  if (["pie_chart", "donut_chart", "stacked_proportional_bar"].includes(t)) next.donutData = toDonut(viz)
  if (t === "box_plot") next.boxPlots = viz.boxes
  if (t === "frequency_histogram") next.histograms = viz.histograms
  if (t === "density_area_curve") next.densityCurves = viz.curves
  if (t === "scatter_plot_with_trendline" || t === "bubble_chart") {
    next.scatterData = {
      xColumn: viz.x_column,
      yColumn: viz.y_column,
      sizeColumn: viz.size_column,
      trendline: viz.trendline,
      points: viz.data,
    }
  }
  return next
}

/** Split the plain-text AI explanation into a short summary + insight bullets */
/** Build the storyboard from POST /analysis/execute */
export function applyAnalysisResultToStory(
  base: StoryBoardConfig,
  result: any,
  meta?: DatasetMeta | null
): StoryBoardConfig {
  if (!result) return base
  // Each chart card prepares its own visualization using its column context.
  const story: StoryBoardConfig = { ...base }

  const cols: string[] = result.selected_columns || []
  story.datasetTitle = meta?.name || story.datasetTitle
  story.analysisTitle = `${String(result.analysis_type || "").replace(/^\w/, (c: string) => c.toUpperCase())} Analysis of ${cols.join(", ")}`

  const goals = result.result?.goal_results
  if (Array.isArray(goals) && goals.length > 0) {
    story.metrics = buildUnifiedGoalKpis(goals)
  } else {
    story.metrics = buildDynamicKpis(result)
  }

  // Only render the backend's validated explanation fields.
  story.insights = Array.isArray(result.insights) ? result.insights : []
  story.chartExplanation = result.summary || ""
  story.takeawayMessage = result.summary || ""
  story.actionRecommendation = result.recommended_action || ""
  story.explanationSource = result.explanation_source || undefined

  return story
}
