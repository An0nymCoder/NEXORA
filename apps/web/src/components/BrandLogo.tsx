import { PUBLIC_CONFIG } from "@/lib/env";

interface BrandLogoProps {
  /** Affichage complet (logo + mot-symbole) ou compact (icône carrée seule). */
  variant?: "full" | "compact";
  /** Chemin optionnel personnalisé vers le logo. */
  logoSrc?: string;
  subtitle?: string;
  /** Afficher l'ancien pictogramme SVG uniquement sur demande explicite. */
  useFallback?: boolean;
  className?: string;
}

export function BrandLogo({
  variant = "full",
  logoSrc,
  subtitle,
  useFallback = false,
  className = "",
}: BrandLogoProps) {
  const isCompact = variant === "compact";
  const resolvedSrc = logoSrc ?? (isCompact ? "/nexora-mark.png" : "/nexora-logo.png");

  if (useFallback) {
    return (
      <div className={`flex items-center gap-3 ${className}`}>
        <div
          aria-hidden="true"
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-nexora-cyan/40 bg-nexora-panelSoft shadow-[0_0_18px_rgba(79,209,255,0.2)]"
        >
          <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none">
            <path
              d="M12 2L20 6.5V17.5L12 22L4 17.5V6.5L12 2Z"
              stroke="#4fd1ff"
              strokeWidth="1.8"
            />
            <path
              d="M8.5 15.5V8.5L15.5 15.5V8.5"
              stroke="#8b7cf6"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </div>
        {!isCompact ? (
          <div className="min-w-0">
            <span className="bg-gradient-to-r from-nexora-violet via-nexora-cyan to-nexora-pink bg-clip-text font-mono text-lg font-bold tracking-[0.22em] text-transparent">
              {PUBLIC_CONFIG.appName}
            </span>
            {subtitle ? (
              <p className="truncate font-mono text-[11px] tracking-wider text-nexora-muted">
                {subtitle}
              </p>
            ) : null}
          </div>
        ) : null}
      </div>
    );
  }

  if (isCompact) {
    return (
      <div className={`inline-flex shrink-0 items-center justify-center ${className}`}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={resolvedSrc}
          alt={PUBLIC_CONFIG.appName}
          width={36}
          height={36}
          className="h-9 w-9 rounded-xl border border-nexora-border/80 bg-[#070f1c] object-cover shadow-[0_0_14px_rgba(79,209,255,0.14)]"
        />
      </div>
    );
  }

  return (
    <div className={`flex flex-col gap-1 ${className}`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={resolvedSrc}
        alt={`${PUBLIC_CONFIG.appName} — Quartier Général IA`}
        width={184}
        height={64}
        className="h-8 w-auto max-w-[168px] object-contain object-left sm:h-9"
      />
      {subtitle ? (
        <p className="truncate font-mono text-[11px] tracking-wider text-nexora-muted">
          {subtitle}
        </p>
      ) : null}
    </div>
  );
}
