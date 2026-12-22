import { redirect } from "next/navigation";

import { MissionsView } from "@/components/MissionsView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function MissionsPage() {
  const token = await getSessionToken();
  if (!token) redirect("/login?next=/missions");
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) redirect("/api/auth/clear?next=/missions");
  return <MissionsView userEmail={session.data.user.email} />;
}
