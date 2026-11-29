"use client"

import React, { useState, useEffect, useRef } from "react"
import {
  BarChart3,
  TrendingUp,
  PieChart,
  GitFork,
  Activity,
  Sparkles,
  ArrowRight,
  ArrowLeft,
  Check,
  Bot,
  Database,
} from "lucide-react"
import { DatasetMeta } from "@/lib/dataset-models"
import { analysisApi } from "@/lib/api"
import type { QuickGoalExample } from "./column-recommendation-step"

export interface AnalysisTypeItem {
  id: string
  title: string
  targetCols: string
  objective: string
  icon: React.ComponentType<{ className?: string }>
  isAiRecommended: boolean
  isFallbackRecommended?: boolean
  isCompatible?: boolean
  reason: string
}

export interface AiRecommendationPayload {
  recommended_analysis_type: string
  backend_analysis_type: string
  reason: string
  compatible_analysis_types: string[]
  goal_errors?: string[]
  recommendation_source: "AI" | "Rule-Based Fallback"
}

const BASE_ANALYSIS_MATRIX: AnalysisTypeItem[] = [
  {
    id: "trend",
    title: "Temporal / Trend Analysis",
    targetCols: "Date + Numeric Metric",
    objective: "See how your numbers change, grow, or drop over time.",
    icon: TrendingUp,
    isAiRecommended: false,
    reason: "Best narrative fit for time-series progressions and quarterly trajectory",
  },
  {
    id: "comparison",
    title: "Comparison Analysis",
    targetCols: "Categorical + Numeric Metric",
    objective: "Compare your products, categories, or groups to see who performs best.",
    icon: BarChart3,
    isAiRecommended: false,
    reason: "Ideal for ranking metrics across discrete categories or platform tiers",
  },
  {
    id: "desc_freq",
    title: "Frequency & Share Analysis",
    targetCols: "Single Categorical Dimension",
    objective: "See how your data is divided, like percentage shares or most common reasons.",
    icon: PieChart,
    isAiRecommended: false,
    reason: "Displays value distribution and percentage share across channels/plans",
  },
  {
    id: "desc_numeric",
    title: "Distribution & Spread Analysis",
    targetCols: "Single Continuous Numeric",
    objective: "Understand typical values and spot unusually high or low numbers.",
    icon: Activity,
    isAiRecommended: false,
    reason: "Examines spread, skewness, and frequency density of numeric attributes",
  },
  {
    id: "correlation",
    title: "Relationship / Correlation Analysis",
    targetCols: "Numeric + Numeric Variables",
    objective: "See if two numbers are connected, like whether spending more brings higher sales.",
    icon: GitFork,
    isAiRecommended: false,
    reason: "Evaluates dependency and mathematical correlation between continuous metrics",
  },
]

/**
 * Pure helper function to project analysis options with dynamic dataset recommendation state
 */
export function buildAnalysisOptionsWithRecommendation(
  recommendedId: string,
  recommendationSource?: "AI" | "Rule-Based Fallback" | "",
  customReason?: string,
  compatibleTypes?: string[]
): AnalysisTypeItem[] {
  const options = BASE_ANALYSIS_MATRIX.map((item) => {
    const isRecommended = Boolean(recommendedId) && item.id === recommendedId
    const isAi = isRecommended && recommendationSource === "AI"
    const isFallback = isRecommended && recommendationSource === "Rule-Based Fallback"
    const isCompat = !compatibleTypes || compatibleTypes.includes(item.id)

    let dynamicReason = item.reason
    if (isRecommended && customReason) {
      dynamicReason = customReason
    }

    return {
      ...item,
      isAiRecommended: isAi,
      isFallbackRecommended: isFallback,
      isCompatible: isCompat,
      reason: dynamicReason,
    }
  })

  return [
    ...options.filter((option) => option.isCompatible),
    ...options.filter((option) => !option.isCompatible),
  ]
}

// ==============================================================================
// Modular UI Sub-Components
// ==============================================================================

