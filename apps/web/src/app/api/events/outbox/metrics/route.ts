import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/events/outbox/metrics",
    method: "GET",
    fallbackDetail: "Impossible de lire les métriques de la file d'événements.",
  });
}
