import { proxyToBackend } from "@/lib/bff";

export async function GET() {
  return proxyToBackend({
    endpoint: "/virtual-office/overview",
    fallbackDetail: "Vue du siège virtuel indisponible.",
  });
}
