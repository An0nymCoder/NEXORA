import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";

const ALLOWED_SKILL_ACTIONS = new Set([
  "analyze",
  "submit-review",
  "approve",
  "reject",
  "disable",
  "reactivate",
]);

export async function POST(
  request: Request,
  { params }: { params: Promise<{ id: string; action: string }> },
) {
  const token = await getSessionToken();
  if (!token) return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });

  const { id, action } = await params;
  if (!ALLOWED_SKILL_ACTIONS.has(action)) {
    return NextResponse.json({ detail: "Action non autorisée." }, { status: 400 });
  }

  const body = action === "analyze" ? undefined : await request.json().catch(() => null);
  const res = await fetchFromBackend(`/skills/${id}/${action}`, {
    method: "POST",
    token,
    body,
  });
  if (!res.ok || !res.data) {
    const r = NextResponse.json(
      { detail: res.detail ?? "Opération impossible." },
      { status: res.status || 500 },
    );
    if (res.status === 401) r.cookies.delete(SESSION_COOKIE_NAME);
    return r;
  }
  return NextResponse.json(res.data, { status: 200 });
}
