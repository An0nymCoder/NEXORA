import { redirect } from "next/navigation";

import { AgentDetailView } from "@/components/AgentDetailView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

interface AgentPageProps {
  params: Promise<{ id: string }>;
}

export default async function AgentPage({ params }: AgentPageProps) {
  const { id } = await params;
  const token = await getSessionToken();
  if (!token) {
    redirect(`/login?next=/agents/${id}`);
  }
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) {
    redirect(`/api/auth/clear?next=${encodeURIComponent(`/agents/${id}`)}`);
  }
  return <AgentDetailView agentId={id} userEmail={session.data.user.email} />;
}
