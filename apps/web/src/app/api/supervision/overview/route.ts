import { proxyToBackend } from "@/lib/bff";

export async function GET() {
  return proxyToBackend({
    endpoint: "/supervision/overview",
    fallbackDetail: "Synthèse de supervision indisponible.",
  });
}
