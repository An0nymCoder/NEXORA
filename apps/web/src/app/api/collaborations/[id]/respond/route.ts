import { proxyToBackend } from "@/lib/bff";

export async function POST(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend({
    request,
    endpoint: `/collaborations/${id}/respond`,
    method: "POST",
    fallbackDetail: "Réponse à la collaboration impossible.",
  });
}
