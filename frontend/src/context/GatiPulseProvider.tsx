"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { usePathname } from "next/navigation";
import {
  acknowledgeAlertApi,
  clearCorridorApi,
  fetchAlerts,
  fetchCorridors,
  fetchJunctions,
  triggerCorridorApi,
  WS_BASE_URL,
} from "@/lib/api";
import type {
  AlertItem,
  CorridorEvent,
  Junction,
  Language,
  WsTelemetryMessage,
} from "@/types/gatipulse";

export type WsStatus = "connecting" | "connected" | "reconnecting" | "offline";

interface GatiPulseContextValue {
  language: Language;
  setLanguage: (lang: Language) => void;
  toggleLanguage: () => void;
  junctions: Junction[];
  alerts: AlertItem[];
  corridors: CorridorEvent[];
  wsStatus: WsStatus;
  backendError: string | null;
  loadingInitial: boolean;
  lastServerTime: string | null;
  wsJunctionFilter: number | null;
  setWsJunctionFilter: (junctionId: number | null) => void;
  refreshAll: () => Promise<void>;
  acknowledgeAlert: (
    alertId: number,
    acknowledgedBy?: string,
    dispatchNote?: string
  ) => Promise<void>;
  triggerCorridor: (payload: {
    origin_junction_id: number;
    downstream_junction_ids: number[];
    priority_approach: string;
    vehicle_class?: string;
    ttl_seconds?: number;
  }) => Promise<CorridorEvent>;
  clearCorridor: (corridorId: string) => Promise<void>;
}

const GatiPulseContext = createContext<GatiPulseContextValue | null>(null);

