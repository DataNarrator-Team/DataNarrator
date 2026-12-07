"use client"

import Link from "next/link"
import { useEffect, useState, type FormEvent } from "react"
import { apiRequest } from "@/lib/api"

export default function ResetPasswordPage() {
  const [token, setToken] = useState("")
  const [password, setPassword] = useState("")
  const [confirmPassword, setConfirmPassword] = useState("")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const [complete, setComplete] = useState(false)

  useEffect(() => {
    setToken(window.location.hash.slice(1))
  }, [])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError("")
    if (password !== confirmPassword) {
      setError("The passwords do not match.")
      return
    }
    setSaving(true)
    try {
      await apiRequest("/reset-password", { method: "POST", auth: false, body: { token, password } })
      window.history.replaceState(null, "", window.location.pathname)
      setComplete(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reset your password.")
    } finally {
      setSaving(false)
    }
  }

  const fieldStyle = "w-full rounded-xl border border-slate-300 bg-transparent px-3 py-2 dark:border-zinc-600"
  return (
    <main className="grid min-h-screen place-items-center bg-slate-50 p-4 text-slate-900 dark:bg-zinc-950 dark:text-white">
      <section className="w-full max-w-md space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-zinc-700 dark:bg-zinc-900">
        <h1 className="text-2xl font-bold">Reset password</h1>
        {complete ? (
          <p role="status">Password updated. You can now log in.</p>
        ) : token ? (
          <form onSubmit={submit} className="space-y-4">
            <label className="block">New password
              <input type="password" required minLength={6} maxLength={128} autoComplete="new-password"
                className={fieldStyle} value={password} onChange={(event) => setPassword(event.target.value)} />
            </label>
            <label className="block">Confirm password
              <input type="password" required minLength={6} maxLength={128} autoComplete="new-password"
                className={fieldStyle} value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} />
            </label>
            {error && <p role="alert" className="text-rose-700 dark:text-rose-300">{error}</p>}
            <button type="submit" disabled={saving} className="rounded-xl bg-[#4a7ff7] px-4 py-2 font-semibold text-white disabled:opacity-50">
              {saving ? "Saving…" : "Reset password"}
            </button>
          </form>
        ) : <p>Open the password reset link from your email.</p>}
        <Link href="/signin" className="inline-block text-[#4a7ff7] underline">Back to log in</Link>
      </section>
    </main>
  )
}