/** 1. Step badge and active dataset tag with subtle integrated evaluation indicator */
function StepHeaderBadge({
  datasetName,
  isLoading,
}: {
  datasetName?: string
  isLoading?: boolean
}) {
  return (
    <div className="flex flex-col items-center gap-2 mb-3">
      <div className="inline-flex items-center gap-2 rounded-full border border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-800/80 px-3.5 py-1 text-xs font-semibold text-slate-600 dark:text-zinc-300 shadow-sm transition-all">
        {isLoading ? (
          <Sparkles className="size-3.5 text-[#e99842] animate-spin" />
        ) : (
          <Bot className="size-3.5 text-[#e99842]" />
        )}
        <span>Step 3 of 4 • Analytical Approach</span>
        {isLoading && (
          <span className="text-[10px] text-amber-600 dark:text-amber-400 font-medium pl-2 border-l border-slate-200 dark:border-zinc-700 animate-pulse">
            Evaluating AI Pick...
          </span>
        )}
      </div>
      {datasetName && (
        <div className="inline-flex items-center gap-1.5 rounded-lg bg-slate-100 dark:bg-zinc-800 px-2.5 py-1 text-xs font-semibold text-slate-700 dark:text-zinc-300">
          <Database className="size-3 text-[#4a7ff7]" />
          <span>{datasetName}</span>
        </div>
      )}
    </div>
  )
}

/** 2. Page header and description */
function AnalysisHeaderSection({
  datasetName,
  isLoading,
}: {
  datasetName?: string
  isLoading?: boolean
}) {
  return (
    <header className="text-center mb-5">
      <StepHeaderBadge datasetName={datasetName} isLoading={isLoading} />
      <h1 className="text-2xl font-bold text-slate-800 dark:text-zinc-100">Select Analysis Type</h1>
      <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1">
        Choose your analytical objective from the compatible options below.
      </p>
    </header>
  )
}

/** 3. Analysis type badge icon */
function AnalysisTypeIcon({
  icon: Icon,
  isSelected,
  isAiRecommended,
  isCompatible,
}: {
  icon: React.ComponentType<{ className?: string }>
  isSelected: boolean
  isAiRecommended: boolean
  isCompatible: boolean
}) {
  return (
    <div
      className={`size-10 rounded-xl flex items-center justify-center shrink-0 border transition-colors ${
        !isCompatible
          ? "border-slate-200 dark:border-zinc-800 bg-slate-100 dark:bg-zinc-800/40 text-slate-400 dark:text-zinc-600"
          : isSelected
          ? isAiRecommended
            ? "bg-[#4a7ff7] border-[#4a7ff7] text-white"
            : "bg-slate-800 dark:bg-zinc-700 border-slate-800 dark:border-zinc-700 text-white"
          : "border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-800 text-slate-500 dark:text-zinc-400"
      }`}
    >
      <Icon className="size-5" />
    </div>
  )
}

