import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

const ALLOWED_DRAFT_ACTIONS = new Set(["approve", "reject"]);

export async function POST(
  request: Request,
  { params }: { params: Promise<{ id: string; action: string }> },
) {
  const { id, action } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) return NextResponse.json({ detail: "Identifiant invalide." }, { status: 400 });
  if (!ALLOWED_DRAFT_ACTIONS.has(action)) {
    return NextResponse.json({ detail: "Action non autorisée." }, { status: 400 });
  }
  return proxyToBackend({
    request,
    endpoint: `/awa/drafts/${safeId}/${action}`,
    method: "POST",
    fallbackDetail: "Opération refusée.",
  });
}
