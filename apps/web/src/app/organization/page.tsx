import { redirect } from "next/navigation";

import { OrganizationAdminView } from "@/components/OrganizationAdminView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function OrganizationPage() {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login?next=/organization");
  }
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) {
    redirect("/api/auth/clear?next=/organization");
  }
  return <OrganizationAdminView userEmail={session.data.user.email} />;
}
