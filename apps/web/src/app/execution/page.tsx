import { redirect } from "next/navigation";

import { ExecutionConsoleView } from "@/components/ExecutionConsoleView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function ExecutionPage() {
  const token = await getSessionToken();
  if (!token) redirect("/login?next=/execution");

  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) redirect("/api/auth/clear?next=/execution");

  return <ExecutionConsoleView userEmail={session.data.user.email} />;
}
