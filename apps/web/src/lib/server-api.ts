import { cookies } from "next/headers";

import { getBackendApiBaseUrl, SESSION_COOKIE_NAME } from "@/lib/env";

export async function getSessionToken(): Promise<string | null> {
  const cookieStore = await cookies();
  const token = cookieStore.get(SESSION_COOKIE_NAME)?.value;
  return token && token.trim().length > 0 ? token : null;
}

function extractBackendDetail(data: unknown, status: number): string {
  if (data && typeof data === "object" && "detail" in data) {
    const detail = (data as { detail: unknown }).detail;
    if (typeof detail === "string" && detail.trim().length > 0) {
      return detail;
    }
    if (Array.isArray(detail) && detail.length > 0) {
      const parts = detail
        .map((item) => {
          if (typeof item === "string") return item;
          if (item && typeof item === "object") {
            const loc = Array.isArray((item as { loc?: unknown }).loc)
              ? (item as { loc: unknown[] }).loc
                  .filter((p) => p !== "body")
                  .map(String)
                  .join(".")
              : "";
            const msg =
              typeof (item as { msg?: unknown }).msg === "string"
                ? (item as { msg: string }).msg
                : "valeur invalide";
            return loc ? `${loc} (${msg})` : msg;
          }
          return null;
        })
        .filter((v): v is string => Boolean(v));
      if (parts.length > 0) {
        return status === 422 ? `Données invalides : ${parts.join(", ")}.` : parts.join(", ");
      }
    }
  }
  return "Erreur backend.";
}

export async function fetchFromBackend<T>(
  endpoint: string,
  options: { token?: string | null; method?: string; body?: unknown; timeoutMs?: number } = {},
): Promise<{ status: number; ok: boolean; data: T | null; detail?: string }> {
  const baseUrl = getBackendApiBaseUrl();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }

  const controller = new AbortController();
  const timeoutMs = options.timeoutMs ?? 10000;
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(`${baseUrl}${endpoint}`, {
      method: options.method ?? "GET",
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: controller.signal,
      cache: "no-store",
    });

    if (response.status === 204) {
      return { status: 204, ok: true, data: null };
    }

    const data = await response.json().catch(() => null);
    if (!response.ok) {
      return {
        status: response.status,
        ok: false,
        data: data as T | null,
        detail: extractBackendDetail(data, response.status),
      };
    }
    return { status: response.status, ok: true, data: data as T };
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") {
      return {
        status: 504,
        ok: false,
        data: null,
        detail: "Délai d'attente dépassé auprès du backend.",
      };
    }
    return {
      status: 503,
      ok: false,
      data: null,
      detail: "Backend FastAPI indisponible.",
    };
  } finally {
    clearTimeout(timer);
  }
}
