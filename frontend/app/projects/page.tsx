"use client"

import React, { useState, useEffect } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { FolderKanban, Plus, Loader2 } from "lucide-react"
import { AppSidebar } from "@/components/app-sidebar"
import { DecorativeBackground } from "@/components/decorative-background"
import { AppFooter } from "@/components/app-footer"
import { useAuth } from "@/lib/auth"
import { projectsApi, type ProjectSummary } from "@/lib/projects"

// ----------------------------------------------------
// 2. Sub-Components
// ----------------------------------------------------

// Create Project Button
function CreateProjectButton() {
  return (
    <Link
      href="/upload"
      className="inline-flex items-center gap-2 rounded-xl bg-[#4a7ff7] px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-[#3870ec] active:scale-95 cursor-pointer"
    >
      <Plus className="size-4" />
      Create new project
    </Link>
  )
}

// Empty State View
function EmptyStateView() {
  return (
    <div className="relative z-10 flex w-full max-w-md flex-col items-center rounded-2xl border border-slate-200/80 dark:border-zinc-700 bg-white/75 dark:bg-[#23262e]/90 p-8 text-center shadow-sm backdrop-blur-md">
      <div className="mb-4 flex size-16 items-center justify-center rounded-2xl bg-[#4a7ff7]/10 text-[#4a7ff7]">
        <FolderKanban className="size-8" />
      </div>
      <h2 className="text-xl font-bold tracking-tight text-slate-800 dark:text-zinc-100">
        No projects yet
      </h2>
      <p className="mt-2 mb-6 text-sm leading-relaxed text-slate-500 dark:text-zinc-300">
        Saved Storyboards will appear here after you select Save Project.
      </p>
      <CreateProjectButton />
    </div>
  )
}

// Loading View
function LoadingView() {
  return (
    <div className="flex flex-col items-center justify-center gap-3 text-slate-400 dark:text-zinc-500">
      <Loader2 className="size-8 animate-spin text-[#4a7ff7]" />
      <span className="text-sm">Loading your projects...</span>
    </div>
  )
}

// Project Card
function ProjectCard({ project, busy, onRename, onDelete }: {
  project: ProjectSummary
  busy: boolean
  onRename: () => void
  onDelete: () => void
}) {
  return (
    <div className="rounded-xl border border-slate-200 dark:border-zinc-700 bg-white dark:bg-[#252830] p-5 shadow-sm transition hover:shadow-md">
      <h3 className="wrap-anywhere font-semibold text-slate-800 dark:text-zinc-100">{project.name}</h3>
      <p className="mt-1 wrap-anywhere text-xs text-slate-600 dark:text-zinc-300">{project.dataset_name}</p>
      <p className="mt-1 text-xs text-slate-500 dark:text-zinc-300">
        Updated <time dateTime={project.updated_at}>{new Date(project.updated_at).toLocaleString()}</time>
      </p>
      <div className="mt-4 flex flex-wrap gap-3 text-sm font-semibold">
        <Link href={`/projects/${project.id}`} className="text-blue-700 dark:text-blue-300">Open</Link>
        <button type="button" disabled={busy} onClick={onRename} className="text-slate-700 disabled:opacity-50 dark:text-zinc-200">Rename</button>
        <button type="button" disabled={busy} onClick={onDelete} className="text-rose-700 disabled:opacity-50 dark:text-rose-300">Delete</button>
      </div>
    </div>
  )
}

// Projects Content Renderer
export default function MyProjectsPage() {
  const router = useRouter()
  const { isLoggedIn, isLoading: authLoading } = useAuth()
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState("")
  const [actionMessage, setActionMessage] = useState("")
  const [actionError, setActionError] = useState("")
  const [busy, setBusy] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (authLoading) return
    if (!isLoggedIn) {
      router.replace("/signin?redirect=/projects")
      return
    }
    const request = new AbortController()
    setIsLoading(true)
    setLoadError("")
    projectsApi.list(request.signal)
      .then((result) => { if (!request.signal.aborted) setProjects(result.projects) })
      .catch((error) => { if (!request.signal.aborted) setLoadError(error.message || "Could not load projects.") })
      .finally(() => { if (!request.signal.aborted) setIsLoading(false) })
    return () => request.abort()
  }, [attempt, authLoading, isLoggedIn, router])

  async function updateProject(project: ProjectSummary, remove: boolean) {
    if (busy) return
    const name = remove ? null : window.prompt("Project name", project.name)?.trim()
    if (remove ? !window.confirm(`Delete “${project.name}”?`) : !name || name === project.name) return
    setBusy(true)
    setActionError("")
    setActionMessage("")
    try {
      if (remove) {
        await projectsApi.remove(project.id)
        setProjects((previous) => previous.filter((item) => item.id !== project.id))
      } else if (name) {
        const result = await projectsApi.rename(project.id, name)
        setProjects((previous) => [result.project, ...previous.filter((item) => item.id !== project.id)])
      }
      setActionMessage(remove ? "Project deleted." : "Project renamed.")
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Could not update the project.")
    } finally {
      setBusy(false)
    }
  }

  // Page orchestrates components
  return (
    <div className="relative flex h-dvh w-full overflow-hidden bg-white dark:bg-[#181a20]">
      <DecorativeBackground />
      <AppSidebar />
      <main className="relative z-10 flex flex-1 flex-col h-full min-w-0 overflow-y-auto">
        <div className="flex flex-1 flex-col items-center justify-center gap-4 px-6 py-10 sm:px-10">
          {actionMessage && <p role="status" className="text-sm text-emerald-700 dark:text-emerald-300">{actionMessage}</p>}
          {actionError && <p role="alert" className="text-sm text-rose-700 dark:text-rose-300">{actionError}</p>}
          {!isLoggedIn || isLoading ? <LoadingView /> : loadError ? (
            <div role="alert" className="text-sm text-rose-700 dark:text-rose-300">
              <p>{loadError}</p>
              <button type="button" onClick={() => setAttempt((value) => value + 1)} className="mt-2 font-semibold underline">Retry</button>
            </div>
          ) : projects.length === 0 ? <EmptyStateView /> : (
            <>
              <div className="flex w-full max-w-5xl flex-wrap items-center justify-between gap-3">
                <h1 className="text-xl font-bold text-slate-800 dark:text-zinc-100">My Projects</h1>
                <CreateProjectButton />
              </div>
              <div className="grid w-full max-w-5xl grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3">
                {projects.map((project) => (
                  <ProjectCard key={project.id} project={project} busy={busy}
                    onRename={() => updateProject(project, false)} onDelete={() => updateProject(project, true)} />
                ))}
              </div>
            </>
          )}
        </div>
        <AppFooter className="mt-auto w-full" />
      </main>
    </div>
  )
}
