import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/conversations",
    fallbackDetail: "Erreur serveur.",
  });
}

export async function POST(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/conversations",
    method: "POST",
    successStatus: 201,
    fallbackDetail: "Création impossible.",
  });
}
