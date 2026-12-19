import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";

export async function POST(
  request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const token = await getSessionToken();
  if (!token) return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  const { id } = await params;
  const body = await request.json().catch(() => null);
  const res = await fetchFromBackend(`/awa/conversations/${id}/messages`, {
    method: "POST",
    token,
    body,
  });
  if (!res.ok || !res.data) {
    const r = NextResponse.json(
      { detail: res.detail ?? "Erreur lors de l'échange avec Awa." },
      { status: res.status || 500 },
    );
    if (res.status === 401) r.cookies.delete(SESSION_COOKIE_NAME);
    return r;
  }
  return NextResponse.json(res.data, { status: 200 });
}
