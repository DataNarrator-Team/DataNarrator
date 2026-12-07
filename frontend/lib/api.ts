"use client";

import type { AnalyticalGoalBundle } from "@/lib/dataset-models"

// ==============================================================================
// DataNarrator backend API client
// All requests go to "/api/*", which next.config.mjs proxies to the Flask
// backend (BACKEND_URL, default http://127.0.0.1:5000).
// ==============================================================================

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "/api";

const STORAGE_KEY_TOKEN = "datanarrator_access_token";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return sessionStorage.getItem(STORAGE_KEY_TOKEN) || localStorage.getItem(STORAGE_KEY_TOKEN);
  } catch {
    return null;
  }
}

export function setToken(token: string | null, remember = false): void {
  if (typeof window === "undefined") return;
  try {
    sessionStorage.removeItem(STORAGE_KEY_TOKEN);
    localStorage.removeItem(STORAGE_KEY_TOKEN);
    if (token) (remember ? localStorage : sessionStorage).setItem(STORAGE_KEY_TOKEN, token);
  } catch {
    // ignore storage error
  }
}

export class ApiError extends Error {
  status: number;
  data: any;
  constructor(message: string, status: number, data: any) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

type RequestOptions = {
  method?: string;
  body?: any; // plain object (sent as JSON) or FormData
  auth?: boolean; // default true
  raw?: boolean; // return the Response (for file downloads)
  signal?: AbortSignal;
};

export async function apiRequest<T = any>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, auth = true, raw = false, signal } = options;
  const headers: Record<string, string> = {};

  if (auth) {
    const token = getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;
  }

  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { method, headers, body: payload, signal });
  } catch (e: any) {
    if (e?.name === "AbortError") throw e;
    throw new ApiError("Cannot reach the DataNarrator server. Please make sure the backend is running.", 0, null);
  }

  if (raw && response.ok) return response as unknown as T;

  let data: any = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await response.json().catch(() => null);
  } else {
    const text = await response.text().catch(() => "");
    data = text ? { message: text } : null;
  }

  if (!response.ok) {
    if (headers.Authorization && headers.Authorization === `Bearer ${getToken()}` &&
      ((response.status === 401 || response.status === 422) && typeof data?.msg === "string")) {
      window.dispatchEvent(new Event("datanarrator_session_expired"));
    }
    const message =
      data?.error || data?.message || data?.msg || `Request failed (${response.status})`;
    throw new ApiError(message, response.status, data);
  }

  return data as T;
}

/** Download a binary response (PNG / PDF) as a file in the browser. */
export interface StoryboardExport {
  analysis_session_id: number
  record_count?: number
  palette?: { primary: string; secondary: string; series: string[] }
  charts: { chart_id: number; visualization_type: string }[]
  metrics: { label: string; value: string; badge: string; group?: number }[]
  narrative: {
    source?: string
    summary: string
    next_step: string
    findings: { title: string; takeaway: string; meaning?: string; scope?: string; goal_id?: string }[]
  }
}