/** 4. Analysis option card */
function AnalysisOptionCard({
  item,
  isSelected,
  onSelect,
}: {
  item: AnalysisTypeItem
  isSelected: boolean
  onSelect: () => void
}) {
  const isCompat = item.isCompatible !== false

  return (
    <div
      onClick={isCompat ? onSelect : undefined}
      className={`flex items-start justify-between rounded-2xl p-4 border transition-all select-none ${
        !isCompat
          ? "opacity-50 border-slate-200 dark:border-zinc-800/60 bg-slate-50/50 dark:bg-zinc-800/20 cursor-not-allowed"
          : isSelected
          ? item.isAiRecommended
            ? "border-[#4a7ff7] bg-[#4a7ff7]/5 dark:bg-[#4a7ff7]/15 shadow-2xs cursor-pointer ring-1 ring-[#4a7ff7]/40"
            : "border-slate-800 dark:border-zinc-500 bg-slate-50/80 dark:bg-zinc-700/60 shadow-2xs cursor-pointer"
          : "border-slate-200 dark:border-zinc-700 bg-white dark:bg-[#282b34] hover:bg-slate-50 dark:hover:bg-[#2e323d] opacity-95 dark:opacity-95 cursor-pointer"
      }`}
    >
      <div className="flex items-start gap-3.5 flex-1 pr-2">
        <AnalysisTypeIcon
          icon={item.icon}
          isSelected={isSelected}
          isAiRecommended={item.isAiRecommended}
          isCompatible={isCompat}
        />

        <div className="flex-1">
          <div className="flex items-center gap-2 mb-1 flex-wrap">
            <h3 className={`text-sm font-bold ${!isCompat ? "text-slate-400 dark:text-zinc-500" : "text-slate-800 dark:text-zinc-100"}`}>
              {item.title}
            </h3>
            <span className="rounded-md bg-slate-100 dark:bg-zinc-800 px-2 py-0.5 text-[10px] font-semibold text-slate-500 dark:text-zinc-400">
              {item.targetCols}
            </span>
            {item.isAiRecommended && (
              <span className="inline-flex items-center gap-1 rounded-md bg-[#e99842]/15 dark:bg-[#e99842]/20 px-2 py-0.5 text-[10px] font-bold text-[#b86b1c] dark:text-[#f3a85b]">
                <Sparkles className="size-2.5 text-[#e99842]" />
                AI Pick
              </span>
            )}
            {item.isFallbackRecommended && (
              <span className="inline-flex items-center gap-1 rounded-md bg-blue-500/10 dark:bg-blue-500/20 px-2 py-0.5 text-[10px] font-bold text-blue-600 dark:text-blue-400">
                <Check className="size-2.5 text-blue-500" />
                Recommended
              </span>
            )}
            {!isCompat && (
              <span className="inline-flex items-center gap-1 rounded-md bg-slate-200/60 dark:bg-zinc-800 px-2 py-0.5 text-[10px] text-slate-400 dark:text-zinc-500 font-medium">
                Incompatible
              </span>
            )}
          </div>

          <p className="text-xs text-slate-600 dark:text-zinc-300 leading-relaxed">
            {item.objective}
          </p>

          {/* Contextual rationale when card is recommended */}
          {(item.isAiRecommended || item.isFallbackRecommended) && item.reason && (
            <div className={`mt-2.5 text-[11px] leading-relaxed rounded-lg p-2.5 border flex items-start gap-1.5 ${
              item.isAiRecommended
                ? "bg-amber-500/10 dark:bg-amber-500/15 border-amber-500/25 text-[#9e5714] dark:text-[#f3a85b]"
                : "bg-blue-500/10 dark:bg-blue-500/15 border-blue-500/25 text-blue-700 dark:text-blue-300"
            }`}>
              {item.isAiRecommended ? (
                <Sparkles className="size-3.5 text-[#e99842] shrink-0 mt-0.5" />
              ) : (
                <Check className="size-3.5 text-blue-500 shrink-0 mt-0.5" />
              )}
              <span className="font-medium">{item.reason}</span>
            </div>
          )}
        </div>
      </div>

      <div
        className={`size-5 rounded-md flex items-center justify-center border shrink-0 mt-1 transition-colors ${
          !isCompat
            ? "border-slate-200 dark:border-zinc-800 bg-slate-100/50 dark:bg-zinc-800/20"
            : isSelected
            ? item.isAiRecommended
              ? "bg-[#4a7ff7] border-[#4a7ff7] text-white"
              : "bg-slate-800 dark:bg-zinc-700 border-slate-800 dark:border-zinc-700 text-white"
            : "border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-800"
        }`}
      >
        {isSelected && isCompat && <Check className="size-3.5 stroke-[3]" />}
      </div>
    </div>
  )
}

/** 5. Action and navigation buttons */
function AnalysisActionControls({
  isAiSelected,
  hasRecommended,
  canProceed,
  onBack,
  onResetToRecommended,
  onAcceptRecommended,
  onConfirmSelection,
}: {
  isAiSelected: boolean
  hasRecommended: boolean
  canProceed: boolean
  onBack: () => void
  onResetToRecommended: () => void
  onAcceptRecommended: () => void
  onConfirmSelection: () => void
}) {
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

      <div className="flex items-center gap-2">
        {!isAiSelected ? (
          <>
            {hasRecommended && (
              <button
                type="button"
                onClick={onResetToRecommended}
                className="inline-flex items-center gap-1.5 px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-zinc-700 text-xs font-semibold text-slate-700 dark:text-zinc-300 hover:bg-slate-50 dark:hover:bg-zinc-800 cursor-pointer transition-colors"
              >
                <Sparkles className="size-3.5 text-[#e99842]" />
                <span>Reset to AI</span>
              </button>
            )}

            <button
              type="button"
              disabled={!canProceed}
              onClick={onConfirmSelection}
              className={`inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-semibold shadow-sm transition-colors ${
                canProceed
                  ? "bg-[#4a7ff7] text-white hover:bg-[#3870ec] cursor-pointer"
                  : "bg-slate-200 dark:bg-zinc-800 text-slate-400 dark:text-zinc-500 cursor-not-allowed"
              }`}
            >
              <span>Generate Storyboard</span>
              <ArrowRight className="size-3.5" />
            </button>
          </>
        ) : (
          <button
            type="button"
            disabled={!canProceed}
            onClick={onAcceptRecommended}
            className={`inline-flex items-center gap-2 px-6 py-2.5 rounded-xl text-xs font-semibold shadow-sm transition-colors ${
              canProceed
                ? "bg-[#4a7ff7] text-white hover:bg-[#3870ec] cursor-pointer"
                : "bg-slate-200 dark:bg-zinc-800 text-slate-400 dark:text-zinc-500 cursor-not-allowed"
            }`}
          >
            <Sparkles className="size-3.5 text-[#e99842]" />
            <span>Accept AI & Generate Storyboard</span>
            <ArrowRight className="size-3.5" />
          </button>
        )}
      </div>
    </footer>
  )
}

