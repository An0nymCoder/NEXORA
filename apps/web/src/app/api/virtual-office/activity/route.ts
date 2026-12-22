import { proxyToBackend } from "@/lib/bff";

export async function GET() {
  return proxyToBackend({
    endpoint: "/virtual-office/activity",
    fallbackDetail: "Activité du siège virtuel indisponible.",
  });
}
