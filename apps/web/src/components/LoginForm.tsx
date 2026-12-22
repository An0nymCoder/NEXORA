"use client";

import { motion } from "framer-motion";
import { AlertCircle, ArrowRight, Lock, Mail } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { BrandLogo } from "@/components/BrandLogo";
import { ApiError, apiRequest } from "@/lib/api-client";

interface LoginFormProps {
  nextPath?: string;
}

function safeNextPath(raw: string | undefined, fallback = "/virtual-hq"): string {
  if (!raw || typeof raw !== "string") return fallback;
  const trimmed = raw.trim();
  if (!trimmed.startsWith("/")) return fallback;
  if (trimmed.startsWith("//") || trimmed.startsWith("/\\")) return fallback;
  if (/[\x00-\x1f\x7f\\]/.test(trimmed)) return fallback;
  if (trimmed.includes("://")) return fallback;
  return trimmed;
}

export function LoginForm({ nextPath = "/virtual-hq" }: LoginFormProps) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);

    const normalizedEmail = email.trim();
    if (!normalizedEmail || !normalizedEmail.includes("@")) {
      setErrorMessage("Veuillez saisir une adresse email valide.");
      return;
    }
    if (!password) {
      setErrorMessage("Veuillez saisir votre mot de passe.");
      return;
    }

    setSubmitting(true);
    try {
      await apiRequest("/api/auth/login", {
        method: "POST",
        body: { email: normalizedEmail, password },
      });
      const safeTarget = safeNextPath(nextPath, "/virtual-hq");
      router.push(safeTarget);
      router.refresh();
    } catch (error) {
      if (error instanceof ApiError) {
        setErrorMessage(error.message);
      } else {
        setErrorMessage("Erreur inattendue lors de la connexion.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25 }}
      className="nexora-panel w-full max-w-md rounded-2xl p-6 shadow-2xl sm:p-8"
    >
      <div className="mb-6">
        <BrandLogo subtitle="Quartier Général · Direction Founder & CEO" />
        <h1 className="mt-6 text-xl font-semibold text-white">Connexion sécurisée</h1>
        <p className="mt-1 text-sm text-nexora-muted">
          Connectez-vous pour piloter vos équipes IA, vos missions et la gouvernance de NEXORA.
        </p>
      </div>

      {errorMessage ? (
        <div
          role="alert"
          className="mb-4 flex items-start gap-2.5 rounded-xl border border-nexora-pink/50 bg-nexora-pink/10 px-3.5 py-2.5 text-sm text-nexora-pink"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{errorMessage}</span>
        </div>
      ) : null}

      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <div>
          <label htmlFor="email" className="mb-1.5 block font-mono text-xs uppercase tracking-wider text-nexora-muted">
            Email CEO
          </label>
          <div className="relative">
            <Mail className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-nexora-muted" />
            <input
              id="email"
              name="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="ceo@nexora.dev"
              className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] py-2.5 pl-10 pr-3 text-sm text-white placeholder:text-nexora-muted/60 focus:border-nexora-cyan focus:outline-none"
            />
          </div>
        </div>

        <div>
          <label htmlFor="password" className="mb-1.5 block font-mono text-xs uppercase tracking-wider text-nexora-muted">
            Mot de passe
          </label>
          <div className="relative">
            <Lock className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-nexora-muted" />
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••••••"
              className="w-full rounded-xl border border-nexora-border bg-[#0d0e1f] py-2.5 pl-10 pr-3 text-sm text-white placeholder:text-nexora-muted/60 focus:border-nexora-cyan focus:outline-none"
            />
          </div>
        </div>

        <button
          type="submit"
          disabled={submitting}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-nexora-cyan/60 bg-nexora-cyan/15 px-4 py-2.5 font-mono text-sm font-medium text-nexora-cyan transition hover:bg-nexora-cyan/25 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {submitting ? "Vérification en cours..." : "Accéder à NEXORA"}
          <ArrowRight className="h-4 w-4" />
        </button>
      </form>
    </motion.div>
  );
}
