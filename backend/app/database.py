"""SQLite persistence layer (SQLAlchemy 2.0) for GatiPulse."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.config import settings
from app.schemas import (
    AlertOut,
    CorridorEventOut,
    JunctionCreate,
    JunctionUpdate,
    LaneTelemetry,
    SignalRecommendation,
    TelemetryHistoryRecord,
)


def utc_now() -> datetime:
    """Return real timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def infer_source_type(video_source: str | None) -> str:
    """Classify a camera/video source without altering credentials."""
    if not video_source or not video_source.strip():
        return "none"
    lowered = video_source.strip().lower()
    if lowered.startswith(("rtsp://", "rtsps://", "http://", "https://")):
        return "rtsp"
    return "local_file"


class Base(DeclarativeBase):
    """SQLAlchemy declarative base."""


class JunctionORM(Base):
    __tablename__ = "junctions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    city_zone: Mapped[str | None] = mapped_column(String(120), nullable=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    video_source: Mapped[str | None] = mapped_column(String(512), nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="none")
    cycle_length_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    min_green_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    max_green_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    baseline_timings_json: Mapped[str] = mapped_column(Text, nullable=False)
    lane_polygons_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="awaiting_feed")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class TelemetryLogORM(Base):
    __tablename__ = "telemetry_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    junction_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("junctions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stream_fps: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_pcu: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    overall_congestion_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    congestion_level: Mapped[str] = mapped_column(String(24), nullable=False, default="LOW")
    lane_metrics_json: Mapped[str] = mapped_column(Text, nullable=False)
    signal_plan_json: Mapped[str] = mapped_column(Text, nullable=True)


