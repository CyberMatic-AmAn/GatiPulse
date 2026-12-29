"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Languages,
  MapPin,
  Radio,
  RefreshCw,
  ShieldCheck,
  Siren,
  WifiOff,
} from "lucide-react";
import { useGatiPulse } from "@/context/GatiPulseProvider";
import { getCopy, translateLane } from "@/lib/i18n";
import {
  formatUtcTime,
  getBandVisuals,
  getJunctionBand,
} from "@/lib/traffic-utils";
import type { AlertItem, Language } from "@/types/gatipulse";

const STORAGE_KEY = "gatipulse_constable_junction_id";

function getAlertBadge(
  alert: AlertItem,
  lang: Language,
  copy: ReturnType<typeof getCopy>
) {
  switch (alert.alert_type) {
    case "emergency_corridor":
      return {
        label: copy.constableAlertCorridor,
        cardBorder: "border-red-600 bg-white",
        headerBg: "bg-red-700 text-white",
        icon: <Siren className="h-5 w-5 shrink-0" />,
      };
    case "stalled_vehicle":
      return {
        label: copy.constableAlertStalled,
        cardBorder: "border-amber-600 bg-white",
        headerBg: "bg-amber-600 text-white",
        icon: <AlertTriangle className="h-5 w-5 shrink-0" />,
      };
    case "severe_spillback":
      return {
        label: copy.constableAlertSpillback,
        cardBorder: "border-red-600 bg-white",
        headerBg: "bg-red-600 text-white",
        icon: <AlertTriangle className="h-5 w-5 shrink-0" />,
      };
    case "stream_dropout":
      return {
        label: copy.constableAlertDropout,
        cardBorder: "border-slate-700 bg-white",
        headerBg: "bg-slate-800 text-white",
        icon: <WifiOff className="h-5 w-5 shrink-0" />,
      };
    default:
      return {
        label: `${copy.constableAlertOther} (${lang.toUpperCase()})`,
        cardBorder: "border-slate-800 bg-white",
        headerBg: "bg-slate-900 text-white",
        icon: <AlertTriangle className="h-5 w-5 shrink-0" />,
      };
  }
}

