import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

export async function GET(
  request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) {
    return NextResponse.json({ detail: "Identifiant de brouillon invalide." }, { status: 400 });
  }
  return proxyToBackend({
    request,
    endpoint: `/awa/drafts/${safeId}`,
    method: "GET",
    fallbackDetail: "Brouillon introuvable.",
  });
}

export async function PATCH(
  request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) {
    return NextResponse.json({ detail: "Identifiant de brouillon invalide." }, { status: 400 });
  }
  return proxyToBackend({
    request,
    endpoint: `/awa/drafts/${safeId}`,
    method: "PATCH",
    fallbackDetail: "Impossible de modifier le brouillon.",
  });
}
