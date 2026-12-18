"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { LayoutDashboard, LogOut, UserCheck } from "lucide-react";

import { BrandLogo } from "@/components/BrandLogo";
import { apiRequest } from "@/lib/api-client";

interface AppShellProps {
  children: ReactNode;
  userEmail?: string;
}

export function AppShell({ children, userEmail }: AppShellProps) {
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
    { href: "/dashboard", label: "Dashboard CEO", icon: LayoutDashboard },
    { href: "/profile", label: "Profil CEO", icon: UserCheck },
  ];

  return (
    <div className="min-h-screen flex flex-col">
      <header className="sticky top-0 z-20 border-b border-nexora-border bg-nexora-bg/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <Link href="/dashboard" className="focus:outline-none">
            <BrandLogo subtitle="Phase 1 · Fondations techniques" />
          </Link>

          <nav className="flex flex-wrap items-center gap-2">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = pathname === item.href;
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

            {userEmail ? (
              <span className="hidden rounded-full border border-nexora-border bg-nexora-panel px-3 py-1.5 font-mono text-[11px] text-nexora-muted md:inline-block">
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
