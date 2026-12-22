import { redirect } from "next/navigation";

import { GovernanceView } from "@/components/GovernanceView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function GovernancePage() {
  const token = await getSessionToken();
  if (!token) redirect("/login?next=/governance");
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) redirect("/api/auth/clear?next=/governance");
  return <GovernanceView userEmail={session.data.user.email} />;
}
