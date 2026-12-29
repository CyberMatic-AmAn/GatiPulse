"use client";

import dynamic from "next/dynamic";
import { useMemo, useState } from "react";
import { MapPin, Siren } from "lucide-react";
import { useGatiPulse } from "@/context/GatiPulseProvider";
import { getCopy, translateLane } from "@/lib/i18n";
import { PriorityQueueSection } from "@/components/PriorityQueueSection";
import { ActionFeed } from "@/components/ActionFeed";
import { JunctionDrawer } from "@/components/JunctionDrawer";
import type { Junction } from "@/types/gatipulse";

const JunctionMap = dynamic(() => import("@/components/JunctionMap"), {
  ssr: false,
  loading: () => (
    <div className="flex h-[380px] w-full items-center justify-center rounded-xl border border-slate-200 bg-slate-100 text-sm font-semibold text-slate-600 sm:h-[430px]">
      Loading OpenStreetMap view...
    </div>
  ),
});

export default function CommandOverviewPage() {
  const { junctions, corridors, language, clearCorridor } = useGatiPulse();
  const copy = getCopy(language);
  const [selectedJunctionId, setSelectedJunctionId] = useState<number | null>(
    null
  );
  const [clearingId, setClearingId] = useState<string | null>(null);

  const selectedJunction: Junction | null = useMemo(() => {
    if (selectedJunctionId === null) return null;
    return junctions.find((j) => j.id === selectedJunctionId) ?? null;
  }, [junctions, selectedJunctionId]);

  const activeCorridors = corridors.filter((c) => c.active);
  const junctionNameMap = useMemo(
    () => new Map(junctions.map((j) => [j.id, j.name])),
    [junctions]
  );

  const handleClearCorridor = async (corridorId: string) => {
    setClearingId(corridorId);
    try {
      await clearCorridor(corridorId);
    } finally {
      setClearingId(null);
    }
  };

  return (
    <div className="space-y-6">
      {activeCorridors.length > 0 && (
        <section className="rounded-2xl border border-red-300 bg-red-50/90 px-5 py-4 shadow-sm">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <Siren className="mt-0.5 h-5 w-5 shrink-0 animate-pulse text-red-600" />
              <div className="space-y-1">
                <div className="text-sm font-extrabold text-red-950">
                  {copy.emergencyCorridors} ({activeCorridors.length})
                </div>
                {activeCorridors.map((c) => {
                  const chainNames = c.ordered_junction_ids
                    .map((id) => junctionNameMap.get(id) || `J#${id}`)
                    .join(" → ");
                  return (
                    <div
                      key={c.corridor_id}
                      className="flex flex-wrap items-center gap-2 text-xs font-semibold text-red-900"
                    >
                      <span className="font-mono font-bold">{c.corridor_id}</span>
                      <span>·</span>
                      <span>
                        {translateLane(c.priority_approach, language)} (
                        {c.vehicle_class})
                      </span>
                      <span>·</span>
                      <span>{chainNames}</span>
                      <button
                        type="button"
                        disabled={clearingId === c.corridor_id}
                        onClick={() => void handleClearCorridor(c.corridor_id)}
                        className="ml-2 cursor-pointer rounded-lg border border-red-300 bg-white px-2.5 py-1 text-xs font-bold text-red-800 hover:bg-red-100 disabled:opacity-50"
                      >
                        {clearingId === c.corridor_id
                          ? "..."
                          : copy.clearCorridorBtn}
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </section>
      )}

      <PriorityQueueSection />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="gp-card flex flex-col justify-between p-6 lg:col-span-7">
          <div className="space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-xl font-extrabold tracking-tight text-slate-900">
                  {copy.mapTitle}
                </h2>
                <p className="mt-1 text-sm text-slate-600">{copy.mapDesc}</p>
              </div>
              <div className="flex flex-wrap items-center gap-3 text-xs font-bold text-slate-700">
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" />
                  {copy.statusNormal}
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-amber-500" />
                  {copy.statusBuilding}
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-red-600" />
                  {copy.statusSevere}
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-slate-500" />
                  {copy.statusAwaiting}
                </span>
              </div>
            </div>

            <JunctionMap
              junctions={junctions}
              corridors={corridors}
              selectedJunctionId={selectedJunctionId}
              language={language}
              onSelectJunction={(j) => setSelectedJunctionId(j.id)}
            />
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-xs font-medium text-slate-600">
            <span className="inline-flex items-center gap-1.5">
              <MapPin className="h-3.5 w-3.5 text-slate-500" />
              <span>
                OpenStreetMap · {junctions.length} registered junction(s)
              </span>
            </span>
          </div>
        </section>

        <div className="lg:col-span-5">
          <ActionFeed />
        </div>
      </div>

      <JunctionDrawer
        junction={selectedJunction}
        corridors={corridors}
        language={language}
        onClose={() => setSelectedJunctionId(null)}
      />
    </div>
  );
}
