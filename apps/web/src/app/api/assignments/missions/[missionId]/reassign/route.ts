import { proxyToBackend } from "@/lib/bff";

export async function POST(
  request: Request,
  { params }: { params: Promise<{ missionId: string }> },
) {
  const { missionId } = await params;
  return proxyToBackend({
    request,
    endpoint: `/assignments/missions/${missionId}/reassign`,
    method: "POST",
    fallbackDetail: "Réattribution impossible.",
  });
}
