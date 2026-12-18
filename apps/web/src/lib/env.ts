export const PUBLIC_CONFIG = {
  appName: process.env.NEXT_PUBLIC_APP_NAME ?? "NEXORA",
  apiBaseUrl: process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8100/api/v1",
} as const;

export const SESSION_COOKIE_NAME = "nexora_session";

export function getBackendApiBaseUrl(): string {
  return (
    process.env.NEXORA_API_INTERNAL_URL ||
    process.env.NEXT_PUBLIC_API_BASE_URL ||
    "http://127.0.0.1:8100/api/v1"
  ).replace(/\/$/, "");
}
