# GatiPulse Backend — AI Traffic Congestion Co-Pilot API

FastAPI + WebSocket + SQLite + Ultralytics YOLO backend for **GatiPulse**, an Indian mixed-traffic congestion monitoring, adaptive signal timing, and emergency green-corridor co-pilot for traffic police control rooms.

---

## Folder Structure

```text
backend/
  app/
    __init__.py
    main.py            # FastAPI app, CORS, healthcheck, REST APIs, /ws/junctions WebSocket
    config.py          # Environment configuration loaded via python-dotenv
    schemas.py         # Pydantic v2 request/response and telemetry models
    database.py        # SQLite (SQLAlchemy 2.0 WAL mode) schema & CRUD
    vision_worker.py   # OpenCV VideoCapture (.mp4 / RTSP) + YOLO ByteTrack + polygon counting
    pcu_engine.py      # IRC-106 inspired PCU weights, density & congestion score (0–100)
    signal_advisor.py  # Adaptive green-light split optimizer + baseline delta directives
    alerts.py          # Stalled vehicle, spillback, emergency corridor & Hindi/English alerts
  models/              # Drop best.pt, best.onnx, and classes.json exported from Phase 1 Colab
  tests/
    test_backend.py    # Unit & FastAPI/WebSocket integration test suite
  requirements.txt
  .env.example
  README.md
```

---

## Prerequisites & Setup

1. **Copy Phase 1 Model Artifacts** from Google Drive (`/content/drive/MyDrive/GatiPulse/artifacts/`) into `backend/models/`:
   - `backend/models/best.pt` (preferred for Ultralytics PyTorch GPU/CPU tracking; or `backend/models/best.onnx`)
   - `backend/models/classes.json`

2. **Create a Virtual Environment & Install Dependencies**:

```bash
cd backend
python -m venv .venv
```

- **Windows (PowerShell)**:
```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

- **Linux / macOS**:
```bash
source .venv/bin/activate
pip install -r requirements.txt
```

3. **Configure Environment Variables**:

```bash
cp .env.example .env
```
*(Windows PowerShell: `Copy-Item .env.example .env`)*

Edit `.env` to match your camera paths, RTSP credentials (never hardcode them in source), or signal thresholds. Leave `API_AUTH_KEY` empty for local development, or set a shared secret to enforce `X-API-Key` on write endpoints.

---

## Exact Local Run Commands

Start the FastAPI + WebSocket server from inside `backend/`:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Verify the server is running:
- Interactive OpenAPI docs: `http://localhost:8000/docs`
- Healthcheck: `http://localhost:8000/health`
- WebSocket stream: `ws://localhost:8000/ws/junctions` (optional filter: `ws://localhost:8000/ws/junctions?junction_id=1`)

---

## REST & WebSocket API Quickstart

### 1. Register a Junction (No Video Source Yet -> `awaiting_feed`)

```bash
curl -X POST http://localhost:8000/api/junctions \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Silk Board Junction",
    "city_zone": "Bengaluru South",
    "latitude": 12.9177,
    "longitude": 77.6238,
    "video_source": null,
    "cycle_length_sec": 120,
    "min_green_sec": 15,
    "max_green_sec": 60,
    "baseline_timings": {"North": 30, "South": 30, "East": 30, "West": 30}
  }'
```

When `video_source` is omitted or `null`, `GET /api/junctions` explicitly returns `status: "awaiting_feed"` and empty telemetry (`recorded_at: null`, `lanes: {}`). No fake counts or dummy timestamps are generated.

### 2. Upload a Real Indian Traffic `.mp4` Clip to Run Inference Immediately

```bash
curl -X POST http://localhost:8000/api/video/upload \
  -F "junction_id=1" \
  -F "loop=false" \
  -F "file=@/path/to/indian_junction.mp4"
```

### 3. Trigger an Emergency Green Corridor Across Ordered Downstream Junctions

```bash
curl -X POST http://localhost:8000/api/corridor/trigger \
  -H "Content-Type: application/json" \
  -d '{
    "origin_junction_id": 1,
    "downstream_junction_ids": [2, 3],
    "priority_approach": "North",
    "vehicle_class": "ambulance",
    "ttl_seconds": 180
  }'
```

### 4. View Telemetry History & Acknowledge Constable Alerts

```bash
curl "http://localhost:8000/api/junctions/1/history?limit=50"
curl "http://localhost:8000/api/alerts?acknowledged=false"

curl -X POST http://localhost:8000/api/alerts/1/ack \
  -H "Content-Type: application/json" \
  -d '{"acknowledged_by": "ASI Ramesh Kumar", "dispatch_note": "Traffic crane dispatched to Northbound lane"}'
```

---

## Running Tests

From inside `backend/`:

```bash
pytest -v
```
