import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

const ALLOWED_SKILL_ACTIONS = new Set([
  "analyze",
  "submit-review",
  "approve",
  "reject",
  "disable",
  "reactivate",
]);

export async function POST(
  request: Request,
  { params }: { params: Promise<{ id: string; action: string }> },
) {
  const { id, action } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) return NextResponse.json({ detail: "Identifiant invalide." }, { status: 400 });
  if (!ALLOWED_SKILL_ACTIONS.has(action)) {
    return NextResponse.json({ detail: "Action non autorisée." }, { status: 400 });
  }
  return proxyToBackend({
    request,
    endpoint: `/skills/${safeId}/${action}`,
    method: "POST",
    ...(action === "analyze" ? { body: undefined } : {}),
    fallbackDetail: "Opération impossible.",
  });
}
