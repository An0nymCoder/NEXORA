import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useNexoraEvents } from "@/hooks/useNexoraEvents";

class MockEventSource {
  static instances: MockEventSource[] = [];
  url: string;
  listeners: Record<string, Array<(ev: MessageEvent) => void>> = {};
  onerror: ((ev: Event) => void) | null = null;
  closed = false;

  constructor(url: string) {
    this.url = url;
    MockEventSource.instances.push(this);
  }

  addEventListener(type: string, cb: (ev: MessageEvent) => void) {
    this.listeners[type] = this.listeners[type] ?? [];
    this.listeners[type].push(cb);
  }

  emit(type: string, data: unknown) {
    const event = { data: JSON.stringify(data) } as MessageEvent;
    for (const cb of this.listeners[type] ?? []) {
      cb(event);
    }
  }

  close() {
    this.closed = true;
  }
}

describe("useNexoraEvents SSE hook", () => {
  beforeEach(() => {
    MockEventSource.instances = [];
    vi.useFakeTimers();
    vi.stubGlobal("EventSource", MockEventSource);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("deduplicates events by sequence_id and stops after bounded reconnect attempts", () => {
    const onEvent = vi.fn();
    const { result } = renderHook(() => useNexoraEvents({ enabled: true, onEvent }));

    expect(result.current.status).toBe("reconnecting");
    const first = MockEventSource.instances[0];
    expect(first.url).toBe("/api/events/stream");

    act(() => {
      first.emit("connected", { status: "connected" });
    });
    expect(result.current.status).toBe("connected");

    const samplePayload = {
      id: "e1",
      sequence_id: 10,
      type: "agent.updated",
      aggregate_type: "agent",
      aggregate_id: "ag-1",
      actor_id: "ceo",
      correlation_id: null,
      payload: {},
      created_at: "2026-12-18T20:35:00Z",
    };

    act(() => {
      first.emit("agent.updated", samplePayload);
      first.emit("agent.updated", samplePayload);
    });
    expect(onEvent).toHaveBeenCalledTimes(1);
    expect(result.current.lastSequenceId).toBe(10);

    // Trigger error -> reconnecting with last_event_id=10
    act(() => {
      first.onerror?.(new Event("error"));
    });
    expect(result.current.status).toBe("reconnecting");

    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(MockEventSource.instances.length).toBe(2);
    expect(MockEventSource.instances[1].url).toBe("/api/events/stream?last_event_id=10");

    // Exhaust remaining reconnect attempts (attempts 2..6 -> disconnected)
    for (let i = 1; i <= 5; i += 1) {
      const current = MockEventSource.instances[MockEventSource.instances.length - 1];
      act(() => {
        current.onerror?.(new Event("error"));
        vi.advanceTimersByTime(20000);
      });
    }

    expect(result.current.status).toBe("disconnected");
  });
});
