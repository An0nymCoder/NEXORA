import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/awa/conversations",
    fallbackDetail: "Erreur serveur.",
  });
}

export async function POST(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/awa/conversations",
    method: "POST",
    successStatus: 201,
    fallbackDetail: "Impossible de démarrer la conversation avec Awa.",
  });
}
