import { redirect } from "next/navigation";

import { getSessionToken } from "@/lib/server-api";

export default async function HomePage() {
  const token = await getSessionToken();
  if (!token) {
    redirect("/login");
  }
  redirect("/virtual-hq");
}
