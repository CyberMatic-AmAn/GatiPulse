"""OpenCV video ingestion, Ultralytics YOLO tracking, and polygon lane counting workers."""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.alerts import CorridorManager, IncidentDetector, create_stream_dropout_alert
from app.config import settings
from app.database import DatabaseManager, JunctionORM, utc_now
from app.pcu_engine import DetectedRoadObject, PCUEngine
from app.schemas import JunctionStatus, LiveTelemetrySnapshot
from app.signal_advisor import compute_adaptive_signal_plan

logger = logging.getLogger("gatipulse.vision")


def resolve_weights_path() -> Path | None:
    """Locate Phase 1 exported model weights (best.pt preferred, then best.onnx)."""
    if settings.model_weights_path.is_file():
        return settings.model_weights_path
    if settings.fallback_onnx_path.is_file():
        return settings.fallback_onnx_path
    return None


def resolve_yolo_device() -> str | int:
    """Select CUDA device 0 if requested/available, else CPU."""
    req = settings.yolo_device.strip().lower()
    if req != "auto":
        return 0 if req in {"0", "cuda", "gpu"} else req
    try:
        import torch

        return 0 if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def build_pixel_polygons(
    raw_polygons: dict[str, list[list[float]]], width: int, height: int
) -> tuple[dict[str, np.ndarray], dict[str, float]]:
    """Convert normalized [0..1] or pixel polygon vertices into OpenCV int32 arrays."""
    polys: dict[str, np.ndarray] = {}
    areas: dict[str, float] = {}
    for lane, pts in raw_polygons.items():
        if len(pts) < 3:
            continue
        is_normalized = all(0.0 <= float(x) <= 1.0 and 0.0 <= float(y) <= 1.0 for x, y in pts)
        scaled = [
            [
                int(round(float(x) * width)) if is_normalized else int(round(float(x))),
                int(round(float(y) * height)) if is_normalized else int(round(float(y))),
            ]
            for x, y in pts
        ]
        arr = np.array(scaled, dtype=np.int32)
        polys[lane] = arr
        areas[lane] = max(float(cv2.contourArea(arr)), 1.0)
    return polys, areas


class _LanePresenceTracker:
    """Tracks unique vehicle track IDs entering and exiting each approach polygon."""

    def __init__(self, lane_names: list[str], min_dwell: int = 2, exit_grace: int = 5):
        self.min_dwell = min_dwell
        self.exit_grace = exit_grace
        self.dwell_counts: dict[str, dict[int, int]] = {l: {} for l in lane_names}
        self.absent_counts: dict[str, dict[int, int]] = {l: {} for l in lane_names}
        self.entered_ids: dict[str, set[int]] = {l: set() for l in lane_names}
        self.exited_ids: dict[str, set[int]] = {l: set() for l in lane_names}

    def update(self, detections: list[DetectedRoadObject], pcu_engine: PCUEngine) -> tuple[dict[str, int], dict[str, int]]:
        inside_by_lane: dict[str, set[int]] = {l: set() for l in self.entered_ids}
        for det in detections:
            if det.lane is None or det.lane not in inside_by_lane:
                continue
            spec = pcu_engine.resolve_class(det.class_name)
            if not spec.is_vehicle:
                continue
            tid = det.track_id
            inside_by_lane[det.lane].add(tid)
            self.absent_counts[det.lane][tid] = 0
            cnt = self.dwell_counts[det.lane].get(tid, 0) + 1
            self.dwell_counts[det.lane][tid] = cnt
            if cnt >= self.min_dwell:
                self.entered_ids[det.lane].add(tid)
                self.exited_ids[det.lane].discard(tid)

        for lane, entered in self.entered_ids.items():
            for tid in list(entered - self.exited_ids[lane]):
                if tid not in inside_by_lane[lane]:
                    miss = self.absent_counts[lane].get(tid, 0) + 1
                    self.absent_counts[lane][tid] = miss
                    if miss >= self.exit_grace:
                        self.exited_ids[lane].add(tid)

        return (
            {l: len(s) for l, s in self.entered_ids.items()},
            {l: len(s) for l, s in self.exited_ids.items()},
        )