// ==============================================================================
// 6. Main Container Component (AnalysisType)
// ==============================================================================

export function AnalysisType({
  datasetMeta,
  confirmedColumns,
  selectedGoals,
  prefetchedRecommendation,
  isRecommendationLoading = false,
  fetchRecommendation,
  onBack,
  onGenerate,
  onUpdateDatasetMeta,
}: {
  datasetMeta?: DatasetMeta | null
  confirmedColumns?: string[]
  selectedGoals?: QuickGoalExample[]
  prefetchedRecommendation?: AiRecommendationPayload | null
  isRecommendationLoading?: boolean
  fetchRecommendation?: (backendId: number, columns: string[], goals?: QuickGoalExample[]) => Promise<AiRecommendationPayload>
  onBack: () => void
  onGenerate: (analysisTypeId: string, recommendationMeta?: { reason: string; source: string }) => void
  onUpdateDatasetMeta?: (updater: (prev: DatasetMeta | null) => DatasetMeta | null) => void
}) {
  const [recommendedAnalysisId, setRecommendedAnalysisId] = useState<string>(
    prefetchedRecommendation?.recommended_analysis_type || ""
  )
  const [recommendationReason, setRecommendationReason] = useState<string>(
    prefetchedRecommendation?.reason || ""
  )
  const [recommendationSource, setRecommendationSource] = useState<"AI" | "Rule-Based Fallback" | "">(
    prefetchedRecommendation?.recommendation_source || ""
  )
  const [compatibleTypes, setCompatibleTypes] = useState<string[]>(
    prefetchedRecommendation?.compatible_analysis_types || []
  )
  const [selectedAnalysisId, setSelectedAnalysisId] = useState<string>(
    prefetchedRecommendation?.recommended_analysis_type || ""
  )
  const [isLoadingRecommendation, setIsLoadingRecommendation] = useState<boolean>(
    !prefetchedRecommendation && isRecommendationLoading
  )
  const [recommendationErrors, setRecommendationErrors] = useState<string[]>(
    prefetchedRecommendation?.goal_errors || []
  )
  const [userHasManuallySelected, setUserHasManuallySelected] = useState<boolean>(false)

  const userHasManuallySelectedRef = useRef<boolean>(false)
  useEffect(() => {
    userHasManuallySelectedRef.current = userHasManuallySelected
  }, [userHasManuallySelected])

  // Synchronize when prefetchedRecommendation becomes available or updates
  useEffect(() => {
    if (prefetchedRecommendation) {
      setRecommendedAnalysisId(prefetchedRecommendation.recommended_analysis_type)
      setRecommendationReason(prefetchedRecommendation.reason)
      setRecommendationSource(prefetchedRecommendation.recommendation_source)
      setCompatibleTypes(prefetchedRecommendation.compatible_analysis_types || [])
      setRecommendationErrors(prefetchedRecommendation.goal_errors || [])
      setIsLoadingRecommendation(false)

      if (!userHasManuallySelectedRef.current) {
        setSelectedAnalysisId(prefetchedRecommendation.recommended_analysis_type)
      }
    } else {
      setIsLoadingRecommendation(isRecommendationLoading)
    }
  }, [prefetchedRecommendation, isRecommendationLoading])

  // If no prefetched recommendation exists, fetch or attach to the active promise
  useEffect(() => {
    let isCancelled = false
    const backendId = datasetMeta?.backendId

    if (!backendId || !confirmedColumns || confirmedColumns.length === 0) {
      setIsLoadingRecommendation(false)
      return
    }

    // If already provided via prefetch, skip redundant fetch
    if (prefetchedRecommendation) {
      setIsLoadingRecommendation(false)
      return
    }

    setIsLoadingRecommendation(true)
    setRecommendationErrors([])

    const requestPromise = fetchRecommendation
      ? fetchRecommendation(backendId, confirmedColumns, selectedGoals)
      : analysisApi.aiRecommend(backendId, confirmedColumns, selectedGoals)

    requestPromise
      .then((res) => {
        if (isCancelled) return
        const recId = res.recommended_analysis_type
        const reason = res.reason
        const source = res.recommendation_source
        const compatible = res.compatible_analysis_types || []

        setRecommendedAnalysisId(recId)
        setRecommendationReason(reason)
        setRecommendationSource(source)
        setCompatibleTypes(compatible)
        setRecommendationErrors(res.goal_errors || [])

        // Only default the selection if the user hasn't manually clicked another card
        if (!userHasManuallySelectedRef.current) {
          setSelectedAnalysisId(recId)
        }

        // Keep datasetMeta in sync
        if (onUpdateDatasetMeta) {
          onUpdateDatasetMeta((prev) =>
            prev
              ? {
                  ...prev,
                  recommendedAnalysisId: recId,
                  analysisReason: reason,
                }
              : prev
          )
        }
      })
      .catch((err) => {
        if (isCancelled) return
        setCompatibleTypes([])
        setRecommendationErrors([err instanceof Error ? err.message : "Could not load analysis options."])
        console.error("AI recommendation request failed:", err)
      })
      .finally(() => {
        if (!isCancelled) {
          setIsLoadingRecommendation(false)
        }
      })

    return () => {
      isCancelled = true
    }
  }, [datasetMeta?.backendId, confirmedColumns, selectedGoals, prefetchedRecommendation, fetchRecommendation])

  // Build analysis options with recommendation state
  const analysisOptions = buildAnalysisOptionsWithRecommendation(
    recommendedAnalysisId,
    recommendationSource,
    recommendationReason,
    compatibleTypes
  )

  // Single Responsibility Action Handlers
  function handleSelectOption(id: string): void {
    setUserHasManuallySelected(true)
    setSelectedAnalysisId(id)
  }

  function handleResetToRecommended(): void {
    if (recommendedAnalysisId) {
      setUserHasManuallySelected(false)
      setSelectedAnalysisId(recommendedAnalysisId)
    }
  }

  function handleAcceptRecommended(): void {
    if (!compatibleTypes.includes(recommendedAnalysisId)) return
    onGenerate(recommendedAnalysisId, {
      reason: recommendationReason,
      source: recommendationSource,
    })
  }

  function handleConfirmCustom(): void {
    if (!compatibleTypes.includes(selectedAnalysisId)) return
    onGenerate(selectedAnalysisId, {
      reason: selectedAnalysisId === recommendedAnalysisId ? recommendationReason : "Custom user selection",
      source: selectedAnalysisId === recommendedAnalysisId ? recommendationSource : "User Selection",
    })
  }

  const isAiSelected =
    compatibleTypes.includes(recommendedAnalysisId) &&
    selectedAnalysisId === recommendedAnalysisId &&
    recommendationSource === "AI"

  const canProceed = compatibleTypes.includes(selectedAnalysisId)

  return (
    <div className="my-auto flex w-full max-w-xl shrink-0 flex-col rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm dark:border-zinc-700/80 dark:bg-[#22252c] sm:max-h-full sm:px-6">
      <AnalysisHeaderSection datasetName={datasetMeta?.name} isLoading={isLoadingRecommendation} />

      {recommendationErrors.length > 0 && (
        <div role="alert" className="mb-3 rounded-lg border border-amber-300 p-3 text-sm text-slate-700 dark:border-amber-700 dark:text-slate-200">
          {recommendationErrors.map((message, index) => <p key={index}>{message}</p>)}
          <button type="button" onClick={onBack} className="mt-2 font-semibold underline">
            Back to Column Selection
          </button>
        </div>
      )}

      <div className="max-h-[460px] min-h-0 space-y-3 overflow-y-auto pr-1">
        {analysisOptions.map((item) => (
          <AnalysisOptionCard
            key={item.id}
            item={item}
            isSelected={selectedAnalysisId === item.id}
            onSelect={() => handleSelectOption(item.id)}
          />
        ))}
      </div>

      <AnalysisActionControls
        isAiSelected={isAiSelected}
        hasRecommended={Boolean(recommendedAnalysisId)}
        canProceed={canProceed}
        onBack={onBack}
        onResetToRecommended={handleResetToRecommended}
        onAcceptRecommended={handleAcceptRecommended}
        onConfirmSelection={handleConfirmCustom}
      />
    </div>
  )
}

export default AnalysisType
