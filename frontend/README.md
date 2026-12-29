# GatiPulse Frontend — ICCC Traffic Command Dashboard

Next.js (App Router) + Tailwind CSS + TypeScript + Leaflet (OpenStreetMap) + Recharts frontend for the **GatiPulse** Indian Traffic Management Co-Pilot.

## Setup & Local Run

1. **Configure Environment Variables**:

```bash
cd frontend
cp .env.local.example .env.local
```
*(Windows PowerShell: `Copy-Item .env.local.example .env.local`)*

Verify `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_WS_URL` point to your running GatiPulse FastAPI backend (default: `http://localhost:8000` and `ws://localhost:8000`).

2. **Install Dependencies & Start Dev Server**:

```bash
pnpm install
pnpm dev
```

Open `http://localhost:3000`.

## Verification Commands

```bash
pnpm typecheck
pnpm lint
pnpm build
```
