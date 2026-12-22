import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

export async function GET(
  request: Request,
  { params }: { params: Promise<{ missionId: string }> },
) {
  const { missionId } = await params;
  const safeId = safePathSegment(missionId);
  if (!safeId) return NextResponse.json({ detail: "Identifiant invalide." }, { status: 400 });
  return proxyToBackend({
    request,
    endpoint: `/assignments/missions/${safeId}/history`,
    fallbackDetail: "Historique d'attribution indisponible.",
  });
}
