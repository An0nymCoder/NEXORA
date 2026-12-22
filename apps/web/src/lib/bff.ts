import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";

const UUID_REGEX = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const SAFE_SEGMENT_REGEX = /^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$/;

export function isUuid(value: string): boolean {
  return UUID_REGEX.test(value);
}

/**
 * Validate and encode a dynamic route segment (UUID or safe slug).
 * Rejects path traversal (`..`), slashes, backslashes, `%`, whitespace, and control chars.
 */
export function safePathSegment(value: string): string | null {
  if (typeof value !== "string" || value.length === 0 || value.length > 128) {
    return null;
  }
  if (
    value.includes("..") ||
    value.includes("/") ||
    value.includes("\\") ||
    value.includes("%") ||
    /\s/.test(value) ||
    !SAFE_SEGMENT_REGEX.test(value)
  ) {
    return null;
  }
  return encodeURIComponent(value);
}

export function isHttpsRequest(request: Request): boolean {
  const forwardedProto = request.headers.get("x-forwarded-proto");
  if (forwardedProto) {
    const firstProto = forwardedProto.split(",")[0]?.trim().toLowerCase();
    if (firstProto) {
      return firstProto === "https";
    }
  }
  return request.url.startsWith("https://");
}

export function setSessionCookie(
  response: NextResponse,
  token: string,
  maxAgeSeconds: number,
  request: Request,
): void {
  response.cookies.set({
    name: SESSION_COOKIE_NAME,
    value: token,
    httpOnly: true,
    sameSite: "lax",
    secure: isHttpsRequest(request),
    path: "/",
    maxAge: maxAgeSeconds,
  });
}

export function clearSessionCookie(response: NextResponse, request?: Request): void {
  response.cookies.set({
    name: SESSION_COOKIE_NAME,
    value: "",
    httpOnly: true,
    sameSite: "lax",
    path: "/",
    maxAge: 0,
    ...(request ? { secure: isHttpsRequest(request) } : {}),
  });
}

export function sanitizeNextPath(raw: string | null | undefined, fallback = "/dashboard"): string {
  if (!raw || typeof raw !== "string") return fallback;
  const trimmed = raw.trim();
  if (!trimmed.startsWith("/")) return fallback;
  if (trimmed.startsWith("//") || trimmed.startsWith("/\\")) return fallback;
  if (/[\x00-\x1f\x7f\\]/.test(trimmed)) return fallback;
  if (trimmed.includes("://")) return fallback;
  return trimmed;
}

interface ProxyOptions {
  request?: Request;
  endpoint: string;
  method?: string;
  body?: unknown;
  successStatus?: number;
  fallbackDetail?: string;
  forwardQuery?: boolean;
  timeoutMs?: number;
}

/** Forward a same-origin browser request to FastAPI using the secure session cookie. */
export async function proxyToBackend(options: ProxyOptions): Promise<NextResponse> {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  }

  let endpoint = options.endpoint;
  if (options.forwardQuery && options.request) {
    const query = new URL(options.request.url).searchParams.toString();
    if (query) endpoint = `${endpoint}?${query}`;
  }

  const method = (options.method ?? "GET").toUpperCase();
  let body = options.body;
  if (body === undefined && options.request && method !== "GET" && method !== "HEAD") {
    const raw = await options.request.text().catch(() => "");
    if (raw.trim().length > 0) {
      try {
        body = JSON.parse(raw);
      } catch {
        return NextResponse.json({ detail: "Corps JSON invalide." }, { status: 400 });
      }
    }
  }

  const fetchOptions: { token: string; method: string; body?: unknown; timeoutMs?: number } = {
    token,
    method,
    timeoutMs: options.timeoutMs,
  };
  if (body !== undefined) fetchOptions.body = body;

  const res = await fetchFromBackend(endpoint, fetchOptions);
  if (res.ok && res.status === 204) {
    return new NextResponse(null, { status: 204 });
  }
  if (!res.ok || res.data === null) {
    const response = NextResponse.json(
      { detail: res.detail ?? options.fallbackDetail ?? "Erreur serveur." },
      { status: res.status || 503 },
    );
    if (res.status === 401) {
      clearSessionCookie(response, options.request);
    }
    return response;
  }
  return NextResponse.json(res.data, { status: options.successStatus ?? 200 });
}
