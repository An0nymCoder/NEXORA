import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/missions",
    forwardQuery: true,
    fallbackDetail: "Erreur serveur.",
  });
}

export async function POST(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/missions",
    method: "POST",
    successStatus: 201,
    fallbackDetail: "Création impossible.",
  });
}
