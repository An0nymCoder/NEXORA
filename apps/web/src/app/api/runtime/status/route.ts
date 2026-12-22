import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/runtime/status",
    fallbackDetail: "Impossible de lire le statut du moteur d'exécution.",
  });
}
