import { redirect } from "next/navigation";

import { SupervisionView } from "@/components/SupervisionView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function SupervisionPage() {
  const token = await getSessionToken();
  if (!token) redirect("/login?next=/supervision");
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) redirect("/api/auth/clear?next=/supervision");
  return <SupervisionView userEmail={session.data.user.email} />;
}
