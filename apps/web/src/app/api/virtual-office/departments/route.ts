import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/virtual-office/departments",
    method: "GET",
    forwardQuery: true,
    fallbackDetail: "Impossible de charger les départements du siège virtuel.",
  });
}
