"use client";

import { useRouter } from "next/navigation";
import { AuthView } from "@/components/auth-view";

export default function SignInPage() {
  const router = useRouter();

  return <AuthView openLogin onSuccess={(role) => {
    const destination = new URLSearchParams(window.location.search).get("redirect") ?? "";
    const allowed = /^\/(?:upload|settings|projects(?:\/[\da-f-]{36})?)$/i.test(destination);
    router.replace(allowed ? destination : (role === "admin" || role === "super_admin") ? "/admin" : "/upload");
  }} />;
}
