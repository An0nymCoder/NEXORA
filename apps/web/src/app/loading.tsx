import { BrandLogo } from "@/components/BrandLogo";

export default function AppLoading() {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex min-h-[60vh] flex-col items-center justify-center gap-4 px-4"
    >
      <div className="animate-pulse">
        <BrandLogo variant="compact" />
      </div>
      <div className="flex items-center gap-2 font-mono text-xs text-nexora-muted">
        <span className="h-2 w-2 animate-ping rounded-full bg-nexora-cyan" />
        Chargement de NEXORA...
      </div>
    </div>
  );
}
