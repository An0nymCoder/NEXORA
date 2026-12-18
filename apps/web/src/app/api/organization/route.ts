import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { OrganizationSummary } from "@/lib/types";

export async function PATCH(request: Request) {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  }

  const body = await request.json().catch(() => null);
  const res = await fetchFromBackend<OrganizationSummary>("/organization", {
    method: "PATCH",
    token,
    body,
  });

  if (!res.ok || !res.data) {
    const response = NextResponse.json(
      { detail: res.detail ?? "Erreur lors de la mise à jour de l'organisation." },
      { status: res.status || 500 },
    );
    if (res.status === 401) {
      response.cookies.delete(SESSION_COOKIE_NAME);
    }
    return response;
  }

  return NextResponse.json(res.data, { status: 200 });
}
