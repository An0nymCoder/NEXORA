import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/agents",
    forwardQuery: true,
    fallbackDetail: "Impossible de charger les agents.",
  });
}
