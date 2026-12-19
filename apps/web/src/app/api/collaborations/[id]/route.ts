import { proxyToBackend } from "@/lib/bff";

export async function GET(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return proxyToBackend({
    endpoint: `/collaborations/${id}`,
    fallbackDetail: "Collaboration introuvable.",
  });
}
