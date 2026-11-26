import { performance } from "perf_hooks";
import { inferColumnType, isCellFormatErrorFast, checkCellError, isMissingCellValue, } from "../frontend/components/dataset-error-inspector-modal.tsx";
// Create sample columns
const columns = [
    "customer_id",
    "full_name",
    "email",
    "signup_date",
    "age",
    "total_spend",
    "status",
    "phone_number",
    "country",
    "score"
];
// Create sample rows
const sampleRowsCount = 1000;
const rawRows = [];
for (let i = 1; i <= sampleRowsCount; i++) {
    rawRows.push({
        rowNum: i,
        customer_id: i % 10 === 0 ? "CUST-" + i : String(1000 + i),
        full_name: i % 25 === 0 ? "" : "Customer " + i,
        email: i % 30 === 0 ? null : `user${i}@example.com`,
        signup_date: i % 15 === 0 ? "2026/02/15" : "2026-02-15",
        age: i % 12 === 0 ? "twenty-five" : String(20 + (i % 50)),
        total_spend: i % 8 === 0 ? "$1,200.00" : String(100 + i * 2.5),
        status: i % 20 === 0 ? "True" : "Active",
        phone_number: i % 18 === 0 ? "0501234abc" : "+1234567890",
        country: "USA",
        score: String(50 + (i % 50)),
    });
}
const mockReport = {
    previewRows: rawRows.slice(0, 50),
    duplicateRows: [{ rowIndex: 5, duplicateOfIndex: 1 }, { rowIndex: 20, duplicateOfIndex: 2 }],
    missingValues: [],
    formatErrors: []
};
console.log(`Running benchmark on ${sampleRowsCount} rows x ${columns.length} columns (${sampleRowsCount * columns.length} cells)...`);
// ==========================================
// 1. OLD APPROACH (Unmemoized repeated passes)
// ==========================================
const t0 = performance.now();
// Pass 1: missingRowsCount
let oldMissingRowsCount = rawRows.filter((r) => columns.some((col) => checkCellError(col, r[col], mockReport).isMissing)).length;
// Pass 2: formatRowsCount
let oldFormatRowsCount = rawRows.filter((r) => columns.some((col) => checkCellError(col, r[col], mockReport).isFormatError)).length;
// Pass 3: allIssuesCount (calls checkCellError again for every cell in getRowIssues)
let oldAllIssuesCount = 0;
rawRows.forEach((r) => {
    let hasMissing = false;
    let hasFormat = false;
    columns.forEach((col) => {
        const res = checkCellError(col, r[col], mockReport);
        if (res.isMissing)
            hasMissing = true;
        if (res.isFormatError)
            hasFormat = true;
    });
    const isDup = mockReport.duplicateRows.some((dr) => dr.rowIndex === r.rowNum);
    if (hasMissing || hasFormat || isDup)
        oldAllIssuesCount++;
});
// Pass 4: filtering (e.g. viewMode = 'format')
let oldFilteredRows = rawRows.filter((r) => columns.some((col) => checkCellError(col, r[col], mockReport).isFormatError));
const oldDurationMs = performance.now() - t0;
// ==========================================
// 2. NEW OPTIMIZED APPROACH (Single pass + memoized column types)
// ==========================================
const t1 = performance.now();
// Step A: Infer column types ONCE
const columnTypesMap = {};
for (const col of columns) {
    columnTypesMap[col] = inferColumnType(col, mockReport, mockReport.previewRows);
}
// Step B: Duplicate Sets
const copyIndices = new Set(mockReport.duplicateRows.map((dr) => dr.rowIndex));
const pairIndices = new Set([
    ...mockReport.duplicateRows.map((dr) => dr.rowIndex),
    ...mockReport.duplicateRows.map((dr) => dr.duplicateOfIndex),
]);
// Step C: Single Pass
let newMissingRowsCount = 0;
let newFormatRowsCount = 0;
let newAllIssuesCount = 0;
const rowStatusMap = new Map();
for (let i = 0; i < rawRows.length; i++) {
    const row = rawRows[i];
    const missingCols = new Set();
    const formatCols = new Set();
    for (let j = 0; j < columns.length; j++) {
        const col = columns[j];
        const val = row[col];
        const colType = columnTypesMap[col] || "other";
        if (isMissingCellValue(val, col)) {
            missingCols.add(col);
        }
        else if (isCellFormatErrorFast(col, val, colType, mockReport)) {
            formatCols.add(col);
        }
    }
    const isDupCopy = copyIndices.has(row.rowNum);
    const isDupPair = pairIndices.has(row.rowNum);
    const hasMissing = missingCols.size > 0;
    const hasFormat = formatCols.size > 0;
    const hasAnyIssue = hasMissing || hasFormat || isDupCopy;
    if (hasMissing)
        newMissingRowsCount++;
    if (hasFormat)
        newFormatRowsCount++;
    if (hasAnyIssue)
        newAllIssuesCount++;
    rowStatusMap.set(row.rowNum, {
        missingCols,
        formatCols,
        hasMissing,
        hasFormat,
        hasAnyIssue,
        isDuplicatePair: isDupPair,
    });
}
// Step D: Filter (O(1) lookup per row)
let newFilteredRows = [];
for (let i = 0; i < rawRows.length; i++) {
    const row = rawRows[i];
    const status = rowStatusMap.get(row.rowNum);
    if (status.hasFormat) {
        newFilteredRows.push(row);
    }
}
const newDurationMs = performance.now() - t1;
console.log("\n--- VERIFICATION OF ACCURACY ---");
console.log(`Missing Rows Count: Old=${oldMissingRowsCount}, New=${newMissingRowsCount} -> Match: ${oldMissingRowsCount === newMissingRowsCount}`);
console.log(`Format Rows Count: Old=${oldFormatRowsCount}, New=${newFormatRowsCount} -> Match: ${oldFormatRowsCount === newFormatRowsCount}`);
console.log(`All Issues Count: Old=${oldAllIssuesCount}, New=${newAllIssuesCount} -> Match: ${oldAllIssuesCount === newAllIssuesCount}`);
console.log(`Filtered Rows Count: Old=${oldFilteredRows.length}, New=${newFilteredRows.length} -> Match: ${oldFilteredRows.length === newFilteredRows.length}`);
console.log("\n--- INFERRED COLUMN TYPES ---");
console.log(columnTypesMap);
console.log("\n--- PERFORMANCE RESULTS ---");
console.log(`Old Approach Execution Time: ${oldDurationMs.toFixed(2)} ms`);
console.log(`New Approach Execution Time: ${newDurationMs.toFixed(2)} ms`);
console.log(`Speedup Factor: ${(oldDurationMs / newDurationMs).toFixed(1)}x faster (${((1 - newDurationMs / oldDurationMs) * 100).toFixed(1)}% reduction in execution time)`);
