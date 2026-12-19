import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";

export async function GET() {
  const token = await getSessionToken();
  if (!token) return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  const res = await fetchFromBackend("/runtime/status", { token });
  if (!res.ok || !res.data) {
    const r = NextResponse.json(
      { detail: res.detail ?? "Impossible de lire le statut runtime." },
      { status: res.status || 503 },
    );
    if (res.status === 401) r.cookies.delete(SESSION_COOKIE_NAME);
    return r;
  }
  return NextResponse.json(res.data, { status: 200 });
}
