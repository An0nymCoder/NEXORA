import { cookies } from "next/headers";

import { getBackendApiBaseUrl, SESSION_COOKIE_NAME } from "@/lib/env";

export async function getSessionToken(): Promise<string | null> {
  const cookieStore = await cookies();
  const token = cookieStore.get(SESSION_COOKIE_NAME)?.value;
  return token && token.trim().length > 0 ? token : null;
}

export async function fetchFromBackend<T>(
  endpoint: string,
  options: { token?: string | null; method?: string; body?: unknown } = {},
): Promise<{ status: number; ok: boolean; data: T | null; detail?: string }> {
  const baseUrl = getBackendApiBaseUrl();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }

  try {
    const response = await fetch(`${baseUrl}${endpoint}`, {
      method: options.method ?? "GET",
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      cache: "no-store",
    });

    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail =
        data && typeof data === "object" && "detail" in data && typeof data.detail === "string"
          ? data.detail
          : "Erreur backend.";
      return { status: response.status, ok: false, data: data as T | null, detail };
    }
    return { status: response.status, ok: true, data: data as T };
  } catch {
    return {
      status: 503,
      ok: false,
      data: null,
      detail: "Backend FastAPI indisponible.",
    };
  }
}
