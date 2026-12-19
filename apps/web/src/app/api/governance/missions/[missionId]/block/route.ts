import { proxyToBackend } from "@/lib/bff";

export async function POST(
  request: Request,
  { params }: { params: Promise<{ missionId: string }> },
) {
  const { missionId } = await params;
  return proxyToBackend({
    request,
    endpoint: `/governance/missions/${missionId}/block`,
    method: "POST",
    fallbackDetail: "Blocage de mission impossible.",
  });
}