class AlertORM(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    junction_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("junctions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alert_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    lane_approach: Mapped[str | None] = mapped_column(String(32), nullable=True)
    track_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vehicle_class: Mapped[str | None] = mapped_column(String(64), nullable=True)
    message_en: Mapped[str] = mapped_column(Text, nullable=False)
    message_hi: Mapped[str] = mapped_column(Text, nullable=False)
    snapshot_b64: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    acknowledged: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    acknowledged_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    dispatch_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )


class CorridorEventORM(Base):
    __tablename__ = "corridor_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    corridor_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    origin_junction_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("junctions.id", ondelete="CASCADE"), nullable=False
    )
    ordered_junction_ids_json: Mapped[str] = mapped_column(Text, nullable=False)
    priority_approach: Mapped[str] = mapped_column(String(32), nullable=False)
    trigger_source: Mapped[str] = mapped_column(String(32), nullable=False)
    vehicle_class: Mapped[str] = mapped_column(String(64), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class DatabaseManager:
    """Thread-safe SQLite database manager supporting production and isolated test DB paths."""

    def __init__(self, db_path: Path | None = None):
        self.db_path = (db_path or settings.sqlite_db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(
            f"sqlite:///{self.db_path}",
            connect_args={"check_same_thread": False, "timeout": 15.0},
            future=True,
        )

        @event.listens_for(self.engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn: sqlite3.Connection, _record: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.close()

        self.SessionLocal = sessionmaker(
            bind=self.engine, autoflush=False, autocommit=False, expire_on_commit=False
        )

    def init_db(self) -> None:
        Base.metadata.create_all(bind=self.engine)

    def dispose(self) -> None:
        self.engine.dispose()

    @contextmanager
    def session(self) -> Iterator[Session]:
        sess = self.SessionLocal()
        try:
            yield sess
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()

    # ------------------------------------------------------------------
    # Junction CRUD
    # ------------------------------------------------------------------
    def create_junction(self, payload: JunctionCreate) -> JunctionORM:
        source_clean = payload.video_source.strip() if payload.video_source else None
        if source_clean == "":
            source_clean = None
        source_type = infer_source_type(source_clean)
        initial_status = "active" if source_clean else "awaiting_feed"

        with self.session() as sess:
            existing = sess.scalar(
                select(JunctionORM).where(JunctionORM.name == payload.name.strip())
            )
            if existing is not None:
                raise ValueError(f"Junction '{payload.name}' already exists (id={existing.id}).")

            row = JunctionORM(
                name=payload.name.strip(),
                city_zone=payload.city_zone.strip() if payload.city_zone else None,
                latitude=payload.latitude,
                longitude=payload.longitude,
                video_source=source_clean,
                source_type=source_type,
                cycle_length_sec=payload.cycle_length_sec,
                min_green_sec=payload.min_green_sec,
                max_green_sec=payload.max_green_sec,
                baseline_timings_json=json.dumps(payload.baseline_timings),
                lane_polygons_json=json.dumps(payload.lane_polygons),
                status=initial_status,
                last_error=None,
            )
            sess.add(row)
            sess.flush()
            sess.refresh(row)
            return row

    def list_junctions(self) -> list[JunctionORM]:
        with self.session() as sess:
            return list(sess.scalars(select(JunctionORM).order_by(JunctionORM.id.asc())).all())

    def get_junction(self, junction_id: int) -> JunctionORM | None:
        with self.session() as sess:
            return sess.get(JunctionORM, junction_id)

    def update_junction_source(
        self,
        junction_id: int,
        video_source: str | None,
        source_type: str,
        status: str,
        last_error: str | None = None,
    ) -> JunctionORM | None:
        with self.session() as sess:
            row = sess.get(JunctionORM, junction_id)
            if row is None:
                return None
            row.video_source = video_source
            row.source_type = source_type
            row.status = status
            row.last_error = last_error
            row.updated_at = utc_now()
            sess.flush()
            sess.refresh(row)
            return row

    def update_junction_status(
        self, junction_id: int, status: str, last_error: str | None = None
    ) -> None:
        with self.session() as sess:
            row = sess.get(JunctionORM, junction_id)
            if row is not None:
                row.status = status
                row.last_error = last_error
                row.updated_at = utc_now()

    def update_junction_config(
        self, junction_id: int, payload: JunctionUpdate
    ) -> tuple[JunctionORM | None, bool]:
        """Update junction config; returns (updated_row, source_changed)."""
        with self.session() as sess:
            row = sess.get(JunctionORM, junction_id)
            if row is None:
                return (None, False)

            source_changed = False
            if payload.name is not None:
                row.name = payload.name.strip()
            if payload.city_zone is not None:
                row.city_zone = payload.city_zone.strip() or None
            if payload.video_source is not None:
                cleaned = payload.video_source.strip() or None
                if cleaned != row.video_source:
                    source_changed = True
                row.video_source = cleaned
                row.source_type = infer_source_type(cleaned)
                row.status = "active" if cleaned else "awaiting_feed"
                row.last_error = None

            new_cycle = payload.cycle_length_sec or row.cycle_length_sec
            new_min = payload.min_green_sec or row.min_green_sec
            new_max = payload.max_green_sec or row.max_green_sec
            new_timings = payload.baseline_timings or json.loads(row.baseline_timings_json)
            new_polys = payload.lane_polygons or json.loads(row.lane_polygons_json)

            # Re-validate consistency via JunctionCreate rules
            JunctionCreate(
                name=row.name,
                city_zone=row.city_zone,
                latitude=row.latitude,
                longitude=row.longitude,
                video_source=row.video_source,
                cycle_length_sec=new_cycle,
                min_green_sec=new_min,
                max_green_sec=new_max,
                baseline_timings=new_timings,
                lane_polygons=new_polys,
            )

            row.cycle_length_sec = new_cycle
            row.min_green_sec = new_min
            row.max_green_sec = new_max
            row.baseline_timings_json = json.dumps(new_timings)
            row.lane_polygons_json = json.dumps(new_polys)
            row.updated_at = utc_now()
            sess.flush()
            sess.refresh(row)
            return (row, source_changed)

    def delete_junction(self, junction_id: int) -> bool:
        with self.session() as sess:
            row = sess.get(JunctionORM, junction_id)
            if row is None:
                return False
            sess.delete(row)
            return True

    # ------------------------------------------------------------------
    # Telemetry History CRUD
    # ------------------------------------------------------------------
    def insert_telemetry(
        self,
        junction_id: int,
        recorded_at: datetime,
        frame_index: int,
        stream_fps: float,
        total_pcu: float,
        overall_congestion_score: float,
        congestion_level: str,
        lanes: dict[str, LaneTelemetry],
        signal_recommendation: SignalRecommendation | None,
    ) -> TelemetryLogORM:
        with self.session() as sess:
            row = TelemetryLogORM(
                junction_id=junction_id,
                recorded_at=recorded_at,
                frame_index=frame_index,
                stream_fps=stream_fps,
                total_pcu=total_pcu,
                overall_congestion_score=overall_congestion_score,
                congestion_level=congestion_level,
                lane_metrics_json=json.dumps(
                    {k: v.model_dump() for k, v in lanes.items()}
                ),
                signal_plan_json=(
                    json.dumps(signal_recommendation.model_dump())
                    if signal_recommendation is not None
                    else None
                ),
            )
            sess.add(row)
            sess.flush()
            sess.refresh(row)
            return row

    def get_telemetry_history(
        self,
        junction_id: int,
        limit: int = 100,
        since: datetime | None = None,
    ) -> list[TelemetryHistoryRecord]:
        with self.session() as sess:
            stmt = select(TelemetryLogORM).where(TelemetryLogORM.junction_id == junction_id)
            if since is not None:
                stmt = stmt.where(TelemetryLogORM.recorded_at >= since)
            stmt = stmt.order_by(TelemetryLogORM.recorded_at.desc(), TelemetryLogORM.id.desc()).limit(limit)
            rows = list(sess.scalars(stmt).all())

        records: list[TelemetryHistoryRecord] = []
        for row in rows:
            lanes_raw = json.loads(row.lane_metrics_json or "{}")
            lanes = {k: LaneTelemetry(**v) for k, v in lanes_raw.items()}
            sig_raw = json.loads(row.signal_plan_json) if row.signal_plan_json else None
            sig = SignalRecommendation(**sig_raw) if sig_raw else None
            records.append(
                TelemetryHistoryRecord(
                    id=row.id,
                    junction_id=row.junction_id,
                    recorded_at=row.recorded_at,
                    frame_index=row.frame_index,
                    stream_fps=row.stream_fps,
                    total_pcu=row.total_pcu,
                    overall_congestion_score=row.overall_congestion_score,
                    congestion_level=row.congestion_level,
                    lanes=lanes,
                    signal_recommendation=sig,
                )
            )
        return records

    # ------------------------------------------------------------------
    # Alerts CRUD
    # ------------------------------------------------------------------
    def create_alert(
        self,
        junction_id: int,
        alert_type: str,
        severity: str,
        message_en: str,
        message_hi: str,
        lane_approach: str | None = None,
        track_id: int | None = None,
        vehicle_class: str | None = None,
        snapshot_b64: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AlertOut:
        with self.session() as sess:
            row = AlertORM(
                junction_id=junction_id,
                alert_type=alert_type,
                severity=severity,
                lane_approach=lane_approach,
                track_id=track_id,
                vehicle_class=vehicle_class,
                message_en=message_en,
                message_hi=message_hi,
                snapshot_b64=snapshot_b64,
                metadata_json=json.dumps(metadata or {}),
            )
            sess.add(row)
            sess.flush()
            sess.refresh(row)
            return self._alert_to_schema(row)

    def list_alerts(
        self,
        junction_id: int | None = None,
        acknowledged: bool | None = None,
        severity: str | None = None,
        limit: int = 100,
    ) -> list[AlertOut]:
        with self.session() as sess:
            stmt = select(AlertORM)
            if junction_id is not None:
                stmt = stmt.where(AlertORM.junction_id == junction_id)
            if acknowledged is not None:
                stmt = stmt.where(AlertORM.acknowledged == acknowledged)
            if severity is not None:
                stmt = stmt.where(AlertORM.severity == severity.upper())
            stmt = stmt.order_by(AlertORM.created_at.desc(), AlertORM.id.desc()).limit(limit)
            rows = list(sess.scalars(stmt).all())
        return [self._alert_to_schema(r) for r in rows]

    def acknowledge_alert(
        self, alert_id: int, acknowledged_by: str, dispatch_note: str | None = None
    ) -> AlertOut | None:
        with self.session() as sess:
            row = sess.get(AlertORM, alert_id)
            if row is None:
                return None
            row.acknowledged = True
            row.acknowledged_by = acknowledged_by.strip()
            row.dispatch_note = dispatch_note.strip() if dispatch_note else None
            row.acknowledged_at = utc_now()
            sess.flush()
            sess.refresh(row)
            return self._alert_to_schema(row)

    @staticmethod
    def _alert_to_schema(row: AlertORM) -> AlertOut:
        return AlertOut(
            id=row.id,
            junction_id=row.junction_id,
            alert_type=row.alert_type,
            severity=row.severity,
            lane_approach=row.lane_approach,
            track_id=row.track_id,
            vehicle_class=row.vehicle_class,
            message_en=row.message_en,
            message_hi=row.message_hi,
            snapshot_b64=row.snapshot_b64,
            metadata=json.loads(row.metadata_json or "{}"),
            acknowledged=row.acknowledged,
            acknowledged_by=row.acknowledged_by,
            dispatch_note=row.dispatch_note,
            acknowledged_at=row.acknowledged_at,
            created_at=row.created_at,
        )

    # ------------------------------------------------------------------
    # Emergency Corridor CRUD
    # ------------------------------------------------------------------
    def create_corridor_event(
        self,
        origin_junction_id: int,
        ordered_junction_ids: list[int],
        priority_approach: str,
        trigger_source: str,
        vehicle_class: str,
        ttl_seconds: int,
    ) -> CorridorEventOut:
        now = utc_now()
        expires = now + timedelta(seconds=ttl_seconds)
        corridor_id = f"CORR-{now.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        with self.session() as sess:
            row = CorridorEventORM(
                corridor_id=corridor_id,
                origin_junction_id=origin_junction_id,
                ordered_junction_ids_json=json.dumps(ordered_junction_ids),
                priority_approach=priority_approach,
                trigger_source=trigger_source,
                vehicle_class=vehicle_class,
                active=True,
                expires_at=expires,
                created_at=now,
            )
            sess.add(row)
            sess.flush()
            sess.refresh(row)
            return CorridorEventOut(
                corridor_id=row.corridor_id,
                origin_junction_id=row.origin_junction_id,
                ordered_junction_ids=ordered_junction_ids,
                priority_approach=row.priority_approach,
                trigger_source=row.trigger_source,
                vehicle_class=row.vehicle_class,
                active=row.active,
                expires_at=row.expires_at,
                created_at=row.created_at,
                alerts_created=[],
            )

    def deactivate_corridor(self, corridor_id: str) -> bool:
        with self.session() as sess:
            row = sess.scalar(
                select(CorridorEventORM).where(CorridorEventORM.corridor_id == corridor_id)
            )
            if row is None:
                return False
            row.active = False
            return True

    def list_active_corridors(self) -> list[CorridorEventOut]:
        now = utc_now()
        with self.session() as sess:
            rows = list(
                sess.scalars(
                    select(CorridorEventORM)
                    .where(CorridorEventORM.active == True)  # noqa: E712
                    .where(CorridorEventORM.expires_at > now)
                    .order_by(CorridorEventORM.created_at.desc())
                ).all()
            )
        return [
            CorridorEventOut(
                corridor_id=r.corridor_id,
                origin_junction_id=r.origin_junction_id,
                ordered_junction_ids=json.loads(r.ordered_junction_ids_json),
                priority_approach=r.priority_approach,
                trigger_source=r.trigger_source,
                vehicle_class=r.vehicle_class,
                active=r.active,
                expires_at=r.expires_at,
                created_at=r.created_at,
                alerts_created=[],
            )
            for r in rows
        ]
