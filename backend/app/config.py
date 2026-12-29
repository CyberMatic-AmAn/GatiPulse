"""Environment-driven configuration for the GatiPulse backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_ROOT / ".env")


def _resolve_path(env_key: str, default_rel: str) -> Path:
    raw = os.getenv(env_key, default_rel).strip()
    path = Path(raw)
    return path if path.is_absolute() else (BACKEND_ROOT / path).resolve()


def _parse_csv(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    """Typed runtime settings loaded exclusively from environment variables."""

    app_name: str
    app_env: str
    api_host: str
    api_port: int
    cors_origins: list[str]
    api_auth_key: str | None

    sqlite_db_path: Path
    upload_video_dir: Path
    model_weights_path: Path
    fallback_onnx_path: Path
    classes_json_path: Path

    yolo_conf_threshold: float
    yolo_iou_threshold: float
    yolo_imgsz: int
    yolo_tracker: str
    yolo_device: str

    ws_broadcast_interval_sec: float
    telemetry_persist_interval_sec: float
    rtsp_reconnect_delay_sec: float
    rtsp_max_retries: int
    rtsp_read_timeout_ms: int

    stationary_min_seconds: float
    stationary_disp_threshold_px: float
    spillback_congestion_threshold: float
    spillback_persist_seconds: float
    emergency_confirm_frames: int
    emergency_corridor_ttl_seconds: int
    reference_lane_capacity_pcu: float

    default_cycle_seconds: int
    default_min_green_seconds: int
    default_max_green_seconds: int


def load_settings() -> Settings:
    """Load fresh settings from environment variables."""
    load_dotenv(BACKEND_ROOT / ".env", override=False)
    auth_key = os.getenv("API_AUTH_KEY", "").strip() or None
    return Settings(
        app_name=os.getenv("APP_NAME", "GatiPulse Traffic Co-Pilot API"),
        app_env=os.getenv("APP_ENV", "development"),
        api_host=os.getenv("API_HOST", "0.0.0.0"),
        api_port=int(os.getenv("API_PORT", "8000")),
        cors_origins=_parse_csv(
            os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173")
        ),
        api_auth_key=auth_key,
        sqlite_db_path=_resolve_path("SQLITE_DB_PATH", "data/gatipulse.db"),
        upload_video_dir=_resolve_path("UPLOAD_VIDEO_DIR", "data/uploads"),
        model_weights_path=_resolve_path("MODEL_WEIGHTS_PATH", "models/best.pt"),
        fallback_onnx_path=_resolve_path("FALLBACK_ONNX_PATH", "models/best.onnx"),
        classes_json_path=_resolve_path("CLASSES_JSON_PATH", "models/classes.json"),
        yolo_conf_threshold=float(os.getenv("YOLO_CONF_THRESHOLD", "0.25")),
        yolo_iou_threshold=float(os.getenv("YOLO_IOU_THRESHOLD", "0.50")),
        yolo_imgsz=int(os.getenv("YOLO_IMGSZ", "640")),
        yolo_tracker=os.getenv("YOLO_TRACKER", "bytetrack.yaml"),
        yolo_device=os.getenv("YOLO_DEVICE", "auto"),
        ws_broadcast_interval_sec=float(os.getenv("WS_BROADCAST_INTERVAL_SEC", "1.0")),
        telemetry_persist_interval_sec=float(
            os.getenv("TELEMETRY_PERSIST_INTERVAL_SEC", "2.0")
        ),
        rtsp_reconnect_delay_sec=float(os.getenv("RTSP_RECONNECT_DELAY_SEC", "3.0")),
        rtsp_max_retries=int(os.getenv("RTSP_MAX_RETRIES", "10")),
        rtsp_read_timeout_ms=int(os.getenv("RTSP_READ_TIMEOUT_MS", "5000")),
        stationary_min_seconds=float(os.getenv("STATIONARY_MIN_SECONDS", "15.0")),
        stationary_disp_threshold_px=float(
            os.getenv("STATIONARY_DISP_THRESHOLD_PX", "18.0")
        ),
        spillback_congestion_threshold=float(
            os.getenv("SPILLBACK_CONGESTION_THRESHOLD", "80.0")
        ),
        spillback_persist_seconds=float(os.getenv("SPILLBACK_PERSIST_SECONDS", "10.0")),
        emergency_confirm_frames=int(os.getenv("EMERGENCY_CONFIRM_FRAMES", "2")),
        emergency_corridor_ttl_seconds=int(
            os.getenv("EMERGENCY_CORRIDOR_TTL_SECONDS", "180")
        ),
        reference_lane_capacity_pcu=float(
            os.getenv("REFERENCE_LANE_CAPACITY_PCU", "18.0")
        ),
        default_cycle_seconds=int(os.getenv("DEFAULT_CYCLE_SECONDS", "120")),
        default_min_green_seconds=int(os.getenv("DEFAULT_MIN_GREEN_SECONDS", "15")),
        default_max_green_seconds=int(os.getenv("DEFAULT_MAX_GREEN_SECONDS", "60")),
    )


settings = load_settings()
