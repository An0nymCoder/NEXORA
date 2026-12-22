import { redirect } from "next/navigation";

import { CollaborationView } from "@/components/CollaborationView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function CollaborationPage() {
  const token = await getSessionToken();
  if (!token) redirect("/login?next=/collaboration");
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) redirect("/api/auth/clear?next=/collaboration");
  return <CollaborationView userEmail={session.data.user.email} />;
}
