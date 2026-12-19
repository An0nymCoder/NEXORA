import { proxyToBackend } from "@/lib/bff";

export async function POST(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend({
    endpoint: `/orchestrations/${id}/recompute`,
    method: "POST",
    body: {},
    fallbackDetail: "Recalcul d'orchestration impossible.",
  });
}
