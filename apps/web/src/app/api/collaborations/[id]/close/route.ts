import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

export async function POST(
  request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) {
    return NextResponse.json({ detail: "Identifiant de collaboration invalide." }, { status: 400 });
  }
  return proxyToBackend({
    request,
    endpoint: `/collaborations/${safeId}/close`,
    method: "POST",
    fallbackDetail: "Impossible de clôturer la collaboration.",
  });
}
