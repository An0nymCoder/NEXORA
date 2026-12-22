"use client";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="fr">
      <body className="min-h-screen bg-[#0a0b14] text-[#e8e9f5] font-sans flex items-center justify-center p-4">
        <div className="w-full max-w-lg rounded-2xl border border-[#2a2c4a] bg-[#141527] p-8 text-center shadow-2xl">
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-[#4fd1ff]">NEXORA</p>
          <h1 className="mt-3 text-xl font-semibold text-white">
            Erreur critique de l&apos;interface
          </h1>
          <p className="mt-2 text-sm text-[#8a8fb0]">
            L&apos;application a rencontré un incident global. Rechargez la page pour reprendre le
            pilotage.
          </p>
          {error.digest ? (
            <p className="mt-3 font-mono text-[11px] text-[#8a8fb0]">
              Référence : {error.digest}
            </p>
          ) : null}
          <button
            type="button"
            onClick={reset}
            className="mt-6 rounded-xl border border-[#4fd1ff]/60 bg-[#4fd1ff]/15 px-5 py-2.5 font-mono text-xs font-medium text-[#4fd1ff] transition hover:bg-[#4fd1ff]/25"
          >
            Recharger NEXORA
          </button>
        </div>
      </body>
    </html>
  );
}
