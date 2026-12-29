import type { Metadata } from "next";
import "./globals.css";
import { GatiPulseProvider } from "@/context/GatiPulseProvider";
import { TopBar } from "@/components/TopBar";

export const metadata: Metadata = {
  title: "GatiPulse | ICCC Traffic Congestion Co-Pilot",
  description:
    "Indian mixed-traffic congestion monitoring, PCU analytics, adaptive signal advisor, and emergency green corridor command center.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-[#F3F6FA] font-sans text-slate-900">
        <GatiPulseProvider>
          <TopBar />
          <main className="mx-auto max-w-[1480px] px-4 py-6 sm:px-6 lg:px-8">
            {children}
          </main>
        </GatiPulseProvider>
      </body>
    </html>
  );
}
