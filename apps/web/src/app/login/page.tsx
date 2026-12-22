import { redirect } from "next/navigation";

import { LoginForm } from "@/components/LoginForm";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

interface LoginPageProps {
  searchParams: Promise<{ next?: string }>;
}

export default async function LoginPage({ searchParams }: LoginPageProps) {
  const token = await getSessionToken();
  if (token) {
    const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
    if (session.ok) {
      redirect("/virtual-hq");
    }
  }

  const params = await searchParams;
  const nextPath = typeof params.next === "string" ? params.next : "/virtual-hq";

  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-12">
      <LoginForm nextPath={nextPath} />
    </main>
  );
}
