import { NextResponse } from "next/server";

import { clearSessionCookie } from "@/lib/bff";
import { getBackendApiBaseUrl } from "@/lib/env";
import { getSessionToken } from "@/lib/server-api";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function GET(request: Request) {
  const token = await getSessionToken();
  if (!token) {
    return NextResponse.json({ detail: "Non authentifié." }, { status: 401 });
  }

  const url = new URL(request.url);
  const lastEventIdParam = url.searchParams.get("last_event_id");
  const lastEventIdHeader = request.headers.get("last-event-id");
  const backendUrl = new URL(`${getBackendApiBaseUrl()}/events/stream`);
  if (lastEventIdParam && /^\d+$/.test(lastEventIdParam)) {
    backendUrl.searchParams.set("last_event_id", lastEventIdParam);
  }

  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    Accept: "text/event-stream",
  };
  if (lastEventIdHeader && /^\d+$/.test(lastEventIdHeader.trim())) {
    headers["Last-Event-ID"] = lastEventIdHeader.trim();
  }

  const upstreamController = new AbortController();
  const abortUpstream = () => upstreamController.abort();
  request.signal.addEventListener("abort", abortUpstream, { once: true });

  try {
    const upstream = await fetch(backendUrl.toString(), {
      method: "GET",
      headers,
      signal: upstreamController.signal,
      cache: "no-store",
    });

    if (!upstream.ok || !upstream.body) {
      request.signal.removeEventListener("abort", abortUpstream);
      const response = NextResponse.json(
        { detail: "Flux temps réel indisponible." },
        { status: upstream.status || 503 },
      );
      if (upstream.status === 401) {
        clearSessionCookie(response, request);
      }
      return response;
    }

    const reader = upstream.body.getReader();
    const cancelReader = () => {
      void reader.cancel().catch(() => undefined);
    };
    request.signal.addEventListener("abort", cancelReader, { once: true });

    const stream = new ReadableStream<Uint8Array>({
      async pull(controller) {
        try {
          const { done, value } = await reader.read();
          if (done) {
            request.signal.removeEventListener("abort", cancelReader);
            request.signal.removeEventListener("abort", abortUpstream);
            controller.close();
            return;
          }
          controller.enqueue(value);
        } catch {
          request.signal.removeEventListener("abort", cancelReader);
          request.signal.removeEventListener("abort", abortUpstream);
          try {
            controller.close();
          } catch {
            // Stream already closed.
          }
        }
      },
      cancel() {
        request.signal.removeEventListener("abort", cancelReader);
        request.signal.removeEventListener("abort", abortUpstream);
        void reader.cancel().catch(() => undefined);
        upstreamController.abort();
      },
    });

    return new Response(stream, {
      status: 200,
      headers: {
        "Content-Type": "text/event-stream; charset=utf-8",
        "Cache-Control": "no-cache, no-transform",
        Connection: "keep-alive",
        "X-Accel-Buffering": "no",
      },
    });
  } catch {
    request.signal.removeEventListener("abort", abortUpstream);
    return NextResponse.json({ detail: "Flux temps réel inaccessible." }, { status: 503 });
  }
}