export async function apiDownload(path: string, body: any, fileName: string): Promise<void> {
  const response = await apiRequest<Response>(path, { method: "POST", body, raw: true });
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = fileName;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Backend keys columns as "Name (column 3)" — strip that suffix. */
export function cleanColumnKey(key: string): string {
  // Remove the separator added by the backend and preserve whitespace in the header itself.
  return String(key).replace(/ ?\(column \d+\)$/, "");
}

// ------------------------------------------------------------------------------
// Auth
// ------------------------------------------------------------------------------
export const authApi = {
  login: (login: string, password: string) =>
    apiRequest<{ access_token: string; user_id: number; role: string }>("/login", {
      method: "POST",
      body: { login, password },
      auth: false,
    }),
  register: (username: string, email: string, password: string) =>
    apiRequest<{ user_id: number }>("/register", {
      method: "POST",
      body: { username, email, password },
      auth: false,
    }),
};

// ------------------------------------------------------------------------------
// Settings
// ------------------------------------------------------------------------------
export interface BackendProfile {
  id: number;
  username: string;
  email: string;
  display_name: string;
  profile_image?: string | null;
  role: UserRole;
}

export const settingsApi = {
  getProfile: () => apiRequest<{ profile: BackendProfile }>("/settings/profile"),
  updateProfile: (username: string, display_name: string) =>
    apiRequest<{ profile: BackendProfile }>("/settings/profile", {
      method: "PATCH",
      body: { username, display_name },
    }),
  uploadPhoto: (file: File) => {
    const form = new FormData();
    form.append("profile_image", file);
    return apiRequest("/settings/profile/photo", { method: "POST", body: form });
  },
  changePassword: (current_password: string, new_password: string, confirm_password: string) =>
    apiRequest("/settings/password", {
      method: "PATCH",
      body: { current_password, new_password, confirm_password },
    }),
  setChartColor: (chart_color: string) =>
    apiRequest("/settings/preferences/chart-color", { method: "PATCH", body: { chart_color } }),
  setCurrency: (currency: string) =>
    apiRequest("/settings/preferences/currency", { method: "PATCH", body: { currency } }),
  setNumberDisplay: (number_display: string) =>
    apiRequest("/settings/preferences/number-display", { method: "PATCH", body: { number_display } }),
  setTheme: (theme: string) =>
    apiRequest("/settings/preferences/theme", { method: "PATCH", body: { theme } }),
  logout: () => apiRequest("/settings/logout", { method: "POST" }),
  deleteAccount: (current_password: string) =>
    apiRequest<{ message: string }>("/settings/account", { method: "DELETE", body: { current_password } }),
};

// ------------------------------------------------------------------------------
// Datasets
// ------------------------------------------------------------------------------
export const datasetApi = {
  /** Reads the file and returns the full quality report (no persistence). */
  inspect: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiRequest("/dataset/test-upload", { method: "POST", body: form, auth: false });
  },
  /** Saves the file for the logged in user, performs quality inspection, and returns dataset_id and quality report in a single request. */
  upload: (file: File, signal?: AbortSignal) => {
    const form = new FormData();
    form.append("file", file);
    return apiRequest<{
      dataset_id: number;
      file_name: string;
      [key: string]: any;
    }>("/dataset/upload", {
      method: "POST",
      body: form,
      signal,
    });
  },
  columns: (id: number) => apiRequest<{ column_names: string[] }>(`/dataset/${id}/columns`),
  preview: (id: number) => apiRequest(`/dataset/${id}/preview`),
  downloadSaved: (id: number, filename: string) =>
    apiDownload(`/dataset/${id}/download`, undefined, filename.replace(/\.(?:xlsx?|csv)$/i, "") +
      (/\.csv$/i.test(filename) ? "-cleaned.csv" : "-cleaned.xlsx")),
  aiRecommendColumns: (id: number) => apiRequest(`/dataset/${id}/ai-recommend-columns`),
  quickExamples: (id: number) => apiRequest<{ quick_examples: AnalyticalGoalBundle[] }>(`/dataset/${id}/quick-examples`),
  selectColumns: (id: number, selected_columns: string[], selected_goals: AnalyticalGoalBundle[]) =>
    apiRequest<{ compatible_analysis_types: string[]; goal_errors: string[] }>(
      `/dataset/${id}/select-columns`, { method: "POST", body: { selected_columns, selected_goals } }
    ),
  cleanMissing: (
    id: number,
    payload: { strategies: Record<string, string>; custom_values?: Record<string, string> } | Record<string, any>
  ) => {
    const body = "strategies" in payload ? payload : { strategies: payload };
    return apiRequest(`/dataset/${id}/clean-missing`, { method: "POST", body });
  },
  standardizeDates: (id: number, dateColumns: string[]) =>
    apiRequest(`/dataset/${id}/standardize-dates`, { method: "POST", body: { date_columns: dateColumns } }),
  standardizeFormats: (
    id: number,
    payload: {
      date_columns?: string[];
      numeric_columns?: string[];
      identifier_columns?: string[];
      format_decisions?: Record<string, any>;
    }
  ) => apiRequest(`/dataset/${id}/standardize-formats`, { method: "POST", body: payload }),
  detectDuplicateRows: (id: number) =>
    apiRequest(`/dataset/${id}/detect-duplicate-rows`, { method: "POST", body: {} }),
  purgeDuplicates: (id: number, duplicate_rows: number[], dataset_revision: string) =>
    apiRequest(`/dataset/${id}/purge-duplicates`, { method: "POST", body: { duplicate_rows, dataset_revision } }),
  applyCleaning: (
    id: number,
    payload: {
      date_columns?: string[];
      numeric_columns?: string[];
      identifier_columns?: string[];
      format_decisions?: Record<string, any>;
      strategies?: Record<string, string>;
      custom_values?: Record<string, string>;
      excluded_columns?: string[];
      duplicate_rows?: number[];
      dataset_revision?: string;
    }
  ) =>
    apiRequest<{ dataset_id: number; message: string; rows: number; columns: number; [key: string]: any }>(
      `/dataset/${id}/apply-cleaning`,
      { method: "POST", body: payload }
    ),
};

