import { proxyToBackend } from "@/lib/bff";

export async function POST(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/awa/analyze",
    method: "POST",
    successStatus: 201,
    fallbackDetail: "Analyse impossible.",
  });
}
