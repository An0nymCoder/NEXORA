import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

export async function GET(
  request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) {
    return NextResponse.json({ detail: "Identifiant d'agent invalide." }, { status: 400 });
  }
  return proxyToBackend({
    request,
    endpoint: `/virtual-office/agents/${safeId}/messages`,
    method: "GET",
    fallbackDetail: "Impossible de charger la discussion avec cet agent.",
  });
}

export async function POST(
  request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) {
    return NextResponse.json({ detail: "Identifiant d'agent invalide." }, { status: 400 });
  }
  return proxyToBackend({
    request,
    endpoint: `/virtual-office/agents/${safeId}/messages`,
    method: "POST",
    timeoutMs: 120_000,
    fallbackDetail: "Impossible d'envoyer le message à cet agent.",
  });
}
