import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/skills",
    forwardQuery: true,
    fallbackDetail: "Erreur serveur.",
  });
}
