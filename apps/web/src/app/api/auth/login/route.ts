import { NextResponse } from "next/server";

import { setSessionCookie } from "@/lib/bff";
import { fetchFromBackend } from "@/lib/server-api";

interface BackendLoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: unknown;
}

export async function POST(request: Request) {
  let body: { email?: unknown; password?: unknown } | null = null;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Corps JSON invalide." }, { status: 400 });
  }
  if (!body || typeof body.email !== "string" || typeof body.password !== "string") {
    return NextResponse.json({ detail: "Email et mot de passe requis." }, { status: 400 });
  }

  const res = await fetchFromBackend<BackendLoginResponse>("/auth/login", {
    method: "POST",
    body: { email: body.email, password: body.password },
  });

  if (!res.ok || !res.data?.access_token) {
    return NextResponse.json(
      { detail: res.detail ?? "Identifiants invalides." },
      { status: res.status || 401 },
    );
  }

  const response = NextResponse.json({ user: res.data.user }, { status: 200 });
  setSessionCookie(response, res.data.access_token, res.data.expires_in, request);
  return response;
}
