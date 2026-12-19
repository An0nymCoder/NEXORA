import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/collaborations",
    forwardQuery: true,
    fallbackDetail: "Demandes de collaboration indisponibles.",
  });
}

export async function POST(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/collaborations",
    method: "POST",
    successStatus: 201,
    fallbackDetail: "Création de la demande de collaboration impossible.",
  });
}
