"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  Languages,
  LayoutDashboard,
  Radio,
  Settings2,
  Siren,
  Smartphone,
  WifiOff,
} from "lucide-react";
import { useGatiPulse } from "@/context/GatiPulseProvider";
import { getCopy } from "@/lib/i18n";

export function TopBar() {
  const pathname = usePathname();
  const {
    language,
    toggleLanguage,
    junctions,
    corridors,
    wsStatus,
    lastServerTime,
  } = useGatiPulse();

  const copy = getCopy(language);
  if (pathname?.startsWith("/constable")) {
    return null;
  }

  const activeFeedsCount = junctions.filter(
    (j) => j.telemetry.status === "active"
  ).length;
  const totalJunctions = junctions.length;
  const activeCorridorsCount = corridors.filter((c) => c.active).length;

  const wsBadge = (() => {
    if (wsStatus === "connected") {
      return {
        label: copy.wsLive,
        classes: "bg-emerald-50 text-emerald-800 border-emerald-200",
        dot: "bg-emerald-600 animate-pulse",
        icon: <Activity className="h-4 w-4 text-emerald-700" />,
      };
    }
    if (wsStatus === "connecting" || wsStatus === "reconnecting") {
      return {
        label:
          wsStatus === "connecting" ? copy.wsConnecting : copy.wsReconnecting,
        classes: "bg-amber-50 text-amber-800 border-amber-200",
        dot: "bg-amber-500 animate-pulse",
        icon: <Radio className="h-4 w-4 text-amber-700" />,
      };
    }
    return {
      label: copy.wsOffline,
      classes: "bg-red-50 text-red-800 border-red-200",
      dot: "bg-red-600",
      icon: <WifiOff className="h-4 w-4 text-red-700" />,
    };
  })();

  return (
    <header className="sticky top-0 z-40 border-b border-slate-200/90 bg-white/90 backdrop-blur-md">
      <div className="mx-auto flex max-w-[1480px] flex-wrap items-center justify-between gap-4 px-4 py-3.5 sm:px-6 lg:px-8">
        <div className="flex items-center gap-6">
          <Link href="/" className="flex items-center gap-3 focus:outline-none">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-700 text-white shadow-sm">
              <Activity className="h-5 w-5" />
            </div>
            <div>
              <div className="text-xl font-extrabold tracking-tight text-slate-900">
                GatiPulse
              </div>
              <div className="text-xs font-medium text-slate-600">
                {copy.brandSubtitle}
              </div>
            </div>
          </Link>

          <nav className="flex items-center gap-1.5 rounded-xl bg-slate-100 p-1">
            <Link
              href="/"
              className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-semibold transition-colors ${
                pathname === "/"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <LayoutDashboard className="h-4 w-4" />
              <span>{copy.navOverview}</span>
            </Link>
            <Link
              href="/feeds"
              className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-semibold transition-colors ${
                pathname.startsWith("/feeds")
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <Settings2 className="h-4 w-4" />
              <span>{copy.navFeeds}</span>
            </Link>
            <Link
              href="/constable"
              className="inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-semibold text-slate-600 transition-colors hover:text-slate-900"
            >
              <Smartphone className="h-4 w-4" />
              <span>{copy.navConstable}</span>
            </Link>
          </nav>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div
            className={`inline-flex items-center gap-2 rounded-xl border px-3 py-2 text-xs font-bold tracking-wide ${wsBadge.classes}`}
            title={lastServerTime ? `Last server tick: ${lastServerTime}` : undefined}
          >
            <span className={`h-2.5 w-2.5 rounded-full ${wsBadge.dot}`} />
            {wsBadge.icon}
            <span className="gp-tabular">{wsBadge.label}</span>
          </div>

          <div className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm font-semibold text-slate-800">
            <span className="text-slate-600">{copy.activeFeeds}:</span>
            <span className="gp-tabular font-mono font-bold text-slate-900">
              {activeFeedsCount} / {totalJunctions}
            </span>
          </div>

          <div
            className={`inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-sm font-semibold ${
              activeCorridorsCount > 0
                ? "border-red-300 bg-red-50 text-red-800"
                : "border-slate-200 bg-white text-slate-800"
            }`}
          >
            <Siren
              className={`h-4 w-4 ${
                activeCorridorsCount > 0
                  ? "animate-pulse text-red-600"
                  : "text-slate-500"
              }`}
            />
            <span>{copy.emergencyCorridors}:</span>
            <span className="gp-tabular font-mono font-bold">
              {activeCorridorsCount}
            </span>
          </div>

          <button
            type="button"
            onClick={toggleLanguage}
            className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm font-bold text-slate-900 transition-colors hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700"
            aria-label="Toggle language between English and Hindi"
          >
            <Languages className="h-4 w-4 text-blue-700" />
            <span>{language === "en" ? "EN / हिंदी" : "हिंदी / EN"}</span>
          </button>
        </div>
      </div>
    </header>
  );
}
