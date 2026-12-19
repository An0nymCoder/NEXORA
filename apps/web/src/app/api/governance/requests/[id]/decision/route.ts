import { proxyToBackend } from "@/lib/bff";

export async function POST(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend({
    request,
    endpoint: `/governance/requests/${id}/decision`,
    method: "POST",
    fallbackDetail: "Décision de gouvernance impossible.",
  });
}
