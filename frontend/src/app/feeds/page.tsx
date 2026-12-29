"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  PlusCircle,
  Radio,
  Trash2,
  Upload,
  VideoOff,
} from "lucide-react";
import { useGatiPulse } from "@/context/GatiPulseProvider";
import {
  createJunction,
  deleteJunction,
  uploadVideoClipApi,
} from "@/lib/api";
import { getCopy } from "@/lib/i18n";
import { StatusBadge } from "@/components/StatusBadge";

const DEFAULT_POLYGONS = {
  North: [
    [0.36, 0.04],
    [0.64, 0.04],
    [0.6, 0.36],
    [0.4, 0.36],
  ],
  South: [
    [0.34, 0.64],
    [0.66, 0.64],
    [0.74, 0.96],
    [0.26, 0.96],
  ],
  East: [
    [0.64, 0.36],
    [0.96, 0.32],
    [0.96, 0.68],
    [0.64, 0.64],
  ],
  West: [
    [0.04, 0.32],
    [0.36, 0.36],
    [0.36, 0.64],
    [0.04, 0.68],
  ],
};

type FeedMode = "none" | "rtsp" | "mp4";

export default function FeedsManagerPage() {
  const { junctions, language, refreshAll } = useGatiPulse();
  const copy = getCopy(language);

  const [name, setName] = useState("");
  const [cityZone, setCityZone] = useState("");
  const [latitude, setLatitude] = useState("12.9177");
  const [longitude, setLongitude] = useState("77.6238");
  const [feedMode, setFeedMode] = useState<FeedMode>("none");
  const [rtspUrl, setRtspUrl] = useState("");
  const [mp4File, setMp4File] = useState<File | null>(null);
  const [loopClip, setLoopClip] = useState(false);

  const [cycleLength, setCycleLength] = useState(120);
  const [minGreen, setMinGreen] = useState(15);
  const [maxGreen, setMaxGreen] = useState(60);
  const [baselineNorth, setBaselineNorth] = useState(30);
  const [baselineSouth, setBaselineSouth] = useState(30);
  const [baselineEast, setBaselineEast] = useState(30);
  const [baselineWest, setBaselineWest] = useState(30);
  const [polygonsText, setPolygonsText] = useState(
    JSON.stringify(DEFAULT_POLYGONS, null, 2)
  );

  const [submitting, setSubmitting] = useState(false);
  const [formMessage, setFormMessage] = useState<{
    type: "ok" | "err";
    text: string;
  } | null>(null);

  const [uploadingForId, setUploadingForId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  const baselineSum =
    baselineNorth + baselineSouth + baselineEast + baselineWest;

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormMessage(null);

    let parsedPolygons: Record<string, number[][]>;
    try {
      parsedPolygons = JSON.parse(polygonsText) as Record<string, number[][]>;
    } catch {
      setFormMessage({
        type: "err",
        text: "Lane polygons must be valid JSON.",
      });
      return;
    }

    const latNum = Number(latitude);
    const lngNum = Number(longitude);
    if (Number.isNaN(latNum) || Number.isNaN(lngNum)) {
      setFormMessage({
        type: "err",
        text: "Latitude and longitude must be valid numbers.",
      });
      return;
    }

    if (feedMode === "rtsp" && !rtspUrl.trim()) {
      setFormMessage({
        type: "err",
        text: "Enter an RTSP URL or local camera stream path.",
      });
      return;
    }

    if (feedMode === "mp4" && !mp4File) {
      setFormMessage({
        type: "err",
        text: "Select a real .mp4 traffic video file to upload.",
      });
      return;
    }

    setSubmitting(true);
    try {
      const created = await createJunction({
        name: name.trim(),
        city_zone: cityZone.trim() || null,
        latitude: latNum,
        longitude: lngNum,
        video_source: feedMode === "rtsp" ? rtspUrl.trim() : null,
        cycle_length_sec: cycleLength,
        min_green_sec: minGreen,
        max_green_sec: maxGreen,
        baseline_timings: {
          North: baselineNorth,
          South: baselineSouth,
          East: baselineEast,
          West: baselineWest,
        },
        lane_polygons: parsedPolygons,
      });

      if (feedMode === "mp4" && mp4File) {
        await uploadVideoClipApi(created.id, mp4File, loopClip);
      }

      await refreshAll();
      setName("");
      setCityZone("");
      setRtspUrl("");
      setMp4File(null);
      setFormMessage({
        type: "ok",
        text: `Registered "${created.name}" (ID #${created.id}).`,
      });
    } catch (err) {
      setFormMessage({
        type: "err",
        text:
          err instanceof Error
            ? err.message
            : "Failed to register junction.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleRowUpload = async (junctionId: number, file: File | null) => {
    if (!file) return;
    setUploadingForId(junctionId);
    setFormMessage(null);
    try {
      await uploadVideoClipApi(junctionId, file, false);
      await refreshAll();
      setFormMessage({
        type: "ok",
        text: `Uploaded ${file.name} to Junction #${junctionId} — inference started.`,
      });
    } catch (err) {
      setFormMessage({
        type: "err",
        text: err instanceof Error ? err.message : "Upload failed.",
      });
    } finally {
      setUploadingForId(null);
    }
  };

  const handleDelete = async (junctionId: number, jName: string) => {
    setDeletingId(junctionId);
    try {
      await deleteJunction(junctionId);
      await refreshAll();
      setFormMessage({
        type: "ok",
        text: `Removed junction "${jName}".`,
      });
    } catch (err) {
      setFormMessage({
        type: "err",
        text: err instanceof Error ? err.message : "Delete failed.",
      });
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
          {copy.navFeeds}
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Register traffic junctions, bind live RTSP feeds or real `.mp4` survey
          clips, and configure baseline signal cycles.
        </p>
      </div>

      {formMessage && (
        <div
          className={`rounded-2xl border px-5 py-3.5 text-sm font-semibold ${
            formMessage.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-900"
              : "border-red-200 bg-red-50 text-red-900"
          }`}
        >
          {formMessage.text}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Registration Form */}
        <form
          onSubmit={handleRegister}
          className="gp-card space-y-5 p-6 lg:col-span-5"
        >
          <div className="flex items-center gap-2 text-lg font-extrabold text-slate-900">
            <PlusCircle className="h-5 w-5 text-blue-700" />
            <span>{copy.registerJunctionBtn}</span>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label className="block text-xs font-bold text-slate-700">
                Junction Name *
              </label>
              <input
                type="text"
                required
                placeholder="e.g. Silk Board Junction"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>

            <div className="sm:col-span-2">
              <label className="block text-xs font-bold text-slate-700">
                City Zone / Sector
              </label>
              <input
                type="text"
                placeholder="e.g. Bengaluru South"
                value={cityZone}
                onChange={(e) => setCityZone(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-700">
                Latitude *
              </label>
              <input
                type="number"
                step="any"
                required
                value={latitude}
                onChange={(e) => setLatitude(e.target.value)}
                className="gp-tabular mt-1 w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2 font-mono text-sm font-medium text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-bold text-slate-700">
                Longitude *
              </label>
              <input
                type="number"
                step="any"
                required
                value={longitude}
                onChange={(e) => setLongitude(e.target.value)}
                className="gp-tabular mt-1 w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2 font-mono text-sm font-medium text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>
          </div>

          {/* Video Source Mode */}
          <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/80 p-4">
            <div className="text-xs font-bold text-slate-800">
              Camera Feed Input
            </div>
            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                onClick={() => setFeedMode("none")}
                className={`cursor-pointer rounded-lg border px-2.5 py-2 text-xs font-bold transition-colors ${
                  feedMode === "none"
                    ? "border-blue-700 bg-blue-50 text-blue-900"
                    : "border-slate-300 bg-white text-slate-700"
                }`}
              >
                <VideoOff className="mx-auto mb-1 h-4 w-4" />
                Awaiting
              </button>
              <button
                type="button"
                onClick={() => setFeedMode("rtsp")}
                className={`cursor-pointer rounded-lg border px-2.5 py-2 text-xs font-bold transition-colors ${
                  feedMode === "rtsp"
                    ? "border-blue-700 bg-blue-50 text-blue-900"
                    : "border-slate-300 bg-white text-slate-700"
                }`}
              >
                <Radio className="mx-auto mb-1 h-4 w-4" />
                RTSP URL
              </button>
              <button
                type="button"
                onClick={() => setFeedMode("mp4")}
                className={`cursor-pointer rounded-lg border px-2.5 py-2 text-xs font-bold transition-colors ${
                  feedMode === "mp4"
                    ? "border-blue-700 bg-blue-50 text-blue-900"
                    : "border-slate-300 bg-white text-slate-700"
                }`}
              >
                <Upload className="mx-auto mb-1 h-4 w-4" />
                Upload .mp4
              </button>
            </div>

            {feedMode === "rtsp" && (
              <input
                type="text"
                placeholder="rtsp://user:pass@camera-ip:554/stream1"
                value={rtspUrl}
                onChange={(e) => setRtspUrl(e.target.value)}
                className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2 font-mono text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            )}

            {feedMode === "mp4" && (
              <div className="space-y-2">
                <input
                  type="file"
                  accept=".mp4,.avi,.mov,.mkv,video/*"
                  onChange={(e) =>
                    setMp4File(e.target.files?.[0] ?? null)
                  }
                  className="block w-full text-xs font-medium text-slate-700 file:mr-3 file:cursor-pointer file:rounded-lg file:border-0 file:bg-slate-900 file:px-3 file:py-1.5 file:text-xs file:font-bold file:text-white hover:file:bg-blue-700"
                />
                <label className="inline-flex items-center gap-2 text-xs font-semibold text-slate-700">
                  <input
                    type="checkbox"
                    checked={loopClip}
                    onChange={(e) => setLoopClip(e.target.checked)}
                    className="rounded border-slate-300"
                  />
                  <span>Loop uploaded video clip</span>
                </label>
              </div>
            )}
          </div>

          {/* Signal Cycle & Baseline Timings */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold text-slate-800">
                Signal Cycle & Baseline Fixed Timers (seconds)
              </span>
              <span className="gp-tabular font-mono text-xs font-semibold text-slate-600">
                Sum: {baselineSum}s / Cycle: {cycleLength}s
              </span>
            </div>
            <div className="grid grid-cols-3 gap-2.5">
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">
                  Cycle (s)
                </label>
                <input
                  type="number"
                  min={40}
                  max={300}
                  value={cycleLength}
                  onChange={(e) => setCycleLength(Number(e.target.value))}
                  className="gp-tabular mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs font-bold text-slate-900"
                />
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">
                  Min Green
                </label>
                <input
                  type="number"
                  min={5}
                  max={120}
                  value={minGreen}
                  onChange={(e) => setMinGreen(Number(e.target.value))}
                  className="gp-tabular mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs font-bold text-slate-900"
                />
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">
                  Max Green
                </label>
                <input
                  type="number"
                  min={15}
                  max={240}
                  value={maxGreen}
                  onChange={(e) => setMaxGreen(Number(e.target.value))}
                  className="gp-tabular mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs font-bold text-slate-900"
                />
              </div>
            </div>

            <div className="grid grid-cols-4 gap-2">
              {[
                { label: "North", val: baselineNorth, set: setBaselineNorth },
                { label: "South", val: baselineSouth, set: setBaselineSouth },
                { label: "East", val: baselineEast, set: setBaselineEast },
                { label: "West", val: baselineWest, set: setBaselineWest },
              ].map((item) => (
                <div key={item.label}>
                  <label className="block text-[11px] font-semibold text-slate-600">
                    {item.label}
                  </label>
                  <input
                    type="number"
                    min={0}
                    value={item.val}
                    onChange={(e) => item.set(Number(e.target.value))}
                    className="gp-tabular mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs font-bold text-slate-900"
                  />
                </div>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-xs font-bold text-slate-700">
              Approach Lane Polygons (Normalized [0..1] or Pixel JSON)
            </label>
            <textarea
              rows={6}
              value={polygonsText}
              onChange={(e) => setPolygonsText(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 bg-white p-3 font-mono text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full cursor-pointer rounded-xl bg-blue-700 px-4 py-3 text-sm font-bold text-white transition-colors hover:bg-blue-800 disabled:opacity-50"
          >
            {submitting ? "Registering..." : copy.registerJunctionBtn}
          </button>
        </form>

        {/* Registered Junctions Table */}
        <section className="gp-card p-6 lg:col-span-7">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-extrabold text-slate-900">
              Registered Junctions ({junctions.length})
            </h2>
          </div>

          {junctions.length === 0 ? (
            <div className="mt-4 rounded-xl border border-dashed border-slate-300 bg-slate-50/70 p-8 text-center text-sm font-medium text-slate-600">
              No junctions registered yet. Fill the form on the left to add your
              first intersection.
            </div>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-xs font-bold text-slate-600">
                    <th className="py-3 pr-3">Junction</th>
                    <th className="py-3 pr-3">Source</th>
                    <th className="py-3 pr-3">Status</th>
                    <th className="py-3 pr-3">Upload Clip</th>
                    <th className="py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {junctions.map((j) => (
                    <tr key={j.id} className="hover:bg-slate-50/80">
                      <td className="py-3.5 pr-3">
                        <Link
                          href={`/junctions/${j.id}`}
                          className="font-bold text-slate-900 hover:text-blue-700"
                        >
                          {j.name}
                        </Link>
                        <div className="gp-tabular font-mono text-xs text-slate-500">
                          #{j.id} · {j.latitude.toFixed(4)},{" "}
                          {j.longitude.toFixed(4)}
                        </div>
                      </td>
                      <td className="py-3.5 pr-3">
                        <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-xs font-bold text-slate-700">
                          {j.source_type}
                        </span>
                      </td>
                      <td className="py-3.5 pr-3">
                        <StatusBadge
                          junction={j}
                          language={language}
                          size="sm"
                        />
                      </td>
                      <td className="py-3.5 pr-3">
                        <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-bold text-slate-800 hover:bg-slate-100">
                          <Upload className="h-3.5 w-3.5 text-blue-700" />
                          <span>
                            {uploadingForId === j.id ? "Uploading..." : ".mp4"}
                          </span>
                          <input
                            type="file"
                            accept=".mp4,.avi,.mov,.mkv,video/*"
                            className="hidden"
                            disabled={uploadingForId === j.id}
                            onChange={(e) =>
                              void handleRowUpload(
                                j.id,
                                e.target.files?.[0] ?? null
                              )
                            }
                          />
                        </label>
                      </td>
                      <td className="py-3.5 text-right">
                        <div className="inline-flex items-center gap-2">
                          <Link
                            href={`/junctions/${j.id}`}
                            className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1.5 text-xs font-bold text-white hover:bg-blue-700"
                          >
                            <span>Inspect</span>
                            <ArrowRight className="h-3 w-3" />
                          </Link>
                          <button
                            type="button"
                            disabled={deletingId === j.id}
                            onClick={() => void handleDelete(j.id, j.name)}
                            className="cursor-pointer rounded-lg border border-red-200 p-1.5 text-red-700 hover:bg-red-50 disabled:opacity-50"
                            aria-label={`Delete ${j.name}`}
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
