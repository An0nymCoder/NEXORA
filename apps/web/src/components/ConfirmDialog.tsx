"use client";

import { AlertTriangle } from "lucide-react";

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  destructive?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "Confirmer",
  cancelLabel = "Annuler",
  destructive = false,
  busy = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-dialog-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
    >
      <div className="nexora-panel w-full max-w-md rounded-2xl p-6 shadow-2xl">
        <div className="flex items-start gap-3">
          <div
            className={`mt-0.5 rounded-xl border p-2 ${
              destructive
                ? "border-nexora-pink/50 bg-nexora-pink/15 text-nexora-pink"
                : "border-nexora-amber/50 bg-nexora-amber/15 text-nexora-amber"
            }`}
          >
            <AlertTriangle className="h-5 w-5" />
          </div>
          <div>
            <h2 id="confirm-dialog-title" className="text-lg font-semibold text-white">
              {title}
            </h2>
            <p className="mt-1.5 text-sm text-nexora-muted">{description}</p>
          </div>
        </div>

        <div className="mt-6 flex justify-end gap-2.5">
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            className="rounded-xl border border-nexora-border bg-nexora-panel px-4 py-2 font-mono text-xs text-nexora-muted transition hover:text-white disabled:opacity-50"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className={`rounded-xl border px-4 py-2 font-mono text-xs font-medium transition disabled:opacity-50 ${
              destructive
                ? "border-nexora-pink/60 bg-nexora-pink/20 text-nexora-pink hover:bg-nexora-pink/30"
                : "border-nexora-cyan/60 bg-nexora-cyan/20 text-nexora-cyan hover:bg-nexora-cyan/30"
            }`}
          >
            {busy ? "Traitement..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
