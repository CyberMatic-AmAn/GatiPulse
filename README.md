# GatiPulse — Indian Mixed-Traffic Congestion Co-Pilot

End-to-end computer vision, adaptive signal timing, and command-room platform designed for Indian urban mixed traffic (two-wheelers, auto-rickshaws, cars, buses/trucks) and Integrated Command and Control Centres (ICCCs).

## Repository Components

1. **Phase 1 — Detection, Tracking & ONNX Pipeline (`GatiPulse_Indian_Traffic_Pipeline.ipynb`)**
   - Google Colab notebook ingesting real Roboflow Universe Indian traffic datasets (`idd/idd_project`) via Colab Secrets (`ROBOFLOW_API_KEY`).
   - Fine-tunes Ultralytics `yolo26s.pt` (fallback `yolo11s.pt`), benchmarks `bytetrack.yaml` vs default Ultralytics Tracker, counts unique vehicle IDs across North/South/East/West approach polygons, computes IRC-inspired PCU density and stationary-vehicle anomalies (`> 15s`), and exports `best.pt`, static `best.onnx` (`dynamic=False`), and `classes.json`.
2. **Phase 2 — FastAPI + WebSocket + SQLite Backend (`backend/`)**
   - Real-time OpenCV (`.mp4` & RTSP) + Ultralytics ByteTrack workers (`vision_worker.py`).
   - IRC-106 inspired PCU density & 0–100 queue scoring (`pcu_engine.py`).
   - Proportional + water-filling adaptive green-light split optimizer (`signal_advisor.py`) and emergency green corridor propagation (`alerts.py`) with bilingual English/Hindi constable instructions.
   - REST endpoints + 1-second `/ws/junctions` WebSocket broadcaster (`main.py`), returning explicit `status: "awaiting_feed"` and empty telemetry when no feed is connected.
3. **Phase 3 — Next.js ICCC Command Dashboard & Mobile Field View (`frontend/`)**
   - `/` Command Overview: Top 3 Congested Junctions priority queue, interactive OpenStreetMap Leaflet view with detail drawer, adaptive signal deltas, and incident dispatch queue with cropped CCTV snapshots and `EN / हिंदी` toggle.
   - `/junctions/[id]`: Live video frame snapshot viewer with toggleable SVG approach polygons, per-lane PCU breakdown table, Recharts baseline vs. recommended green-light comparison chart, emergency corridor trigger, and `.mp4`/polygon setup panel.
   - `/feeds`: Junction registration and RTSP / `.mp4` upload manager.
   - `/constable`: Mobile-first, high-contrast outdoor view for field traffic constables over 4G, subscribing to `/ws/junctions?junction_id=<id>` with 48px+ touch targets and `Mark Resolved / हल हो गया` action cards.
4. **SUMO Quantitative Benchmark (`benchmark/`)**
   - 3600-second 4-way urban arterial simulation (`seed=42`, 1,526 spawned vehicles) comparing fixed-time `30s/approach` vs `GatiPulse` PCU-adaptive signal optimization over Indian mixed traffic (`motorcycle`, `autorickshaw`, `car`, `bus`).

### Measured 3600s SUMO Results (`seed=42`)

| Metric | Baseline Fixed (30s) | GatiPulse PCU-Adaptive | Delta | % Improvement |
| --- | ---: | ---: | ---: | ---: |
| Average Waiting Time (s/veh) | 89.90 | 34.24 | -55.66 | +61.91% |
| Average Queue Length (vehicles) | 38.11 | 14.51 | -23.60 | +61.93% |
| Total Throughput (vehicles cleared) | 1468.0 | 1475.0 | +7.0 | +0.48% |
| Peak Queue Length (vehicles) | 108.0 | 36.0 | -72.0 | +66.67% |

![GatiPulse SUMO Mixed-Traffic Benchmark](benchmark/results/benchmark_results.png)

## Quickstart

See [backend/README.md](backend/README.md), [frontend/README.md](frontend/README.md), and [benchmark/README.md](benchmark/README.md) for exact environment setup, tests, and run commands.
