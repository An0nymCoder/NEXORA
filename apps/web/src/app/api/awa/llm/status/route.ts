import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/awa/llm/status",
    fallbackDetail: "Impossible de lire le statut budgétaire et modèle IA.",
  });
}
