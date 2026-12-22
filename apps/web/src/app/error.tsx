"use client";

import { AlertTriangle, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";

import { BrandLogo } from "@/components/BrandLogo";

export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("[NEXORA] Erreur de route:", error);
  }, [error]);

  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-12">
      <div className="nexora-panel w-full max-w-lg rounded-2xl p-6 text-center shadow-2xl sm:p-8">
        <div className="mb-5 flex justify-center">
          <BrandLogo variant="compact" />
        </div>
        <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-2xl border border-nexora-pink/50 bg-nexora-pink/15 text-nexora-pink">
          <AlertTriangle className="h-6 w-6" />
        </div>
        <h1 className="text-xl font-semibold text-white">Une erreur inattendue est survenue</h1>
        <p className="mt-2 text-sm text-nexora-muted">
          Le chargement de cette section a été interrompu. Vous pouvez réessayer ou revenir au
          tableau de bord.
        </p>
        {error.digest ? (
          <p className="mt-3 font-mono text-[11px] text-nexora-muted/80">
            Référence : {error.digest}
          </p>
        ) : null}
        <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
          <button
            type="button"
            onClick={reset}
            className="inline-flex items-center gap-2 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2 font-mono text-xs font-medium text-nexora-cyan transition hover:bg-nexora-cyan/25"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Réessayer
          </button>
          <Link
            href="/dashboard"
            className="rounded-xl border border-nexora-border bg-nexora-panel px-4 py-2 font-mono text-xs text-nexora-muted transition hover:text-white"
          >
            Retour au tableau de bord
          </Link>
        </div>
      </div>
    </main>
  );
}
