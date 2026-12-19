import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/orchestrations",
    forwardQuery: true,
    fallbackDetail: "Orchestrations indisponibles.",
  });
}

export async function POST(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/orchestrations",
    method: "POST",
    fallbackDetail: "Initialisation d'orchestration impossible.",
  });
}
