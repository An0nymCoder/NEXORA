import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";

export async function POST() {
  const token = await getSessionToken();
  if (token) {
    await fetchFromBackend("/auth/logout", { method: "POST", token });
  }

  const response = NextResponse.json({ status: "logged_out" }, { status: 200 });
  response.cookies.delete(SESSION_COOKIE_NAME);
  return response;
}
