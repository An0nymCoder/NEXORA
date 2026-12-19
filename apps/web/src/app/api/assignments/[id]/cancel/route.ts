import { proxyToBackend } from "@/lib/bff";

export async function POST(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend({
    request,
    endpoint: `/assignments/${id}/cancel`,
    method: "POST",
    fallbackDetail: "Annulation d'attribution impossible.",
  });
}
