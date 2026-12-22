import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/organization/overview",
    fallbackDetail: "Impossible de charger l'organisation.",
  });
}