class JunctionVisionWorker:
    """Dedicated background OpenCV + YOLO ByteTrack worker thread for one junction."""

    def __init__(
        self,
        junction: JunctionORM,
        db: DatabaseManager,
        pcu_engine: PCUEngine,
        corridor_manager: CorridorManager,
        state_callback: Any,
        loop_video: bool = False,
        downstream_junction_ids: list[int] | None = None,
    ):
        self.junction_id = junction.id
        self.junction_name = junction.name
        self.video_source = (junction.video_source or "").strip()
        self.source_type = junction.source_type
        self.cycle_length_sec = junction.cycle_length_sec
        self.min_green_sec = junction.min_green_sec
        self.max_green_sec = junction.max_green_sec
        self.baseline_timings: dict[str, int] = json.loads(junction.baseline_timings_json)
        self.raw_polygons: dict[str, list[list[float]]] = json.loads(junction.lane_polygons_json)

        self.db = db
        self.pcu_engine = pcu_engine
        self.corridor_manager = corridor_manager
        self.state_callback = state_callback
        self.frame_callback: Any = None
        self.loop_video = loop_video
        self.downstream_junction_ids = downstream_junction_ids or []

        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name=f"gatipulse-worker-j{self.junction_id}",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)

    def _emit_status(self, status: JunctionStatus, last_error: str | None = None) -> None:
        self.db.update_junction_status(self.junction_id, status, last_error)
        self.state_callback(
            self.junction_id,
            LiveTelemetrySnapshot(
                status=status,
                recorded_at=None,
                last_error=last_error,
            ),
        )

    def _open_capture(self) -> cv2.VideoCapture:
        if self.source_type == "rtsp":
            cap = cv2.VideoCapture(self.video_source, cv2.CAP_FFMPEG)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 2)
        else:
            cap = cv2.VideoCapture(self.video_source)
        return cap

    def _sleep_interruptible(self, seconds: float) -> bool:
        """Sleep up to `seconds`; returns True if stop was requested."""
        return self._stop_event.wait(timeout=max(0.0, seconds))

    def _run_loop(self) -> None:
        if not self.video_source:
            self._emit_status("awaiting_feed", None)
            return

        if self.source_type != "rtsp" and not Path(self.video_source).is_file():
            err = f"Video file not found on disk: {self.video_source}"
            logger.error("Junction %s: %s", self.junction_id, err)
            create_stream_dropout_alert(self.db, self.junction_id, err)
            self._emit_status("stream_error", err)
            return

        weights_path = resolve_weights_path()
        if weights_path is None:
            err = (
                "Trained YOLO model weights not found in backend/models/ "
                "(expected best.pt or best.onnx from Phase 1)."
            )
            logger.warning("Junction %s: %s", self.junction_id, err)
            self._emit_status("model_missing", err)
            return

        try:
            from ultralytics import YOLO
        except ImportError as exc:
            err = f"ultralytics dependency is not installed: {exc}"
            logger.error("Junction %s: %s", self.junction_id, err)
            self._emit_status("model_missing", err)
            return

        try:
            model = YOLO(str(weights_path))
        except Exception as exc:
            err = f"Failed to load YOLO weights ({weights_path.name}): {exc}"
            logger.exception("Junction %s: %s", self.junction_id, err)
            self._emit_status("stream_error", err)
            return

        device = resolve_yolo_device()
        incident_detector = IncidentDetector(
            junction_id=self.junction_id,
            db=self.db,
            pcu_engine=self.pcu_engine,
            corridor_manager=self.corridor_manager,
            downstream_junction_ids=self.downstream_junction_ids,
        )
        lane_names = list(self.raw_polygons.keys())
        presence = _LanePresenceTracker(lane_names=lane_names)

        cap: cv2.VideoCapture | None = None
        rtsp_attempts = 0
        frame_index = 0
        last_persist_wall = 0.0
        accumulated_time_offset = 0.0
        poly_cache: tuple[dict[str, np.ndarray], dict[str, float], int, int] | None = None

        try:
            while not self._stop_event.is_set():
                if cap is None or not cap.isOpened():
                    cap = self._open_capture()
                    if not cap.isOpened():
                        if self.source_type == "rtsp" and rtsp_attempts < settings.rtsp_max_retries:
                            rtsp_attempts += 1
                            msg = f"RTSP connect failed; retry {rtsp_attempts}/{settings.rtsp_max_retries}"
                            logger.warning("Junction %s: %s", self.junction_id, msg)
                            self._emit_status("reconnecting", msg)
                            cap.release()
                            cap = None
                            backoff = min(settings.rtsp_reconnect_delay_sec * rtsp_attempts, 15.0)
                            if self._sleep_interruptible(backoff):
                                break
                            continue

                        err = f"Unable to open video source: {self.video_source}"
                        create_stream_dropout_alert(self.db, self.junction_id, err)
                        self._emit_status("stream_error", err)
                        break

                loop_t0 = time.perf_counter()
                ret, frame = cap.read()
                if not ret or frame is None:
                    if self.source_type == "rtsp":
                        rtsp_attempts += 1
                        if rtsp_attempts <= settings.rtsp_max_retries:
                            msg = f"RTSP stream dropped; reconnecting ({rtsp_attempts}/{settings.rtsp_max_retries})"
                            logger.warning("Junction %s: %s", self.junction_id, msg)
                            self._emit_status("reconnecting", msg)
                            cap.release()
                            cap = None
                            backoff = min(settings.rtsp_reconnect_delay_sec * rtsp_attempts, 15.0)
                            if self._sleep_interruptible(backoff):
                                break
                            continue
                        err = f"RTSP stream dropped permanently after {settings.rtsp_max_retries} retries."
                        create_stream_dropout_alert(self.db, self.junction_id, err)
                        self._emit_status("stream_error", err)
                        break

                    # Local .mp4 EOF handling
                    if self.loop_video and frame_index > 0:
                        fps_meta = float(cap.get(cv2.CAP_PROP_FPS)) or 15.0
                        accumulated_time_offset += frame_index / max(fps_meta, 1.0)
                        frame_index = 0
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        continue

                    self.db.update_junction_status(self.junction_id, "feed_ended", None)
                    break

                # Valid frame read resets RTSP retry counter
                rtsp_attempts = 0
                h, w = frame.shape[:2]
                fps_raw = float(cap.get(cv2.CAP_PROP_FPS))
                stream_fps = fps_raw if 1.0 <= fps_raw <= 120.0 else 15.0

                if poly_cache is None or poly_cache[2] != w or poly_cache[3] != h:
                    polys_px, areas_px2 = build_pixel_polygons(self.raw_polygons, w, h)
                    poly_cache = (polys_px, areas_px2, w, h)
                    self.db.update_junction_status(self.junction_id, "active", None)

                polys_px, areas_px2, _, _ = poly_cache
                frame_area_px2 = float(w * h)

                results = model.track(
                    source=frame,
                    persist=True,
                    tracker=settings.yolo_tracker,
                    conf=settings.yolo_conf_threshold,
                    iou=settings.yolo_iou_threshold,
                    imgsz=settings.yolo_imgsz,
                    device=device,
                    verbose=False,
                )

                detections: list[DetectedRoadObject] = []
                if results and results[0].boxes is not None:
                    boxes_obj = results[0].boxes
                    xyxy_arr = boxes_obj.xyxy.cpu().numpy()
                    cls_arr = boxes_obj.cls.int().cpu().tolist()
                    conf_arr = boxes_obj.conf.cpu().tolist()
                    if boxes_obj.id is not None:
                        id_arr = boxes_obj.id.int().cpu().tolist()
                    else:
                        id_arr = list(range(len(xyxy_arr)))

                    names_map = results[0].names or model.names
                    for box, tid, cid, conf in zip(xyxy_arr, id_arr, cls_arr, conf_arr):
                        x1, y1, x2, y2 = map(float, box)
                        footprint = ((x1 + x2) / 2.0, y2)
                        matched_lane = next(
                            (
                                lane_name
                                for lane_name, poly in polys_px.items()
                                if cv2.pointPolygonTest(poly, footprint, False) >= 0
                            ),
                            None,
                        )
                        cls_name = str(names_map.get(cid, cid))
                        detections.append(
                            DetectedRoadObject(
                                track_id=int(tid),
                                class_name=cls_name,
                                confidence=float(conf),
                                bbox=(int(x1), int(y1), int(x2), int(y2)),
                                footprint=footprint,
                                lane=matched_lane,
                            )
                        )

                entered_counts, exited_counts = presence.update(detections, self.pcu_engine)
                lane_telemetry, total_pcu, overall_score, congestion_lvl = (
                    self.pcu_engine.evaluate_frame(
                        detections=detections,
                        lane_names=lane_names,
                        lane_areas_px2=areas_px2,
                        frame_area_px2=frame_area_px2,
                        unique_entered=entered_counts,
                        unique_exited=exited_counts,
                    )
                )

                stream_time_sec = accumulated_time_offset + (frame_index / stream_fps)
                incident_detector.process_frame(
                    timestamp_sec=stream_time_sec,
                    frame_bgr=frame,
                    detections=detections,
                    lanes=lane_telemetry,
                )

                prio_approach, corridor_id = self.corridor_manager.get_priority_for_junction(
                    self.junction_id
                )
                signal_plan = compute_adaptive_signal_plan(
                    lanes=lane_telemetry,
                    baseline_timings=self.baseline_timings,
                    cycle_length_sec=self.cycle_length_sec,
                    min_green_sec=self.min_green_sec,
                    max_green_sec=self.max_green_sec,
                    emergency_priority_approach=prio_approach,
                    corridor_id=corridor_id,
                )

                now_utc = utc_now()
                unacked_alerts = self.db.list_alerts(
                    junction_id=self.junction_id, acknowledged=False, limit=10
                )

                snapshot = LiveTelemetrySnapshot(
                    status="active",
                    recorded_at=now_utc,
                    frame_index=frame_index,
                    frame_width=w,
                    frame_height=h,
                    stream_fps=round(stream_fps, 2),
                    total_pcu=total_pcu,
                    overall_congestion_score=overall_score,
                    congestion_level=congestion_lvl,
                    lanes=lane_telemetry,
                    signal_recommendation=signal_plan,
                    active_alerts=unacked_alerts,
                    last_error=None,
                )
                if self.frame_callback is not None:
                    ok_jpg, jpg_buf = cv2.imencode(
                        ".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80]
                    )
                    if ok_jpg:
                        self.frame_callback(self.junction_id, jpg_buf.tobytes())
                self.state_callback(self.junction_id, snapshot)

                now_wall = time.time()
                if (now_wall - last_persist_wall) >= settings.telemetry_persist_interval_sec:
                    last_persist_wall = now_wall
                    self.db.insert_telemetry(
                        junction_id=self.junction_id,
                        recorded_at=now_utc,
                        frame_index=frame_index,
                        stream_fps=round(stream_fps, 2),
                        total_pcu=total_pcu,
                        overall_congestion_score=overall_score,
                        congestion_level=congestion_lvl,
                        lanes=lane_telemetry,
                        signal_recommendation=signal_plan,
                    )

                frame_index += 1
                target_period = 1.0 / min(stream_fps, 15.0)
                elapsed = time.perf_counter() - loop_t0
                if elapsed < target_period:
                    if self._sleep_interruptible(target_period - elapsed):
                        break
        finally:
            if cap is not None:
                cap.release()


