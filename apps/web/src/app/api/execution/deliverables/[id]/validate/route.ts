import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

export async function POST(
  request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) {
    return NextResponse.json({ detail: "Identifiant de livrable invalide." }, { status: 400 });
  }
  return proxyToBackend({
    request,
    endpoint: `/execution/deliverables/${safeId}/validate`,
    method: "POST",
    fallbackDetail: "Impossible de valider le livrable.",
  });
}
