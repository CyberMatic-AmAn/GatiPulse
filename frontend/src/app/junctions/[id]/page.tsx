"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  Clock,
  Eye,
  EyeOff,
  History,
  MapPin,
  Save,
  Siren,
  Upload,
  VideoOff,
} from "lucide-react";
import { useGatiPulse } from "@/context/GatiPulseProvider";
import {
  fetchJunction,
  fetchJunctionHistory,
  getJunctionFrameUrl,
  updateJunction,
  uploadVideoClipApi,
} from "@/lib/api";
import { getCopy, translateLane } from "@/lib/i18n";
import {
  formatUtcTime,
  groupLaneVehicleCounts,
} from "@/lib/traffic-utils";
import { StatusBadge } from "@/components/StatusBadge";
import { SignalComparisonChart } from "@/components/SignalComparisonChart";
import type {
  Junction,
  TelemetryHistoryRecord,
} from "@/types/gatipulse";

const LANE_OVERLAY_COLORS: Record<string, { stroke: string; fill: string }> = {
  North: { stroke: "#2563EB", fill: "rgba(37, 99, 235, 0.16)" },
  South: { stroke: "#059669", fill: "rgba(5, 150, 105, 0.16)" },
  East: { stroke: "#D97706", fill: "rgba(217, 119, 6, 0.16)" },
  West: { stroke: "#9333EA", fill: "rgba(147, 51, 234, 0.16)" },
};

