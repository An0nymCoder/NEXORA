"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { EventEnvelope, NexoraEventType, SseConnectionState } from "@/lib/types";

const TRACKED_EVENTS: NexoraEventType[] = [
  "organization.updated",
  "department.updated",
  "agent.updated",
  "agent.status_changed",
  "audit.created",
  "system.health_changed",
  "conversation.message_created",
  "mission.created",
  "mission.updated",
  "mission.status_changed",
  "mission.delegated",
  "mission.report_generated",
  "runtime.session_started",
  "runtime.progress",
  "runtime.tool_requested",
  "runtime.permission_required",
  "runtime.error",
  "runtime.session_completed",
  "runtime.session_interrupted",
  "skill.discovered",
  "skill.imported",
  "skill.analyzed",
  "skill.status_changed",
  "skill.distributed",
  "awa.plan_created",
  "awa.draft_approved",
  "awa.draft_rejected",
  "awa.conversation_turn",
  "mission.cancelled",
  "orchestration.created",
  "orchestration.updated",
  "task.assigned",
  "task.reassigned",
  "task.ready",
  "task.blocked",
  "collaboration.requested",
  "collaboration.accepted",
  "collaboration.rejected",
  "agent.message.created",
  "workflow.created",
  "workflow.transitioned",
  "workflow.blocked",
  "governance.approval_required",
  "governance.approved",
  "governance.rejected",
];

const MAX_RECONNECT_ATTEMPTS = 5;

/** Compute bounded exponential backoff with subtractive jitter (prevents thundering herd). */
function computeBackoffDelayMs(attempt: number): number {
  const baseDelay = Math.min(15000, 1000 * 2 ** Math.max(0, attempt - 1));
  const jitterWindow = Math.min(250, Math.floor(baseDelay * 0.2));
  const jitter = Math.floor(Math.random() * (jitterWindow + 1));
  return Math.max(250, baseDelay - jitter);
}

/** Optional debounce helper for refresh callbacks triggered by rapid event bursts. */
export function debounceEventCallback(fn: () => void, waitMs = 250): {
  trigger: () => void;
  cancel: () => void;
} {
  let timer: ReturnType<typeof setTimeout> | null = null;
  return {
    trigger() {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        timer = null;
        fn();
      }, waitMs);
    },
    cancel() {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
    },
  };
}

interface UseNexoraEventsOptions {
  enabled?: boolean;
  onEvent?: (event: EventEnvelope) => void;
  /** Optional debounce window (ms) before delivering burst events via onEvent. */
  debounceMs?: number;
}

export function useNexoraEvents(options: UseNexoraEventsOptions = {}) {
  const { enabled = true, onEvent, debounceMs = 0 } = options;
  const [status, setStatus] = useState<SseConnectionState>(
    enabled ? "reconnecting" : "disconnected",
  );
  const [lastSequenceId, setLastSequenceId] = useState<number>(0);

  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;
  const debounceMsRef = useRef(debounceMs);
  debounceMsRef.current = debounceMs;

  const seenSequencesRef = useRef<Set<number>>(new Set());
  const lastSeqRef = useRef<number>(0);
  const attemptsRef = useRef<number>(0);
  const esRef = useRef<EventSource | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const unmountedRef = useRef<boolean>(false);

  const cleanup = useCallback(() => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    if (debounceTimerRef.current) {
      clearTimeout(debounceTimerRef.current);
      debounceTimerRef.current = null;
    }
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }
  }, []);

  const connect = useCallback(() => {
    if (!enabled || unmountedRef.current || typeof EventSource === "undefined") {
      setStatus("disconnected");
      return;
    }

    cleanup();
    setStatus("reconnecting");

    const url =
      lastSeqRef.current > 0
        ? `/api/events/stream?last_event_id=${lastSeqRef.current}`
        : "/api/events/stream";

    const es = new EventSource(url);
    esRef.current = es;

    es.addEventListener("connected", () => {
      if (unmountedRef.current) return;
      attemptsRef.current = 0;
      setStatus("connected");
    });

    es.addEventListener("heartbeat", () => {
      if (unmountedRef.current) return;
      setStatus("connected");
    });

    for (const eventType of TRACKED_EVENTS) {
      es.addEventListener(eventType, (rawEvent) => {
        if (unmountedRef.current) return;
        const message = rawEvent as MessageEvent<string>;
        let parsed: EventEnvelope | null = null;
        try {
          parsed = JSON.parse(message.data) as EventEnvelope;
        } catch {
          return;
        }

        if (!parsed || typeof parsed !== "object") {
          return;
        }

        if (typeof parsed.sequence_id === "number") {
          if (seenSequencesRef.current.has(parsed.sequence_id)) {
            return;
          }
          seenSequencesRef.current.add(parsed.sequence_id);
          if (seenSequencesRef.current.size > 500) {
            const oldest = seenSequencesRef.current.values().next().value;
            if (typeof oldest === "number") {
              seenSequencesRef.current.delete(oldest);
            }
          }
          lastSeqRef.current = Math.max(lastSeqRef.current, parsed.sequence_id);
          setLastSequenceId(lastSeqRef.current);
        }

        const waitMs = debounceMsRef.current;
        if (waitMs > 0) {
          const latestEvent = parsed;
          if (debounceTimerRef.current) {
            clearTimeout(debounceTimerRef.current);
          }
          debounceTimerRef.current = setTimeout(() => {
            debounceTimerRef.current = null;
            if (!unmountedRef.current) {
              onEventRef.current?.(latestEvent);
            }
          }, waitMs);
        } else {
          onEventRef.current?.(parsed);
        }
      });
    }

    es.onerror = () => {
      if (unmountedRef.current) return;
      es.close();
      esRef.current = null;

      attemptsRef.current += 1;
      if (attemptsRef.current > MAX_RECONNECT_ATTEMPTS) {
        setStatus("disconnected");
        return;
      }

      setStatus("reconnecting");
      const delayMs = computeBackoffDelayMs(attemptsRef.current);
      timerRef.current = setTimeout(() => {
        if (!unmountedRef.current) {
          connect();
        }
      }, delayMs);
    };
  }, [cleanup, enabled]);

  useEffect(() => {
    unmountedRef.current = false;
    if (enabled) {
      connect();
    } else {
      setStatus("disconnected");
    }

    function handleOnline() {
      if (enabled && !unmountedRef.current && !esRef.current) {
        attemptsRef.current = 0;
        connect();
      }
    }

    function handleVisibilityChange() {
      if (
        enabled &&
        !unmountedRef.current &&
        typeof document !== "undefined" &&
        document.visibilityState === "visible" &&
        !esRef.current
      ) {
        attemptsRef.current = 0;
        connect();
      }
    }

    if (typeof window !== "undefined") {
      window.addEventListener("online", handleOnline);
    }
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", handleVisibilityChange);
    }

    return () => {
      unmountedRef.current = true;
      if (typeof window !== "undefined") {
        window.removeEventListener("online", handleOnline);
      }
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", handleVisibilityChange);
      }
      cleanup();
    };
  }, [cleanup, connect, enabled]);

  const reconnect = useCallback(() => {
    attemptsRef.current = 0;
    connect();
  }, [connect]);

  return {
    status,
    lastSequenceId,
    reconnect,
  };
}
