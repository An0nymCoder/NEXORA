import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { OrganizationOverviewResponse } from "@/lib/types";

export async function GET() {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  }

  const res = await fetchFromBackend<OrganizationOverviewResponse>("/organization/overview", {
    token,
  });
  if (!res.ok || !res.data) {
    const response = NextResponse.json(
      { detail: res.detail ?? "Impossible de charger l'organisation." },
      { status: res.status || 503 },
    );
    if (res.status === 401) {
      response.cookies.delete(SESSION_COOKIE_NAME);
    }
    return response;
  }

  return NextResponse.json(res.data, { status: 200 });
}
