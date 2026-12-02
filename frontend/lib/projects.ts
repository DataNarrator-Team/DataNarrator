import { analysisApi, apiRequest } from "@/lib/api"
import type { ChartPaletteKey } from "@/lib/chart-palettes"
import type { AnalyticalGoalBundle, DatasetMeta, MetricCard } from "@/lib/dataset-models"

export interface ProjectSnapshot {
  version: 1
  dataset: DatasetMeta
  cleaning: unknown
  columns: string[]
  goals: AnalyticalGoalBundle[]
  analysisType: string
  chartId: string
  palette: ChartPaletteKey
  trendIntervals: Record<string, string>
  chartSelections: Record<string, string>
  visualizations: Record<string, any>
  metrics: MetricCard[]
  bottomLine: string
  nextStep: string
  result: Awaited<ReturnType<typeof analysisApi.execute>>
  insights: Awaited<ReturnType<typeof analysisApi.generateInsights>>
}

export interface ProjectSummary {
  id: string
  name: string
  dataset_name: string
  created_at: string
  updated_at: string
}

export type SavedProject = ProjectSummary & { snapshot: ProjectSnapshot }

export const projectsApi = {
  list: (signal?: AbortSignal) => apiRequest<{ projects: ProjectSummary[] }>("/projects", { signal }),
  open: (id: string, signal?: AbortSignal) =>
    apiRequest<{ project: SavedProject }>(`/projects/${encodeURIComponent(id)}`, { signal }),
  save: (id: string, snapshot: ProjectSnapshot) =>
    apiRequest<{ project: ProjectSummary }>(`/projects/${encodeURIComponent(id)}`, {
      method: "PUT", body: { analysis_session_id: snapshot.result.analysis_session_id, snapshot },
    }),
  rename: (id: string, name: string) =>
    apiRequest<{ project: ProjectSummary }>(`/projects/${encodeURIComponent(id)}`, { method: "PATCH", body: { name } }),
  remove: (id: string) =>
    apiRequest(`/projects/${encodeURIComponent(id)}`, { method: "DELETE" }),
}
