import { redirect } from "next/navigation";

import { DashboardView } from "@/components/DashboardView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function DashboardPage() {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login?next=/dashboard");
  }

  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) {
    redirect("/api/auth/clear?next=/dashboard");
  }

  return <DashboardView userEmail={session.data.user.email} />;
}
