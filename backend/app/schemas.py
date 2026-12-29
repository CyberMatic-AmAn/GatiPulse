"""Pydantic v2 domain, request, and response schemas for GatiPulse."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

ApproachName = Literal["North", "South", "East", "West"]
JunctionStatus = Literal[
    "awaiting_feed",
    "active",
    "reconnecting",
    "stream_error",
    "feed_ended",
    "model_missing",
    "paused",
]
CongestionLevel = Literal["UNAVAILABLE", "LOW", "MODERATE", "HIGH", "SEVERE"]
AlertSeverity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
AlertType = Literal[
    "stalled_vehicle",
    "severe_spillback",
    "emergency_corridor",
    "stream_dropout",
]

DEFAULT_APPROACH_POLYGONS_NORM: dict[str, list[list[float]]] = {
    "North": [[0.36, 0.04], [0.64, 0.04], [0.60, 0.36], [0.40, 0.36]],
    "South": [[0.34, 0.64], [0.66, 0.64], [0.74, 0.96], [0.26, 0.96]],
    "East": [[0.64, 0.36], [0.96, 0.32], [0.96, 0.68], [0.64, 0.64]],
    "West": [[0.04, 0.32], [0.36, 0.36], [0.36, 0.64], [0.04, 0.68]],
}


def default_baseline_timings() -> dict[str, int]:
    return {"North": 30, "South": 30, "East": 30, "West": 30}


class LaneTelemetry(BaseModel):
    """Real per-approach metrics derived from tracked detections inside the lane polygon."""

    lane: str
    class_counts: dict[str, int] = Field(default_factory=dict)
    vehicle_count: int = 0
    live_pcu: float = 0.0
    pcu_density: float = 0.0
    pcu_per_10k_px2: float = 0.0
    queue_score: float = Field(default=0.0, ge=0.0, le=100.0)
    congestion_level: CongestionLevel = "LOW"
    unique_entered: int = 0
    unique_exited: int = 0
    emergency_present: bool = False
    hazard_count: int = 0


class SignalRecommendation(BaseModel):
    """Output of the adaptive green-light split optimizer."""

    cycle_length_sec: int
    min_green_sec: int
    max_green_sec: int
    mode: Literal["FIXED_BASELINE", "ADAPTIVE_PCU", "EMERGENCY_CORRIDOR_PRIORITY"]
    baseline_timings: dict[str, int]
    recommended_green_splits: dict[str, int]
    deltas_sec: dict[str, int]
    recommendation_summary: str
    emergency_priority_approach: str | None = None
    corridor_id: str | None = None


class AlertOut(BaseModel):
    """Persisted operational alert with bilingual constable instructions."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    junction_id: int
    alert_type: str
    severity: str
    lane_approach: str | None = None
    track_id: int | None = None
    vehicle_class: str | None = None
    message_en: str
    message_hi: str
    snapshot_b64: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    acknowledged: bool = False
    acknowledged_by: str | None = None
    dispatch_note: str | None = None
    acknowledged_at: datetime | None = None
    created_at: datetime


class LiveTelemetrySnapshot(BaseModel):
    """Live junction telemetry state; explicit empty state when awaiting_feed."""

    status: JunctionStatus
    recorded_at: datetime | None = None
    frame_index: int = 0
    frame_width: int = 0
    frame_height: int = 0
    stream_fps: float = 0.0
    total_pcu: float = 0.0
    overall_congestion_score: float = Field(default=0.0, ge=0.0, le=100.0)
    congestion_level: CongestionLevel = "UNAVAILABLE"
    lanes: dict[str, LaneTelemetry] = Field(default_factory=dict)
    signal_recommendation: SignalRecommendation | None = None
    active_alerts: list[AlertOut] = Field(default_factory=list)
    last_error: str | None = None


