import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import type { ReactNode } from "react";

import "@/app/globals.css";
import { PUBLIC_CONFIG } from "@/lib/env";

const fontSans = Inter({
  subsets: ["latin"],
  variable: "--font-sans",
});

const fontMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-mono",
});

export const metadata: Metadata = {
  title: `${PUBLIC_CONFIG.appName} — Quartier Général de votre Startup IA`,
  description: "NEXORA — Quartier Général de votre Startup IA",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="fr" className={`${fontSans.variable} ${fontMono.variable}`}>
      <body className="font-sans antialiased selection:bg-nexora-cyan/30 selection:text-white">
        {children}
      </body>
    </html>
  );
}
