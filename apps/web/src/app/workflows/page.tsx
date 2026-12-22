import { redirect } from "next/navigation";

import { WorkflowsView } from "@/components/WorkflowsView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function WorkflowsPage() {
  const token = await getSessionToken();
  if (!token) redirect("/login?next=/workflows");
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) redirect("/api/auth/clear?next=/workflows");
  return <WorkflowsView userEmail={session.data.user.email} />;
}
