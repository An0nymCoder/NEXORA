import { proxyToBackend } from "@/lib/bff";

export async function POST(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/execution/recovery/reconcile",
    method: "POST",
    fallbackDetail: "Impossible de lancer la réconciliation après redémarrage.",
  });
}