class JunctionCreate(BaseModel):
    """Payload to register a traffic junction and camera feed."""

    name: str = Field(..., min_length=2, max_length=120)
    city_zone: str | None = Field(default=None, max_length=120)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    video_source: str | None = Field(
        default=None,
        description="RTSP URL or local .mp4 file path. Leave null/empty for awaiting_feed.",
    )
    cycle_length_sec: int = Field(default=120, ge=40, le=300)
    min_green_sec: int = Field(default=15, ge=5, le=120)
    max_green_sec: int = Field(default=60, ge=15, le=240)
    baseline_timings: dict[str, int] = Field(default_factory=default_baseline_timings)
    lane_polygons: dict[str, list[list[float]]] = Field(
        default_factory=lambda: {
            k: [list(pt) for pt in v] for k, v in DEFAULT_APPROACH_POLYGONS_NORM.items()
        }
    )

    @model_validator(mode="after")
    def validate_signal_and_polygons(self) -> "JunctionCreate":
        if self.min_green_sec > self.max_green_sec:
            raise ValueError("min_green_sec cannot exceed max_green_sec.")
        if not self.lane_polygons:
            raise ValueError("lane_polygons must define at least one approach polygon.")
        for lane, pts in self.lane_polygons.items():
            if len(pts) < 3:
                raise ValueError(f"Polygon for lane '{lane}' must have at least 3 points.")
            for pt in pts:
                if len(pt) != 2:
                    raise ValueError(f"Vertex in lane '{lane}' must be [x, y].")
        if not self.baseline_timings:
            raise ValueError("baseline_timings cannot be empty.")
        n_lanes = len(self.lane_polygons)
        if n_lanes * self.min_green_sec > self.cycle_length_sec:
            raise ValueError(
                f"Infeasible bounds: {n_lanes} lanes * min_green({self.min_green_sec}s) "
                f"exceeds cycle_length_sec({self.cycle_length_sec}s)."
            )
        if n_lanes * self.max_green_sec < self.cycle_length_sec:
            raise ValueError(
                f"Infeasible bounds: {n_lanes} lanes * max_green({self.max_green_sec}s) "
                f"is less than cycle_length_sec({self.cycle_length_sec}s)."
            )
        for lane in self.lane_polygons:
            if lane not in self.baseline_timings:
                raise ValueError(
                    f"baseline_timings missing configured approach '{lane}'."
                )
        for lane, secs in self.baseline_timings.items():
            if secs < 0:
                raise ValueError(f"Baseline timing for '{lane}' must be non-negative.")
        return self


class JunctionUpdate(BaseModel):
    """Partial update payload for junction signal timings, polygons, or camera feed."""

    name: str | None = Field(default=None, min_length=2, max_length=120)
    city_zone: str | None = Field(default=None, max_length=120)
    video_source: str | None = None
    cycle_length_sec: int | None = Field(default=None, ge=40, le=300)
    min_green_sec: int | None = Field(default=None, ge=5, le=120)
    max_green_sec: int | None = Field(default=None, ge=15, le=240)
    baseline_timings: dict[str, int] | None = None
    lane_polygons: dict[str, list[list[float]]] | None = None


class JunctionOut(BaseModel):
    """Junction registration metadata paired with live telemetry state."""

    id: int
    name: str
    city_zone: str | None = None
    latitude: float
    longitude: float
    video_source: str | None = None
    source_type: str
    cycle_length_sec: int
    min_green_sec: int
    max_green_sec: int
    baseline_timings: dict[str, int]
    lane_polygons: dict[str, list[list[float]]]
    status: JunctionStatus
    last_error: str | None = None
    created_at: datetime
    updated_at: datetime
    telemetry: LiveTelemetrySnapshot


class TelemetryHistoryRecord(BaseModel):
    """Real persisted telemetry sample from SQLite."""

    id: int
    junction_id: int
    recorded_at: datetime
    frame_index: int
    stream_fps: float
    total_pcu: float
    overall_congestion_score: float
    congestion_level: str
    lanes: dict[str, LaneTelemetry]
    signal_recommendation: SignalRecommendation | None = None


class TelemetryHistoryResponse(BaseModel):
    junction_id: int
    junction_name: str
    status: JunctionStatus
    count: int
    records: list[TelemetryHistoryRecord]


class AlertAckRequest(BaseModel):
    acknowledged_by: str = Field(..., min_length=2, max_length=120)
    dispatch_note: str | None = Field(default=None, max_length=500)


class CorridorTriggerRequest(BaseModel):
    origin_junction_id: int = Field(..., ge=1)
    downstream_junction_ids: list[int] = Field(default_factory=list)
    priority_approach: str = Field(default="North", min_length=1, max_length=32)
    vehicle_class: str = Field(default="ambulance", min_length=2, max_length=64)
    ttl_seconds: int = Field(default=180, ge=30, le=1800)


class CorridorEventOut(BaseModel):
    corridor_id: str
    origin_junction_id: int
    ordered_junction_ids: list[int]
    priority_approach: str
    trigger_source: str
    vehicle_class: str
    active: bool
    expires_at: datetime
    created_at: datetime
    alerts_created: list[AlertOut] = Field(default_factory=list)


class VideoUploadResponse(BaseModel):
    junction_id: int
    status: JunctionStatus
    filename: str
    saved_path: str
    video_fps: float
    frame_width: int
    frame_height: int
    total_frames: int
    loop: bool
