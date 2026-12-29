"""Comprehensive unit and API/WebSocket integration tests for the GatiPulse backend."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.alerts import CorridorManager, IncidentDetector, encode_crop_jpeg_base64
from app.database import DatabaseManager
from app.main import create_app
from app.pcu_engine import DetectedRoadObject, PCUEngine
from app.schemas import JunctionCreate, LaneTelemetry
from app.signal_advisor import compute_adaptive_signal_plan


def _sample_lanes_payload() -> dict[str, list[list[float]]]:
    return {
        "North": [[0.36, 0.04], [0.64, 0.04], [0.60, 0.36], [0.40, 0.36]],
        "South": [[0.34, 0.64], [0.66, 0.64], [0.74, 0.96], [0.26, 0.96]],
        "East": [[0.64, 0.36], [0.96, 0.32], [0.96, 0.68], [0.64, 0.64]],
        "West": [[0.04, 0.32], [0.36, 0.36], [0.36, 0.64], [0.04, 0.68]],
    }


def test_pcu_engine_weights_and_anti_double_count() -> None:
    engine = PCUEngine(classes_json_path=Path("nonexistent_classes.json"))
    detections = [
        DetectedRoadObject(1, "motorcycle", 0.9, (10, 10, 40, 60), (25.0, 60.0), "North"),
        # Rider must score 0.0 PCU so motorcycle + rider isn't double-counted
        DetectedRoadObject(2, "rider", 0.85, (12, 5, 38, 45), (25.0, 45.0), "North"),
        DetectedRoadObject(3, "autorickshaw", 0.92, (50, 20, 100, 90), (75.0, 90.0), "North"),
        DetectedRoadObject(4, "bus", 0.95, (120, 30, 260, 200), (190.0, 200.0), "North"),
        DetectedRoadObject(5, "ambulance", 0.88, (300, 50, 380, 140), (340.0, 140.0), "East"),
        DetectedRoadObject(6, "person", 0.80, (400, 80, 420, 140), (410.0, 140.0), "West"),
    ]
    areas = {"North": 100_000.0, "South": 100_000.0, "East": 100_000.0, "West": 100_000.0}
    lanes, total_pcu, overall_score, level = engine.evaluate_frame(
        detections=detections,
        lane_names=["North", "South", "East", "West"],
        lane_areas_px2=areas,
        frame_area_px2=1_000_000.0,
    )

    assert lanes["North"].vehicle_count == 3
    assert lanes["North"].live_pcu == pytest.approx(4.5)  # 0.5 + 1.0 + 3.0
    assert lanes["East"].live_pcu == pytest.approx(1.0)
    assert lanes["East"].emergency_present is True
    assert lanes["West"].vehicle_count == 0
    assert lanes["West"].hazard_count == 1
    assert total_pcu == pytest.approx(5.5)
    assert 0.0 <= overall_score <= 100.0
    assert level in {"LOW", "MODERATE", "HIGH", "SEVERE"}


def test_signal_advisor_proportional_bounds_and_emergency() -> None:
    baseline = {"North": 30, "South": 30, "East": 30, "West": 30}

    # 1. Zero traffic keeps exact baseline fixed timings
    empty_lanes = {
        k: LaneTelemetry(lane=k, live_pcu=0.0, pcu_density=0.0, queue_score=0.0)
        for k in baseline
    }
    plan_idle = compute_adaptive_signal_plan(empty_lanes, baseline, 120, 15, 60)
    assert plan_idle.mode == "FIXED_BASELINE"
    assert plan_idle.recommended_green_splits == baseline
    assert all(d == 0 for d in plan_idle.deltas_sec.values())

    # 2. Heavily congested Northbound should expand toward max_green while preserving sum=120
    busy_lanes = {
        "North": LaneTelemetry(lane="North", live_pcu=22.0, pcu_density=18.0, queue_score=92.0),
        "South": LaneTelemetry(lane="South", live_pcu=8.0, pcu_density=6.0, queue_score=40.0),
        "East": LaneTelemetry(lane="East", live_pcu=1.0, pcu_density=0.8, queue_score=5.0),
        "West": LaneTelemetry(lane="West", live_pcu=1.0, pcu_density=0.8, queue_score=5.0),
    }
    plan_adapt = compute_adaptive_signal_plan(busy_lanes, baseline, 120, 15, 60)
    assert plan_adapt.mode == "ADAPTIVE_PCU"
    assert sum(plan_adapt.recommended_green_splits.values()) == 120
    assert all(15 <= v <= 60 for v in plan_adapt.recommended_green_splits.values())
    assert plan_adapt.recommended_green_splits["North"] > 30
    assert plan_adapt.deltas_sec["North"] > 0
    assert "Extend Northbound" in plan_adapt.recommendation_summary

    # 3. Emergency priority locks North at max_green (60s) and obeys cycle budget
    plan_emg = compute_adaptive_signal_plan(
        busy_lanes,
        baseline,
        120,
        15,
        60,
        emergency_priority_approach="North",
        corridor_id="CORR-TEST",
    )
    assert plan_emg.mode == "EMERGENCY_CORRIDOR_PRIORITY"
    assert plan_emg.recommended_green_splits["North"] == 60
    assert sum(plan_emg.recommended_green_splits.values()) == 120
    assert all(15 <= v <= 60 for v in plan_emg.recommended_green_splits.values())


def test_incident_detector_stalled_spillback_and_emergency(tmp_path: Path) -> None:
    db = DatabaseManager(db_path=tmp_path / "test_alerts.db")
    db.init_db()
    j1 = db.create_junction(
        JunctionCreate(name="J1", latitude=12.9, longitude=77.6)
    )
    j2 = db.create_junction(
        JunctionCreate(name="J2", latitude=12.91, longitude=77.61)
    )
    pcu_engine = PCUEngine(classes_json_path=tmp_path / "none.json")
    corridor_mgr = CorridorManager(db=db)
    detector = IncidentDetector(
        junction_id=j1.id,
        db=db,
        pcu_engine=pcu_engine,
        corridor_manager=corridor_mgr,
        downstream_junction_ids=[j2.id],
        stationary_min_sec=15.0,
        stationary_disp_px=18.0,
        spillback_threshold=80.0,
        spillback_persist_sec=10.0,
    )

    frame_bgr = np.full((240, 320, 3), 128, dtype=np.uint8)
    assert encode_crop_jpeg_base64(frame_bgr, (20, 20, 100, 100)) is not None

    severe_lanes = {
        "North": LaneTelemetry(lane="North", live_pcu=20.0, pcu_density=15.0, queue_score=88.0),
        "South": LaneTelemetry(lane="South", live_pcu=2.0, pcu_density=1.0, queue_score=10.0),
        "East": LaneTelemetry(lane="East", live_pcu=1.0, pcu_density=0.5, queue_score=5.0),
        "West": LaneTelemetry(lane="West", live_pcu=1.0, pcu_density=0.5, queue_score=5.0),
    }

    # Initial frame at t=0.0
    dets_t0 = [
        DetectedRoadObject(101, "truck", 0.9, (40, 40, 120, 120), (80.0, 120.0), "North"),
        DetectedRoadObject(202, "ambulance", 0.92, (150, 40, 210, 110), (180.0, 110.0), "North"),
    ]
    alerts_t0 = detector.process_frame(0.0, frame_bgr, dets_t0, severe_lanes)
    assert alerts_t0 == []

    # Second confirmation frame at t=1.0 triggers emergency corridor across J1 -> J2
    dets_t1 = [
        DetectedRoadObject(101, "truck", 0.9, (41, 40, 121, 120), (81.0, 120.0), "North"),
        DetectedRoadObject(202, "ambulance", 0.92, (150, 35, 210, 105), (180.0, 105.0), "North"),
    ]
    alerts_t1 = detector.process_frame(1.0, frame_bgr, dets_t1, severe_lanes)
    assert len(alerts_t1) == 2
    assert all(a.alert_type == "emergency_corridor" for a in alerts_t1)
    assert corridor_mgr.get_priority_for_junction(j1.id)[0] == "North"
    assert corridor_mgr.get_priority_for_junction(j2.id)[0] == "North"

    # Sustained spillback (>=10s) and stalled truck (>15s) at t=16.5
    dets_t16 = [
        DetectedRoadObject(101, "truck", 0.9, (42, 41, 122, 121), (82.0, 121.0), "North"),
    ]
    alerts_t16 = detector.process_frame(16.5, frame_bgr, dets_t16, severe_lanes)
    alert_types = {a.alert_type for a in alerts_t16}
    assert "stalled_vehicle" in alert_types
    assert "severe_spillback" in alert_types
    for a in alerts_t16:
        assert a.message_en and a.message_hi
        assert a.snapshot_b64 is not None

    db.dispose()


def test_fastapi_endpoints_awaiting_feed_corridor_alerts_and_ws(tmp_path: Path) -> None:
    app = create_app(
        db_path=tmp_path / "api_test.db",
        upload_dir=tmp_path / "uploads",
    )
    with TestClient(app) as client:
        # 1. Healthcheck
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        # 2. Register two junctions without video_source -> must report awaiting_feed & empty telemetry
        r_j1 = client.post(
            "/api/junctions",
            json={
                "name": "Hebbal Flyover",
                "city_zone": "Bengaluru North",
                "latitude": 13.0354,
                "longitude": 77.5988,
                "video_source": None,
                "lane_polygons": _sample_lanes_payload(),
            },
        )
        assert r_j1.status_code == 201
        j1 = r_j1.json()
        assert j1["status"] == "awaiting_feed"
        assert j1["telemetry"]["status"] == "awaiting_feed"
        assert j1["telemetry"]["recorded_at"] is None
        assert j1["telemetry"]["lanes"] == {}
        assert j1["telemetry"]["total_pcu"] == 0.0

        r_j2 = client.post(
            "/api/junctions",
            json={
                "name": "Mekhri Circle",
                "latitude": 13.0126,
                "longitude": 77.5835,
            },
        )
        assert r_j2.status_code == 201
        j2 = r_j2.json()

        # 3. GET /api/junctions reflects awaiting_feed cleanly
        r_list = client.get("/api/junctions")
        assert r_list.status_code == 200
        assert len(r_list.json()) == 2

        # 4. History is genuinely empty (no fake records)
        r_hist = client.get(f"/api/junctions/{j1['id']}/history")
        assert r_hist.status_code == 200
        assert r_hist.json()["count"] == 0
        assert r_hist.json()["records"] == []

        # 5. Trigger emergency corridor across [j1, j2]
        r_corr = client.post(
            "/api/corridor/trigger",
            json={
                "origin_junction_id": j1["id"],
                "downstream_junction_ids": [j2["id"]],
                "priority_approach": "North",
                "vehicle_class": "ambulance",
                "ttl_seconds": 120,
            },
        )
        assert r_corr.status_code == 201
        corr_data = r_corr.json()
        assert corr_data["ordered_junction_ids"] == [j1["id"], j2["id"]]
        assert len(corr_data["alerts_created"]) == 2

        # 5b. Active corridors endpoint returns triggered corridor before clear
        r_corrs = client.get("/api/corridors")
        assert r_corrs.status_code == 200
        assert len(r_corrs.json()) == 1
        assert r_corrs.json()[0]["corridor_id"] == corr_data["corridor_id"]

        # 6. List alerts & acknowledge one
        r_alerts = client.get("/api/alerts", params={"acknowledged": "false"})
        assert r_alerts.status_code == 200
        alerts = r_alerts.json()
        assert len(alerts) == 2
        assert "आपातकालीन ग्रीन कॉरिडोर" in alerts[0]["message_hi"]

        aid = alerts[0]["id"]
        r_ack = client.post(
            f"/api/alerts/{aid}/ack",
            json={"acknowledged_by": "Inspector Verma", "dispatch_note": "On site"},
        )
        assert r_ack.status_code == 200
        assert r_ack.json()["acknowledged"] is True
        assert r_ack.json()["acknowledged_by"] == "Inspector Verma"

        # 7. Clear corridor
        r_clear = client.post(f"/api/corridor/{corr_data['corridor_id']}/clear")
        assert r_clear.status_code == 200
        assert r_clear.json()["active"] is False

        # 8. Reject invalid video upload cleanly (wrong extension & corrupted mp4)
        r_bad_ext = client.post(
            "/api/video/upload",
            data={"junction_id": str(j1["id"])},
            files={"file": ("not_a_video.txt", b"hello", "text/plain")},
        )
        assert r_bad_ext.status_code == 400

        r_bad_mp4 = client.post(
            "/api/video/upload",
            data={"junction_id": str(j1["id"])},
            files={"file": ("corrupt.mp4", b"not-real-mp4-bytes", "video/mp4")},
        )
        assert r_bad_mp4.status_code == 422

        # 9. WebSocket /ws/junctions sends real awaiting_feed status without fake feeds
        with client.websocket_connect("/ws/junctions") as ws:
            msg = ws.receive_json()
            assert msg["event"] == "telemetry_tick"
            assert msg["active_feed_count"] == 0
            assert msg["feeds"] == []
            assert len(msg["awaiting_or_idle_junctions"]) == 2
            assert msg["awaiting_or_idle_junctions"][0]["status"] == "awaiting_feed"

            # Verify periodic 1-second broadcaster tick also fires cleanly
            msg2 = ws.receive_json()
            assert msg2["event"] == "telemetry_tick"
            assert msg2["active_feed_count"] == 0

        # 10. Real persisted telemetry history retrieval from SQLite
        container = app.state.container
        from app.database import utc_now

        real_lanes = {
            "North": LaneTelemetry(
                lane="North",
                class_counts={"car": 4, "autorickshaw": 2},
                vehicle_count=6,
                live_pcu=6.0,
                pcu_density=4.8,
                queue_score=38.0,
                congestion_level="MODERATE",
                unique_entered=10,
                unique_exited=4,
            )
        }
        container.db.insert_telemetry(
            junction_id=j1["id"],
            recorded_at=utc_now(),
            frame_index=120,
            stream_fps=25.0,
            total_pcu=6.0,
            overall_congestion_score=38.0,
            congestion_level="MODERATE",
            lanes=real_lanes,
            signal_recommendation=None,
        )
        r_hist_filled = client.get(f"/api/junctions/{j1['id']}/history")
        assert r_hist_filled.status_code == 200
        hist_json = r_hist_filled.json()
        assert hist_json["count"] == 1
        assert hist_json["records"][0]["total_pcu"] == pytest.approx(6.0)
        assert hist_json["records"][0]["lanes"]["North"]["class_counts"] == {
            "car": 4,
            "autorickshaw": 2,
        }

        # 11. Frame endpoint returns 404 when awaiting_feed, PATCH updates timings, DELETE removes junction
        r_frame = client.get(f"/api/junctions/{j1['id']}/frame")
        assert r_frame.status_code == 404

        r_patch = client.patch(
            f"/api/junctions/{j1['id']}",
            json={"baseline_timings": {"North": 40, "South": 30, "East": 25, "West": 25}},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["baseline_timings"]["North"] == 40

        r_del = client.delete(f"/api/junctions/{j2['id']}")
        assert r_del.status_code == 204
        assert client.get(f"/api/junctions/{j2['id']}").status_code == 404


def test_dropped_or_missing_video_source_handled_gracefully(tmp_path: Path) -> None:
    import time

    app = create_app(
        db_path=tmp_path / "rtsp_err_test.db",
        upload_dir=tmp_path / "uploads",
    )
    with TestClient(app) as client:
        r = client.post(
            "/api/junctions",
            json={
                "name": "Silk Board Missing Feed",
                "latitude": 12.9177,
                "longitude": 77.6238,
                "video_source": str(tmp_path / "does_not_exist.mp4"),
            },
        )
        assert r.status_code == 201
        jid = r.json()["id"]

        # Worker fails gracefully without crashing FastAPI server
        deadline = time.time() + 3.0
        status_val = r.json()["status"]
        while time.time() < deadline and status_val == "active":
            time.sleep(0.1)
            status_val = client.get(f"/api/junctions/{jid}").json()["status"]

        assert status_val in {"stream_error", "model_missing"}
        alerts = client.get("/api/alerts", params={"junction_id": jid}).json()
        assert len(alerts) >= 1
        assert alerts[0]["alert_type"] == "stream_dropout"
