import { NextResponse } from "next/server";

import { SESSION_COOKIE_NAME } from "@/lib/env";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";

interface ProxyOptions {
  request?: Request;
  endpoint: string;
  method?: string;
  body?: unknown;
  successStatus?: number;
  fallbackDetail?: string;
  forwardQuery?: boolean;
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
    body = await options.request.json().catch(() => null);
  }

  const fetchOptions: { token: string; method: string; body?: unknown } = { token, method };
  if (body !== undefined) fetchOptions.body = body;

  const res = await fetchFromBackend(endpoint, fetchOptions);
  if (!res.ok || res.data === null) {
    const response = NextResponse.json(
      { detail: res.detail ?? options.fallbackDetail ?? "Erreur serveur." },
      { status: res.status || 503 },
    );
    if (res.status === 401) response.cookies.delete(SESSION_COOKIE_NAME);
    return response;
  }
  return NextResponse.json(res.data, { status: options.successStatus ?? 200 });
}
