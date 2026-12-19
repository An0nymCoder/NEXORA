import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/workflows",
    forwardQuery: true,
    fallbackDetail: "Workflows indisponibles.",
  });
}
