"""Rule-based + proportional adaptive green-light split optimizer."""

from __future__ import annotations

from app.schemas import LaneTelemetry, SignalRecommendation

APPROACH_LABELS: dict[str, str] = {
    "North": "Northbound",
    "South": "Southbound",
    "East": "Eastbound",
    "West": "Westbound",
}


def _approach_display(lane: str) -> str:
    return APPROACH_LABELS.get(lane, f"{lane}bound")


def _apportion_with_bounds(
    weights: dict[str, float],
    total_budget: int,
    min_green: int,
    max_green: int,
    locked_lanes: dict[str, int] | None = None,
) -> dict[str, int]:
    """Allocate integer green seconds summing exactly to total_budget within [min, max]."""
    lanes = list(weights.keys())
    if not lanes:
        return {}

    allocation: dict[str, int] = {}
    locked = locked_lanes or {}
    remaining_budget = total_budget

    free_lanes: list[str] = []
    for lane in lanes:
        if lane in locked:
            val = max(min_green, min(max_green, int(locked[lane])))
            allocation[lane] = val
            remaining_budget -= val
        else:
            free_lanes.append(lane)

    if not free_lanes:
        return allocation

    # Ensure remaining budget is feasible for free lanes; clamp gently if caller forced locks
    remaining_budget = max(len(free_lanes) * min_green, min(len(free_lanes) * max_green, remaining_budget))

    # Iterative water-filling over continuous targets before integer rounding
    continuous: dict[str, float] = {lane: float(min_green) for lane in free_lanes}
    spare = float(remaining_budget - len(free_lanes) * min_green)
    active = list(free_lanes)

    while spare > 1e-6 and active:
        total_w = sum(max(weights[l], 1e-6) for l in active)
        hit_cap = False
        used_this_round = 0.0
        next_active: list[str] = []

        for lane in active:
            share = spare * (max(weights[lane], 1e-6) / total_w)
            headroom = float(max_green) - continuous[lane]
            if share >= headroom - 1e-9:
                continuous[lane] = float(max_green)
                used_this_round += headroom
                hit_cap = True
            else:
                continuous[lane] += share
                used_this_round += share
                next_active.append(lane)

        spare = max(0.0, spare - used_this_round)
        active = next_active
        if not hit_cap:
            break

    # Largest Remainder (Hamilton) integer rounding respecting [min_green, max_green]
    floors = {lane: max(min_green, min(max_green, int(continuous[lane]))) for lane in free_lanes}
    deficit = remaining_budget - sum(floors.values())

    if deficit > 0:
        remainders = sorted(
            free_lanes,
            key=lambda l: (continuous[l] - floors[l], weights[l]),
            reverse=True,
        )
        for lane in remainders:
            if deficit == 0:
                break
            if floors[lane] < max_green:
                floors[lane] += 1
                deficit -= 1
    elif deficit < 0:
        remainders = sorted(
            free_lanes,
            key=lambda l: (continuous[l] - floors[l], weights[l]),
        )
        for lane in remainders:
            if deficit == 0:
                break
            if floors[lane] > min_green:
                floors[lane] -= 1
                deficit += 1

    allocation.update(floors)
    return allocation


