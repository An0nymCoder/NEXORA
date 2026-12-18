import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuditLogListResponse } from "@/lib/types";

export async function GET(request: Request) {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  }

  const url = new URL(request.url);
  const query = url.searchParams.toString();
  const endpoint = query ? `/audit-logs?${query}` : "/audit-logs";

  const res = await fetchFromBackend<AuditLogListResponse>(endpoint, { token });
  if (!res.ok || !res.data) {
    const response = NextResponse.json(
      { detail: res.detail ?? "Impossible de consulter les journaux d'audit." },
      { status: res.status || 503 },
    );
    if (res.status === 401) {
      response.cookies.delete(SESSION_COOKIE_NAME);
    }
    return response;
  }

  return NextResponse.json(res.data, { status: 200 });
}
