import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/messages/conversations",
    forwardQuery: true,
    fallbackDetail: "Conversations indisponibles.",
  });
}
