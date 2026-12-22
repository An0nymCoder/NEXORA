import { NextResponse } from "next/server";

import { clearSessionCookie } from "@/lib/bff";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";

export async function POST(request: Request) {
  const token = await getSessionToken();
  if (token) {
    await fetchFromBackend("/auth/logout", { method: "POST", token });
  }

  const response = NextResponse.json({ status: "logged_out" }, { status: 200 });
  clearSessionCookie(response, request);
  return response;
}
