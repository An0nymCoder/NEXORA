import { redirect } from "next/navigation";

import { MissionDetailView } from "@/components/MissionDetailView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export default async function MissionDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const token = await getSessionToken();
  if (!token) redirect(`/login?next=/missions/${id}`);
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) redirect(`/api/auth/clear?next=${encodeURIComponent(`/missions/${id}`)}`);
  return <MissionDetailView missionId={id} userEmail={session.data.user.email} />;
}
