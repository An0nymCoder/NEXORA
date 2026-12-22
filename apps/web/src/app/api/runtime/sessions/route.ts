import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/runtime/sessions",
    method: "GET",
    forwardQuery: true,
    fallbackDetail: "Impossible de charger les sessions runtime.",
  });
}
