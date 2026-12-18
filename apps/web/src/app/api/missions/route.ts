import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";

export async function GET(request: Request) {
  const token = await getSessionToken();
  if (!token) return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  const query = new URL(request.url).searchParams.toString();
  const res = await fetchFromBackend(query ? `/missions?${query}` : "/missions", { token });
  if (!res.ok || !res.data) {
    const r = NextResponse.json({ detail: res.detail ?? "Erreur serveur." }, { status: res.status || 503 });
    if (res.status === 401) r.cookies.delete(SESSION_COOKIE_NAME);
    return r;
  }
  return NextResponse.json(res.data, { status: 200 });
}

export async function POST(request: Request) {
  const token = await getSessionToken();
  if (!token) return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  const body = await request.json().catch(() => null);
  const res = await fetchFromBackend("/missions", { method: "POST", token, body });
  if (!res.ok || !res.data) {
    const r = NextResponse.json({ detail: res.detail ?? "Création impossible." }, { status: res.status || 500 });
    if (res.status === 401) r.cookies.delete(SESSION_COOKIE_NAME);
    return r;
  }
  return NextResponse.json(res.data, { status: 201 });
}
