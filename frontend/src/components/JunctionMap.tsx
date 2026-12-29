"use client";

import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { CorridorEvent, Junction, Language } from "@/types/gatipulse";
import { getBandVisuals, getJunctionBand } from "@/lib/traffic-utils";

interface JunctionMapProps {
  junctions: Junction[];
  corridors: CorridorEvent[];
  selectedJunctionId: number | null;
  language: Language;
  onSelectJunction: (junction: Junction) => void;
}

export default function JunctionMap({
  junctions,
  corridors,
  selectedJunctionId,
  language,
  onSelectJunction,
}: JunctionMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);
  const onSelectRef = useRef(onSelectJunction);
  const hasFittedRef = useRef(false);

  onSelectRef.current = onSelectJunction;

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [20.5937, 78.9629],
      zoom: 5,
      zoomControl: true,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(map);

    const group = L.layerGroup().addTo(map);
    mapRef.current = map;
    layerGroupRef.current = group;

    return () => {
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
      hasFittedRef.current = false;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    const group = layerGroupRef.current;
    if (!map || !group) return;

    group.clearLayers();

    const corridorJunctionIds = new Set<number>();
    for (const c of corridors) {
      if (c.active) {
        for (const id of c.ordered_junction_ids) {
          corridorJunctionIds.add(id);
        }
      }
    }

    for (const junction of junctions) {
      const band = getJunctionBand(junction);
      const vis = getBandVisuals(band, language);
      const isSelected = junction.id === selectedJunctionId;
      const inCorridor = corridorJunctionIds.has(junction.id);

      if (inCorridor) {
        L.circleMarker([junction.latitude, junction.longitude], {
          radius: 19,
          color: "#DC2626",
          weight: 2.5,
          opacity: 0.75,
          fillColor: "#FCA5A5",
          fillOpacity: 0.28,
        }).addTo(group);
      }

      const marker = L.circleMarker([junction.latitude, junction.longitude], {
        radius: isSelected ? 13 : 11,
        color: isSelected ? "#0F172A" : "#FFFFFF",
        weight: isSelected ? 3 : 2.5,
        fillColor: vis.hex,
        fillOpacity: 0.94,
      }).addTo(group);

      const scoreText =
        junction.telemetry.status === "active"
          ? `${Math.round(junction.telemetry.overall_congestion_score)}/100 · ${junction.telemetry.total_pcu.toFixed(1)} PCU`
          : vis.label;

      marker.bindTooltip(
        `<div style="font-weight:700;color:#0F172A">${junction.name}</div><div style="font-size:12px;color:#334155">${scoreText}</div>`,
        { direction: "top", offset: [0, -8] }
      );

      marker.on("click", () => {
        onSelectRef.current(junction);
      });
    }

    if (junctions.length > 0 && !hasFittedRef.current) {
      hasFittedRef.current = true;
      if (junctions.length === 1) {
        map.setView([junctions[0].latitude, junctions[0].longitude], 14);
      } else {
        const bounds = L.latLngBounds(
          junctions.map((j) => [j.latitude, j.longitude] as [number, number])
        );
        map.fitBounds(bounds.pad(0.25), { maxZoom: 14 });
      }
    }
  }, [junctions, corridors, selectedJunctionId, language]);

  return (
    <div
      ref={containerRef}
      className="h-[380px] w-full overflow-hidden rounded-xl border border-slate-200 sm:h-[430px]"
    />
  );
}
