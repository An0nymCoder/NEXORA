import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/virtual-office/rooms",
    method: "GET",
    forwardQuery: true,
    fallbackDetail: "Impossible de charger les salles du siège virtuel.",
  });
}
