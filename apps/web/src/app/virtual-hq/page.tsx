import { redirect } from "next/navigation";

import { VirtualHqView } from "@/components/virtual-hq/VirtualHqView";
import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";
import { cookies } from "next/headers";

export default async function VirtualHqPage() {
  const cookieStore = await cookies();
  const token = cookieStore.get(SESSION_COOKIE_NAME)?.value;
  if (!token) redirect("/login?next=/virtual-hq");

  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) redirect("/api/auth/clear?next=/virtual-hq");

  return <VirtualHqView userEmail={session.data.user.email} />;
}
