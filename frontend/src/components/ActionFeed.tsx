"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ShieldAlert,
  Sliders,
} from "lucide-react";
import { useGatiPulse } from "@/context/GatiPulseProvider";
import { getCopy, translateLane } from "@/lib/i18n";
import { formatUtcTime } from "@/lib/traffic-utils";

export function ActionFeed() {
  const { junctions, alerts, language, acknowledgeAlert } = useGatiPulse();
  const copy = getCopy(language);
  const [ackingId, setAckingId] = useState<number | null>(null);
  const [officerName, setOfficerName] = useState<string>("ASI Control Room");
  const [ackError, setAckError] = useState<string | null>(null);

  const junctionNameById = new Map(junctions.map((j) => [j.id, j.name]));
  const activeSignalJunctions = junctions.filter(
    (j) =>
      j.telemetry.status === "active" && j.telemetry.signal_recommendation !== null
  );

  const handleDispatch = async (alertId: number) => {
    setAckingId(alertId);
    setAckError(null);
    try {
      await acknowledgeAlert(
        alertId,
        officerName.trim() || "ICCC Duty Officer",
        "Dispatched via GatiPulse Command Overview"
      );
    } catch (err) {
      setAckError(err instanceof Error ? err.message : "Failed to acknowledge alert.");
    } finally {
      setAckingId(null);
    }
  };

  return (
    <section className="gp-card flex flex-col justify-between p-6">
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xl font-extrabold tracking-tight text-slate-900">
            {copy.actionFeedTitle}
          </h2>
          <div className="flex items-center gap-2 text-xs">
            <label htmlFor="duty-officer-input" className="font-semibold text-slate-600">
              Officer:
            </label>
            <input
              id="duty-officer-input"
              type="text"
              value={officerName}
              onChange={(e) => setOfficerName(e.target.value)}
              className="w-40 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-900 focus:border-blue-600 focus:outline-none"
            />
          </div>
        </div>

        {/* Adaptive Signal Deltas */}
        <div className="space-y-3">
          <div className="flex items-center gap-2 text-sm font-bold text-slate-800">
            <Sliders className="h-4 w-4 text-blue-700" />
            <span>{copy.signalRecommendations}</span>
          </div>

          {activeSignalJunctions.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50/70 px-4 py-4 text-xs text-slate-600">
              {copy.noActiveFeedsBody}
            </div>
          ) : (
            <div className="space-y-2.5">
              {activeSignalJunctions.map((j) => {
                const sig = j.telemetry.signal_recommendation!;
                const deltaEntries = Object.entries(sig.deltas_sec).filter(
                  ([, d]) => d !== 0
                );
                return (
                  <div
                    key={j.id}
                    className="rounded-xl border border-slate-200 bg-white p-3.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <Link
                        href={`/junctions/${j.id}`}
                        className="inline-flex items-center gap-1.5 text-sm font-bold text-slate-900 hover:text-blue-700"
                      >
                        <span>{j.name}</span>
                        <ArrowRight className="h-3.5 w-3.5" />
                      </Link>
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-bold text-slate-700">
                        {sig.mode}
                      </span>
                    </div>
                    <p className="mt-1.5 text-xs font-medium text-slate-700">
                      {sig.recommendation_summary}
                    </p>
                    {deltaEntries.length > 0 && (
                      <div className="mt-2.5 flex flex-wrap gap-1.5">
                        {deltaEntries.map(([lane, delta]) => (
                          <span
                            key={lane}
                            className={`gp-tabular rounded-lg border px-2 py-0.5 font-mono text-xs font-bold ${
                              delta > 0
                                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                                : "border-amber-200 bg-amber-50 text-amber-800"
                            }`}
                          >
                            {delta > 0 ? `+${delta}s` : `${delta}s`}{" "}
                            {translateLane(lane, language)}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Incident & Constable Dispatch Cards */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-bold text-slate-800">
              <ShieldAlert className="h-4 w-4 text-red-600" />
              <span>{copy.incidentAlerts}</span>
            </div>
            <span className="gp-tabular rounded-full bg-slate-100 px-2.5 py-0.5 font-mono text-xs font-bold text-slate-700">
              {alerts.length}
            </span>
          </div>

          {ackError && (
            <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs font-semibold text-red-800">
              {ackError}
            </div>
          )}

          {alerts.length === 0 ? (
            <div className="flex items-center gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50/70 px-4 py-3.5 text-xs font-semibold text-emerald-900">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" />
              <span>
                {language === "hi"
                  ? "कोई लंबित अलर्ट नहीं है।"
                  : "No active unacknowledged incidents across registered junctions."}
              </span>
            </div>
          ) : (
            <div className="max-h-[420px] space-y-3 overflow-y-auto pr-1">
              {alerts.map((alert) => {
                const isCrit =
                  alert.severity === "CRITICAL" ||
                  alert.alert_type === "emergency_corridor";
                const jName =
                  junctionNameById.get(alert.junction_id) ||
                  `Junction #${alert.junction_id}`;

                return (
                  <div
                    key={alert.id}
                    className={`rounded-xl border p-3.5 ${
                      isCrit
                        ? "border-red-200 bg-red-50/60"
                        : "border-amber-200 bg-amber-50/50"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <AlertTriangle
                          className={`h-4 w-4 shrink-0 ${
                            isCrit ? "text-red-600" : "text-amber-600"
                          }`}
                        />
                        <span className="text-xs font-extrabold text-slate-900">
                          {jName}
                        </span>
                        <span
                          className={`rounded-md px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                            isCrit
                              ? "bg-red-100 text-red-800"
                              : "bg-amber-100 text-amber-900"
                          }`}
                        >
                          {alert.severity}
                        </span>
                      </div>
                      <span className="gp-tabular font-mono text-[11px] font-medium text-slate-600">
                        {formatUtcTime(alert.created_at)}
                      </span>
                    </div>

                    <div className="mt-2.5 flex flex-col gap-3 sm:flex-row sm:items-start">
                      {alert.snapshot_b64 && (
                        <img
                          src={`data:image/jpeg;base64,${alert.snapshot_b64}`}
                          alt={`Incident snapshot at ${jName}`}
                          className="h-20 w-28 shrink-0 rounded-lg border border-slate-300 object-cover"
                        />
                      )}
                      <div className="flex-1 space-y-2">
                        <p className="text-xs font-semibold leading-relaxed text-slate-900">
                          {language === "hi" ? alert.message_hi : alert.message_en}
                        </p>
                        <div className="flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            disabled={ackingId === alert.id}
                            onClick={() => void handleDispatch(alert.id)}
                            className="cursor-pointer rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-bold text-white transition-colors hover:bg-blue-700 disabled:opacity-50"
                          >
                            {ackingId === alert.id
                              ? "..."
                              : `${copy.dispatchConstable} / ${copy.acknowledge}`}
                          </button>
                          <Link
                            href={`/junctions/${alert.junction_id}`}
                            className="text-xs font-bold text-blue-700 hover:underline"
                          >
                            {copy.viewActionPlan}
                          </Link>
                        </div>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
