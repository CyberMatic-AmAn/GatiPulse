"use client";

import type { Junction, Language } from "@/types/gatipulse";
import { getBandVisuals, getJunctionBand } from "@/lib/traffic-utils";
import { getCopy } from "@/lib/i18n";

export function StatusBadge({
  junction,
  language,
  size = "md",
}: {
  junction: Junction;
  language: Language;
  size?: "sm" | "md";
}) {
  const copy = getCopy(language);
  const band = getJunctionBand(junction);
  const vis = getBandVisuals(band, language);

  let label: string = vis.label;
  if (junction.telemetry.status === "stream_error") {
    label = copy.statusError;
  } else if (junction.telemetry.status === "model_missing") {
    label = copy.statusModelMissing;
  }

  const sizeCls =
    size === "sm" ? "px-2.5 py-1 text-xs" : "px-3 py-1.5 text-sm";

  return (
    <span
      className={`inline-flex items-center gap-2 rounded-full border font-bold tracking-tight ${vis.badgeBg} ${sizeCls}`}
    >
      <span className={`h-2.5 w-2.5 rounded-full ${vis.dot}`} />
      <span>{label}</span>
    </span>
  );
}
