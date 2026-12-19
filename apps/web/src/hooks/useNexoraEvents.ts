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
];

const MAX_RECONNECT_ATTEMPTS = 5;

interface UseNexoraEventsOptions {
  enabled?: boolean;
  onEvent?: (event: EventEnvelope) => void;
}

export function useNexoraEvents(options: UseNexoraEventsOptions = {}) {
  const { enabled = true, onEvent } = options;
  const [status, setStatus] = useState<SseConnectionState>(
    enabled ? "reconnecting" : "disconnected",
  );
  const [lastSequenceId, setLastSequenceId] = useState<number>(0);

  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  const seenSequencesRef = useRef<Set<number>>(new Set());
  const lastSeqRef = useRef<number>(0);
  const attemptsRef = useRef<number>(0);
  const esRef = useRef<EventSource | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const unmountedRef = useRef<boolean>(false);

  const cleanup = useCallback(() => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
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

        if (eventType === "system.health_changed" && !("sequence_id" in parsed)) {
          setStatus("reconnecting");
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

        onEventRef.current?.(parsed);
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
      const delayMs = Math.min(15000, 1000 * 2 ** (attemptsRef.current - 1));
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
    return () => {
      unmountedRef.current = true;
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
