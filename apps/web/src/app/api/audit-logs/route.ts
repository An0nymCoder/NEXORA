import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/audit-logs",
    forwardQuery: true,
    fallbackDetail: "Impossible de consulter les journaux d'audit.",
  });
}
