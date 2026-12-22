import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/events/outbox/pending",
    method: "GET",
    forwardQuery: true,
    fallbackDetail: "Impossible de charger les entrées de la file d'événements.",
  });
}
