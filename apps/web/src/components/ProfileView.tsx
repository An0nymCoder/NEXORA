"use client";

import { KeyRound, LogOut, Mail, ShieldCheck, User } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { ApiError, apiRequest } from "@/lib/api-client";
import type { AuthSessionResponse } from "@/lib/types";

export function ProfileView() {
  const router = useRouter();
  const [session, setSession] = useState<AuthSessionResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [loggingOut, setLoggingOut] = useState(false);

  useEffect(() => {
    let active = true;
    async function loadSession() {
      try {
        const data = await apiRequest<AuthSessionResponse>("/api/auth/me");
        if (active) {
          setSession(data);
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.push("/login");
          router.refresh();
          return;
        }
        if (active) {
          setError(err instanceof ApiError ? err.message : "Impossible de charger le profil.");
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }
    void loadSession();
    return () => {
      active = false;
    };
  }, [router]);

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await apiRequest("/api/auth/logout", { method: "POST" });
    } finally {
      router.push("/login");
      router.refresh();
    }
  }

  return (
    <AppShell userEmail={session?.user.email}>
      <div className="mx-auto max-w-3xl space-y-6">
        <div>
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-nexora-cyan">
            Identité & Session
          </p>
          <h1 className="mt-1 text-2xl font-semibold text-white">Profil CEO</h1>
        </div>

        {error ? (
          <div className="rounded-2xl border border-nexora-pink/50 bg-nexora-pink/10 p-4 text-sm text-nexora-pink">
            {error}
          </div>
        ) : null}

        {loading ? (
          <div className="nexora-panel rounded-2xl p-6 font-mono text-sm text-nexora-muted">
            Chargement des informations de session...
          </div>
        ) : session ? (
          <div className="space-y-4">
            <div className="nexora-panel rounded-2xl p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-4 border-b border-nexora-border pb-4">
                <div className="flex items-center gap-3">
                  <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-nexora-cyan/40 bg-nexora-cyan/10 text-nexora-cyan">
                    <User className="h-5 w-5" />
                  </div>
                  <div>
                    <h2 className="text-lg font-semibold text-white">{session.user.full_name}</h2>
                    <p className="font-mono text-xs uppercase tracking-wider text-nexora-emerald">
                      Rôle : {session.user.role}
                    </p>
                  </div>
                </div>

                <span className="inline-flex items-center gap-1.5 rounded-full border border-nexora-emerald/40 bg-nexora-emerald/10 px-3 py-1 font-mono text-xs text-nexora-emerald">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Compte actif
                </span>
              </div>

              <dl className="grid gap-4 sm:grid-cols-2">
                <div>
                  <dt className="flex items-center gap-1.5 font-mono text-xs text-nexora-muted">
                    <Mail className="h-3.5 w-3.5" /> Email
                  </dt>
                  <dd className="mt-1 text-sm text-white">{session.user.email}</dd>
                </div>
                <div>
                  <dt className="font-mono text-xs text-nexora-muted">Identifiant utilisateur</dt>
                  <dd className="mt-1 font-mono text-xs text-nexora-text">{session.user.id}</dd>
                </div>
                <div>
                  <dt className="font-mono text-xs text-nexora-muted">Dernière connexion</dt>
                  <dd className="mt-1 font-mono text-xs text-nexora-text">
                    {session.user.last_login_at
                      ? new Date(session.user.last_login_at).toLocaleString("fr-FR")
                      : "Première session"}
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-xs text-nexora-muted">Compte créé le</dt>
                  <dd className="mt-1 font-mono text-xs text-nexora-text">
                    {new Date(session.user.created_at).toLocaleString("fr-FR")}
                  </dd>
                </div>
              </dl>
            </div>

            <div className="nexora-panel rounded-2xl p-6 space-y-4">
              <div className="flex items-center gap-2">
                <KeyRound className="h-4 w-4 text-nexora-violet" />
                <h2 className="font-mono text-sm font-semibold text-white">Session JWT active</h2>
              </div>

              <dl className="grid gap-4 sm:grid-cols-2">
                <div>
                  <dt className="font-mono text-xs text-nexora-muted">Token ID (JTI)</dt>
                  <dd className="mt-1 break-all font-mono text-xs text-nexora-text">
                    {session.token_jti}
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-xs text-nexora-muted">Expiration</dt>
                  <dd className="mt-1 font-mono text-xs text-nexora-text">
                    {new Date(session.token_expires_at).toLocaleString("fr-FR")}
                  </dd>
                </div>
              </dl>

              <div className="pt-2">
                <button
                  type="button"
                  onClick={handleLogout}
                  disabled={loggingOut}
                  className="inline-flex items-center gap-2 rounded-xl border border-nexora-pink/50 bg-nexora-pink/15 px-4 py-2 font-mono text-xs font-medium text-nexora-pink transition hover:bg-nexora-pink/25 disabled:opacity-50"
                >
                  <LogOut className="h-4 w-4" />
                  {loggingOut ? "Révocation en cours..." : "Révoquer la session et se déconnecter"}
                </button>
              </div>
            </div>
          </div>
        ) : null}
      </div>
    </AppShell>
  );
}