// ------------------------------------------------------------------------------
// Analysis
// ------------------------------------------------------------------------------

/** Frontend analysis ids -> backend analysis types */
export const ANALYSIS_TYPE_MAP: Record<string, string> = {
  trend: "comparative", // backend only allows line/area/step charts under "comparative"
  comparison: "comparative",
  desc_freq: "descriptive",
  desc_numeric: "distribution",
  correlation: "relationship",
  outlier: "outlier",
};

export const analysisApi = {
  recommend: (dataset_id: number, selected_columns: string[]) =>
    apiRequest<{ recommended_analysis_types: string[] }>("/analysis/recommend", {
      method: "POST",
      body: { dataset_id, selected_columns },
    }),
  aiRecommend: (
    dataset_id: number,
    selected_columns: string[],
    selected_goals?: Array<{ label: string; hint?: string; columns?: string[]; analysis_type?: string }>
  ) =>
    apiRequest<{
      dataset_id: number
      selected_columns: string[]
      recommended_analysis_type: string
      backend_analysis_type: string
      reason: string
      compatible_analysis_types: string[]
      goal_errors?: string[]
      recommendation_source: "AI" | "Rule-Based Fallback"
    }>("/analysis/ai-recommend", {
      method: "POST",
      body: { dataset_id, selected_columns, selected_goals },
    }),
  execute: (
    dataset_id: number,
    selected_columns: string[],
    analysis_type: string,
    selected_goals?: any,
    defer_insights?: boolean,
    analysis_option?: string,
    trend_intervals?: Record<string, string>,
    project_id?: string
  ) =>
    apiRequest("/analysis/execute", {
      method: "POST",
      body: { dataset_id, selected_columns, analysis_type, selected_goals, defer_insights, analysis_option, trend_intervals, project_id },
    }),
  generateInsights: (
    analysis_session_id: number,
    signal?: AbortSignal
  ) =>
    apiRequest<{
      analysis_session_id: number;
      explanation_source: string;
      summary_source?: string;
      ai_explanation: string;
      summary: string;
      insights: any[];
      recommended_action: string;
      insights_pending?: boolean;
    }>("/analysis/generate-insights", {
      method: "POST",
      body: { analysis_session_id },
      signal,
    }),
  visualization: (analysis_session_id: number, chart_id: number, visualization_type: string) =>
    apiRequest("/analysis/visualization", {
      method: "POST",
      body: { analysis_session_id, chart_id, visualization_type },
    }),
  exportPng: (
    { analysis_session_id, charts, palette }: Pick<StoryboardExport, "analysis_session_id" | "charts" | "palette">,
    fileName: string,
    singleChart = false,
  ) => apiDownload("/analysis/export/png", { analysis_session_id, charts, palette, single_chart: singleChart }, fileName),
  exportPdf: (report: StoryboardExport, fileName: string) =>
    apiDownload("/analysis/export/pdf", report, fileName),
};

// ------------------------------------------------------------------------------
// Admin
// ------------------------------------------------------------------------------
export type UserRole = "super_admin" | "admin" | "user";
export const ROLE_LABELS = { super_admin: "Super Admin", admin: "Admin", user: "User" };

export interface BackendUser {
  id: number;
  username: string;
  email: string;
  role: UserRole;
  display_name: string;
  status: "active" | "deletion_requested";
  datasets_count?: number;
  deletion_request_id?: string | null;
  deletion_requested_at?: string | null;
}

export interface AccountDeletionRequest {
  id: string;
  username: string;
  userDisplayName: string;
  email: string;
  timestamp: string;
  status: "pending" | "approved" | "rejected";
}

export const adminApi = {
  listUsers: () => apiRequest<{ users: BackendUser[] }>("/admin/users"),
  addUser: (data: { username: string; email: string; password: string; display_name: string; role?: UserRole }) =>
    apiRequest<{ user: BackendUser }>("/admin/users", { method: "POST", body: data }),
  updateUser: (id: number, data: { display_name: string; email: string; role?: UserRole }) =>
    apiRequest<{ user: BackendUser }>(`/admin/users/${id}`, { method: "PATCH", body: data }),
  deleteUser: (id: number) => apiRequest(`/admin/users/${id}`, { method: "DELETE" }),
  getUser: (id: number) => apiRequest(`/admin/users/${id}`),
  listDeletionRequests: () => apiRequest<{ requests: AccountDeletionRequest[] }>("/admin/deletion-requests"),
  resolveDeletionRequest: (id: string, action: "approve" | "reject") =>
    apiRequest<{ message: string }>(`/admin/deletion-requests/${id}/${action}`, { method: "POST" }),
};
