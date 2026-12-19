"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import {
  Activity,
  Building2,
  ClipboardList,
  FileSearch,
  GitBranch,
  LayoutDashboard,
  LogOut,
  MessageSquareCode,
  Network,
  Radio,
  Scale,
  ShieldCheck,
  Sparkles,
  UserCheck,
} from "lucide-react";

import { BrandLogo } from "@/components/BrandLogo";
import { apiRequest } from "@/lib/api-client";
import type { SseConnectionState } from "@/lib/types";

interface AppShellProps {
  children: ReactNode;
  userEmail?: string;
  sseStatus?: SseConnectionState;
  onReconnectSse?: () => void;
}

const SSE_BADGE_MAP: Record<
  SseConnectionState,
  { label: string; dotClass: string; borderClass: string }
> = {
  connected: {
    label: "SSE Connecté",
    dotClass: "bg-nexora-emerald",
    borderClass: "border-nexora-emerald/40 text-nexora-emerald",
  },
  reconnecting: {
    label: "SSE Reconnexion",
    dotClass: "bg-nexora-amber animate-pulse",
    borderClass: "border-nexora-amber/40 text-nexora-amber",
  },
  disconnected: {
    label: "SSE Déconnecté",
    dotClass: "bg-nexora-pink",
    borderClass: "border-nexora-pink/40 text-nexora-pink",
  },
};

export function AppShell({ children, userEmail, sseStatus, onReconnectSse }: AppShellProps) {
  const pathname = usePathname();
  const router = useRouter();
  const [loggingOut, setLoggingOut] = useState(false);

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await apiRequest("/api/auth/logout", { method: "POST" });
    } finally {
      router.push("/login");
      router.refresh();
    }
  }

  const navItems = [
    { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
    { href: "/awa", label: "Awa", icon: MessageSquareCode },
    { href: "/awa/plans", label: "Planification", icon: Sparkles },
    { href: "/missions", label: "Missions", icon: ClipboardList },
    { href: "/supervision", label: "Supervision", icon: Activity },
    { href: "/collaboration", label: "Collaboration", icon: Network },
    { href: "/workflows", label: "Workflows", icon: GitBranch },
    { href: "/governance", label: "Gouvernance", icon: Scale },
    { href: "/skills", label: "Skills", icon: ShieldCheck },
    { href: "/organization", label: "Organisation", icon: Building2 },
    { href: "/audit", label: "Audit", icon: FileSearch },
    { href: "/profile", label: "Profil CEO", icon: UserCheck },
  ];

  const badge = sseStatus ? SSE_BADGE_MAP[sseStatus] : null;

  return (
    <div className="min-h-screen flex flex-col">
      <header className="sticky top-0 z-20 border-b border-nexora-border bg-nexora-bg/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <Link href="/dashboard" className="focus:outline-none">
            <BrandLogo subtitle="Phase 5 · Collaboration, Orchestration & Gouvernance" />
          </Link>

          <nav className="flex flex-wrap items-center gap-2">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active =
                pathname === item.href ||
                (item.href === "/missions" && pathname.startsWith("/missions/")) ||
                (item.href === "/organization" &&
                  (pathname.startsWith("/departments/") || pathname.startsWith("/agents/")));
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 font-mono text-xs transition ${
                    active
                      ? "border-nexora-violet bg-nexora-panelSoft text-white shadow-[0_0_12px_rgba(139,124,246,0.25)]"
                      : "border-nexora-border bg-nexora-panel text-nexora-muted hover:border-nexora-cyan/50 hover:text-white"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {item.label}
                </Link>
              );
            })}

            {badge ? (
              <button
                type="button"
                onClick={sseStatus === "disconnected" ? onReconnectSse : undefined}
                title={
                  sseStatus === "disconnected"
                    ? "Flux temps réel interrompu — cliquer pour reconnecter"
                    : "État du flux Server-Sent Events"
                }
                className={`inline-flex items-center gap-1.5 rounded-full border bg-nexora-panel px-3 py-1.5 font-mono text-[11px] ${badge.borderClass}`}
              >
                <span className={`h-2 w-2 rounded-full ${badge.dotClass}`} />
                <Radio className="h-3 w-3" />
                {badge.label}
              </button>
            ) : null}

            {userEmail ? (
              <span className="hidden rounded-full border border-nexora-border bg-nexora-panel px-3 py-1.5 font-mono text-[11px] text-nexora-muted lg:inline-block">
                {userEmail}
              </span>
            ) : null}

            <button
              type="button"
              onClick={handleLogout}
              disabled={loggingOut}
              className="inline-flex items-center gap-1.5 rounded-full border border-nexora-border bg-nexora-panel px-3.5 py-1.5 font-mono text-xs text-nexora-muted transition hover:border-nexora-pink/60 hover:text-white disabled:opacity-50"
            >
              <LogOut className="h-3.5 w-3.5" />
              {loggingOut ? "Déconnexion..." : "Déconnexion"}
            </button>
          </nav>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">{children}</main>
    </div>
  );
}
