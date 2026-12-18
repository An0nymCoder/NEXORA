import { NextResponse } from "next/server";

import { getBackendApiBaseUrl, SESSION_COOKIE_NAME } from "@/lib/env";
import { getSessionToken } from "@/lib/server-api";

export const dynamic = "force-dynamic";

export async function GET(request: Request) {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  }

  const url = new URL(request.url);
  const lastEventIdParam = url.searchParams.get("last_event_id");
  const lastEventIdHeader = request.headers.get("last-event-id");
  const backendUrl = new URL(`${getBackendApiBaseUrl()}/events/stream`);
  if (lastEventIdParam) {
    backendUrl.searchParams.set("last_event_id", lastEventIdParam);
  }

  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    Accept: "text/event-stream",
  };
  if (lastEventIdHeader) {
    headers["Last-Event-ID"] = lastEventIdHeader;
  }

  try {
    const upstream = await fetch(backendUrl.toString(), {
      method: "GET",
      headers,
      signal: request.signal,
      cache: "no-store",
    });

    if (!upstream.ok || !upstream.body) {
      const response = NextResponse.json(
        { detail: "Flux SSE indisponible." },
        { status: upstream.status || 503 },
      );
      if (upstream.status === 401) {
        response.cookies.delete(SESSION_COOKIE_NAME);
      }
      return response;
    }

    return new Response(upstream.body, {
      status: 200,
      headers: {
        "Content-Type": "text/event-stream; charset=utf-8",
        "Cache-Control": "no-cache, no-transform",
        Connection: "keep-alive",
      },
    });
  } catch {
    return NextResponse.json({ detail: "Flux SSE inaccessible." }, { status: 503 });
  }
}
