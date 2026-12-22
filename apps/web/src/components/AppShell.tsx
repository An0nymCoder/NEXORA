"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ComponentType, type ReactNode } from "react";
import {
  Activity,
  Box,
  Building2,
  ClipboardList,
  Coins,
  FileSearch,
  GitBranch,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareCode,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Scale,
  ShieldCheck,
  Sparkles,
  TerminalSquare,
  UserCheck,
  X,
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

interface NavItem {
  href: string;
  label: string;
  icon: ComponentType<{ className?: string }>;
  match?: (pathname: string) => boolean;
}

interface NavGroup {
  title: string;
  items: NavItem[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    title: "Quartier Général",
    items: [
      { href: "/dashboard", label: "Tableau de bord", icon: LayoutDashboard },
      { href: "/virtual-hq", label: "Siège Virtuel", icon: Box },
    ],
  },
  {
    title: "Commandement IA",
    items: [
      {
        href: "/awa",
        label: "Awa Hub",
        icon: MessageSquareCode,
        match: (p) => p === "/awa",
      },
      { href: "/awa/plans", label: "Planification Awa", icon: Sparkles },
    ],
  },
  {
    title: "Opérations",
    items: [
      {
        href: "/missions",
        label: "Missions",
        icon: ClipboardList,
        match: (p) => p === "/missions" || p.startsWith("/missions/"),
      },
      { href: "/execution", label: "Exécution & Livrables", icon: TerminalSquare },
      { href: "/workflows", label: "Workflows", icon: GitBranch },
      { href: "/collaboration", label: "Collaboration", icon: Network },
      { href: "/supervision", label: "Supervision", icon: Activity },
    ],
  },
  {
    title: "Organisation",
    items: [
      {
        href: "/organization",
        label: "Organisation",
        icon: Building2,
        match: (p) =>
          p === "/organization" || p.startsWith("/departments/") || p.startsWith("/agents/"),
      },
      { href: "/skills", label: "Compétences", icon: ShieldCheck },
      { href: "/governance", label: "Gouvernance", icon: Scale },
      { href: "/finops", label: "Budget & FinOps", icon: Coins },
      { href: "/audit", label: "Journal d'audit", icon: FileSearch },
    ],
  },
];

const LIVE_BADGE_MAP: Record<
  SseConnectionState,
  { label: string; dotClass: string; borderClass: string }
> = {
  connected: {
    label: "En direct",
    dotClass: "bg-nexora-emerald shadow-[0_0_8px_rgba(61,220,151,0.7)]",
    borderClass: "border-nexora-emerald/40 text-nexora-emerald",
  },
  reconnecting: {
    label: "Reconnexion...",
    dotClass: "bg-nexora-amber animate-pulse",
    borderClass: "border-nexora-amber/40 text-nexora-amber",
  },
  disconnected: {
    label: "Hors ligne",
    dotClass: "bg-nexora-pink",
    borderClass: "border-nexora-pink/40 text-nexora-pink",
  },
};

function isNavItemActive(item: NavItem, pathname: string): boolean {
  if (item.match) return item.match(pathname);
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

function resolveCurrentSectionTitle(pathname: string): string {
  if (pathname === "/profile") return "Profil CEO";
  if (pathname.startsWith("/departments/")) return "Détail département";
  if (pathname.startsWith("/agents/")) return "Détail agent";
  if (pathname.startsWith("/missions/")) return "Détail mission";
  for (const group of NAV_GROUPS) {
    for (const item of group.items) {
      if (isNavItemActive(item, pathname)) {
        return item.label;
      }
    }
  }
  return "Quartier Général";
}

function initialsFromEmail(email?: string): string {
  if (!email) return "PD";
  const prefix = email.split("@")[0] ?? "";
  const parts = prefix.split(/[._-]+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return prefix.slice(0, 2).toUpperCase() || "PD";
}

export function AppShell({ children, userEmail, sseStatus, onReconnectSse }: AppShellProps) {
  const pathname = usePathname();
  const router = useRouter();
  const [loggingOut, setLoggingOut] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem("nexora_sidebar_collapsed");
      if (saved === "1") setCollapsed(true);
    } catch {
      // Ignore storage access errors.
    }
  }, []);

  useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  function toggleSidebar() {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem("nexora_sidebar_collapsed", next ? "1" : "0");
      } catch {
        // Ignore storage access errors.
      }
      return next;
    });
  }

  async function handleLogout() {
    setLoggingOut(true);
    try {
      await apiRequest("/api/auth/logout", { method: "POST" });
    } finally {
      router.push("/login");
      router.refresh();
    }
  }

  const badge = sseStatus ? LIVE_BADGE_MAP[sseStatus] : null;
  const currentTitle = resolveCurrentSectionTitle(pathname);
  const initials = initialsFromEmail(userEmail);

  function renderNavContent(isCompact: boolean) {
    return (
      <nav aria-label="Navigation principale" className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
        {NAV_GROUPS.map((group) => (
          <div key={group.title}>
            {!isCompact ? (
              <p className="mb-2 px-2.5 font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-nexora-muted/75">
                {group.title}
              </p>
            ) : (
              <div className="mx-auto mb-2 h-px w-6 bg-nexora-border/70" aria-hidden="true" />
            )}
            <ul className="space-y-1">
              {group.items.map((item) => {
                const Icon = item.icon;
                const active = isNavItemActive(item, pathname);
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      title={isCompact ? item.label : undefined}
                      aria-current={active ? "page" : undefined}
                      className={`group flex items-center rounded-xl border text-xs transition ${
                        isCompact ? "justify-center px-2 py-2.5" : "gap-2.5 px-3 py-2"
                      } ${
                        active
                          ? "border-nexora-violet/70 bg-nexora-panelSoft text-white shadow-[0_0_16px_rgba(139,124,246,0.2)]"
                          : "border-transparent text-nexora-muted hover:border-nexora-border hover:bg-nexora-panel/80 hover:text-white"
                      }`}
                    >
                      <Icon
                        className={`h-4 w-4 shrink-0 ${
                          active ? "text-nexora-cyan" : "text-nexora-muted group-hover:text-nexora-cyan"
                        }`}
                      />
                      {!isCompact ? <span className="truncate font-medium">{item.label}</span> : null}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>
    );
  }

  return (
    <div className="flex min-h-screen bg-nexora-bg">
      {/* Desktop collapsible sidebar */}
      <aside
        className={`sticky top-0 hidden h-screen shrink-0 flex-col border-r border-nexora-border bg-[#0b0d1b]/95 backdrop-blur-md transition-[width] duration-200 lg:flex ${
          collapsed ? "w-[74px]" : "w-64"
        }`}
      >
        <div
          className={`flex h-16 items-center border-b border-nexora-border/80 ${
            collapsed ? "justify-center px-2" : "justify-between px-4"
          }`}
        >
          <Link href="/dashboard" className="min-w-0 rounded-lg">
            <BrandLogo variant={collapsed ? "compact" : "full"} />
          </Link>
          {!collapsed ? (
            <button
              type="button"
              onClick={toggleSidebar}
              aria-label="Réduire la barre latérale"
              className="rounded-lg border border-transparent p-1.5 text-nexora-muted transition hover:border-nexora-border hover:text-white"
            >
              <PanelLeftClose className="h-4 w-4" />
            </button>
          ) : null}
        </div>

        {renderNavContent(collapsed)}

        <div className="border-t border-nexora-border/80 p-3">
          {collapsed ? (
            <button
              type="button"
              onClick={toggleSidebar}
              aria-label="Déployer la barre latérale"
              className="flex w-full items-center justify-center rounded-xl border border-nexora-border bg-nexora-panel py-2 text-nexora-muted transition hover:border-nexora-cyan/50 hover:text-white"
            >
              <PanelLeftOpen className="h-4 w-4" />
            </button>
          ) : (
            <Link
              href="/profile"
              aria-current={pathname === "/profile" ? "page" : undefined}
              className={`flex items-center gap-2.5 rounded-xl border px-3 py-2 text-xs transition ${
                pathname === "/profile"
                  ? "border-nexora-violet/70 bg-nexora-panelSoft text-white"
                  : "border-nexora-border/70 bg-nexora-panel/70 text-nexora-muted hover:border-nexora-cyan/40 hover:text-white"
              }`}
            >
              <UserCheck className="h-4 w-4 shrink-0 text-nexora-cyan" />
              <span className="truncate font-medium">Profil CEO</span>
            </Link>
          )}
        </div>
      </aside>

      {/* Mobile slide-over drawer */}
      {mobileOpen ? (
        <div
          className="fixed inset-0 z-50 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Menu de navigation"
        >
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 flex h-full w-72 max-w-[85vw] flex-col border-r border-nexora-border bg-[#0b0d1b] shadow-2xl">
            <div className="flex h-16 items-center justify-between border-b border-nexora-border px-4">
              <Link href="/dashboard" className="rounded-lg">
                <BrandLogo />
              </Link>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Fermer le menu"
                className="rounded-lg border border-nexora-border p-1.5 text-nexora-muted transition hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {renderNavContent(false)}
            <div className="border-t border-nexora-border p-3 space-y-2">
              <Link
                href="/profile"
                aria-current={pathname === "/profile" ? "page" : undefined}
                className="flex items-center gap-2.5 rounded-xl border border-nexora-border bg-nexora-panel px-3 py-2 text-xs text-nexora-muted transition hover:text-white"
              >
                <UserCheck className="h-4 w-4 text-nexora-cyan" />
                <span>Profil CEO</span>
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                disabled={loggingOut}
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-nexora-border bg-nexora-panel px-3 py-2 font-mono text-xs text-nexora-muted transition hover:border-nexora-pink/60 hover:text-white disabled:opacity-50"
              >
                <LogOut className="h-3.5 w-3.5" />
                {loggingOut ? "Déconnexion..." : "Déconnexion"}
              </button>
            </div>
          </aside>
        </div>
      ) : null}

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between gap-3 border-b border-nexora-border bg-nexora-bg/85 px-4 backdrop-blur-md sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Ouvrir le menu de navigation"
              className="rounded-xl border border-nexora-border bg-nexora-panel p-2 text-nexora-muted transition hover:border-nexora-cyan/50 hover:text-white lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <Link href="/dashboard" className="shrink-0 lg:hidden">
              <BrandLogo variant="compact" />
            </Link>
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold text-white sm:text-base">
                {currentTitle}
              </h2>
              <p className="hidden truncate font-mono text-[10px] uppercase tracking-[0.16em] text-nexora-muted sm:block">
                Quartier Général NEXORA
              </p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2 sm:gap-2.5">
            {badge ? (
              <button
                type="button"
                onClick={sseStatus === "disconnected" ? onReconnectSse : undefined}
                title={
                  sseStatus === "disconnected"
                    ? "Connexion temps réel interrompue — cliquer pour rétablir"
                    : "État de la synchronisation en temps réel"
                }
                className={`inline-flex items-center gap-1.5 rounded-full border bg-nexora-panel px-2.5 py-1.5 font-mono text-[11px] transition sm:px-3 ${badge.borderClass} ${
                  sseStatus === "disconnected" ? "cursor-pointer hover:bg-nexora-pink/10" : "cursor-default"
                }`}
              >
                <span className={`h-2 w-2 rounded-full ${badge.dotClass}`} />
                <span className="hidden sm:inline">{badge.label}</span>
              </button>
            ) : null}

            <Link
              href="/profile"
              title="Accéder au profil CEO"
              className="inline-flex items-center gap-2 rounded-full border border-nexora-border bg-nexora-panel px-2.5 py-1 text-xs text-nexora-muted transition hover:border-nexora-cyan/50 hover:text-white"
            >
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-nexora-violet/25 font-mono text-[10px] font-semibold text-nexora-cyan">
                {initials}
              </span>
              {userEmail ? (
                <span className="hidden max-w-[180px] truncate font-mono text-[11px] md:inline">
                  {userEmail}
                </span>
              ) : (
                <span className="hidden font-mono text-[11px] md:inline">Profil</span>
              )}
            </Link>

            <button
              type="button"
              onClick={handleLogout}
              disabled={loggingOut}
              aria-label="Déconnexion"
              className="inline-flex items-center gap-1.5 rounded-full border border-nexora-border bg-nexora-panel px-3 py-1.5 font-mono text-xs text-nexora-muted transition hover:border-nexora-pink/60 hover:text-white disabled:opacity-50"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">
                {loggingOut ? "Déconnexion..." : "Déconnexion"}
              </span>
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">{children}</main>
      </div>
    </div>
  );
}
