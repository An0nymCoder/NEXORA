import { proxyToBackend } from "@/lib/bff";

export async function GET() {
  return proxyToBackend({
    endpoint: "/supervision/agents",
    fallbackDetail: "État des agents indisponible.",
  });
}
