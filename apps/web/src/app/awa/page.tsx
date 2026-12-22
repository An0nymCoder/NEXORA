import { redirect } from "next/navigation";

import { AwaWorkspaceView } from "@/components/AwaWorkspaceView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function AwaPage() {
  const token = await getSessionToken();
  if (!token) redirect("/login?next=/awa");
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) redirect("/api/auth/clear?next=/awa");
  return <AwaWorkspaceView userEmail={session.data.user.email} />;
}
