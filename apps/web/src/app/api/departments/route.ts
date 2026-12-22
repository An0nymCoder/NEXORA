import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/departments",
    fallbackDetail: "Impossible de charger les départements.",
  });
}
