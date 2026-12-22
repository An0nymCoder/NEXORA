import { proxyToBackend } from "@/lib/bff";

export async function PATCH(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/organization",
    method: "PATCH",
    fallbackDetail: "Erreur lors de la mise à jour de l'organisation.",
  });
}
