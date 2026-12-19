import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";

const PROTECTED_PREFIXES = [
  "/dashboard",
  "/profile",
  "/organization",
  "/departments",
  "/agents",
  "/audit",
  "/awa",
  "/missions",
  "/supervision",
  "/collaboration",
  "/workflows",
  "/governance",
  "/skills",
];

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const hasSession = Boolean(request.cookies.get(SESSION_COOKIE_NAME)?.value?.trim());

  const isProtected =
    pathname === "/" ||
    PROTECTED_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));

  if (isProtected && !hasSession) {
    const loginUrl = new URL("/login", request.url);
    if (pathname !== "/") {
      loginUrl.searchParams.set("next", pathname);
    }
    return NextResponse.redirect(loginUrl);
  }

  if (pathname === "/login" && hasSession) {
    return NextResponse.redirect(new URL("/dashboard", request.url));
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    "/",
    "/login",
    "/dashboard/:path*",
    "/profile/:path*",
    "/organization/:path*",
    "/departments/:path*",
    "/agents/:path*",
    "/audit/:path*",
    "/awa/:path*",
    "/missions/:path*",
    "/supervision/:path*",
    "/collaboration/:path*",
    "/workflows/:path*",
    "/governance/:path*",
    "/skills/:path*",
  ],
};