class VisionWorkerManager:
    """Orchestrates background OpenCV/YOLO worker threads across all registered junctions."""

    def __init__(
        self,
        db: DatabaseManager,
        pcu_engine: PCUEngine,
        corridor_manager: CorridorManager,
    ):
        self.db = db
        self.pcu_engine = pcu_engine
        self.corridor_manager = corridor_manager
        self._lock = threading.Lock()
        self._workers: dict[int, JunctionVisionWorker] = {}
        self._latest_snapshots: dict[int, LiveTelemetrySnapshot] = {}
        self._latest_frames: dict[int, bytes] = {}

    def _on_snapshot(self, junction_id: int, snapshot: LiveTelemetrySnapshot) -> None:
        with self._lock:
            self._latest_snapshots[junction_id] = snapshot

    def _on_frame(self, junction_id: int, jpeg_bytes: bytes) -> None:
        with self._lock:
            self._latest_frames[junction_id] = jpeg_bytes

    def get_latest_frame_jpeg(self, junction_id: int) -> bytes | None:
        with self._lock:
            return self._latest_frames.get(junction_id)

    def start_junction(
        self,
        junction: JunctionORM,
        loop_video: bool = False,
        downstream_junction_ids: list[int] | None = None,
    ) -> None:
        self.stop_junction(junction.id)
        if not junction.video_source or not junction.video_source.strip():
            self.db.update_junction_status(junction.id, "awaiting_feed", None)
            self._on_snapshot(
                junction.id,
                LiveTelemetrySnapshot(status="awaiting_feed", recorded_at=None),
            )
            return

        worker = JunctionVisionWorker(
            junction=junction,
            db=self.db,
            pcu_engine=self.pcu_engine,
            corridor_manager=self.corridor_manager,
            state_callback=self._on_snapshot,
            loop_video=loop_video,
            downstream_junction_ids=downstream_junction_ids,
        )
        worker.frame_callback = self._on_frame
        with self._lock:
            self._workers[junction.id] = worker
        worker.start()

    def stop_junction(self, junction_id: int) -> None:
        with self._lock:
            worker = self._workers.pop(junction_id, None)
            self._latest_frames.pop(junction_id, None)
        if worker is not None:
            worker.stop()

    def start_all_configured(self) -> None:
        for junction in self.db.list_junctions():
            if junction.video_source and junction.status in {"active", "reconnecting"}:
                self.start_junction(junction)

    def stop_all(self) -> None:
        with self._lock:
            workers = list(self._workers.values())
            self._workers.clear()
        for w in workers:
            w.stop()

    def active_worker_count(self) -> int:
        with self._lock:
            return sum(
                1 for w in self._workers.values() if w._thread is not None and w._thread.is_alive()
            )

    def get_snapshot(self, junction: JunctionORM) -> LiveTelemetrySnapshot:
        """Return latest real snapshot or explicit awaiting_feed empty telemetry."""
        if not junction.video_source or not junction.video_source.strip():
            alerts = self.db.list_alerts(
                junction_id=junction.id, acknowledged=False, limit=10
            )
            return LiveTelemetrySnapshot(
                status="awaiting_feed",
                recorded_at=None,
                frame_index=0,
                stream_fps=0.0,
                total_pcu=0.0,
                overall_congestion_score=0.0,
                congestion_level="UNAVAILABLE",
                lanes={},
                signal_recommendation=None,
                active_alerts=alerts,
                last_error=None,
            )

        with self._lock:
            cached = self._latest_snapshots.get(junction.id)

        if cached is not None:
            # Refresh unacknowledged alerts & active corridor state cleanly
            alerts = self.db.list_alerts(
                junction_id=junction.id, acknowledged=False, limit=10
            )
            cached_copy = cached.model_copy(update={"active_alerts": alerts})
            return cached_copy

        return LiveTelemetrySnapshot(
            status=junction.status,  # type: ignore[arg-type]
            recorded_at=None,
            last_error=junction.last_error,
            active_alerts=self.db.list_alerts(
                junction_id=junction.id, acknowledged=False, limit=10
            ),
        )
