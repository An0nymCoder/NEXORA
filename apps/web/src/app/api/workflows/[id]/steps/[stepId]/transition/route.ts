import { proxyToBackend } from "@/lib/bff";

export async function POST(
  request: Request,
  { params }: { params: Promise<{ id: string; stepId: string }> },
) {
  const { id, stepId } = await params;
  return proxyToBackend({
    request,
    endpoint: `/workflows/${id}/steps/${stepId}/transition`,
    method: "POST",
    fallbackDetail: "Transition de préparation impossible.",
  });
}
