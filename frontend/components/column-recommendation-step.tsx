"use client"

import React, { useState, useMemo } from "react"
import {
  Sparkles,
  ArrowRight,
  ArrowLeft,
  Check,
  Bot,
  Database,
  LoaderCircle,
} from "lucide-react"
import type { AnalyticalGoalBundle, ColumnDefinition } from "@/lib/dataset-models"

export type QuickGoalExample = AnalyticalGoalBundle
export type QuickExamplesStatus = "loading" | "success" | "error"

// ==============================================================================
// Pure Helper Functions (Single Responsibility Principle)
// ==============================================================================

/**
 * Checks whether a given column is present in current selection
 */
export function isColumnSelected(selectedList: string[], columnName: string): boolean {
  return selectedList.includes(columnName)
}

/**
 * Toggles column presence in selection array (immutable)
 */
export function toggleColumnInList(currentSelection: string[], columnName: string): string[] {
  if (currentSelection.includes(columnName)) {
    return currentSelection.filter((item) => item !== columnName)
  }
  return [...currentSelection, columnName]
}

/**
 * Filters goal columns to ensure they exist within available dataset schema
 */
export function filterValidColumnsForGoal(goalColumns: string[], availableColumns: ColumnDefinition[]): string[] {
  return goalColumns.filter((colName) => availableColumns.some((col) => col.name === colName))
}

/**
 * Extracts column names flagged as AI recommended (isAiPick = true)
 */
export function extractRecommendedColumnNames(columns: ColumnDefinition[]): string[] {
  return columns.filter((col) => col.isAiPick).map((col) => col.name)
}

/**
 * Determines whether the user selection matches the AI recommendation set
 */
export function checkIsSelectionMatchingRecommended(selectedColumns: string[], recommendedColumns: string[]): boolean {
  return (
    selectedColumns.length === recommendedColumns.length &&
    recommendedColumns.every((col) => selectedColumns.includes(col))
  )
}

// ==============================================================================
// Modular UI Sub-Components
// ==============================================================================

/** 1. Step header and active dataset indicator */
function StepHeader({ datasetName }: { datasetName?: string }) {
  return (
    <header className="text-center mb-5">
      <div className="inline-flex items-center gap-2 rounded-full border border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-800/80 px-3 py-1 text-xs font-semibold text-slate-600 dark:text-zinc-300 shadow-sm mb-2.5">
        <Bot className="size-3.5 text-[#e99842]" />
        <span>Step 2 of 4 • Column Selection & Goals</span>
      </div>
      <h1 className="text-2xl font-bold text-slate-800 dark:text-zinc-100">Choose Columns</h1>
      {datasetName && (
        <div className="mt-1 inline-flex items-center gap-1.5 rounded-lg bg-slate-100 dark:bg-zinc-800 px-2.5 py-0.5 text-xs font-semibold text-slate-700 dark:text-zinc-300">
          <Database className="size-3 text-[#4a7ff7]" />
          <span>{datasetName}</span>
        </div>
      )}
      <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1.5">
        Pick what you want to learn from your data. You can choose 1, 2, or more columns.
      </p>
    </header>
  )
}

