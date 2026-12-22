import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) return NextResponse.json({ detail: "Identifiant invalide." }, { status: 400 });
  return proxyToBackend({
    request,
    endpoint: `/awa/conversations/${safeId}`,
    fallbackDetail: "Conversation introuvable.",
  });
}