export default function ConstableMobilePage() {
  const {
    language,
    toggleLanguage,
    junctions,
    alerts,
    wsStatus,
    backendError,
    loadingInitial,
    setWsJunctionFilter,
    refreshAll,
    acknowledgeAlert,
  } = useGatiPulse();

  const copy = getCopy(language);

  const [selectedJunctionId, setSelectedJunctionId] = useState<number | null>(
    null
  );
  const [resolvingId, setResolvingId] = useState<number | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);

  // Restore saved intersection or default to first registered junction
  useEffect(() => {
    if (junctions.length === 0) {
      setSelectedJunctionId(null);
      return;
    }

    setSelectedJunctionId((current) => {
      if (current !== null && junctions.some((j) => j.id === current)) {
        return current;
      }
      try {
        const saved = window.localStorage.getItem(STORAGE_KEY);
        if (saved) {
          const parsed = Number(saved);
          if (junctions.some((j) => j.id === parsed)) {
            return parsed;
          }
        }
      } catch {
        // ignore storage restrictions
      }
      return junctions[0].id;
    });
  }, [junctions]);

  // Connect WebSocket filtered strictly to the constable's selected junction ID
  useEffect(() => {
    setWsJunctionFilter(selectedJunctionId);
    return () => {
      setWsJunctionFilter(null);
    };
  }, [selectedJunctionId, setWsJunctionFilter]);

  const handleSelectJunction = (nextId: number) => {
    setSelectedJunctionId(nextId);
    setActionError(null);
    try {
      window.localStorage.setItem(STORAGE_KEY, String(nextId));
    } catch {
      // ignore
    }
  };

  const selectedJunction = useMemo(
    () => junctions.find((j) => j.id === selectedJunctionId) ?? null,
    [junctions, selectedJunctionId]
  );

  // Filter real unacknowledged alerts to the constable's junction, CRITICAL first
  const junctionAlerts = useMemo(() => {
    if (selectedJunctionId === null) return [];
    return alerts
      .filter((a) => !a.acknowledged && a.junction_id === selectedJunctionId)
      .sort((a, b) => {
        const aCrit =
          a.severity === "CRITICAL" || a.alert_type === "emergency_corridor"
            ? 1
            : 0;
        const bCrit =
          b.severity === "CRITICAL" || b.alert_type === "emergency_corridor"
            ? 1
            : 0;
        if (aCrit !== bCrit) return bCrit - aCrit;
        return (
          new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
        );
      });
  }, [alerts, selectedJunctionId]);

  const handleMarkResolved = async (alertId: number) => {
    setResolvingId(alertId);
    setActionError(null);
    try {
      const officerLabel =
        language === "hi"
          ? "फील्ड ट्रैफिक सिपाही (मोबाइल)"
          : "Field Traffic Constable (Mobile)";
      await acknowledgeAlert(
        alertId,
        officerLabel,
        "Resolved on ground via /constable mobile view"
      );
    } catch (err) {
      setActionError(
        err instanceof Error
          ? err.message
          : "Network failed while marking resolved. Please retry."
      );
    } finally {
      setResolvingId(null);
    }
  };

  const handleManualSync = async () => {
    setSyncing(true);
    setActionError(null);
    await refreshAll();
    setSyncing(false);
  };

  const wsBadge = (() => {
    if (wsStatus === "connected") {
      return {
        text: copy.wsLive,
        cls: "border-emerald-700 bg-emerald-50 text-emerald-950",
        icon: <Activity className="h-4 w-4 text-emerald-700" />,
      };
    }
    if (wsStatus === "connecting" || wsStatus === "reconnecting") {
      return {
        text: copy.wsReconnecting,
        cls: "border-amber-700 bg-amber-100 text-amber-950",
        icon: <Radio className="h-4 w-4 animate-pulse text-amber-800" />,
      };
    }
    return {
      text: copy.wsOffline,
      cls: "border-red-700 bg-red-100 text-red-950",
      icon: <WifiOff className="h-4 w-4 text-red-700" />,
    };
  })();

  const selectedBandVis = selectedJunction
    ? getBandVisuals(getJunctionBand(selectedJunction), language)
    : null;

  return (
    <div className="mx-auto max-w-lg space-y-4 pb-10">
      {/* High-Contrast Sunlight-Readable Mobile Header */}
      <header className="rounded-2xl border-2 border-slate-900 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Link
              href="/"
              className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-slate-950 text-white"
              aria-label={copy.backToOverview}
            >
              <ShieldCheck className="h-6 w-6" />
            </Link>
            <div>
              <h1 className="text-lg font-extrabold leading-tight text-slate-950">
                {copy.constableHeaderTitle}
              </h1>
              <p className="text-xs font-bold text-slate-700">
                {copy.constableHeaderSub}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={toggleLanguage}
            className="inline-flex min-h-[48px] cursor-pointer items-center gap-2 rounded-xl border-2 border-slate-950 bg-slate-950 px-4 text-sm font-extrabold text-white active:bg-slate-800"
            aria-label="Switch language EN or Hindi"
          >
            <Languages className="h-4 w-4" />
            <span>{language === "en" ? "EN / हिंदी" : "हिंदी / EN"}</span>
          </button>
        </div>

        {/* Connection + Manual Sync Row (48px touch targets) */}
        <div className="mt-3 flex items-center justify-between gap-2">
          <div
            className={`inline-flex min-h-[44px] flex-1 items-center gap-2 rounded-xl border-2 px-3 text-xs font-extrabold ${wsBadge.cls}`}
          >
            {wsBadge.icon}
            <span className="gp-tabular truncate">{wsBadge.text}</span>
          </div>

          <button
            type="button"
            disabled={syncing}
            onClick={() => void handleManualSync()}
            className="inline-flex min-h-[48px] cursor-pointer items-center gap-1.5 rounded-xl border-2 border-slate-900 bg-white px-4 text-xs font-extrabold text-slate-950 active:bg-slate-100 disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${syncing ? "animate-spin" : ""}`} />
            <span>{copy.constableSyncNow}</span>
          </button>
        </div>

        {(backendError || wsStatus === "offline" || wsStatus === "reconnecting") && (
          <div className="mt-3 rounded-xl border-2 border-amber-700 bg-amber-50 px-3 py-2 text-xs font-bold text-amber-950">
            {backendError || copy.constablePatchyNetwork}
          </div>
        )}
      </header>

      {/* Live Junction Selector */}
      <section className="rounded-2xl border-2 border-slate-900/20 bg-white p-4 shadow-sm">
        <label
          htmlFor="constable-junction-select"
          className="flex items-center gap-2 text-sm font-extrabold text-slate-950"
        >
          <MapPin className="h-4 w-4 text-blue-700" />
          <span>{copy.constableSelectJunction}</span>
        </label>

        {loadingInitial ? (
          <div className="mt-2 h-12 animate-pulse rounded-xl bg-slate-200" />
        ) : junctions.length === 0 ? (
          <div className="mt-2 rounded-xl border-2 border-dashed border-slate-400 bg-slate-50 p-4 text-sm font-bold text-slate-800">
            <p>{copy.constableNoJunctions}</p>
            <Link
              href="/feeds"
              className="mt-3 inline-flex min-h-[48px] w-full items-center justify-center rounded-xl bg-blue-700 px-4 text-sm font-extrabold text-white"
            >
              {copy.registerJunctionBtn}
            </Link>
          </div>
        ) : (
          <>
            <select
              id="constable-junction-select"
              value={selectedJunctionId ?? ""}
              onChange={(e) => handleSelectJunction(Number(e.target.value))}
              className="mt-2 min-h-[52px] w-full rounded-xl border-2 border-slate-900 bg-white px-3.5 text-base font-extrabold text-slate-950 focus:border-blue-700 focus:outline-none"
            >
              {junctions.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.name}
                  {j.city_zone ? ` (${j.city_zone})` : ""}
                </option>
              ))}
            </select>

            {selectedJunction && selectedBandVis && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-300 bg-slate-50 px-3.5 py-2.5">
                <span
                  className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-extrabold ${selectedBandVis.badgeBg}`}
                >
                  <span
                    className={`h-2.5 w-2.5 rounded-full ${selectedBandVis.dot}`}
                  />
                  <span>
                    {selectedJunction.telemetry.status === "active"
                      ? `${selectedBandVis.label} · ${Math.round(
                          selectedJunction.telemetry.overall_congestion_score
                        )}/100`
                      : copy.awaitingFeedLabel}
                  </span>
                </span>

                <span className="gp-tabular font-mono text-xs font-bold text-slate-800">
                  {selectedJunction.telemetry.status === "active"
                    ? `${selectedJunction.telemetry.total_pcu.toFixed(1)} PCU`
                    : selectedJunction.telemetry.status}
                </span>
              </div>
            )}

            {selectedJunction?.telemetry.signal_recommendation && (
              <div className="mt-3 rounded-xl border-2 border-blue-700 bg-blue-50 px-3.5 py-3">
                <div className="text-xs font-extrabold uppercase tracking-wide text-blue-900">
                  {copy.constableLiveSignal}
                </div>
                <p className="mt-1 text-sm font-bold leading-snug text-slate-950">
                  {
                    selectedJunction.telemetry.signal_recommendation
                      .recommendation_summary
                  }
                </p>
              </div>
            )}
          </>
        )}
      </section>

      {actionError && (
        <div className="rounded-2xl border-2 border-red-700 bg-red-50 p-4 text-sm font-extrabold text-red-950">
          {actionError}
        </div>
      )}

      {/* Actionable Alert Cards (Zero Mock Alerts) */}
      <section className="space-y-4">
        {selectedJunction && junctionAlerts.length === 0 ? (
          <div className="rounded-2xl border-2 border-emerald-700 bg-white p-6 text-center shadow-sm">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-emerald-100 text-emerald-800">
              <CheckCircle2 className="h-8 w-8" />
            </div>
            <h2 className="mt-3 text-lg font-extrabold text-slate-950">
              {copy.constableAllClearTitle}
            </h2>
            <p className="mt-1 text-sm font-semibold text-slate-700">
              {copy.constableAllClearBody}
            </p>
            {selectedJunction.telemetry.status !== "active" && (
              <p className="mt-3 rounded-xl bg-slate-100 px-3 py-2 text-xs font-bold text-slate-800">
                {copy.constableAwaitingFeedNote}
              </p>
            )}
          </div>
        ) : (
          junctionAlerts.map((alert) => {
            const badge = getAlertBadge(alert, language, copy);
            const instruction =
              language === "hi" ? alert.message_hi : alert.message_en;

            return (
              <article
                key={alert.id}
                className={`overflow-hidden rounded-2xl border-2 shadow-sm ${badge.cardBorder}`}
              >
                <div
                  className={`flex items-center justify-between gap-2 px-4 py-3 ${badge.headerBg}`}
                >
                  <div className="flex items-center gap-2 text-xs font-extrabold tracking-wide">
                    {badge.icon}
                    <span>{badge.label}</span>
                    {alert.lane_approach ? (
                      <span>
                        · {translateLane(alert.lane_approach, language)}
                      </span>
                    ) : null}
                  </div>
                  <span className="gp-tabular font-mono text-xs font-bold">
                    {formatUtcTime(alert.created_at)}
                  </span>
                </div>

                <div className="space-y-4 p-4">
                  {alert.snapshot_b64 && (
                    <img
                      src={`data:image/jpeg;base64,${alert.snapshot_b64}`}
                      alt={`CCTV incident crop #${alert.id}`}
                      className="h-48 w-full rounded-xl border-2 border-slate-900/20 object-cover"
                    />
                  )}

                  <p className="text-lg font-extrabold leading-snug text-slate-950">
                    {instruction}
                  </p>

                  <button
                    type="button"
                    disabled={resolvingId === alert.id}
                    onClick={() => void handleMarkResolved(alert.id)}
                    className="flex min-h-[52px] w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-emerald-700 px-5 text-base font-extrabold text-white transition-colors active:bg-emerald-900 hover:bg-emerald-800 disabled:opacity-60"
                  >
                    <CheckCircle2 className="h-5 w-5" />
                    <span>
                      {resolvingId === alert.id
                        ? copy.constableResolving
                        : `${copy.constableMarkResolved} / ${
                            language === "en" ? "हल हो गया" : "Mark Resolved"
                          }`}
                    </span>
                  </button>
                </div>
              </article>
            );
          })
        )}
      </section>
    </div>
  );
}