/** 2. Quick Goal Card (1-click selection card) */
function stripEmoji(text: string): string {
  return text
    .replace(/[#*0-9]\uFE0F?\u20E3|[\p{Extended_Pictographic}\p{Regional_Indicator}\p{Emoji_Modifier}\u200D\uFE0F\u{E0020}-\u{E007F}]/gu, "")
    .replace(/\s{2,}/g, " ")
    .trim()
}

function QuickGoalCard({
  goal,
  isSelected,
  onSelect,
}: {
  goal: QuickGoalExample
  isSelected: boolean
  onSelect: () => void
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className={`group relative flex min-w-0 flex-col justify-start text-left p-3 sm:p-4 rounded-2xl border-2 transition-all cursor-pointer ${
        isSelected
          ? "border-[#4a7ff7] bg-blue-50/70 dark:bg-blue-950/30 shadow-sm ring-1 ring-[#4a7ff7]/30"
          : "border-slate-200/90 dark:border-zinc-700/90 bg-white dark:bg-[#282b34] hover:border-[#4a7ff7]/50 hover:bg-slate-50/80 dark:hover:bg-[#2e323d] shadow-2xs"
      }`}
    >
      <div className="flex items-center justify-between w-full mb-1.5 gap-2">
        <span className="min-w-0 wrap-anywhere text-sm font-bold text-slate-800 dark:text-zinc-100 group-hover:text-[#4a7ff7] dark:group-hover:text-[#60a5fa]">
          {stripEmoji(goal.label)}
        </span>
        <span
          className={`size-4 rounded-full flex items-center justify-center shrink-0 border transition-all ${
            isSelected
              ? "bg-[#4a7ff7] border-[#4a7ff7] text-white"
              : "border-slate-300 dark:border-zinc-600 bg-white dark:bg-zinc-800"
          }`}
        >
          {isSelected && <Check className="size-2.5 stroke-[3]" />}
        </span>
      </div>

      <p className="wrap-anywhere text-xs leading-relaxed text-slate-500 dark:text-zinc-400">
        {stripEmoji(goal.hint)}
      </p>
    </button>
  )
}

/** 3. Quick Analytical Goals Section */
function QuickGoalsSection({
  goals,
  selectedGoals,
  onToggleGoal,
}: {
  goals: QuickGoalExample[]
  selectedGoals: QuickGoalExample[]
  onToggleGoal: (goal: QuickGoalExample) => void
}) {
  return (
    <section className="mb-6 shrink-0">
      <div className="flex items-center justify-between mb-2.5 px-0.5">
        <span className="text-xs font-bold text-slate-600 dark:text-zinc-300 uppercase tracking-wider flex items-center gap-1.5">
          <Sparkles className="size-3.5 text-[#e99842]" />
          Quick Examples (Multi-select enabled):
        </span>
        <span className="text-[11px] text-slate-400 dark:text-zinc-500 hidden sm:inline">
          Pick 1 or more analysis goals
        </span>
      </div>

      <div className="grid max-h-[min(30dvh,14rem)] grid-cols-1 gap-3 overflow-y-auto sm:grid-cols-3">
        {goals.map((goal) => {
          const isSelected = selectedGoals.includes(goal)

          return (
            <QuickGoalCard
              key={goal.label}
              goal={goal}
              isSelected={isSelected}
              onSelect={() => onToggleGoal(goal)}
            />
          )
        })}
      </div>
    </section>
  )
}

/** 4. Individual Column Card */
function ColumnCard({
  name,
  isAiPick,
  reason,
  isSelected,
  onToggle,
  showQualityWarning,
}: {
  name: string
  isAiPick: boolean
  reason: string
  isSelected: boolean
  onToggle: () => void
  showQualityWarning: boolean
}) {
  return (
    <div
      onClick={onToggle}
      // Keyboard support: the card works like a toggle button
      role="button"
      tabIndex={0}
      aria-pressed={isSelected}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault()
          onToggle()
        }
      }}
      className={`flex items-start gap-2.5 rounded-xl p-2.5 border transition-all cursor-pointer select-none ${
        isSelected
          ? isAiPick
            ? "border-[#4a7ff7] bg-[#4a7ff7]/5 dark:bg-[#4a7ff7]/15 shadow-2xs"
            : "border-slate-800 dark:border-zinc-500 bg-slate-50/80 dark:bg-zinc-700/60 shadow-2xs"
          : "border-slate-200 dark:border-zinc-700/80 bg-white dark:bg-[#282b34] hover:border-slate-300 dark:hover:border-zinc-600 hover:bg-slate-50/80 dark:hover:bg-[#2e323d]"
      }`}
    >
      <div
        className={`size-4 rounded-md flex items-center justify-center border shrink-0 mt-0.5 transition-colors ${
          isSelected
            ? isAiPick
              ? "bg-[#4a7ff7] border-[#4a7ff7] text-white"
              : "bg-slate-800 dark:border-zinc-700 border-slate-800 dark:border-zinc-700 text-white"
            : "border-slate-300 dark:border-zinc-600 bg-white dark:bg-zinc-800"
        }`}
      >
        {isSelected && <Check className="size-2.5 stroke-[3]" />}
      </div>

      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5 flex-wrap">
          <span className="text-xs font-bold text-slate-800 dark:text-zinc-100 truncate" title={name}>
            {name}
          </span>
          {isAiPick && (
            <span className="inline-flex items-center gap-1 rounded-md bg-[#e99842]/15 dark:bg-[#e99842]/20 px-1.5 py-0.5 text-[9px] font-bold text-[#b86b1c] dark:text-[#f3a85b]">
              <Sparkles className="size-2 text-[#e99842]" />
              Recommended
            </span>
          )}
        </div>
        <p className="text-[11px] text-slate-400 dark:text-zinc-500 truncate mt-0.5" title={reason}>
          {reason}
        </p>
        {showQualityWarning && (
          <p className="mt-1 text-[11px] text-amber-800 dark:text-amber-300">
            More than 20% of this column's original values had data quality issues. Cleaning may affect the reliability of analysis results.
          </p>
        )}
      </div>
    </div>
  )
}

