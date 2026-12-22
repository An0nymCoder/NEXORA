import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

export async function GET(
  request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) {
    return NextResponse.json({ detail: "Identifiant de workflow invalide." }, { status: 400 });
  }
  return proxyToBackend({
    request,
    endpoint: `/workflows/${safeId}/transitions`,
    method: "GET",
    fallbackDetail: "Impossible de charger les transitions du workflow.",
  });
}
