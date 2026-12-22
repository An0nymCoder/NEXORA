import { proxyToBackend } from "@/lib/bff";

export async function POST(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/skills/discover",
    method: "POST",
    fallbackDetail: "Découverte impossible.",
  });
}
