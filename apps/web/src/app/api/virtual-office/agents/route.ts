import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/virtual-office/agents",
    method: "GET",
    forwardQuery: true,
    fallbackDetail: "Impossible de charger les agents du siège virtuel.",
  });
}