/** 5. Available Columns Grid Section */
function columnDisplayGroup(column: ColumnDefinition): number {
  if ((column.missingPercentage ?? 0) > 20) return 3
  if (column.isAiPick) return 0
  return column.dataType === "identifier" ? 2 : 1
}

function AvailableColumnsSection({
  columns,
  selectedColumns,
  onToggleColumn,
}: {
  columns: ColumnDefinition[]
  selectedColumns: string[]
  onToggleColumn: (columnName: string) => void
}) {
  const displayColumns = [...columns].sort((a, b) => columnDisplayGroup(a) - columnDisplayGroup(b))
  return (
    <section className="flex flex-col sm:min-h-24">
      <div className="mb-2 flex shrink-0 items-center justify-between px-0.5">
        <span className="text-xs font-bold text-slate-500 dark:text-zinc-400 uppercase tracking-wider">
          Available Columns ({columns.length})
        </span>
        <span className="text-[11px] font-medium text-slate-400 dark:text-zinc-500">
          {selectedColumns.length} selected
        </span>
      </div>

      <div className="grid min-h-0 max-h-[300px] grid-cols-1 gap-2 overflow-y-auto pr-1 sm:grid-cols-2">
        {displayColumns.map((col) => (
          <ColumnCard
            key={col.name}
            name={col.name}
            isAiPick={col.isAiPick}
            reason={col.reason}
            isSelected={isColumnSelected(selectedColumns, col.name)}
            onToggle={() => onToggleColumn(col.name)}
            showQualityWarning={(col.originalIssuePercentage ?? 0) > (col.qualityWarningThreshold ?? 20)}
          />
        ))}
      </div>
    </section>
  )
}

