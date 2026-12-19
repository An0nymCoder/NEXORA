import { proxyToBackend } from "@/lib/bff";

export async function GET(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/messages",
    forwardQuery: true,
    fallbackDetail: "Messages indisponibles.",
  });
}

export async function POST(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/messages",
    method: "POST",
    successStatus: 201,
    fallbackDetail: "Envoi du message impossible.",
  });
}
