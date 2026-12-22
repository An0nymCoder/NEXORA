import { redirect } from "next/navigation";

import { ProfileView } from "@/components/ProfileView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function ProfilePage() {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login?next=/profile");
  }

  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) {
    redirect("/api/auth/clear?next=/profile");
  }

  return <ProfileView />;
}
