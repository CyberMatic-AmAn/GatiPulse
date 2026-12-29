"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Language, SignalRecommendation } from "@/types/gatipulse";
import { getCopy, translateLane } from "@/lib/i18n";

interface SignalComparisonChartProps {
  recommendation: SignalRecommendation | null;
  baselineTimings: Record<string, number>;
  language: Language;
}

export function SignalComparisonChart({
  recommendation,
  baselineTimings,
  language,
}: SignalComparisonChartProps) {
  const copy = getCopy(language);

  if (!recommendation) {
    return (
      <div className="flex h-64 items-center justify-center rounded-xl border border-dashed border-slate-300 bg-slate-50/70 p-6 text-center text-sm font-medium text-slate-600">
        {copy.awaitingFeedLabel} — {copy.noActiveFeedsBody}
      </div>
    );
  }

  const approaches = Object.keys(baselineTimings);
  const data = approaches.map((lane) => ({
    lane: translateLane(lane, language),
    baseline: recommendation.baseline_timings[lane] ?? baselineTimings[lane] ?? 0,
    recommended: recommendation.recommended_green_splits[lane] ?? 0,
    delta: recommendation.deltas_sec[lane] ?? 0,
  }));

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-blue-200 bg-blue-50/70 px-4 py-3 text-sm font-semibold text-blue-950">
        {recommendation.recommendation_summary}
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={data}
            margin={{ top: 10, right: 16, left: 0, bottom: 4 }}
          >
            <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
            <XAxis
              dataKey="lane"
              tick={{ fill: "#334155", fontSize: 12, fontWeight: 600 }}
            />
            <YAxis
              unit="s"
              tick={{ fill: "#475569", fontSize: 12 }}
            />
            <Tooltip
              contentStyle={{
                borderRadius: "12px",
                border: "1px solid #DCE3EE",
                fontSize: "12px",
              }}
            />
            <Legend wrapperStyle={{ fontSize: "12px", fontWeight: 600 }} />
            <Bar
              dataKey="baseline"
              name="Baseline Fixed (s)"
              fill="#94A3B8"
              radius={[6, 6, 0, 0]}
            />
            <Bar
              dataKey="recommended"
              name="GatiPulse Recommended (s)"
              fill="#1D4ED8"
              radius={[6, 6, 0, 0]}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>

      <div className="flex flex-wrap gap-2">
        {data.map((row) => (
          <span
            key={row.lane}
            className={`gp-tabular rounded-lg border px-2.5 py-1 font-mono text-xs font-bold ${
              row.delta > 0
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : row.delta < 0
                ? "border-amber-200 bg-amber-50 text-amber-800"
                : "border-slate-200 bg-slate-50 text-slate-700"
            }`}
          >
            {row.lane}: {row.recommended}s ({row.delta >= 0 ? `+${row.delta}s` : `${row.delta}s`})
          </span>
        ))}
      </div>
    </div>
  );
}
