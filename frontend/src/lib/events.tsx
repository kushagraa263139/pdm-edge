import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";

export type LiveEvent = { type: string; data: any; ts: string };
type Listener = (e: LiveEvent) => void;

type Ctx = {
  connected: boolean;
  status: any | null;
  lastEvent: LiveEvent | null;
  subscribe: (fn: Listener) => () => void;
  refreshStatus: () => void;
};

const EventsCtx = createContext<Ctx | null>(null);
const TYPES = ["status", "recording", "alarm", "agent_run", "recommendation", "governance", "error"];

/** One shared Server-Sent Events connection; pages subscribe to refresh when relevant data changes. */
export function EventsProvider({ children }: { children: ReactNode }) {
  const [connected, setConnected] = useState(false);
  const [status, setStatus] = useState<any | null>(null);
  const [lastEvent, setLastEvent] = useState<LiveEvent | null>(null);
  const listeners = useRef(new Set<Listener>());

  const refreshStatus = useCallback(() => {
    api.get("/runtime").then(setStatus).catch(() => undefined);
  }, []);

  useEffect(() => {
    let es: EventSource | null = null;
    let retry: number | undefined;
    // `?nostream` disables the live stream (static captures / headless screenshots only).
    if (new URLSearchParams(window.location.search).has("nostream")) {
      refreshStatus();
      setConnected(true);
      return;
    }
    const open = () => {
      es = new EventSource("/api/stream");
      es.onopen = () => setConnected(true);
      es.onerror = () => {
        setConnected(false);
        es?.close();
        retry = window.setTimeout(open, 3000);
      };
      for (const t of TYPES) {
        es.addEventListener(t, (m) => {
          const raw = JSON.parse((m as MessageEvent).data);
          const ev: LiveEvent = raw.type ? raw : { type: t, data: raw, ts: new Date().toISOString() };
          if (ev.type === "status") setStatus(ev.data);
          setLastEvent(ev);
          listeners.current.forEach((fn) => fn(ev));
        });
      }
    };
    open();
    const poll = window.setInterval(refreshStatus, 10000);
    return () => {
      es?.close();
      window.clearTimeout(retry);
      window.clearInterval(poll);
    };
  }, [refreshStatus]);

  const subscribe = useCallback((fn: Listener) => {
    listeners.current.add(fn);
    return () => {
      listeners.current.delete(fn);
    };
  }, []);

  return (
    <EventsCtx.Provider value={{ connected, status, lastEvent, subscribe, refreshStatus }}>{children}</EventsCtx.Provider>
  );
}

export function useEvents() {
  const c = useContext(EventsCtx);
  if (!c) throw new Error("EventsProvider missing");
  return c;
}

/** Fetch `path`; refetch when any of `refreshOn` event types arrives (debounced). */
export function useLive<T = any>(path: string | null, refreshOn: string[] = [], intervalMs?: number) {
  const { subscribe } = useEvents();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const timer = useRef<number | undefined>();

  const load = useCallback(() => {
    if (!path) return;
    api
      .get<T>(path)
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [path]);

  useEffect(() => {
    setLoading(true);
    load();
  }, [load]);

  const key = refreshOn.join(",");
  useEffect(() => {
    if (!refreshOn.length) return;
    return subscribe((e) => {
      if (refreshOn.includes(e.type)) {
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(load, 250);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subscribe, load, key]);

  useEffect(() => {
    if (!intervalMs) return;
    const t = window.setInterval(load, intervalMs);
    return () => window.clearInterval(t);
  }, [load, intervalMs]);

  return { data, error, loading, reload: load };
}
