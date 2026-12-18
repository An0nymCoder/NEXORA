import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AgentSummary } from "@/lib/types";

interface RouteParams {
  params: Promise<{ id: string }>;
}

export async function GET(_request: Request, { params }: RouteParams) {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  }
  const { id } = await params;
  const res = await fetchFromBackend<AgentSummary>(`/agents/${id}`, { token });
  if (!res.ok || !res.data) {
    const response = NextResponse.json(
      { detail: res.detail ?? "Agent introuvable." },
      { status: res.status || 500 },
    );
    if (res.status === 401) {
      response.cookies.delete(SESSION_COOKIE_NAME);
    }
    return response;
  }
  return NextResponse.json(res.data, { status: 200 });
}

export async function PATCH(request: Request, { params }: RouteParams) {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  }
  const { id } = await params;
  const body = await request.json().catch(() => null);
  const res = await fetchFromBackend<AgentSummary>(`/agents/${id}`, {
    method: "PATCH",
    token,
    body,
  });
  if (!res.ok || !res.data) {
    const response = NextResponse.json(
      { detail: res.detail ?? "Échec de mise à jour de l'agent." },
      { status: res.status || 500 },
    );
    if (res.status === 401) {
      response.cookies.delete(SESSION_COOKIE_NAME);
    }
    return response;
  }
  return NextResponse.json(res.data, { status: 200 });
}
