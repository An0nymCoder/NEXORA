import Link from "next/link";

import { BrandLogo } from "@/components/BrandLogo";

export default function NotFound() {
  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-12">
      <div className="nexora-panel w-full max-w-md rounded-2xl p-8 text-center shadow-2xl">
        <div className="mb-5 flex justify-center">
          <BrandLogo variant="compact" />
        </div>
        <p className="font-mono text-xs uppercase tracking-[0.22em] text-nexora-cyan">404</p>
        <h1 className="mt-2 text-2xl font-semibold text-white">Page introuvable</h1>
        <p className="mt-2 text-sm text-nexora-muted">
          Cette section du Quartier Général n&apos;existe pas ou a été déplacée.
        </p>
        <div className="mt-6 flex justify-center gap-3">
          <Link
            href="/dashboard"
            className="rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2 font-mono text-xs font-medium text-nexora-cyan transition hover:bg-nexora-cyan/25"
          >
            Tableau de bord
          </Link>
          <Link
            href="/virtual-hq"
            className="rounded-xl border border-nexora-border bg-nexora-panel px-4 py-2 font-mono text-xs text-nexora-muted transition hover:text-white"
          >
            Siège Virtuel
          </Link>
        </div>
      </div>
    </main>
  );
}
