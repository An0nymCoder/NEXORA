import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/auth/me",
    fallbackDetail: "Session invalide ou expirée.",
  });
}
