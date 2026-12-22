import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";

const PROTECTED_PREFIXES = [
  "/dashboard",
  "/virtual-hq",
  "/profile",
  "/organization",
  "/departments",
  "/agents",
  "/audit",
  "/awa",
  "/missions",
  "/execution",
  "/finops",
  "/supervision",
  "/collaboration",
  "/workflows",
  "/governance",
  "/skills",
] as const;

function isProtectedPath(pathname: string): boolean {
  return (
    pathname === "/" ||
    PROTECTED_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`))
  );
}

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const hasSession = Boolean(request.cookies.get(SESSION_COOKIE_NAME)?.value?.trim());

  if (isProtectedPath(pathname) && !hasSession) {
    const loginUrl = new URL("/login", request.url);
    if (pathname !== "/") {
      loginUrl.searchParams.set("next", pathname);
    }
    return NextResponse.redirect(loginUrl);
  }

  // Do NOT blindly redirect /login -> /dashboard purely on a non-empty cookie.
  // src/app/login/page.tsx validates the session against /auth/me before redirecting,
  // avoiding ERR_TOO_MANY_REDIRECTS when a stale or revoked cookie is present.
  return NextResponse.next();
}

export const config = {
  matcher: [
    "/",
    "/login",
    "/dashboard/:path*",
    "/virtual-hq/:path*",
    "/profile/:path*",
    "/organization/:path*",
    "/departments/:path*",
    "/agents/:path*",
    "/audit/:path*",
    "/awa/:path*",
    "/missions/:path*",
    "/execution/:path*",
    "/finops/:path*",
    "/supervision/:path*",
    "/collaboration/:path*",
    "/workflows/:path*",
    "/governance/:path*",
    "/skills/:path*",
  ],
};
