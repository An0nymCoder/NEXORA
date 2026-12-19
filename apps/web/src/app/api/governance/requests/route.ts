import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/governance/requests",
    forwardQuery: true,
    fallbackDetail: "Demandes de gouvernance indisponibles.",
  });
}
