import { redirect } from "next/navigation";

import { DepartmentDetailView } from "@/components/DepartmentDetailView";
import { fetchFromBackend, getSessionToken } from "@/lib/server-api";
import type { AuthSessionResponse } from "@/lib/types";

interface DepartmentPageProps {
  params: Promise<{ id: string }>;
}

export default async function DepartmentPage({ params }: DepartmentPageProps) {
  const { id } = await params;
  const token = await getSessionToken();
  if (!token) {
    redirect(`/login?next=/departments/${id}`);
  }
  const session = await fetchFromBackend<AuthSessionResponse>("/auth/me", { token });
  if (!session.ok || !session.data) {
    redirect(`/api/auth/clear?next=${encodeURIComponent(`/departments/${id}`)}`);
  }
  return <DepartmentDetailView departmentId={id} userEmail={session.data.user.email} />;
}
