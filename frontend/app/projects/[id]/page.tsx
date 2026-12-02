"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { useParams, useRouter } from "next/navigation"
import { AppSidebar } from "@/components/app-sidebar"
import { AppFooter } from "@/components/app-footer"
import { StoryDashboard } from "@/components/story-dashboard"
import { useAuth } from "@/lib/auth"
import { CHART_PALETTES } from "@/lib/chart-palettes"
import { projectsApi, type SavedProject } from "@/lib/projects"

export default function SavedProjectPage() {
  const { id } = useParams<{ id: string }>()
  const router = useRouter()
  const { isLoggedIn, isLoading } = useAuth()
  const [project, setProject] = useState<SavedProject | null>(null)
  const [error, setError] = useState("")
  const [savedNotice, setSavedNotice] = useState(false)

  useEffect(() => {
    if (isLoading) return
    if (!isLoggedIn) {
      router.replace(`/signin?redirect=${encodeURIComponent(`/projects/${id}`)}`)
      return
    }
    const request = new AbortController()
    setProject(null)
    setError("")
    setSavedNotice(new URLSearchParams(window.location.search).get("saved") === "1")
    projectsApi.open(id, request.signal).then(({ project: saved }) => {
      if (request.signal.aborted) return
      if (!Object.hasOwn(CHART_PALETTES, saved.snapshot.palette)) {
        setError("The saved report has an invalid chart palette.")
        return
      }
      setProject(saved)
    }).catch((failure) => {
      if (!request.signal.aborted) setError(failure.message || "Could not open the saved project.")
    })
    return () => request.abort()
  }, [id, isLoading, isLoggedIn, router])

  const snapshot = project?.snapshot
  return (
    <div className="flex h-dvh w-full overflow-hidden bg-white dark:bg-[#181a20]">
      <AppSidebar />
      <main className="flex min-w-0 flex-1 flex-col overflow-y-auto">
        <div className="flex-1 px-4 py-6 sm:px-8">
          {error ? (
            <div role="alert" className="space-y-3 text-sm text-rose-700 dark:text-rose-300">
              <p>{error}</p>
              <Link href="/projects" className="font-semibold underline">Back to My Projects</Link>
            </div>
          ) : snapshot && project?.id === id.toLowerCase() && isLoggedIn ? (
            <>
              <h1 className="mb-4 wrap-anywhere text-xl font-bold text-slate-800 dark:text-zinc-100">{project.name}</h1>
              <StoryDashboard key={id} projectId={id} restored={snapshot} savedNotice={savedNotice}
                datasetMeta={snapshot.dataset} confirmedColumns={snapshot.columns} selectedGoals={snapshot.goals}
                analysisTypeId={snapshot.analysisType} selectedChartId={snapshot.chartId}
                onBack={() => router.push("/projects")} onNewProject={() => router.push("/upload")} />
            </>
          ) : <p role="status" className="text-sm text-slate-600 dark:text-zinc-300">Opening saved project...</p>}
        </div>
        <AppFooter className="w-full" />
      </main>
    </div>
  )
}
