import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

export async function POST(
  request: Request,
  { params }: { params: Promise<{ outboxId: string }> },
) {
  const { outboxId } = await params;
  const safeId = safePathSegment(outboxId);
  if (!safeId) {
    return NextResponse.json({ detail: "Identifiant outbox invalide." }, { status: 400 });
  }
  return proxyToBackend({
    request,
    endpoint: `/events/outbox/${safeId}/requeue`,
    method: "POST",
    fallbackDetail: "Impossible de remettre l'événement en file d'attente.",
  });
}
