import { redirect } from "next/navigation";

import { AwaPlannerView } from "@/components/AwaPlannerView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function AwaPlansPage() {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login?next=/awa/plans");
  }
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) {
    redirect("/api/auth/clear?next=/awa/plans");
  }
  return <AwaPlannerView userEmail={session.data.user.email} />;
}
