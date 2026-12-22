import { redirect } from "next/navigation";

import { SkillsManagerView } from "@/components/SkillsManagerView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function SkillsPage() {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login?next=/skills");
  }
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) {
    redirect("/api/auth/clear?next=/skills");
  }
  return <SkillsManagerView userEmail={session.data.user.email} />;
}
