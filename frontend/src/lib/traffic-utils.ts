import type { Junction, LaneTelemetry, Language } from "@/types/gatipulse";
import { getCopy } from "@/lib/i18n";

export type SemanticBand = "normal" | "building" | "severe" | "idle";

export function getJunctionBand(junction: Junction): SemanticBand {
  const st = junction.telemetry.status;
  if (
    st === "awaiting_feed" ||
    st === "stream_error" ||
    st === "model_missing" ||
    st === "feed_ended" ||
    st === "paused"
  ) {
    return "idle";
  }
  const score = junction.telemetry.overall_congestion_score;
  if (score >= 70 || junction.telemetry.congestion_level === "SEVERE") {
    return "severe";
  }
  if (
    score >= 30 ||
    junction.telemetry.congestion_level === "MODERATE" ||
    junction.telemetry.congestion_level === "HIGH"
  ) {
    return "building";
  }
  return "normal";
}

export function getBandVisuals(band: SemanticBand, lang: Language) {
  const copy = getCopy(lang);
  switch (band) {
    case "severe":
      return {
        label: copy.statusSevere,
        badgeBg: "bg-red-50 text-red-700 border-red-200",
        dot: "bg-red-600",
        hex: "#DC2626",
        ringHex: "#FCA5A5",
        scoreText: "text-red-700",
      };
    case "building":
      return {
        label: copy.statusBuilding,
        badgeBg: "bg-amber-50 text-amber-800 border-amber-200",
        dot: "bg-amber-500",
        hex: "#D97706",
        ringHex: "#FCD34D",
        scoreText: "text-amber-700",
      };
    case "normal":
      return {
        label: copy.statusNormal,
        badgeBg: "bg-emerald-50 text-emerald-700 border-emerald-200",
        dot: "bg-emerald-600",
        hex: "#059669",
        ringHex: "#6EE7B7",
        scoreText: "text-emerald-700",
      };
    default:
      return {
        label: copy.statusAwaiting,
        badgeBg: "bg-slate-100 text-slate-700 border-slate-200",
        dot: "bg-slate-500",
        hex: "#64748B",
        ringHex: "#CBD5E1",
        scoreText: "text-slate-600",
      };
  }
}

export function getDominantBottleneckLane(
  lanes: Record<string, LaneTelemetry>
): LaneTelemetry | null {
  const list = Object.values(lanes);
  if (list.length === 0) return null;
  return list.reduce((best, cur) => {
    if (cur.queue_score > best.queue_score) return cur;
    if (cur.queue_score === best.queue_score && cur.live_pcu > best.live_pcu) {
      return cur;
    }
    return best;
  });
}

export interface GroupedVehicleCounts {
  twoWheeler: number;
  autoRickshaw: number;
  car: number;
  heavyVehicle: number;
}

export function groupLaneVehicleCounts(
  classCounts: Record<string, number>
): GroupedVehicleCounts {
  const grouped: GroupedVehicleCounts = {
    twoWheeler: 0,
    autoRickshaw: 0,
    car: 0,
    heavyVehicle: 0,
  };
  for (const [rawLabel, count] of Object.entries(classCounts)) {
    const label = rawLabel.trim().toLowerCase().replaceAll("_", " ");
    if (
      label.includes("motor") ||
      label.includes("bike") ||
      label.includes("scooter") ||
      label.includes("bicycle") ||
      label.includes("cycle")
    ) {
      grouped.twoWheeler += count;
    } else if (
      label.includes("auto") ||
      label.includes("rickshaw") ||
      label.includes("three wheeler") ||
      label.includes("cng")
    ) {
      grouped.autoRickshaw += count;
    } else if (
      label.includes("bus") ||
      label.includes("truck") ||
      label.includes("trailer") ||
      label.includes("tractor") ||
      label.includes("minibus")
    ) {
      grouped.heavyVehicle += count;
    } else {
      grouped.car += count;
    }
  }
  return grouped;
}

export function formatUtcTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}
