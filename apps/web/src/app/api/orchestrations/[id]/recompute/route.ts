import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

export async function POST(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) return NextResponse.json({ detail: "Identifiant invalide." }, { status: 400 });
  return proxyToBackend({
    request,
    endpoint: `/orchestrations/${safeId}/recompute`,
    method: "POST",
    body: {},
    fallbackDetail: "Recalcul d'orchestration impossible.",
  });
}
