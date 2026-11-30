import { useEffect, useRef, useState } from "react";
import { gql } from "../api/client";
import { Q_EVENTS, S_EVENTS, S_TELEMETRY } from "../api/operations";
import { subscribe } from "../api/subscriptions";
import type { Device, AssistantEvent } from "../api/types";

/** Connected devices, refreshed several times a second. */
export function useTelemetry(intervalMs = 200): { devices: Device[]; live: boolean } {
  const [devices, setDevices] = useState<Device[]>([]);
  const [live, setLive] = useState(false);
  useEffect(
    () =>
      subscribe<{ telemetry: Device[] }>(
        S_TELEMETRY,
        { ms: intervalMs },
        (d) => {
          setDevices(d.telemetry);
          setLive(true);
        },
        () => setLive(false),
      ),
    [intervalMs],
  );
  return { devices, live };
}

/** Recent activity plus everything that happens from now on. */
export function useEvents(limit = 300, onEvent?: (e: AssistantEvent) => void): AssistantEvent[] {
  const [events, setEvents] = useState<AssistantEvent[]>([]);
  const callback = useRef(onEvent);
  callback.current = onEvent;
  useEffect(() => {
    let alive = true;
    gql<{ events: AssistantEvent[] }>(Q_EVENTS, { limit })
      .then((d) => alive && setEvents((cur) => merge(d.events, cur, limit)))
      .catch(() => undefined);
    const stop = subscribe<{ events: AssistantEvent }>(S_EVENTS, {}, (d) => {
      setEvents((cur) => merge(cur, [d.events], limit));
      callback.current?.(d.events);
    });
    return () => {
      alive = false;
      stop();
    };
  }, [limit]);
  return events;
}

function merge(a: AssistantEvent[], b: AssistantEvent[], limit: number): AssistantEvent[] {
  const byId = new Map<number, AssistantEvent>();
  for (const e of [...a, ...b]) byId.set(e.id, e);
  return [...byId.values()].sort((x, y) => x.id - y.id).slice(-limit);
}
