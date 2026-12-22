import { NextResponse } from "next/server";

import { clearSessionCookie, sanitizeNextPath } from "@/lib/bff";

export async function GET(request: Request) {
  const url = new URL(request.url);
  const safeNext = sanitizeNextPath(url.searchParams.get("next"), "/dashboard");
  const loginUrl = new URL("/login", request.url);
  if (safeNext && safeNext !== "/dashboard") {
    loginUrl.searchParams.set("next", safeNext);
  } else if (url.searchParams.has("next")) {
    loginUrl.searchParams.set("next", safeNext);
  }

  const response = NextResponse.redirect(loginUrl);
  clearSessionCookie(response, request);
  return response;
}
