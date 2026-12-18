import { NextResponse } from "next/server";

import { fetchFromBackend } from "@/lib/server-api";
import type { HealthResponse } from "@/lib/types";

export async function GET() {
  const res = await fetchFromBackend<HealthResponse>("/health");
  if (!res.data) {
    return NextResponse.json(
      {
        status: "degraded",
        service: "NEXORA",
        environment: "unknown",
        dependencies: {
          postgresql: { status: "down", latency_ms: null, detail: "Backend inaccessible" },
          redis: { status: "down", latency_ms: null, detail: "Backend inaccessible" },
        },
      } satisfies HealthResponse,
      { status: 503 },
    );
  }
  return NextResponse.json(res.data, { status: res.status });
}
