"use client";

import Link from "next/link";
import {
  ArrowRight,
  MapPin,
  PlusCircle,
  Upload,
  VideoOff,
} from "lucide-react";
import { useGatiPulse } from "@/context/GatiPulseProvider";
import { getCopy, translateLane } from "@/lib/i18n";
import {
  getBandVisuals,
  getDominantBottleneckLane,
  getJunctionBand,
} from "@/lib/traffic-utils";
import { StatusBadge } from "@/components/StatusBadge";

export function PriorityQueueSection() {
  const { junctions, language, loadingInitial, backendError } = useGatiPulse();
  const copy = getCopy(language);

  const activeFeeds = junctions.filter((j) => j.telemetry.status === "active");

  // Rank strictly by live congestion score descending (active feeds first)
  const rankedTop3 = [...junctions]
    .sort((a, b) => {
      const aActive = a.telemetry.status === "active" ? 1 : 0;
      const bActive = b.telemetry.status === "active" ? 1 : 0;
      if (aActive !== bActive) return bActive - aActive;
      return (
        b.telemetry.overall_congestion_score -
        a.telemetry.overall_congestion_score
      );
    })
    .slice(0, 3);

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
            {copy.priorityQueueTitle}
          </h1>
          <p className="mt-1 max-w-3xl text-sm text-slate-600">
            {copy.priorityQueueDesc}
          </p>
        </div>
      </div>

      {backendError && (
        <div className="rounded-2xl border border-red-200 bg-red-50 px-5 py-4 text-sm font-medium text-red-900">
          Backend connection error: {backendError}. Start FastAPI on{" "}
          <code className="font-mono font-bold">localhost:8000</code> and verify{" "}
          <code className="font-mono font-bold">NEXT_PUBLIC_API_URL</code>.
        </div>
      )}

      {loadingInitial ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          {[1, 2, 3].map((slot) => (
            <div
              key={slot}
              className="gp-card h-52 animate-pulse bg-white/70 p-6"
            />
          ))}
        </div>
      ) : activeFeeds.length === 0 ? (
        <div className="gp-card flex flex-col items-start justify-between gap-6 p-6 sm:flex-row sm:items-center sm:p-8">
          <div className="flex items-start gap-4">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-slate-100 text-slate-700">
              <VideoOff className="h-6 w-6" />
            </div>
            <div>
              <h2 className="text-lg font-bold text-slate-900">
                {copy.noActiveFeedsTitle}
              </h2>
              <p className="mt-1 max-w-2xl text-sm leading-relaxed text-slate-600">
                {copy.noActiveFeedsBody}
              </p>
              {junctions.length > 0 && (
                <p className="mt-2 text-xs font-semibold text-slate-700">
                  {junctions.length} junction(s) registered in{" "}
                  <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono">
                    awaiting_feed
                  </code>{" "}
                  state.
                </p>
              )}
            </div>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-3">
            <Link
              href="/feeds"
              className="inline-flex items-center gap-2 rounded-xl bg-blue-700 px-4 py-2.5 text-sm font-bold text-white transition-colors hover:bg-blue-800"
            >
              <PlusCircle className="h-4 w-4" />
              <span>{copy.registerJunctionBtn}</span>
            </Link>
            <Link
              href="/feeds?tab=upload"
              className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-bold text-slate-900 transition-colors hover:bg-slate-50"
            >
              <Upload className="h-4 w-4" />
              <span>{copy.uploadVideoBtn}</span>
            </Link>
          </div>
        </div>
      ) : null}

      {rankedTop3.length > 0 && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
          {rankedTop3.map((junction, idx) => {
            const band = getJunctionBand(junction);
            const vis = getBandVisuals(band, language);
            const bottleneck = getDominantBottleneckLane(
              junction.telemetry.lanes
            );
            const isActive = junction.telemetry.status === "active";

            return (
              <article
                key={junction.id}
                className="gp-card flex flex-col justify-between p-6 transition-shadow hover:shadow-md"
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <span className="gp-tabular flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-slate-900 font-mono text-sm font-bold text-white">
                        #{idx + 1}
                      </span>
                      <div>
                        <h2 className="text-lg font-extrabold leading-snug text-slate-900">
                          {junction.name}
                        </h2>
                        <div className="mt-0.5 flex items-center gap-1.5 text-xs font-medium text-slate-600">
                          <MapPin className="h-3.5 w-3.5" />
                          <span>
                            {junction.city_zone ||
                              `${junction.latitude.toFixed(4)}, ${junction.longitude.toFixed(4)}`}
                          </span>
                        </div>
                      </div>
                    </div>
                    <StatusBadge junction={junction} language={language} size="sm" />
                  </div>

                  <div className="mt-5 grid grid-cols-3 gap-3 rounded-xl border border-slate-200/80 bg-slate-50/80 p-3.5">
                    <div>
                      <div className="text-xs font-semibold text-slate-600">
                        {copy.congestionScore}
                      </div>
                      <div
                        className={`gp-tabular mt-1 font-mono text-3xl font-extrabold leading-none ${vis.scoreText}`}
                      >
                        {isActive
                          ? Math.round(junction.telemetry.overall_congestion_score)
                          : "—"}
                      </div>
                    </div>

                    <div>
                      <div className="text-xs font-semibold text-slate-600">
                        {copy.livePcu}
                      </div>
                      <div className="gp-tabular mt-1 font-mono text-2xl font-bold leading-none text-slate-900">
                        {isActive ? junction.telemetry.total_pcu.toFixed(1) : "—"}
                      </div>
                    </div>

                    <div>
                      <div className="text-xs font-semibold text-slate-600">
                        {copy.bottleneckLane}
                      </div>
                      <div className="mt-1 text-sm font-bold text-slate-900">
                        {bottleneck
                          ? translateLane(bottleneck.lane, language)
                          : copy.awaitingFeedLabel}
                      </div>
                    </div>
                  </div>
                </div>

                <div className="mt-4 flex items-center justify-between gap-3 pt-1">
                  <span className="truncate text-xs font-medium text-slate-600">
                    {junction.telemetry.signal_recommendation
                      ?.recommendation_summary ||
                      junction.last_error ||
                      copy.awaitingFeedLabel}
                  </span>
                  <Link
                    href={`/junctions/${junction.id}`}
                    className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-bold text-white transition-colors hover:bg-blue-700"
                  >
                    <span>{copy.viewActionPlan}</span>
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
