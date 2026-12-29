"""FastAPI entrypoint, REST endpoints, and /ws/junctions WebSocket broadcaster for GatiPulse."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.middleware.cors import CORSMiddleware

from app.alerts import CorridorManager
from app.config import settings
from app.database import DatabaseManager, JunctionORM, utc_now
from app.pcu_engine import PCUEngine
from app.schemas import (
    AlertAckRequest,
    AlertOut,
    CorridorEventOut,
    CorridorTriggerRequest,
    JunctionCreate,
    JunctionOut,
    JunctionUpdate,
    TelemetryHistoryResponse,
    VideoUploadResponse,
)
from app.vision_worker import VisionWorkerManager, resolve_weights_path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("gatipulse.api")

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv"}


class AppContainer:
    """Dependency container holding initialized services for the active FastAPI app."""

    def __init__(self, db_path: Path | None = None, upload_dir: Path | None = None):
        self.db = DatabaseManager(db_path=db_path)
        self.pcu_engine = PCUEngine()
        self.corridor_manager = CorridorManager(db=self.db)
        self.worker_manager = VisionWorkerManager(
            db=self.db,
            pcu_engine=self.pcu_engine,
            corridor_manager=self.corridor_manager,
        )
        self.upload_dir = (upload_dir or settings.upload_video_dir).resolve()
        self.ws_clients: set[tuple[WebSocket, int | None]] = set()
        self._broadcaster_task: asyncio.Task[None] | None = None


def verify_optional_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key")
) -> None:
    """Enforce X-API-Key only when API_AUTH_KEY is explicitly configured in environment."""
    if settings.api_auth_key and x_api_key != settings.api_auth_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header.",
        )


def _junction_to_out(
    row: JunctionORM, worker_manager: VisionWorkerManager
) -> JunctionOut:
    telemetry = worker_manager.get_snapshot(row)
    return JunctionOut(
        id=row.id,
        name=row.name,
        city_zone=row.city_zone,
        latitude=row.latitude,
        longitude=row.longitude,
        video_source=row.video_source,
        source_type=row.source_type,
        cycle_length_sec=row.cycle_length_sec,
        min_green_sec=row.min_green_sec,
        max_green_sec=row.max_green_sec,
        baseline_timings=json.loads(row.baseline_timings_json),
        lane_polygons=json.loads(row.lane_polygons_json),
        status=telemetry.status,
        last_error=telemetry.last_error or row.last_error,
        created_at=row.created_at,
        updated_at=row.updated_at,
        telemetry=telemetry,
    )


def _build_ws_payload(
    container: AppContainer, filter_junction_id: int | None = None
) -> dict[str, Any]:
    junctions = container.db.list_junctions()
    if filter_junction_id is not None:
        junctions = [j for j in junctions if j.id == filter_junction_id]

    active_feeds: list[dict[str, Any]] = []
    awaiting_feeds: list[dict[str, Any]] = []

    for j in junctions:
        snap = container.worker_manager.get_snapshot(j)
        if snap.status == "active" and snap.recorded_at is not None:
            sig = snap.signal_recommendation
            active_feeds.append(
                {
                    "junction_id": j.id,
                    "name": j.name,
                    "status": snap.status,
                    "recorded_at": snap.recorded_at.isoformat(),
                    "frame_index": snap.frame_index,
                    "stream_fps": snap.stream_fps,
                    "lanes": {k: v.model_dump(mode="json") for k, v in snap.lanes.items()},
                    "total_pcu": snap.total_pcu,
                    "overall_congestion_score": snap.overall_congestion_score,
                    "congestion_level": snap.congestion_level,
                    "recommended_green_splits": sig.recommended_green_splits if sig else {},
                    "baseline_timings": sig.baseline_timings if sig else json.loads(j.baseline_timings_json),
                    "deltas_sec": sig.deltas_sec if sig else {},
                    "advisor_summary": sig.recommendation_summary if sig else None,
                    "emergency_override": bool(sig and sig.mode == "EMERGENCY_CORRIDOR_PRIORITY"),
                    "active_alerts": [a.model_dump(mode="json") for a in snap.active_alerts],
                }
            )
        else:
            awaiting_feeds.append(
                {
                    "junction_id": j.id,
                    "name": j.name,
                    "status": snap.status,
                    "last_error": snap.last_error or j.last_error,
                    "active_alerts": [a.model_dump(mode="json") for a in snap.active_alerts],
                }
            )

    return {
        "event": "telemetry_tick",
        "server_time": utc_now().isoformat(),
        "active_feed_count": len(active_feeds),
        "feeds": active_feeds,
        "awaiting_or_idle_junctions": awaiting_feeds,
    }


async def _ws_broadcaster_loop(container: AppContainer) -> None:
    while True:
        try:
            await asyncio.sleep(settings.ws_broadcast_interval_sec)
            if not container.ws_clients:
                continue
            stale: list[tuple[WebSocket, int | None]] = []
            # Cache serialized messages per filter_junction_id inside one tick
            cache: dict[int | None, dict[str, Any]] = {}
            for client, jid_filter in list(container.ws_clients):
                if jid_filter not in cache:
                    cache[jid_filter] = _build_ws_payload(container, jid_filter)
                try:
                    await client.send_json(cache[jid_filter])
                except Exception:
                    stale.append((client, jid_filter))
            for item in stale:
                container.ws_clients.discard(item)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.exception("WebSocket broadcaster error: %s", exc)


def create_app(db_path: Path | None = None, upload_dir: Path | None = None) -> FastAPI:
    """Create configured FastAPI application instance (supports isolated test DBs)."""
    container = AppContainer(db_path=db_path, upload_dir=upload_dir)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        container.db.init_db()
        container.upload_dir.mkdir(parents=True, exist_ok=True)
        container.worker_manager.start_all_configured()
        container._broadcaster_task = asyncio.create_task(_ws_broadcaster_loop(container))
        logger.info("GatiPulse API started (DB: %s)", container.db.db_path)
        try:
            yield
        finally:
            if container._broadcaster_task is not None:
                container._broadcaster_task.cancel()
                try:
                    await container._broadcaster_task
                except asyncio.CancelledError:
                    pass
            container.worker_manager.stop_all()
            container.db.dispose()
            logger.info("GatiPulse API shutdown complete.")

    application = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Real-time Indian mixed-traffic congestion detection, PCU analytics, and adaptive signal co-pilot.",
        lifespan=lifespan,
    )
    application.state.container = container

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/health")
    def healthcheck() -> dict[str, Any]:
        weights = resolve_weights_path()
        return {
            "status": "ok",
            "service": settings.app_name,
            "environment": settings.app_env,
            "timestamp": utc_now().isoformat(),
            "model_weights_found": weights is not None,
            "model_weights_path": str(weights) if weights else None,
            "active_vision_workers": container.worker_manager.active_worker_count(),
            "registered_junctions": len(container.db.list_junctions()),
        }

    @application.get("/api/junctions", response_model=list[JunctionOut])
    def list_junctions() -> list[JunctionOut]:
        rows = container.db.list_junctions()
        return [_junction_to_out(r, container.worker_manager) for r in rows]

    @application.post(
        "/api/junctions",
        response_model=JunctionOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(verify_optional_api_key)],
    )
    def register_junction(payload: JunctionCreate) -> JunctionOut:
        try:
            row = container.db.create_junction(payload)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

        container.worker_manager.start_junction(row)
        refreshed = container.db.get_junction(row.id) or row
        return _junction_to_out(refreshed, container.worker_manager)

    @application.get("/api/junctions/{junction_id}", response_model=JunctionOut)
    def get_junction(junction_id: int) -> JunctionOut:
        row = container.db.get_junction(junction_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"Junction {junction_id} not found.")
        return _junction_to_out(row, container.worker_manager)

    @application.patch(
        "/api/junctions/{junction_id}",
        response_model=JunctionOut,
        dependencies=[Depends(verify_optional_api_key)],
    )
    def update_junction(junction_id: int, payload: JunctionUpdate) -> JunctionOut:
        try:
            updated, _ = container.db.update_junction_config(junction_id, payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Junction {junction_id} not found.")
        container.worker_manager.start_junction(updated)
        refreshed = container.db.get_junction(junction_id) or updated
        return _junction_to_out(refreshed, container.worker_manager)

    @application.delete(
        "/api/junctions/{junction_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(verify_optional_api_key)],
    )
    def delete_junction(junction_id: int) -> Response:
        container.worker_manager.stop_junction(junction_id)
        deleted = container.db.delete_junction(junction_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Junction {junction_id} not found.")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @application.get("/api/junctions/{junction_id}/frame")
    def get_junction_frame(junction_id: int) -> Response:
        row = container.db.get_junction(junction_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"Junction {junction_id} not found.")
        jpeg_bytes = container.worker_manager.get_latest_frame_jpeg(junction_id)
        if jpeg_bytes is None:
            raise HTTPException(
                status_code=404,
                detail=f"No live frame captured yet for junction {junction_id} (status: {row.status}).",
            )
        return Response(
            content=jpeg_bytes,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store"},
        )

    @application.get("/api/junctions/{junction_id}/history", response_model=TelemetryHistoryResponse)
    def get_junction_history(
        junction_id: int,
        limit: int = Query(default=100, ge=1, le=2000),
        since: datetime | None = Query(default=None),
    ) -> TelemetryHistoryResponse:
        row = container.db.get_junction(junction_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"Junction {junction_id} not found.")
        records = container.db.get_telemetry_history(
            junction_id=junction_id, limit=limit, since=since
        )
        snap = container.worker_manager.get_snapshot(row)
        return TelemetryHistoryResponse(
            junction_id=row.id,
            junction_name=row.name,
            status=snap.status,
            count=len(records),
            records=records,
        )

    @application.get("/api/alerts", response_model=list[AlertOut])
    def list_alerts(
        junction_id: int | None = Query(default=None, ge=1),
        acknowledged: bool | None = Query(default=None),
        severity: str | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=500),
    ) -> list[AlertOut]:
        return container.db.list_alerts(
            junction_id=junction_id,
            acknowledged=acknowledged,
            severity=severity,
            limit=limit,
        )

    @application.post(
        "/api/alerts/{alert_id}/ack",
        response_model=AlertOut,
        dependencies=[Depends(verify_optional_api_key)],
    )
    def acknowledge_alert(alert_id: int, payload: AlertAckRequest) -> AlertOut:
        updated = container.db.acknowledge_alert(
            alert_id=alert_id,
            acknowledged_by=payload.acknowledged_by,
            dispatch_note=payload.dispatch_note,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found.")
        return updated

    @application.get("/api/corridors", response_model=list[CorridorEventOut])
    def list_active_corridors() -> list[CorridorEventOut]:
        return container.db.list_active_corridors()

    @application.post(
        "/api/corridor/trigger",
        response_model=CorridorEventOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(verify_optional_api_key)],
    )
    def trigger_emergency_corridor(payload: CorridorTriggerRequest) -> CorridorEventOut:
        origin = container.db.get_junction(payload.origin_junction_id)
        if origin is None:
            raise HTTPException(
                status_code=404,
                detail=f"Origin junction {payload.origin_junction_id} not found.",
            )
        for djid in payload.downstream_junction_ids:
            if container.db.get_junction(djid) is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Downstream junction {djid} not found.",
                )

        lane_polygons = json.loads(origin.lane_polygons_json)
        if payload.priority_approach not in lane_polygons:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"priority_approach '{payload.priority_approach}' is not configured "
                    f"on junction {origin.id}. Valid: {list(lane_polygons.keys())}"
                ),
            )

        return container.corridor_manager.trigger_corridor(
            origin_junction_id=payload.origin_junction_id,
            downstream_junction_ids=payload.downstream_junction_ids,
            priority_approach=payload.priority_approach,
            vehicle_class=payload.vehicle_class,
            trigger_source="manual_api",
            ttl_seconds=payload.ttl_seconds,
        )

    @application.post(
        "/api/corridor/{corridor_id}/clear",
        dependencies=[Depends(verify_optional_api_key)],
    )
    def clear_emergency_corridor(corridor_id: str) -> dict[str, Any]:
        cleared = container.corridor_manager.clear_corridor(corridor_id)
        if not cleared:
            raise HTTPException(status_code=404, detail=f"Corridor '{corridor_id}' not found.")
        return {"corridor_id": corridor_id, "active": False}

    @application.post(
        "/api/video/upload",
        response_model=VideoUploadResponse,
        dependencies=[Depends(verify_optional_api_key)],
    )
    async def upload_video_clip(
        junction_id: int = Form(..., ge=1),
        loop: bool = Form(default=False),
        file: UploadFile = File(...),
    ) -> VideoUploadResponse:
        row = container.db.get_junction(junction_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"Junction {junction_id} not found.")

        orig_name = Path(file.filename or "upload.mp4").name
        ext = Path(orig_name).suffix.lower()
        if ext not in ALLOWED_VIDEO_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported video format '{ext}'. Allowed: {sorted(ALLOWED_VIDEO_EXTENSIONS)}",
            )

        container.upload_dir.mkdir(parents=True, exist_ok=True)
        safe_stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in Path(orig_name).stem)
        dest_name = f"j{junction_id}_{safe_stem}_{uuid.uuid4().hex[:8]}{ext}"
        dest_path = (container.upload_dir / dest_name).resolve()

        with dest_path.open("wb") as out_f:
            shutil.copyfileobj(file.file, out_f)
        await file.close()

        if dest_path.stat().st_size == 0:
            dest_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail="Uploaded video file is empty.")

        cap = cv2.VideoCapture(str(dest_path))
        ok_open = cap.isOpened()
        ret, frame0 = cap.read() if ok_open else (False, None)
        fps = float(cap.get(cv2.CAP_PROP_FPS)) if ok_open else 0.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) if ok_open else 0
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) if ok_open else 0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) if ok_open else 0
        cap.release()

        if not ok_open or not ret or frame0 is None or width <= 0 or height <= 0:
            dest_path.unlink(missing_ok=True)
            raise HTTPException(
                status_code=422,
                detail="Uploaded file could not be decoded as a valid video stream.",
            )

        updated = container.db.update_junction_source(
            junction_id=junction_id,
            video_source=str(dest_path),
            source_type="mp4_upload",
            status="active",
            last_error=None,
        )
        if updated is not None:
            container.worker_manager.start_junction(updated, loop_video=loop)

        snap = container.worker_manager.get_snapshot(updated or row)
        return VideoUploadResponse(
            junction_id=junction_id,
            status=snap.status,
            filename=orig_name,
            saved_path=str(dest_path),
            video_fps=round(fps, 2),
            frame_width=width,
            frame_height=height,
            total_frames=total_frames,
            loop=loop,
        )

    @application.websocket("/ws/junctions")
    async def websocket_junctions(
        websocket: WebSocket,
        junction_id: int | None = Query(default=None, ge=1),
    ) -> None:
        await websocket.accept()
        client_entry = (websocket, junction_id)
        container.ws_clients.add(client_entry)
        try:
            # Send immediate state snapshot upon connection (real data or awaiting_feed)
            await websocket.send_json(_build_ws_payload(container, junction_id))
            while True:
                # Keep connection open and handle optional client pings cleanly
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            container.ws_clients.discard(client_entry)

    return application


app = create_app()
