import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/events",
    method: "GET",
    forwardQuery: true,
    fallbackDetail: "Impossible de charger le journal d'événements.",
  });
}
