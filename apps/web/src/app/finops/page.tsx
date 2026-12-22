import { redirect } from "next/navigation";

import { FinOpsView } from "@/components/FinOpsView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function FinOpsPage() {
  const token = await getSessionToken();
  if (!token) redirect("/login?next=/finops");

  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) redirect("/api/auth/clear?next=/finops");

  return <FinOpsView userEmail={session.data.user.email} />;
}
