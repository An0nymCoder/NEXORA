import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

export async function POST(
  request: Request,
  { params }: { params: Promise<{ id: string; stepId: string }> },
) {
  const { id, stepId } = await params;
  const safeId = safePathSegment(id);
  const safeStepId = safePathSegment(stepId);
  if (!safeId || !safeStepId) {
    return NextResponse.json({ detail: "Identifiant invalide." }, { status: 400 });
  }
  return proxyToBackend({
    request,
    endpoint: `/workflows/${safeId}/steps/${safeStepId}/transition`,
    method: "POST",
    fallbackDetail: "Transition de préparation impossible.",
  });
}
