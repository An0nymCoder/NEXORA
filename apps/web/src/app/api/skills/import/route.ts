import { proxyToBackend } from "@/lib/bff";

export async function POST(request: Request) {
  return proxyToBackend({
    request,
    endpoint: "/skills/import",
    method: "POST",
    fallbackDetail: "Importation impossible.",
  });
}