/** 6. Navigation and Confirmation Buttons */
function NavigationActionButtons({
  isMatchingAi,
  selectedCount,
  onBack,
  onResetToRecommended,
  onAcceptRecommended,
  onConfirmSelection,
  isValidating,
}: {
  isMatchingAi: boolean
  selectedCount: number
  onBack: () => void
  onResetToRecommended: () => void
  onAcceptRecommended: () => void
  onConfirmSelection: () => void
  isValidating: boolean
}) {
  const loadingLabel = isValidating ? (
    <span role="status" className="inline-flex items-center gap-2">
      <LoaderCircle aria-hidden="true" className="size-3.5 animate-spin" />
      Finding suitable analysis types...
    </span>
  ) : null

  return (
    <footer className="sticky bottom-0 z-10 mt-3 flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-slate-100 bg-white pt-3 dark:border-zinc-800 dark:bg-[#22252c]">
      <button
        type="button"
        onClick={onBack}
        className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl border border-slate-200 dark:border-zinc-700 text-xs font-semibold text-slate-600 dark:text-zinc-300 hover:bg-slate-50 dark:hover:bg-zinc-800 cursor-pointer transition-colors"
      >
        <ArrowLeft className="size-3.5" />
        <span>Back</span>
      </button>

      <div className="flex min-w-0 flex-wrap items-center gap-2">
        {!isMatchingAi ? (
          <>
            <button
              type="button"
              onClick={onResetToRecommended}
              className="inline-flex items-center gap-1.5 px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-zinc-700 text-xs font-semibold text-slate-700 dark:text-zinc-300 hover:bg-slate-50 dark:hover:bg-zinc-800 cursor-pointer transition-colors"
            >
              <Sparkles className="size-3.5 text-[#e99842]" />
              <span>Reset</span>
            </button>

            <button
              type="button"
              onClick={onConfirmSelection}
              disabled={isValidating}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-[#4a7ff7] text-white text-xs font-semibold hover:bg-[#3870ec] shadow-sm cursor-pointer transition-colors"
            >
              {loadingLabel ?? (
                <>
                  <span>Continue ({selectedCount})</span>
                  <ArrowRight className="size-3.5" />
                </>
              )}
            </button>
          </>
        ) : (
          <button
            type="button"
            onClick={onAcceptRecommended}
            disabled={isValidating}
            className="inline-flex items-center gap-2 px-6 py-2.5 rounded-xl bg-[#4a7ff7] text-white text-xs font-semibold hover:bg-[#3870ec] shadow-sm cursor-pointer transition-colors"
          >
            {loadingLabel ?? (
              <>
                <Sparkles className="size-3.5 text-[#e99842]" />
                <span>Use AI Recommendation</span>
                <ArrowRight className="size-3.5" />
              </>
            )}
          </button>
        )}
      </div>
    </footer>
  )
}

// ==============================================================================
// 7. Main Container Component (ColumnRecommendationStep)
// ==============================================================================

export function ColumnRecommendationStep({
  columns = [],
  goalBundles,
  quickExamplesStatus,
  isValidating = false,
  datasetName,
  initialColumns,
  initialGoals,
  onBack,
  onNext,
}: {
  columns?: ColumnDefinition[]
  goalBundles?: QuickGoalExample[]
  quickExamplesStatus?: QuickExamplesStatus
  isValidating?: boolean
  datasetName?: string
  initialColumns?: string[]
  initialGoals?: QuickGoalExample[]
  onBack: () => void
  onNext: (chosenCols: string[], selectedGoals?: QuickGoalExample[]) => void
}) {
  const activeColumns = columns || []
  const availableGoals = goalBundles?.filter((goal) =>
    goal.columns.length > 0 && filterValidColumnsForGoal(goal.columns, activeColumns).length === goal.columns.length
  )
  
  const [selectedGoals, setSelectedGoals] = useState<QuickGoalExample[]>(initialGoals || [])
  const [showColumnError, setShowColumnError] = useState(false)
  const [columnSelection, setColumnSelection] = useState<string[] | null>(initialColumns?.length ? initialColumns : null)
  const [manualAdditions, setManualAdditions] = useState<string[]>(() => {
    const goalColumns = initialGoals?.flatMap((goal) => goal.columns) || []
    const automaticColumns = initialGoals?.length ? [] : extractRecommendedColumnNames(activeColumns)
    return initialColumns?.filter((column) => !goalColumns.includes(column) && !automaticColumns.includes(column)) || []
  })
  const recommendedColumns = useMemo(() => extractRecommendedColumnNames(columns), [columns])
  const selectedColumns = columnSelection ?? recommendedColumns

  function handleToggleColumn(colName: string): void {
    setShowColumnError(false)
    const nextColumns = toggleColumnInList(selectedColumns, colName)
    setColumnSelection(nextColumns)
    setManualAdditions((prev) => nextColumns.includes(colName)
      ? [...prev, colName]
      : prev.filter((column) => column !== colName))
    setSelectedGoals((prev) => prev.filter((goal) => goal.columns.every((column) => nextColumns.includes(column))))
  }

  function handleToggleQuickGoal(goal: QuickGoalExample): void {
    if (selectedGoals.includes(goal)) {
      const remainingGoals = selectedGoals.filter((selected) => selected !== goal)
      const neededColumns = remainingGoals.flatMap((selected) => selected.columns)
      setColumnSelection(selectedColumns.filter((column) =>
        !goal.columns.includes(column) || neededColumns.includes(column) || manualAdditions.includes(column)
      ))
      setSelectedGoals(remainingGoals)
      return
    }

    const goalColumns = filterValidColumnsForGoal(goal.columns, activeColumns)
    if (!goalColumns.length || goalColumns.length !== goal.columns.length) return
    setShowColumnError(false)

    // The first explicit goal replaces the automatic column picks.
    const nextColumns = [...(selectedGoals.length ? selectedColumns : manualAdditions), ...goalColumns]
    setColumnSelection([...new Set(nextColumns)])
    setSelectedGoals([...selectedGoals, goal])
  }

  function handleResetToAi(): void {
    setShowColumnError(false)
    setColumnSelection(null)
    setSelectedGoals([])
    setManualAdditions([])
  }

  function handleConfirm(): void {
    if (selectedColumns.length === 0) {
      setShowColumnError(true)
      return
    }
    onNext(selectedColumns, selectedGoals)
  }

  const isMatchingAi = selectedColumns.length > 0 && selectedGoals.length === 0 &&
    checkIsSelectionMatchingRecommended(selectedColumns, recommendedColumns)

  return (
    <div className="my-auto flex w-full max-w-2xl shrink-0 flex-col rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm dark:border-zinc-700/80 dark:bg-[#22252c] sm:max-h-full sm:px-6">
      <StepHeader datasetName={datasetName} />

      {availableGoals && availableGoals.length > 0 && (
        <QuickGoalsSection
          goals={availableGoals}
          selectedGoals={selectedGoals}
          onToggleGoal={handleToggleQuickGoal}
        />
      )}
      {quickExamplesStatus === "loading" && (
        <div role="status" className="mb-3 space-y-2 text-xs text-slate-600 dark:text-zinc-300">
          <p>Finding suitable examples...</p>
          <div aria-hidden="true" className="h-10 animate-pulse rounded-lg bg-slate-100 dark:bg-zinc-800" />
        </div>
      )}
      {quickExamplesStatus === "success" && !availableGoals?.length && (
        <p role="status" className="mb-3 text-xs text-slate-600 dark:text-zinc-300">No suitable examples found.</p>
      )}
      {quickExamplesStatus === "error" && (
        <p role="status" className="mb-3 text-xs text-rose-700 dark:text-rose-300">Quick Examples could not be loaded. You can still select columns manually.</p>
      )}

      <AvailableColumnsSection
        columns={activeColumns}
        selectedColumns={selectedColumns}
        onToggleColumn={handleToggleColumn}
      />

      {showColumnError && selectedColumns.length === 0 && (
        <p role="alert" className="mt-2 text-sm text-rose-700 dark:text-rose-300">
          Select at least one column to continue.
        </p>
      )}

      <NavigationActionButtons
        isMatchingAi={isMatchingAi}
        selectedCount={selectedColumns.length}
        onBack={onBack}
        onResetToRecommended={handleResetToAi}
        onAcceptRecommended={handleConfirm}
        onConfirmSelection={handleConfirm}
        isValidating={isValidating}
      />
    </div>
  )
}

export default ColumnRecommendationStep
