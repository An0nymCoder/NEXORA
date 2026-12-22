import { proxyToBackend } from "@/lib/bff";

export async function POST(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/execution/skills/simulate",
    method: "POST",
    fallbackDetail: "Impossible de simuler l'exécution de la compétence.",
  });
}
