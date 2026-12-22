import { redirect } from "next/navigation";

import { AuditLogsView } from "@/components/AuditLogsView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function AuditPage() {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login?next=/audit");
  }
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) {
    redirect("/api/auth/clear?next=/audit");
  }
  return <AuditLogsView userEmail={session.data.user.email} />;
}
