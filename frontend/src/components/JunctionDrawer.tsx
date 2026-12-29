"use client";

import { useEffect } from "react";
import Link from "next/link";
import { ArrowRight, Clock, MapPin, Siren, X } from "lucide-react";
import type { CorridorEvent, Junction, Language } from "@/types/gatipulse";
import { getCopy, translateLane } from "@/lib/i18n";
import { formatUtcTime } from "@/lib/traffic-utils";
import { StatusBadge } from "@/components/StatusBadge";

interface JunctionDrawerProps {
  junction: Junction | null;
  corridors: CorridorEvent[];
  language: Language;
  onClose: () => void;
}

export function JunctionDrawer({
  junction,
  corridors,
  language,
  onClose,
}: JunctionDrawerProps) {
  const copy = getCopy(language);

  useEffect(() => {
    if (!junction) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [junction, onClose]);

  if (!junction) return null;

  const activeCorridor = corridors.find(
    (c) => c.active && c.ordered_junction_ids.includes(junction.id)
  );
  const lanes = Object.values(junction.telemetry.lanes);
  const sig = junction.telemetry.signal_recommendation;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/30 backdrop-blur-[2px]">
      <div
        className="flex-1"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        className="flex h-full w-full max-w-md flex-col justify-between overflow-y-auto border-l border-slate-200 bg-white p-6 shadow-2xl"
        aria-label={junction.name}
      >
        <div className="space-y-5">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h3 className="text-xl font-extrabold text-slate-900">
                {junction.name}
              </h3>
              <div className="mt-1 flex items-center gap-1.5 text-xs font-medium text-slate-600">
                <MapPin className="h-3.5 w-3.5" />
                <span className="gp-tabular font-mono">
                  {junction.latitude.toFixed(4)}, {junction.longitude.toFixed(4)}
                </span>
                {junction.city_zone ? <span>· {junction.city_zone}</span> : null}
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="cursor-pointer rounded-xl border border-slate-200 p-2 text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              aria-label="Close junction drawer"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
            <StatusBadge junction={junction} language={language} />
            <div className="flex items-center gap-1.5 text-xs font-medium text-slate-600">
              <Clock className="h-3.5 w-3.5" />
              <span className="gp-tabular font-mono">
                {formatUtcTime(junction.telemetry.recorded_at)}
              </span>
            </div>
          </div>

          {activeCorridor && (
            <div className="rounded-xl border border-red-200 bg-red-50 p-3.5 text-xs font-semibold text-red-900">
              <div className="flex items-center gap-2 font-bold">
                <Siren className="h-4 w-4 text-red-600" />
                <span>
                  {activeCorridor.corridor_id} ·{" "}
                  {translateLane(activeCorridor.priority_approach, language)}
                </span>
              </div>
            </div>
          )}

          {junction.telemetry.status !== "active" ? (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
              <div className="font-bold text-slate-900">
                {copy.awaitingFeedLabel} ({junction.telemetry.status})
              </div>
              <p className="mt-1 text-xs text-slate-600">
                {junction.last_error || copy.noActiveFeedsBody}
              </p>
            </div>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
                  <div className="text-xs font-semibold text-slate-600">
                    {copy.congestionScore}
                  </div>
                  <div className="gp-tabular mt-1 font-mono text-3xl font-extrabold text-slate-900">
                    {Math.round(junction.telemetry.overall_congestion_score)}
                    <span className="text-sm font-semibold text-slate-500">
                      /100
                    </span>
                  </div>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
                  <div className="text-xs font-semibold text-slate-600">
                    {copy.livePcu}
                  </div>
                  <div className="gp-tabular mt-1 font-mono text-3xl font-extrabold text-slate-900">
                    {junction.telemetry.total_pcu.toFixed(1)}
                  </div>
                </div>
              </div>

              <div className="space-y-2">
                <h4 className="text-sm font-bold text-slate-900">
                  {copy.pcuBreakdownTitle}
                </h4>
                <div className="space-y-2">
                  {lanes.map((lt) => (
                    <div
                      key={lt.lane}
                      className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs"
                    >
                      <span className="font-bold text-slate-900">
                        {translateLane(lt.lane, language)}
                      </span>
                      <div className="flex items-center gap-3 font-mono font-semibold text-slate-700 gp-tabular">
                        <span>{lt.live_pcu.toFixed(1)} PCU</span>
                        <span>Score {Math.round(lt.queue_score)}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {sig && (
                <div className="rounded-xl border border-blue-200 bg-blue-50/70 p-4">
                  <div className="text-xs font-bold text-blue-900">
                    {copy.signalRecommendations}
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-blue-950">
                    {sig.recommendation_summary}
                  </p>
                </div>
              )}
            </>
          )}
        </div>

        <div className="mt-6 flex items-center gap-3 border-t border-slate-200 pt-4">
          <Link
            href={`/junctions/${junction.id}`}
            className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl bg-blue-700 px-4 py-2.5 text-sm font-bold text-white transition-colors hover:bg-blue-800"
          >
            <span>{copy.viewActionPlan}</span>
            <ArrowRight className="h-4 w-4" />
          </Link>
        </div>
      </aside>
    </div>
  );
}
