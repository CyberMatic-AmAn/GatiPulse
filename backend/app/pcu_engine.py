"""IRC-inspired Passenger Car Unit (PCU) density and congestion scoring engine."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from app.config import settings
from app.schemas import CongestionLevel, LaneTelemetry

# Canonical IRC-106 inspired Indian mixed-traffic PCU table
DEFAULT_PCU_EXACT_MAP: dict[str, tuple[str, float, bool, bool]] = {
    # (pcu_group, pcu_weight, is_vehicle, is_emergency)
    "motorcycle": ("two_wheeler", 0.5, True, False),
    "motorbike": ("two_wheeler", 0.5, True, False),
    "scooter": ("two_wheeler", 0.5, True, False),
    "bicycle": ("two_wheeler", 0.5, True, False),
    "cycle": ("two_wheeler", 0.5, True, False),
    "two-wheeler": ("two_wheeler", 0.5, True, False),
    "autorickshaw": ("auto_rickshaw", 1.0, True, False),
    "auto-rickshaw": ("auto_rickshaw", 1.0, True, False),
    "auto rickshaw": ("auto_rickshaw", 1.0, True, False),
    "auto": ("auto_rickshaw", 1.0, True, False),
    "rickshaw": ("auto_rickshaw", 1.0, True, False),
    "three wheelers-cng-": ("auto_rickshaw", 1.0, True, False),
    "three wheelers -cng-": ("auto_rickshaw", 1.0, True, False),
    "three-wheeler": ("auto_rickshaw", 1.0, True, False),
    "car": ("car_lmv", 1.0, True, False),
    "taxi": ("car_lmv", 1.0, True, False),
    "suv": ("car_lmv", 1.0, True, False),
    "van": ("car_lmv", 1.0, True, False),
    "minivan": ("car_lmv", 1.0, True, False),
    "pickup": ("car_lmv", 1.0, True, False),
    "police car": ("car_lmv", 1.0, True, True),
    "policecar": ("car_lmv", 1.0, True, True),
    "ambulance": ("emergency_vehicle", 1.0, True, True),
    "fire truck": ("emergency_vehicle", 3.0, True, True),
    "firetruck": ("emergency_vehicle", 3.0, True, True),
    "minibus": ("lcv_minibus", 1.5, True, False),
    "human hauler": ("lcv_minibus", 1.5, True, False),
    "garbagevan": ("lcv_minibus", 1.5, True, False),
    "garbage van": ("lcv_minibus", 1.5, True, False),
    "caravan": ("lcv_minibus", 1.5, True, False),
    "vehicle fallback": ("lcv_minibus", 1.5, True, False),
    "bus": ("heavy_vehicle", 3.0, True, False),
    "truck": ("heavy_vehicle", 3.0, True, False),
    "trailer": ("heavy_vehicle", 3.0, True, False),
    "tractor": ("heavy_vehicle", 3.0, True, False),
    # Auxiliary / road hazards (0.0 PCU — prevents double-counting rider + motorcycle)
    "rider": ("auxiliary_rider", 0.0, False, False),
    "person": ("pedestrian_hazard", 0.0, False, False),
    "pedestrian": ("pedestrian_hazard", 0.0, False, False),
    "animal": ("animal_hazard", 0.0, False, False),
    "traffic light": ("infrastructure", 0.0, False, False),
    "traffic sign": ("infrastructure", 0.0, False, False),
    "train": ("rail", 0.0, False, False),
}


@dataclass(frozen=True)
class ClassPCUSpec:
    class_name: str
    pcu_group: str
    pcu_weight: float
    is_vehicle: bool
    is_emergency: bool
    is_hazard: bool


@dataclass(frozen=True)
class DetectedRoadObject:
    """Normalized tracked detection emitted by VisionWorker for a single frame."""

    track_id: int
    class_name: str
    confidence: float
    bbox: tuple[int, int, int, int]
    footprint: tuple[float, float]
    lane: str | None


def normalize_label(label: str) -> str:
    return " ".join(label.strip().lower().replace("_", " ").split())


def score_to_congestion_level(score: float) -> CongestionLevel:
    if score >= 80.0:
        return "SEVERE"
    if score >= 55.0:
        return "HIGH"
    if score >= 25.0:
        return "MODERATE"
    return "LOW"


class PCUEngine:
    """Converts per-lane tracked vehicle counts into PCU density and 0–100 congestion scores."""

    def __init__(
        self,
        classes_json_path: Path | None = None,
        reference_lane_capacity_pcu: float | None = None,
    ):
        self.classes_json_path = classes_json_path or settings.classes_json_path
        self.reference_lane_capacity_pcu = (
            reference_lane_capacity_pcu or settings.reference_lane_capacity_pcu
        )
        self._overrides: dict[str, tuple[float, bool, str]] = {}
        self._load_classes_json_if_available()

    def _load_classes_json_if_available(self) -> None:
        if not self.classes_json_path.exists():
            return
        try:
            payload = json.loads(self.classes_json_path.read_text(encoding="utf-8"))
        except Exception:
            return
        weights = payload.get("pcu_weights_by_label", {})
        veh_flags = payload.get("vehicle_flags_by_label", {})
        groups = payload.get("pcu_groups_by_label", {})
        for label, weight in weights.items():
            norm = normalize_label(str(label))
            self._overrides[norm] = (
                float(weight),
                bool(veh_flags.get(label, float(weight) > 0.0)),
                str(groups.get(label, "custom")),
            )

    def resolve_class(self, class_name: str) -> ClassPCUSpec:
        norm = normalize_label(class_name)
        is_emergency = any(k in norm for k in ("ambulance", "fire truck", "firetruck", "police"))
        is_hazard = norm in {"person", "pedestrian", "animal"}

        if norm in self._overrides:
            weight, is_veh, grp = self._overrides[norm]
            return ClassPCUSpec(
                class_name=class_name,
                pcu_group=grp,
                pcu_weight=weight,
                is_vehicle=is_veh,
                is_emergency=is_emergency,
                is_hazard=is_hazard,
            )

        if norm in DEFAULT_PCU_EXACT_MAP:
            grp, weight, is_veh, emg = DEFAULT_PCU_EXACT_MAP[norm]
            return ClassPCUSpec(
                class_name=class_name,
                pcu_group=grp,
                pcu_weight=weight,
                is_vehicle=is_veh,
                is_emergency=emg or is_emergency,
                is_hazard=is_hazard,
            )

        if any(k in norm for k in ("bus", "truck", "lorry", "trailer", "tractor")):
            return ClassPCUSpec(class_name, "heavy_vehicle", 3.0, True, is_emergency, False)
        if any(k in norm for k in ("auto", "rickshaw", "three wheeler", "cng")):
            return ClassPCUSpec(class_name, "auto_rickshaw", 1.0, True, is_emergency, False)
        if any(k in norm for k in ("motor", "bike", "scooter", "bicycle", "cycle")):
            return ClassPCUSpec(class_name, "two_wheeler", 0.5, True, False, False)
        if any(k in norm for k in ("car", "van", "suv", "taxi", "pickup")):
            return ClassPCUSpec(class_name, "car_lmv", 1.0, True, is_emergency, False)
        if any(k in norm for k in ("person", "pedestrian", "animal")):
            return ClassPCUSpec(class_name, "hazard", 0.0, False, False, True)
        return ClassPCUSpec(class_name, "unmapped", 0.0, False, is_emergency, False)

    def evaluate_frame(
        self,
        detections: Iterable[DetectedRoadObject],
        lane_names: Iterable[str],
        lane_areas_px2: dict[str, float],
        frame_area_px2: float,
        unique_entered: dict[str, int] | None = None,
        unique_exited: dict[str, int] | None = None,
    ) -> tuple[dict[str, LaneTelemetry], float, float, CongestionLevel]:
        """Compute per-lane and junction-wide PCU telemetry from real detections."""
        lane_list = list(lane_names)
        per_lane_counts: dict[str, dict[str, int]] = {lane: {} for lane in lane_list}
        per_lane_vehicles: dict[str, int] = {lane: 0 for lane in lane_list}
        per_lane_pcu: dict[str, float] = {lane: 0.0 for lane in lane_list}
        per_lane_emergency: dict[str, bool] = {lane: False for lane in lane_list}
        per_lane_hazards: dict[str, int] = {lane: 0 for lane in lane_list}

        for det in detections:
            if det.lane is None or det.lane not in per_lane_counts:
                continue
            spec = self.resolve_class(det.class_name)
            if spec.is_hazard:
                per_lane_hazards[det.lane] += 1
            if not spec.is_vehicle:
                continue
            counts = per_lane_counts[det.lane]
            counts[det.class_name] = counts.get(det.class_name, 0) + 1
            per_lane_vehicles[det.lane] += 1
            per_lane_pcu[det.lane] += spec.pcu_weight
            if spec.is_emergency:
                per_lane_emergency[det.lane] = True

        lane_telemetry: dict[str, LaneTelemetry] = {}
        lane_scores: list[float] = []
        total_pcu = 0.0

        safe_frame_area = max(frame_area_px2, 1.0)
        for lane in lane_list:
            live_pcu = round(per_lane_pcu[lane], 2)
            total_pcu += live_pcu
            area_px2 = max(lane_areas_px2.get(lane, 10000.0), 1.0)
            area_pct = max((area_px2 / safe_frame_area) * 100.0, 0.5)

            # Resolution-invariant spatial density: PCU per 10% of camera frame area
            pcu_density = round((live_pcu / area_pct) * 10.0, 3)
            pcu_per_10k_px2 = round(live_pcu / (area_px2 / 10000.0), 4)

            # Queue congestion score (0-100): blend of capacity saturation & spatial density
            capacity_ratio = live_pcu / max(self.reference_lane_capacity_pcu, 1.0)
            density_ratio = pcu_density / 16.0
            raw_score = 100.0 * (0.65 * capacity_ratio + 0.35 * density_ratio)
            queue_score = round(min(100.0, max(0.0, raw_score)), 2)

            lane_scores.append(queue_score)
            lane_telemetry[lane] = LaneTelemetry(
                lane=lane,
                class_counts=per_lane_counts[lane],
                vehicle_count=per_lane_vehicles[lane],
                live_pcu=live_pcu,
                pcu_density=pcu_density,
                pcu_per_10k_px2=pcu_per_10k_px2,
                queue_score=queue_score,
                congestion_level=score_to_congestion_level(queue_score),
                unique_entered=(unique_entered or {}).get(lane, 0),
                unique_exited=(unique_exited or {}).get(lane, 0),
                emergency_present=per_lane_emergency[lane],
                hazard_count=per_lane_hazards[lane],
            )

        if lane_scores:
            mean_score = sum(lane_scores) / len(lane_scores)
            max_score = max(lane_scores)
            overall_score = round(min(100.0, 0.6 * mean_score + 0.4 * max_score), 2)
        else:
            overall_score = 0.0

        return (
            lane_telemetry,
            round(total_pcu, 2),
            overall_score,
            score_to_congestion_level(overall_score),
        )
