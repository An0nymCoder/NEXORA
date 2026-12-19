import { proxyToBackend } from "@/lib/bff";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ missionId: string }> },
) {
  const { missionId } = await params;
  return proxyToBackend({
    endpoint: `/assignments/missions/${missionId}/history`,
    fallbackDetail: "Historique d'attribution indisponible.",
  });
}
