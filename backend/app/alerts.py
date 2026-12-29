"""Incident detection, Emergency Green Corridor manager, and Hindi/English constable directives."""

from __future__ import annotations

import base64
import math
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import cv2
import numpy as np

from app.config import settings
from app.database import DatabaseManager
from app.pcu_engine import DetectedRoadObject, PCUEngine
from app.schemas import AlertOut, CorridorEventOut, LaneTelemetry

LANE_HI: dict[str, str] = {
    "North": "उत्तर (Northbound)",
    "South": "दक्षिण (Southbound)",
    "East": "पूर्व (Eastbound)",
    "West": "पश्चिम (Westbound)",
}

VEHICLE_HI: dict[str, str] = {
    "car": "कार",
    "bus": "बस",
    "truck": "ट्रक",
    "autorickshaw": "ऑटो-रिक्शा",
    "auto-rickshaw": "ऑटो-रिक्शा",
    "auto rickshaw": "ऑटो-रिक्शा",
    "motorcycle": "मोटरसाइकिल",
    "motorbike": "मोटरसाइकिल",
    "scooter": "स्कूटर",
    "bicycle": "साइकिल",
    "ambulance": "एम्बुलेंस",
    "police car": "पुलिस वाहन",
    "fire truck": "दमकल वाहन",
    "tractor": "ट्रैक्टर",
    "trailer": "ट्रेलर",
    "van": "वैन",
}


def _lane_hi(lane: str | None) -> str:
    if not lane:
        return "मुख्य जंक्शन"
    return LANE_HI.get(lane, f"{lane} दिशा")


def _vehicle_hi(vehicle_class: str | None) -> str:
    if not vehicle_class:
        return "वाहन"
    return VEHICLE_HI.get(vehicle_class.strip().lower(), vehicle_class)