export function GatiPulseProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isConstableRoute = pathname?.startsWith("/constable") ?? false;

  const [language, setLanguageState] = useState<Language>("en");
  const [junctions, setJunctions] = useState<Junction[]>([]);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [corridors, setCorridors] = useState<CorridorEvent[]>([]);
  const [wsStatus, setWsStatus] = useState<WsStatus>("connecting");
  const [backendError, setBackendError] = useState<string | null>(null);
  const [loadingInitial, setLoadingInitial] = useState<boolean>(true);
  const [lastServerTime, setLastServerTime] = useState<string | null>(null);
  const [wsJunctionFilter, setWsJunctionFilter] = useState<number | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const retryCountRef = useRef<number>(0);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem("gatipulse_lang");
      if (saved === "en" || saved === "hi") {
        setLanguageState(saved);
      }
    } catch {
      // ignore localStorage access restriction
    }
  }, []);

  const setLanguage = useCallback((lang: Language) => {
    setLanguageState(lang);
    try {
      window.localStorage.setItem("gatipulse_lang", lang);
    } catch {
      // ignore
    }
  }, []);

  const toggleLanguage = useCallback(() => {
    setLanguage(language === "en" ? "hi" : "en");
  }, [language, setLanguage]);

  const refreshAll = useCallback(async () => {
    try {
      const [jList, aList, cList] = await Promise.all([
        fetchJunctions(),
        fetchAlerts(false),
        fetchCorridors(),
      ]);
      setJunctions(jList);
      setAlerts(aList);
      setCorridors(cList);
      setBackendError(null);
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Unable to reach GatiPulse FastAPI backend.";
      setBackendError(msg);
    } finally {
      setLoadingInitial(false);
    }
  }, []);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    // On /constable, wait until the constable selects a junction so patchy 4G isn't flooded
    if (isConstableRoute && wsJunctionFilter === null) {
      setWsStatus("connecting");
      return;
    }

    let unmounted = false;
    retryCountRef.current = 0;

    const connectWs = () => {
      if (unmounted) return;
      setWsStatus(retryCountRef.current > 0 ? "reconnecting" : "connecting");

      const query =
        wsJunctionFilter !== null ? `?junction_id=${wsJunctionFilter}` : "";
      const ws = new WebSocket(`${WS_BASE_URL}/ws/junctions${query}`);
      wsRef.current = ws;

      ws.onopen = () => {
        if (unmounted) return;
        retryCountRef.current = 0;
        setWsStatus("connected");
        setBackendError(null);
      };

      ws.onmessage = (event) => {
        if (unmounted) return;
        try {
          const msg = JSON.parse(String(event.data)) as WsTelemetryMessage;
          if (msg.event !== "telemetry_tick") return;
          setLastServerTime(msg.server_time);

          const feedById = new Map(msg.feeds.map((f) => [f.junction_id, f]));
          const idleById = new Map(
            msg.awaiting_or_idle_junctions.map((f) => [f.junction_id, f])
          );

          const mergedAlerts: AlertItem[] = [];
          const seenAlertIds = new Set<number>();
          for (const f of msg.feeds) {
            for (const a of f.active_alerts) {
              if (!seenAlertIds.has(a.id)) {
                seenAlertIds.add(a.id);
                mergedAlerts.push(a);
              }
            }
          }
          for (const f of msg.awaiting_or_idle_junctions) {
            for (const a of f.active_alerts) {
              if (!seenAlertIds.has(a.id)) {
                seenAlertIds.add(a.id);
                mergedAlerts.push(a);
              }
            }
          }

          setJunctions((prev) => {
            if (prev.length === 0) return prev;
            return prev.map((j) => {
              const active = feedById.get(j.id);
              if (active) {
                return {
                  ...j,
                  status: active.status,
                  last_error: null,
                  telemetry: {
                    ...j.telemetry,
                    status: active.status,
                    recorded_at: active.recorded_at,
                    frame_index: active.frame_index,
                    stream_fps: active.stream_fps,
                    total_pcu: active.total_pcu,
                    overall_congestion_score: active.overall_congestion_score,
                    congestion_level: active.congestion_level,
                    lanes: active.lanes,
                    signal_recommendation: {
                      cycle_length_sec: j.cycle_length_sec,
                      min_green_sec: j.min_green_sec,
                      max_green_sec: j.max_green_sec,
                      mode: active.emergency_override
                        ? "EMERGENCY_CORRIDOR_PRIORITY"
                        : active.total_pcu > 0
                        ? "ADAPTIVE_PCU"
                        : "FIXED_BASELINE",
                      baseline_timings: active.baseline_timings,
                      recommended_green_splits: active.recommended_green_splits,
                      deltas_sec: active.deltas_sec,
                      recommendation_summary: active.advisor_summary || "",
                    },
                    active_alerts: active.active_alerts,
                    last_error: null,
                  },
                };
              }
              const idle = idleById.get(j.id);
              if (idle) {
                return {
                  ...j,
                  status: idle.status,
                  last_error: idle.last_error ?? null,
                  telemetry: {
                    ...j.telemetry,
                    status: idle.status,
                    last_error: idle.last_error ?? null,
                    active_alerts: idle.active_alerts,
                  },
                };
              }
              return j;
            });
          });

          if (wsJunctionFilter !== null) {
            setAlerts((prev) => {
              const otherJunctionAlerts = prev.filter(
                (a) => a.junction_id !== wsJunctionFilter
              );
              const nextFiltered = mergedAlerts.filter(
                (a) => !a.acknowledged && a.junction_id === wsJunctionFilter
              );
              return [...nextFiltered, ...otherJunctionAlerts].sort(
                (a, b) =>
                  new Date(b.created_at).getTime() -
                  new Date(a.created_at).getTime()
              );
            });
          } else if (mergedAlerts.length > 0 || msg.feeds.length > 0) {
            setAlerts((prev) => {
              if (mergedAlerts.length === 0) return prev;
              const byId = new Map(prev.map((a) => [a.id, a]));
              for (const a of mergedAlerts) {
                byId.set(a.id, a);
              }
              return Array.from(byId.values())
                .filter((a) => !a.acknowledged)
                .sort(
                  (a, b) =>
                    new Date(b.created_at).getTime() -
                    new Date(a.created_at).getTime()
                );
            });
          }
        } catch {
          // ignore malformed WS frames
        }
      };

      ws.onerror = () => {
        if (!unmounted) {
          setWsStatus("reconnecting");
        }
      };

      ws.onclose = () => {
        if (unmounted) return;
        retryCountRef.current += 1;
        setWsStatus(retryCountRef.current > 4 ? "offline" : "reconnecting");
        const delayMs = Math.min(1000 * retryCountRef.current, 6000);
        reconnectTimerRef.current = setTimeout(connectWs, delayMs);
      };
    };

    connectWs();

    return () => {
      unmounted = true;
      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
      }
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, [isConstableRoute, wsJunctionFilter]);

  const acknowledgeAlert = useCallback(
    async (
      alertId: number,
      acknowledgedBy = "ICCC Duty Officer",
      dispatchNote?: string
    ) => {
      await acknowledgeAlertApi(alertId, acknowledgedBy, dispatchNote);
      setAlerts((prev) => prev.filter((a) => a.id !== alertId));
      await refreshAll();
    },
    [refreshAll]
  );

  const triggerCorridor = useCallback(
    async (payload: {
      origin_junction_id: number;
      downstream_junction_ids: number[];
      priority_approach: string;
      vehicle_class?: string;
      ttl_seconds?: number;
    }) => {
      const evt = await triggerCorridorApi(payload);
      await refreshAll();
      return evt;
    },
    [refreshAll]
  );

  const clearCorridor = useCallback(
    async (corridorId: string) => {
      await clearCorridorApi(corridorId);
      await refreshAll();
    },
    [refreshAll]
  );

  const value = useMemo<GatiPulseContextValue>(
    () => ({
      language,
      setLanguage,
      toggleLanguage,
      junctions,
      alerts,
      corridors,
      wsStatus,
      backendError,
      loadingInitial,
      lastServerTime,
      wsJunctionFilter,
      setWsJunctionFilter,
      refreshAll,
      acknowledgeAlert,
      triggerCorridor,
      clearCorridor,
    }),
    [
      language,
      setLanguage,
      toggleLanguage,
      junctions,
      alerts,
      corridors,
      wsStatus,
      backendError,
      loadingInitial,
      lastServerTime,
      wsJunctionFilter,
      refreshAll,
      acknowledgeAlert,
      triggerCorridor,
      clearCorridor,
    ]
  );

  return (
    <GatiPulseContext.Provider value={value}>
      {children}
    </GatiPulseContext.Provider>
  );
}

export function useGatiPulse(): GatiPulseContextValue {
  const ctx = useContext(GatiPulseContext);
  if (!ctx) {
    throw new Error("useGatiPulse must be used within GatiPulseProvider");
  }
  return ctx;
}
