import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ id: string }> },
) {
  const token = await getSessionToken();
  if (!token) return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  const { id } = await params;
  const res = await fetchFromBackend(`/awa/conversations/${id}`, { token });
  if (!res.ok || !res.data) {
    const r = NextResponse.json(
      { detail: res.detail ?? "Conversation introuvable." },
      { status: res.status || 404 },
    );
    if (res.status === 401) r.cookies.delete(SESSION_COOKIE_NAME);
    return r;
  }
  return NextResponse.json(res.data, { status: 200 });
}
