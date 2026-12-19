import { proxyToBackend } from "@/lib/bff";

export async function POST(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend({
    endpoint: `/messages/${id}/read`,
    method: "POST",
    body: {},
    fallbackDetail: "Marquage du message impossible.",
  });
}
