import { NextResponse } from "next/server";

import { proxyToBackend, safePathSegment } from "@/lib/bff";

interface RouteParams {
  params: Promise<{ id: string }>;
}

export async function GET(request: Request, { params }: RouteParams) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) return NextResponse.json({ detail: "Identifiant invalide." }, { status: 400 });
  return proxyToBackend({
    request,
    endpoint: `/departments/${safeId}`,
    fallbackDetail: "Département introuvable.",
  });
}

export async function PATCH(request: Request, { params }: RouteParams) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) return NextResponse.json({ detail: "Identifiant invalide." }, { status: 400 });
  return proxyToBackend({
    request,
    endpoint: `/departments/${safeId}`,
    method: "PATCH",
    fallbackDetail: "Échec de mise à jour du département.",
  });
}

export async function DELETE(request: Request, { params }: RouteParams) {
  const { id } = await params;
  const safeId = safePathSegment(id);
  if (!safeId) return NextResponse.json({ detail: "Identifiant invalide." }, { status: 400 });
  return proxyToBackend({
    request,
    endpoint: `/departments/${safeId}`,
    method: "DELETE",
    successStatus: 204,
    fallbackDetail: "Suppression refusée.",
  });
}