def encode_crop_jpeg_base64(
    frame_bgr: np.ndarray | None,
    bbox: tuple[int, int, int, int] | None = None,
    padding_px: int = 24,
) -> str | None:
    """Encode a real OpenCV frame or cropped bounding-box region to base64 JPEG."""
    if frame_bgr is None or frame_bgr.size == 0:
        return None
    h, w = frame_bgr.shape[:2]
    crop = frame_bgr
    if bbox is not None:
        x1, y1, x2, y2 = bbox
        cx1 = max(0, x1 - padding_px)
        cy1 = max(0, y1 - padding_px)
        cx2 = min(w, x2 + padding_px)
        cy2 = min(h, y2 + padding_px)
        if cx2 > cx1 and cy2 > cy1:
            crop = frame_bgr[cy1:cy2, cx1:cx2]
    ok, buf = cv2.imencode(".jpg", crop, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    if not ok:
        return None
    return base64.b64encode(buf.tobytes()).decode("ascii")


@dataclass
class ActiveCorridorState:
    corridor_id: str
    origin_junction_id: int
    ordered_junction_ids: list[int]
    priority_approach: str
    vehicle_class: str
    trigger_source: str
    expires_at_epoch: float


class CorridorManager:
    """Thread-safe coordinator managing Emergency Green Corridor overrides across junctions."""

    def __init__(self, db: DatabaseManager):
        self.db = db
        self._lock = threading.Lock()
        self._active_by_junction: dict[int, ActiveCorridorState] = {}

    def get_priority_for_junction(self, junction_id: int) -> tuple[str | None, str | None]:
        """Return (priority_approach, corridor_id) if an unexpired emergency corridor covers this junction."""
        now = time.time()
        with self._lock:
            state = self._active_by_junction.get(junction_id)
            if state is None:
                return (None, None)
            if now >= state.expires_at_epoch:
                self._active_by_junction.pop(junction_id, None)
                return (None, None)
            return (state.priority_approach, state.corridor_id)

    def clear_corridor(self, corridor_id: str) -> bool:
        with self._lock:
            to_remove = [
                jid for jid, st in self._active_by_junction.items() if st.corridor_id == corridor_id
            ]
            for jid in to_remove:
                self._active_by_junction.pop(jid, None)
        return self.db.deactivate_corridor(corridor_id)

    def trigger_corridor(
        self,
        origin_junction_id: int,
        downstream_junction_ids: list[int],
        priority_approach: str = "North",
        vehicle_class: str = "ambulance",
        trigger_source: str = "manual_api",
        ttl_seconds: int = 180,
        snapshot_b64: str | None = None,
    ) -> CorridorEventOut:
        """Activate priority state across origin + ordered downstream junctions & emit constable alerts."""
        ordered_ids: list[int] = [origin_junction_id]
        for jid in downstream_junction_ids:
            if jid not in ordered_ids:
                ordered_ids.append(jid)

        corridor_evt = self.db.create_corridor_event(
            origin_junction_id=origin_junction_id,
            ordered_junction_ids=ordered_ids,
            priority_approach=priority_approach,
            trigger_source=trigger_source,
            vehicle_class=vehicle_class,
            ttl_seconds=ttl_seconds,
        )

        expires_epoch = time.time() + ttl_seconds
        state = ActiveCorridorState(
            corridor_id=corridor_evt.corridor_id,
            origin_junction_id=origin_junction_id,
            ordered_junction_ids=ordered_ids,
            priority_approach=priority_approach,
            vehicle_class=vehicle_class,
            trigger_source=trigger_source,
            expires_at_epoch=expires_epoch,
        )
        with self._lock:
            for jid in ordered_ids:
                self._active_by_junction[jid] = state

        corridor_str = " -> ".join(f"J#{jid}" for jid in ordered_ids)
        veh_hi = _vehicle_hi(vehicle_class)
        lane_hi = _lane_hi(priority_approach)

        created_alerts: list[AlertOut] = []
        for idx, jid in enumerate(ordered_ids):
            role_en = "ORIGIN" if idx == 0 else f"DOWNSTREAM #{idx}"
            role_hi = "मुख्य जंक्शन" if idx == 0 else f"आगामी जंक्शन #{idx}"
            msg_en = (
                f"[{role_en}] EMERGENCY GREEN CORRIDOR ({corridor_evt.corridor_id}): "
                f"{vehicle_class.title()} priority on {priority_approach}bound approach. "
                f"Hold cross-traffic & clear corridor ({corridor_str})."
            )
            msg_hi = (
                f"[{role_hi}] आपातकालीन ग्रीन कॉरिडोर ({corridor_evt.corridor_id}): "
                f"{lane_hi} पर {veh_hi} के लिए रास्ता खाली कराएं और क्रॉस-ट्रैफिक रोकें ({corridor_str})।"
            )
            alert = self.db.create_alert(
                junction_id=jid,
                alert_type="emergency_corridor",
                severity="CRITICAL",
                lane_approach=priority_approach,
                vehicle_class=vehicle_class,
                message_en=msg_en,
                message_hi=msg_hi,
                snapshot_b64=snapshot_b64 if idx == 0 else None,
                metadata={
                    "corridor_id": corridor_evt.corridor_id,
                    "ordered_junction_ids": ordered_ids,
                    "trigger_source": trigger_source,
                    "ttl_seconds": ttl_seconds,
                },
            )
            created_alerts.append(alert)

        corridor_evt.alerts_created = created_alerts
        return corridor_evt


class IncidentDetector:
    """Per-junction real-time incident analyzer (stalled vehicles, spillback, emergency auto-trigger)."""

    def __init__(
        self,
        junction_id: int,
        db: DatabaseManager,
        pcu_engine: PCUEngine,
        corridor_manager: CorridorManager,
        downstream_junction_ids: list[int] | None = None,
        stationary_min_sec: float | None = None,
        stationary_disp_px: float | None = None,
        spillback_threshold: float | None = None,
        spillback_persist_sec: float | None = None,
    ):
        self.junction_id = junction_id
        self.db = db
        self.pcu_engine = pcu_engine
        self.corridor_manager = corridor_manager
        self.downstream_junction_ids = downstream_junction_ids or []

        self.stationary_min_sec = stationary_min_sec or settings.stationary_min_seconds
        self.stationary_disp_px = stationary_disp_px or settings.stationary_disp_threshold_px
        self.spillback_threshold = spillback_threshold or settings.spillback_congestion_threshold
        self.spillback_persist_sec = spillback_persist_sec or settings.spillback_persist_seconds
        self.emergency_confirm_frames = settings.emergency_confirm_frames

        self._anchors: dict[int, dict[str, Any]] = {}
        self._stalled_last_alert: dict[int, float] = {}
        self._spillback_start: dict[str, float | None] = {}
        self._spillback_last_alert: dict[str, float] = {}
        self._emergency_streaks: dict[int, int] = {}
        self._emergency_triggered_ids: set[int] = set()

    def process_frame(
        self,
        timestamp_sec: float,
        frame_bgr: np.ndarray,
        detections: list[DetectedRoadObject],
        lanes: dict[str, LaneTelemetry],
    ) -> list[AlertOut]:
        """Inspect real detections and lane scores to persist new operational alerts."""
        new_alerts: list[AlertOut] = []
        now_wall = time.time()
        seen_ids: set[int] = set()

        for det in detections:
            spec = self.pcu_engine.resolve_class(det.class_name)

            # 1. Emergency vehicle auto-detection hook
            if spec.is_emergency and det.confidence >= 0.45:
                self._emergency_streaks[det.track_id] = (
                    self._emergency_streaks.get(det.track_id, 0) + 1
                )
                if (
                    self._emergency_streaks[det.track_id] >= self.emergency_confirm_frames
                    and det.track_id not in self._emergency_triggered_ids
                ):
                    self._emergency_triggered_ids.add(det.track_id)
                    snap = encode_crop_jpeg_base64(frame_bgr, det.bbox)
                    corridor_evt = self.corridor_manager.trigger_corridor(
                        origin_junction_id=self.junction_id,
                        downstream_junction_ids=self.downstream_junction_ids,
                        priority_approach=det.lane or "North",
                        vehicle_class=det.class_name,
                        trigger_source="auto_ambulance_detection",
                        ttl_seconds=settings.emergency_corridor_ttl_seconds,
                        snapshot_b64=snap,
                    )
                    new_alerts.extend(corridor_evt.alerts_created)

            if not spec.is_vehicle:
                continue

            # 2. Stalled vehicle detection (displacement < threshold for > 15s)
            tid = det.track_id
            seen_ids.add(tid)
            fx, fy = det.footprint
            state = self._anchors.get(tid)
            if state is None:
                self._anchors[tid] = {
                    "t_anchor": timestamp_sec,
                    "x_anchor": fx,
                    "y_anchor": fy,
                    "last_seen": timestamp_sec,
                }
                continue

            state["last_seen"] = timestamp_sec
            disp = math.hypot(fx - state["x_anchor"], fy - state["y_anchor"])
            if disp >= self.stationary_disp_px:
                state["t_anchor"] = timestamp_sec
                state["x_anchor"] = fx
                state["y_anchor"] = fy
                continue

            dwell_sec = timestamp_sec - state["t_anchor"]
            if dwell_sec > self.stationary_min_sec:
                last_sent = self._stalled_last_alert.get(tid, 0.0)
                if (now_wall - last_sent) >= 60.0:
                    self._stalled_last_alert[tid] = now_wall
                    lane_label = det.lane or "Approach"
                    severity = (
                        "CRITICAL" if spec.pcu_group == "heavy_vehicle" else "HIGH"
                    )
                    snap = encode_crop_jpeg_base64(frame_bgr, det.bbox)
                    msg_en = (
                        f"Stalled {det.class_name} (Track ID #{tid}) detected in "
                        f"{lane_label}bound lane for {dwell_sec:.0f}s (disp {disp:.1f}px). "
                        "Dispatch nearest constable & recovery unit immediately."
                    )
                    msg_hi = (
                        f"{_lane_hi(det.lane)} पर {_vehicle_hi(det.class_name)} (ID #{tid}) "
                        f"{dwell_sec:.0f} सेकंड से रुका हुआ है। तुरंत ट्रैफिक सिपाही व रिकवरी क्रेन भेजकर लेन साफ कराएं।"
                    )
                    alert = self.db.create_alert(
                        junction_id=self.junction_id,
                        alert_type="stalled_vehicle",
                        severity=severity,
                        lane_approach=det.lane,
                        track_id=tid,
                        vehicle_class=det.class_name,
                        message_en=msg_en,
                        message_hi=msg_hi,
                        snapshot_b64=snap,
                        metadata={
                            "dwell_sec": round(dwell_sec, 2),
                            "displacement_px": round(disp, 2),
                        },
                    )
                    new_alerts.append(alert)

        # Expire stale track anchors missing beyond 5s occlusion window
        stale = [
            tid
            for tid, st in self._anchors.items()
            if tid not in seen_ids and (timestamp_sec - st["last_seen"]) > 5.0
        ]
        for tid in stale:
            self._anchors.pop(tid, None)
            self._emergency_streaks.pop(tid, None)

        # 3. Severe spillback risk detection
        for lane_name, lt in lanes.items():
            if lt.queue_score >= self.spillback_threshold:
                start_ts = self._spillback_start.get(lane_name)
                if start_ts is None:
                    start_ts = timestamp_sec
                    self._spillback_start[lane_name] = start_ts
                elapsed = timestamp_sec - start_ts
                if elapsed >= self.spillback_persist_sec:
                    last_sent = self._spillback_last_alert.get(lane_name, 0.0)
                    if (now_wall - last_sent) >= 60.0:
                        self._spillback_last_alert[lane_name] = now_wall
                        severity = "CRITICAL" if lt.queue_score >= 90.0 else "HIGH"
                        snap = encode_crop_jpeg_base64(frame_bgr, None)
                        msg_en = (
                            f"Severe spillback risk on {lane_name}bound approach "
                            f"(Queue Score {lt.queue_score:.0f}/100, {lt.live_pcu:.1f} PCU). "
                            f"Hold cross-traffic and flush {lane_name}bound queue manually."
                        )
                        msg_hi = (
                            f"{_lane_hi(lane_name)} पर गंभीर स्पिलबैक जाम का खतरा "
                            f"(स्कोर {lt.queue_score:.0f}/100, {lt.live_pcu:.1f} PCU)। "
                            "क्रॉस-ट्रैफिक रोककर इस लेन को प्राथमिकता से निकालें।"
                        )
                        alert = self.db.create_alert(
                            junction_id=self.junction_id,
                            alert_type="severe_spillback",
                            severity=severity,
                            lane_approach=lane_name,
                            message_en=msg_en,
                            message_hi=msg_hi,
                            snapshot_b64=snap,
                            metadata={
                                "queue_score": lt.queue_score,
                                "live_pcu": lt.live_pcu,
                                "pcu_density": lt.pcu_density,
                                "sustained_sec": round(elapsed, 2),
                            },
                        )
                        new_alerts.append(alert)
            else:
                self._spillback_start[lane_name] = None

        return new_alerts


def create_stream_dropout_alert(
    db: DatabaseManager, junction_id: int, reason: str
) -> AlertOut:
    """Create bilingual alert when an RTSP/video camera feed drops unexpectedly."""
    now_iso = datetime.now(timezone.utc).isoformat()
    return db.create_alert(
        junction_id=junction_id,
        alert_type="stream_dropout",
        severity="HIGH",
        message_en=(
            f"Camera feed interrupted at Junction #{junction_id}: {reason}. "
            "Switch junction signal to fallback fixed-time plan and inspect CCTV link."
        ),
        message_hi=(
            f"जंक्शन #{junction_id} का कैमरा फीड बंद हो गया है ({reason})। "
            "कृपया सिग्नल को फिक्स्ड-टाइम मोड पर रखें और सीसीटीवी कनेक्शन की जांच करें।"
        ),
        metadata={"reason": reason, "detected_at": now_iso},
    )