export default function JunctionDetailPage() {
  const params = useParams<{ id: string }>();
  const junctionId = Number(params.id);

  const {
    junctions,
    corridors,
    language,
    refreshAll,
    triggerCorridor,
    clearCorridor,
  } = useGatiPulse();
  const copy = getCopy(language);

  const [fallbackJunction, setFallbackJunction] = useState<Junction | null>(
    null
  );
  const [loadError, setLoadError] = useState<string | null>(null);
  const [historyRecords, setHistoryRecords] = useState<
    TelemetryHistoryRecord[]
  >([]);

  const [showOverlay, setShowOverlay] = useState(true);
  const [frameSize, setFrameSize] = useState<{ w: number; h: number }>({
    w: 1280,
    h: 720,
  });
  const [frameUnavailable, setFrameUnavailable] = useState(false);

  // Corridor trigger form state
  const [priorityApproach, setPriorityApproach] = useState("North");
  const [downstreamIds, setDownstreamIds] = useState<number[]>([]);
  const [vehicleClass, setVehicleClass] = useState("ambulance");
  const [corridorBusy, setCorridorBusy] = useState(false);
  const [corridorMsg, setCorridorMsg] = useState<string | null>(null);

  // Setup panel state
  const [timingsDraft, setTimingsDraft] = useState<Record<string, number>>({});
  const [cycleDraft, setCycleDraft] = useState<number>(120);
  const [minGreenDraft, setMinGreenDraft] = useState<number>(15);
  const [maxGreenDraft, setMaxGreenDraft] = useState<number>(60);
  const [polygonsDraft, setPolygonsDraft] = useState<string>("");
  const [configInitializedFor, setConfigInitializedFor] = useState<
    number | null
  >(null);
  const [savingConfig, setSavingConfig] = useState(false);
  const [uploadingClip, setUploadingClip] = useState(false);
  const [loopUpload, setLoopUpload] = useState(false);
  const [setupFeedback, setSetupFeedback] = useState<{
    type: "ok" | "err";
    text: string;
  } | null>(null);

  const liveJunction = useMemo(
    () =>
      junctions.find((j) => j.id === junctionId) ?? fallbackJunction,
    [junctions, junctionId, fallbackJunction]
  );

  const loadHistory = useCallback(async () => {
    if (Number.isNaN(junctionId)) return;
    try {
      const hist = await fetchJunctionHistory(junctionId, 20);
      setHistoryRecords(hist.records);
    } catch {
      // handled by main fetch
    }
  }, [junctionId]);

  useEffect(() => {
    if (Number.isNaN(junctionId)) {
      setLoadError("Invalid junction ID.");
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const j = await fetchJunction(junctionId);
        if (!cancelled) {
          setFallbackJunction(j);
          setLoadError(null);
        }
        await loadHistory();
      } catch (err) {
        if (!cancelled) {
          setLoadError(
            err instanceof Error ? err.message : "Failed to load junction."
          );
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [junctionId, loadHistory]);

  // Populate setup form once when junction loads
  useEffect(() => {
    if (!liveJunction || configInitializedFor === liveJunction.id) return;
    setTimingsDraft(liveJunction.baseline_timings);
    setCycleDraft(liveJunction.cycle_length_sec);
    setMinGreenDraft(liveJunction.min_green_sec);
    setMaxGreenDraft(liveJunction.max_green_sec);
    setPolygonsDraft(JSON.stringify(liveJunction.lane_polygons, null, 2));
    const approachKeys = Object.keys(liveJunction.lane_polygons);
    if (approachKeys.length > 0) {
      setPriorityApproach(approachKeys[0]);
    }
    setConfigInitializedFor(liveJunction.id);
  }, [liveJunction, configInitializedFor]);

  useEffect(() => {
    if (liveJunction?.telemetry.status === "active") {
      setFrameUnavailable(false);
    }
  }, [liveJunction?.telemetry.frame_index, liveJunction?.telemetry.status]);

  const activeCorridor = useMemo(
    () =>
      corridors.find(
        (c) => c.active && c.ordered_junction_ids.includes(junctionId)
      ) ?? null,
    [corridors, junctionId]
  );

  const otherJunctions = useMemo(
    () => junctions.filter((j) => j.id !== junctionId),
    [junctions, junctionId]
  );

  const toggleDownstream = (id: number) => {
    setDownstreamIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleTriggerCorridor = async () => {
    if (!liveJunction) return;
    setCorridorBusy(true);
    setCorridorMsg(null);
    try {
      const evt = await triggerCorridor({
        origin_junction_id: liveJunction.id,
        downstream_junction_ids: downstreamIds,
        priority_approach: priorityApproach,
        vehicle_class: vehicleClass,
        ttl_seconds: 180,
      });
      setCorridorMsg(
        `Emergency Corridor ${evt.corridor_id} active across junctions [${evt.ordered_junction_ids.join(" -> ")}].`
      );
    } catch (err) {
      setCorridorMsg(
        err instanceof Error ? err.message : "Failed to trigger corridor."
      );
    } finally {
      setCorridorBusy(false);
    }
  };

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!liveJunction) return;
    setSetupFeedback(null);

    let parsedPolys: Record<string, number[][]>;
    try {
      parsedPolys = JSON.parse(polygonsDraft) as Record<string, number[][]>;
    } catch {
      setSetupFeedback({
        type: "err",
        text: "Lane polygons must be valid JSON.",
      });
      return;
    }

    setSavingConfig(true);
    try {
      await updateJunction(liveJunction.id, {
        cycle_length_sec: cycleDraft,
        min_green_sec: minGreenDraft,
        max_green_sec: maxGreenDraft,
        baseline_timings: timingsDraft,
        lane_polygons: parsedPolys,
      });
      await refreshAll();
      setSetupFeedback({
        type: "ok",
        text: "Updated baseline signal timings and lane polygons.",
      });
    } catch (err) {
      setSetupFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Failed to save config.",
      });
    } finally {
      setSavingConfig(false);
    }
  };

  const handleUploadClip = async (file: File | null) => {
    if (!file || !liveJunction) return;
    setUploadingClip(true);
    setSetupFeedback(null);
    try {
      const res = await uploadVideoClipApi(liveJunction.id, file, loopUpload);
      await refreshAll();
      await loadHistory();
      setSetupFeedback({
        type: "ok",
        text: `Loaded ${res.filename} (${res.frame_width}x${res.frame_height} @ ${res.video_fps} FPS).`,
      });
    } catch (err) {
      setSetupFeedback({
        type: "err",
        text: err instanceof Error ? err.message : "Video upload failed.",
      });
    } finally {
      setUploadingClip(false);
    }
  };

  if (loadError) {
    return (
      <div className="space-y-4">
        <Link
          href="/"
          className="inline-flex items-center gap-2 text-sm font-bold text-blue-700 hover:underline"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>{copy.backToOverview}</span>
        </Link>
        <div className="gp-card p-6 text-sm font-semibold text-red-800">
          {loadError}
        </div>
      </div>
    );
  }

  if (!liveJunction) {
    return (
      <div className="gp-card h-64 animate-pulse bg-white/70 p-8" />
    );
  }

  const approaches = Object.keys(liveJunction.lane_polygons);
  const isFeedActive = liveJunction.telemetry.status === "active";
  const frameUrl = getJunctionFrameUrl(
    liveJunction.id,
    liveJunction.telemetry.frame_index
  );

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 text-xs font-bold text-blue-700 hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>{copy.backToOverview}</span>
          </Link>
          <h1 className="mt-2 text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
            {liveJunction.name}
          </h1>
          <div className="mt-1 flex flex-wrap items-center gap-3 text-xs font-medium text-slate-600">
            <span className="inline-flex items-center gap-1">
              <MapPin className="h-3.5 w-3.5" />
              <span className="gp-tabular font-mono">
                {liveJunction.latitude.toFixed(4)},{" "}
                {liveJunction.longitude.toFixed(4)}
              </span>
            </span>
            {liveJunction.city_zone && <span>· {liveJunction.city_zone}</span>}
            <span className="inline-flex items-center gap-1">
              <Clock className="h-3.5 w-3.5" />
              <span className="gp-tabular font-mono">
                {formatUtcTime(liveJunction.telemetry.recorded_at)}
              </span>
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <StatusBadge junction={liveJunction} language={language} />
          {isFeedActive && (
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-sm font-bold text-slate-900 gp-tabular font-mono">
              Score {Math.round(liveJunction.telemetry.overall_congestion_score)}
              /100 · {liveJunction.telemetry.total_pcu.toFixed(1)} PCU
            </div>
          )}
        </div>
      </div>

      {/* Main Grid: Live Frame Viewer + Signal Comparison */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Live Video Snapshot & Lane Polygon Overlay */}
        <section className="gp-card space-y-4 p-6 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-lg font-extrabold text-slate-900">
                Camera Feed & Approach Zones
              </h2>
              <p className="text-xs text-slate-600">
                Source:{" "}
                <code className="font-mono font-semibold">
                  {liveJunction.video_source || "none (awaiting_feed)"}
                </code>
              </p>
            </div>
            <button
              type="button"
              onClick={() => setShowOverlay((s) => !s)}
              className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs font-bold text-slate-900 hover:bg-slate-50"
            >
              {showOverlay ? (
                <>
                  <Eye className="h-4 w-4 text-blue-700" />
                  <span>{copy.laneOverlayOn}</span>
                </>
              ) : (
                <>
                  <EyeOff className="h-4 w-4 text-slate-500" />
                  <span>{copy.laneOverlayOff}</span>
                </>
              )}
            </button>
          </div>

          <div className="relative aspect-video w-full overflow-hidden rounded-xl border border-slate-200 bg-slate-900">
            {isFeedActive && !frameUnavailable ? (
              <>
                <img
                  src={frameUrl}
                  alt={`Live frame from ${liveJunction.name}`}
                  className="h-full w-full object-contain"
                  onLoad={(e) => {
                    const img = e.currentTarget;
                    if (img.naturalWidth > 0 && img.naturalHeight > 0) {
                      setFrameSize({
                        w: img.naturalWidth,
                        h: img.naturalHeight,
                      });
                    }
                  }}
                  onError={() => setFrameUnavailable(true)}
                />
                {showOverlay && (
                  <svg
                    viewBox={`0 0 ${frameSize.w} ${frameSize.h}`}
                    className="pointer-events-none absolute inset-0 h-full w-full"
                    preserveAspectRatio="xMidYMid meet"
                  >
                    {Object.entries(liveJunction.lane_polygons).map(
                      ([laneName, pts]) => {
                        const isNorm = pts.every(
                          ([x, y]) => x >= 0 && x <= 1 && y >= 0 && y <= 1
                        );
                        const scaledPts = pts.map(([x, y]) => [
                          isNorm ? x * frameSize.w : x,
                          isNorm ? y * frameSize.h : y,
                        ]);
                        const pointsAttr = scaledPts
                          .map(([x, y]) => `${x},${y}`)
                          .join(" ");
                        const cx =
                          scaledPts.reduce((acc, p) => acc + p[0], 0) /
                          Math.max(scaledPts.length, 1);
                        const cy =
                          scaledPts.reduce((acc, p) => acc + p[1], 0) /
                          Math.max(scaledPts.length, 1);
                        const palette = LANE_OVERLAY_COLORS[laneName] ?? {
                          stroke: "#0F172A",
                          fill: "rgba(15, 23, 42, 0.14)",
                        };
                        const laneStats = liveJunction.telemetry.lanes[laneName];
                        return (
                          <g key={laneName}>
                            <polygon
                              points={pointsAttr}
                              fill={palette.fill}
                              stroke={palette.stroke}
                              strokeWidth={3}
                            />
                            <text
                              x={cx}
                              y={cy}
                              textAnchor="middle"
                              fill="#FFFFFF"
                              stroke="#0F172A"
                              strokeWidth={4}
                              paintOrder="stroke"
                              fontSize={Math.max(16, Math.round(frameSize.w * 0.018))}
                              fontWeight="800"
                            >
                              {laneName}
                              {laneStats
                                ? ` (${laneStats.live_pcu.toFixed(1)} PCU)`
                                : ""}
                            </text>
                          </g>
                        );
                      }
                    )}
                  </svg>
                )}
              </>
            ) : (
              <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center text-slate-200">
                <VideoOff className="h-8 w-8 text-slate-400" />
                <div className="text-sm font-bold">
                  Status: {liveJunction.telemetry.status}
                </div>
                <p className="max-w-md text-xs text-slate-300">
                  {liveJunction.last_error ||
                    "Upload a real .mp4 traffic clip below or configure an RTSP URL with YOLO weights in backend/models/ to begin live frame rendering."}
                </p>
              </div>
            )}
          </div>
        </section>

        {/* Baseline vs Recommended Signal Bar Chart */}
        <section className="gp-card space-y-4 p-6 lg:col-span-5">
          <h2 className="text-lg font-extrabold text-slate-900">
            {copy.signalComparisonTitle}
          </h2>
          <SignalComparisonChart
            recommendation={liveJunction.telemetry.signal_recommendation}
            baselineTimings={liveJunction.baseline_timings}
            language={language}
          />
        </section>
      </div>

      {/* Per-Lane PCU Breakdown Table */}
      <section className="gp-card p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-extrabold text-slate-900">
            {copy.pcuBreakdownTitle}
          </h2>
          <span className="gp-tabular font-mono text-xs font-semibold text-slate-600">
            Frame #{liveJunction.telemetry.frame_index} ·{" "}
            {liveJunction.telemetry.stream_fps} FPS
          </span>
        </div>

        {Object.keys(liveJunction.telemetry.lanes).length === 0 ? (
          <div className="mt-4 rounded-xl border border-dashed border-slate-300 bg-slate-50/70 p-6 text-center text-sm font-medium text-slate-600">
            {copy.awaitingFeedLabel} — no live lane detections received yet.
          </div>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-bold text-slate-600">
                  <th className="py-3 pr-4">Approach</th>
                  <th className="py-3 pr-4 text-right">Two-Wheeler</th>
                  <th className="py-3 pr-4 text-right">Auto</th>
                  <th className="py-3 pr-4 text-right">Car / LMV</th>
                  <th className="py-3 pr-4 text-right">Bus / Truck</th>
                  <th className="py-3 pr-4 text-right">Live PCU</th>
                  <th className="py-3 pr-4 text-right">In / Out</th>
                  <th className="py-3 pr-4 text-right">Queue Score</th>
                  <th className="py-3">Level</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {approaches.map((laneName) => {
                  const lt = liveJunction.telemetry.lanes[laneName];
                  if (!lt) return null;
                  const g = groupLaneVehicleCounts(lt.class_counts);
                  return (
                    <tr key={laneName} className="hover:bg-slate-50/80">
                      <td className="py-3 pr-4 font-bold text-slate-900">
                        {translateLane(laneName, language)}
                      </td>
                      <td className="gp-tabular py-3 pr-4 text-right font-mono font-semibold text-slate-800">
                        {g.twoWheeler}
                      </td>
                      <td className="gp-tabular py-3 pr-4 text-right font-mono font-semibold text-slate-800">
                        {g.autoRickshaw}
                      </td>
                      <td className="gp-tabular py-3 pr-4 text-right font-mono font-semibold text-slate-800">
                        {g.car}
                      </td>
                      <td className="gp-tabular py-3 pr-4 text-right font-mono font-semibold text-slate-800">
                        {g.heavyVehicle}
                      </td>
                      <td className="gp-tabular py-3 pr-4 text-right font-mono font-extrabold text-slate-900">
                        {lt.live_pcu.toFixed(1)}
                      </td>
                      <td className="gp-tabular py-3 pr-4 text-right font-mono text-xs font-semibold text-slate-700">
                        {lt.unique_entered} / {lt.unique_exited}
                      </td>
                      <td className="gp-tabular py-3 pr-4 text-right font-mono font-bold text-slate-900">
                        {Math.round(lt.queue_score)}
                      </td>
                      <td className="py-3">
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
                            lt.congestion_level === "SEVERE"
                              ? "bg-red-100 text-red-800"
                              : lt.congestion_level === "HIGH" ||
                                lt.congestion_level === "MODERATE"
                              ? "bg-amber-100 text-amber-900"
                              : "bg-emerald-100 text-emerald-800"
                          }`}
                        >
                          {lt.congestion_level}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Bottom Bento: Emergency Green Corridor + Setup/Upload Panel */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Emergency Green Corridor Trigger */}
        <section className="gp-card space-y-4 p-6 lg:col-span-5">
          <div className="flex items-center gap-2 text-lg font-extrabold text-slate-900">
            <Siren className="h-5 w-5 text-red-600" />
            <span>{copy.triggerCorridorTitle}</span>
          </div>

          {activeCorridor ? (
            <div className="space-y-3 rounded-xl border border-red-300 bg-red-50 p-4">
              <div className="text-xs font-extrabold text-red-950">
                Active Corridor: {activeCorridor.corridor_id}
              </div>
              <div className="text-xs font-semibold text-red-900">
                Priority: {translateLane(activeCorridor.priority_approach, language)} ·{" "}
                {activeCorridor.vehicle_class} · Junctions{" "}
                {activeCorridor.ordered_junction_ids.join(" → ")}
              </div>
              <button
                type="button"
                onClick={() => void clearCorridor(activeCorridor.corridor_id)}
                className="cursor-pointer rounded-xl bg-red-700 px-4 py-2 text-xs font-bold text-white hover:bg-red-800"
              >
                {copy.clearCorridorBtn}
              </button>
            </div>
          ) : null}

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-bold text-slate-700">
                Priority Approach
              </label>
              <select
                value={priorityApproach}
                onChange={(e) => setPriorityApproach(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-bold text-slate-900"
              >
                {approaches.map((a) => (
                  <option key={a} value={a}>
                    {translateLane(a, language)}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-700">
                Emergency Class
              </label>
              <select
                value={vehicleClass}
                onChange={(e) => setVehicleClass(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-bold text-slate-900"
              >
                <option value="ambulance">Ambulance</option>
                <option value="fire truck">Fire Truck</option>
                <option value="police car">Police Escort</option>
              </select>
            </div>
          </div>

          <div>
            <div className="text-xs font-bold text-slate-700">
              Ordered Downstream Junctions (optional)
            </div>
            {otherJunctions.length === 0 ? (
              <p className="mt-1 text-xs text-slate-500">
                Register additional junctions in Setup & Feeds to chain a
                multi-junction corridor.
              </p>
            ) : (
              <div className="mt-2 flex flex-wrap gap-2">
                {otherJunctions.map((oj) => {
                  const selectedIdx = downstreamIds.indexOf(oj.id);
                  const isChecked = selectedIdx !== -1;
                  return (
                    <button
                      key={oj.id}
                      type="button"
                      onClick={() => toggleDownstream(oj.id)}
                      className={`cursor-pointer rounded-lg border px-2.5 py-1.5 text-xs font-bold transition-colors ${
                        isChecked
                          ? "border-red-600 bg-red-50 text-red-900"
                          : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      {isChecked ? `#${selectedIdx + 1} ` : ""}
                      {oj.name}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {corridorMsg && (
            <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800">
              {corridorMsg}
            </div>
          )}

          <button
            type="button"
            disabled={corridorBusy}
            onClick={() => void handleTriggerCorridor()}
            className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-red-600 px-4 py-2.5 text-sm font-bold text-white transition-colors hover:bg-red-700 disabled:opacity-50"
          >
            <Siren className="h-4 w-4" />
            <span>
              {corridorBusy ? "Activating..." : copy.triggerCorridorBtn}
            </span>
          </button>
        </section>

        {/* Configuration & Real .mp4 Upload Panel */}
        <section className="gp-card space-y-5 p-6 lg:col-span-7">
          <h2 className="text-lg font-extrabold text-slate-900">
            {copy.setupPanelTitle}
          </h2>

          {setupFeedback && (
            <div
              className={`rounded-xl border px-4 py-2.5 text-xs font-semibold ${
                setupFeedback.type === "ok"
                  ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                  : "border-red-200 bg-red-50 text-red-900"
              }`}
            >
              {setupFeedback.text}
            </div>
          )}

          {/* Upload Real Video Clip */}
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-slate-50/80 p-4">
            <div>
              <div className="text-xs font-bold text-slate-900">
                Upload Real Traffic `.mp4` Clip
              </div>
              <label className="mt-1 inline-flex items-center gap-2 text-xs font-medium text-slate-600">
                <input
                  type="checkbox"
                  checked={loopUpload}
                  onChange={(e) => setLoopUpload(e.target.checked)}
                />
                <span>Loop playback continuously</span>
              </label>
            </div>
            <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-slate-900 px-4 py-2 text-xs font-bold text-white hover:bg-blue-700">
              <Upload className="h-4 w-4" />
              <span>
                {uploadingClip ? "Uploading..." : copy.uploadVideoBtn}
              </span>
              <input
                type="file"
                accept=".mp4,.avi,.mov,.mkv,video/*"
                className="hidden"
                disabled={uploadingClip}
                onChange={(e) =>
                  void handleUploadClip(e.target.files?.[0] ?? null)
                }
              />
            </label>
          </div>

          <form onSubmit={handleSaveConfig} className="space-y-4">
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-bold text-slate-700">
                  Cycle (s)
                </label>
                <input
                  type="number"
                  value={cycleDraft}
                  onChange={(e) => setCycleDraft(Number(e.target.value))}
                  className="gp-tabular mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs font-bold"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700">
                  Min Green (s)
                </label>
                <input
                  type="number"
                  value={minGreenDraft}
                  onChange={(e) => setMinGreenDraft(Number(e.target.value))}
                  className="gp-tabular mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs font-bold"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700">
                  Max Green (s)
                </label>
                <input
                  type="number"
                  value={maxGreenDraft}
                  onChange={(e) => setMaxGreenDraft(Number(e.target.value))}
                  className="gp-tabular mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs font-bold"
                />
              </div>
            </div>

            <div className="grid grid-cols-4 gap-2.5">
              {approaches.map((lane) => (
                <div key={lane}>
                  <label className="block text-xs font-bold text-slate-700">
                    {lane} Base (s)
                  </label>
                  <input
                    type="number"
                    value={timingsDraft[lane] ?? 30}
                    onChange={(e) =>
                      setTimingsDraft((prev) => ({
                        ...prev,
                        [lane]: Number(e.target.value),
                      }))
                    }
                    className="gp-tabular mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs font-bold"
                  />
                </div>
              ))}
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-700">
                Lane Polygons JSON
              </label>
              <textarea
                rows={5}
                value={polygonsDraft}
                onChange={(e) => setPolygonsDraft(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-300 bg-white p-3 font-mono text-xs text-slate-900"
              />
            </div>

            <button
              type="submit"
              disabled={savingConfig}
              className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-blue-700 px-4 py-2.5 text-sm font-bold text-white hover:bg-blue-800 disabled:opacity-50"
            >
              <Save className="h-4 w-4" />
              <span>
                {savingConfig ? "Saving..." : "Save Polygons & Baseline Timings"}
              </span>
            </button>
          </form>
        </section>
      </div>

      {/* Real SQLite Telemetry History Log */}
      <section className="gp-card p-6">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-lg font-extrabold text-slate-900">
            <History className="h-5 w-5 text-slate-700" />
            <span>Logged Telemetry History (SQLite)</span>
          </div>
          <button
            type="button"
            onClick={() => void loadHistory()}
            className="cursor-pointer rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-bold text-slate-800 hover:bg-slate-50"
          >
            Refresh
          </button>
        </div>
        {historyRecords.length === 0 ? (
          <p className="mt-3 text-xs font-medium text-slate-600">
            No telemetry samples logged in SQLite yet for this junction.
          </p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 font-bold text-slate-600">
                  <th className="py-2 pr-4">Recorded At</th>
                  <th className="py-2 pr-4">Frame</th>
                  <th className="py-2 pr-4">Total PCU</th>
                  <th className="py-2 pr-4">Score</th>
                  <th className="py-2">Congestion Level</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {historyRecords.map((rec) => (
                  <tr key={rec.id}>
                    <td className="gp-tabular py-2 pr-4 font-mono">
                      {formatUtcTime(rec.recorded_at)}
                    </td>
                    <td className="gp-tabular py-2 pr-4 font-mono">
                      #{rec.frame_index}
                    </td>
                    <td className="gp-tabular py-2 pr-4 font-mono font-bold">
                      {rec.total_pcu.toFixed(1)}
                    </td>
                    <td className="gp-tabular py-2 pr-4 font-mono font-bold">
                      {Math.round(rec.overall_congestion_score)}
                    </td>
                    <td className="py-2 font-bold">{rec.congestion_level}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
