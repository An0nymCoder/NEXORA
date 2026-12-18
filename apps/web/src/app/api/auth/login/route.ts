import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend } from "@/lib/server-api";

interface BackendLoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: unknown;
}

export async function POST(request: Request) {
  const body = await request.json().catch(() => null);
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

  const isHttps =
    request.headers.get("x-forwarded-proto") === "https" || request.url.startsWith("https://");

  const response = NextResponse.json({ user: res.data.user }, { status: 200 });
  response.cookies.set({
    name: SESSION_COOKIE_NAME,
    value: res.data.access_token,
    httpOnly: true,
    sameSite: "lax",
    secure: isHttps,
    path: "/",
    maxAge: res.data.expires_in,
  });
  return response;
}
