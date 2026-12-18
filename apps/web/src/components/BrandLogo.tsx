import { PUBLIC_CONFIG } from "@/lib/env";

interface BrandLogoProps {
  /** Chemin optionnel vers le logo officiel une fois sélectionné (ex: /logo.png). */
  logoSrc?: string;
  subtitle?: string;
}

export function BrandLogo({ logoSrc, subtitle }: BrandLogoProps) {
  return (
    <div className="flex items-center gap-3">
      {logoSrc ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={logoSrc}
          alt={`${PUBLIC_CONFIG.appName} logo`}
          className="h-9 w-9 rounded-xl border border-nexora-border object-cover"
        />
      ) : (
        <div
          aria-hidden="true"
          className="flex h-9 w-9 items-center justify-center rounded-xl border border-nexora-cyan/40 bg-nexora-panelSoft shadow-[0_0_18px_rgba(79,209,255,0.2)]"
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
      )}
      <div>
        <span className="bg-gradient-to-r from-nexora-violet via-nexora-cyan to-nexora-pink bg-clip-text font-mono text-lg font-bold tracking-[0.22em] text-transparent">
          {PUBLIC_CONFIG.appName}
        </span>
        {subtitle ? (
          <p className="font-mono text-[11px] tracking-wider text-nexora-muted">{subtitle}</p>
        ) : null}
      </div>
    </div>
  );
}
