import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/execution/storage/status",
    method: "GET",
    fallbackDetail: "Impossible de charger l'état du stockage NexoraDoc.",
  });
}
