import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

export async function GET() {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  }

  const res = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!res.ok || !res.data) {
    const response = NextResponse.json(
      { detail: res.detail ?? "Session invalide ou expirée." },
      { status: res.status || 401 },
    );
    if (res.status === 401) {
      response.cookies.delete(SESSION_COOKIE_NAME);
    }
    return response;
  }

  return NextResponse.json(res.data, { status: 200 });
}
