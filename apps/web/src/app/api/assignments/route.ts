import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/assignments",
    forwardQuery: true,
    fallbackDetail: "Attributions indisponibles.",
  });
}

export async function POST(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/assignments",
    method: "POST",
    successStatus: 201,
    fallbackDetail: "Attribution impossible.",
  });
}