def compute_adaptive_signal_plan(
    lanes: dict[str, LaneTelemetry],
    baseline_timings: dict[str, int],
    cycle_length_sec: int = 120,
    min_green_sec: int = 15,
    max_green_sec: int = 60,
    emergency_priority_approach: str | None = None,
    corridor_id: str | None = None,
) -> SignalRecommendation:
    """Compute recommended green splits and human-readable deltas vs baseline fixed timers."""
    ordered_lanes = list(baseline_timings.keys()) or list(lanes.keys())
    if not ordered_lanes:
        return SignalRecommendation(
            cycle_length_sec=cycle_length_sec,
            min_green_sec=min_green_sec,
            max_green_sec=max_green_sec,
            mode="FIXED_BASELINE",
            baseline_timings={},
            recommended_green_splits={},
            deltas_sec={},
            recommendation_summary="No approach lanes configured.",
        )

    total_live_pcu = sum(lanes[l].live_pcu for l in ordered_lanes if l in lanes)

    # Case 1: Active Emergency Green Corridor priority
    if emergency_priority_approach and emergency_priority_approach in ordered_lanes:
        demand_weights = {}
        for lane in ordered_lanes:
            lt = lanes.get(lane)
            demand_weights[lane] = (
                max(0.25, lt.pcu_density + 0.03 * lt.queue_score) if lt else 1.0
            )
        # Ensure remaining non-priority lanes stay within cycle budget
        n_others = max(1, len(ordered_lanes) - 1)
        max_allowed_priority = min(
            max_green_sec,
            max(min_green_sec, cycle_length_sec - n_others * min_green_sec),
        )
        recommended = _apportion_with_bounds(
            weights=demand_weights,
            total_budget=cycle_length_sec,
            min_green=min_green_sec,
            max_green=max_green_sec,
            locked_lanes={emergency_priority_approach: max_allowed_priority},
        )
        deltas = {
            lane: recommended[lane] - baseline_timings.get(lane, recommended[lane])
            for lane in ordered_lanes
        }
        summary = (
            f"EMERGENCY CORRIDOR ({corridor_id or 'ACTIVE'}): Hold "
            f"{_approach_display(emergency_priority_approach)} green at "
            f"{recommended[emergency_priority_approach]}s "
            f"({deltas[emergency_priority_approach]:+d}s vs baseline); "
            "flush conflicting approaches at minimum safe phases."
        )
        return SignalRecommendation(
            cycle_length_sec=cycle_length_sec,
            min_green_sec=min_green_sec,
            max_green_sec=max_green_sec,
            mode="EMERGENCY_CORRIDOR_PRIORITY",
            baseline_timings=baseline_timings,
            recommended_green_splits=recommended,
            deltas_sec=deltas,
            recommendation_summary=summary,
            emergency_priority_approach=emergency_priority_approach,
            corridor_id=corridor_id,
        )

    # Case 2: Zero observed traffic -> preserve baseline fixed timing without artificial perturbations
    if total_live_pcu <= 0.0:
        deltas = {lane: 0 for lane in ordered_lanes}
        return SignalRecommendation(
            cycle_length_sec=cycle_length_sec,
            min_green_sec=min_green_sec,
            max_green_sec=max_green_sec,
            mode="FIXED_BASELINE",
            baseline_timings=baseline_timings,
            recommended_green_splits=dict(baseline_timings),
            deltas_sec=deltas,
            recommendation_summary=(
                "Live vehicle load is zero across all approaches; retaining baseline fixed signal timings."
            ),
        )

    # Case 3: Proportional PCU density + congestion-weighted optimization
    demand_weights: dict[str, float] = {}
    for lane in ordered_lanes:
        lt = lanes.get(lane)
        if lt is None:
            demand_weights[lane] = 0.05
            continue
        # Small positive floor prevents zero-PCU lanes from starving below min_green
        demand_weights[lane] = max(0.05, lt.pcu_density + 0.04 * lt.queue_score)

    recommended = _apportion_with_bounds(
        weights=demand_weights,
        total_budget=cycle_length_sec,
        min_green=min_green_sec,
        max_green=max_green_sec,
    )
    deltas = {
        lane: recommended[lane] - baseline_timings.get(lane, recommended[lane])
        for lane in ordered_lanes
    }

    extends = [
        f"{_approach_display(l)} by +{deltas[l]}s"
        for l in ordered_lanes
        if deltas[l] > 0
    ]
    trims = [
        f"{_approach_display(l)} by {deltas[l]}s"
        for l in ordered_lanes
        if deltas[l] < 0
    ]

    parts: list[str] = []
    if extends:
        parts.append("Extend " + ", ".join(extends))
    if trims:
        parts.append("trim " + ", ".join(trims))
    summary = (
        "; ".join(parts) + "."
        if parts
        else "Current PCU distribution matches baseline fixed signal split."
    )

    return SignalRecommendation(
        cycle_length_sec=cycle_length_sec,
        min_green_sec=min_green_sec,
        max_green_sec=max_green_sec,
        mode="ADAPTIVE_PCU",
        baseline_timings=baseline_timings,
        recommended_green_splits=recommended,
        deltas_sec=deltas,
        recommendation_summary=summary,
    )
