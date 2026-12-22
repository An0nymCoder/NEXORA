import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

export async function POST(
  request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) {
    return NextResponse.json({ detail: "Identifiant de mission invalide." }, { status: 400 });
  }
  return proxyToBackend({
    request,
    endpoint: `/execution/missions/${safeId}/cancel-preparation`,
    method: "POST",
    fallbackDetail: "Impossible d'annuler la préparation de la mission.",
  });
}
