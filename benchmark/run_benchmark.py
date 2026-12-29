"""Eclipse SUMO + TraCI quantitative benchmark comparing fixed-time vs GatiPulse PCU-adaptive signals."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import pandas as pd

BENCHMARK_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCHMARK_DIR.parent
BACKEND_DIR = REPO_ROOT / "backend"
SUMO_CONFIG_DIR = BENCHMARK_DIR / "sumo_config"
RESULTS_DIR = BENCHMARK_DIR / "results"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.pcu_engine import DetectedRoadObject, PCUEngine  # noqa: E402
from app.signal_advisor import compute_adaptive_signal_plan  # noqa: E402

APPROACH_ORDER = ["North", "East", "South", "West"]
EDGE_BY_APPROACH = {
    "North": "N_in",
    "East": "E_in",
    "South": "S_in",
    "West": "W_in",
}
APPROACH_BY_EDGE = {edge: app for app, edge in EDGE_BY_APPROACH.items()}

BASELINE_TIMINGS = {"North": 30, "South": 30, "East": 30, "West": 30}
CYCLE_GREEN_BUDGET_SEC = 120
MIN_GREEN_SEC = 15
MAX_GREEN_SEC = 60
YELLOW_CLEARANCE_SEC = 3


def _ensure_sumo_env() -> tuple[Any, Any]:
    """Import sumolib and traci cleanly, resolving bundled eclipse-sumo binaries if needed."""
    try:
        import sumo  # type: ignore[import-not-found]

        sumo_pkg_dir = Path(sumo.__file__).resolve().parent
        os.environ.setdefault("SUMO_HOME", str(sumo_pkg_dir))
        bin_dir = sumo_pkg_dir / "bin"
        if bin_dir.is_dir():
            os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"
    except ImportError:
        pass

    try:
        import sumolib  # type: ignore[import-not-found]
        import traci  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Missing Eclipse SUMO Python libraries (`eclipse-sumo`, `traci`, `sumolib`).\n"
            "Install them via: pip install -r benchmark/requirements.txt"
        ) from exc

    return sumolib, traci


def build_intersection_network(sumolib: Any) -> Path:
    """Compile nodes.nod.xml and edges.edg.xml into intersection.net.xml using netconvert."""
    netconvert_bin = sumolib.checkBinary("netconvert")
    nodes_file = SUMO_CONFIG_DIR / "nodes.nod.xml"
    edges_file = SUMO_CONFIG_DIR / "edges.edg.xml"
    net_file = SUMO_CONFIG_DIR / "intersection.net.xml"

    cmd = [
        netconvert_bin,
        "--node-files",
        str(nodes_file),
        "--edge-files",
        str(edges_file),
        "--no-turnarounds",
        "true",
        "--default.junctions.keep-clear",
        "true",
        "--output-file",
        str(net_file),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not net_file.is_file():
        raise RuntimeError(
            f"netconvert failed (code {res.returncode}):\n{res.stdout}\n{res.stderr}"
        )
    return net_file


@dataclass
class SimulationRunResult:
    mode: str
    seed: int
    sim_seconds: int
    spawned_vehicles: int
    vehicles_cleared: int
    residual_queue_end: int
    avg_waiting_time_sec: float
    completed_trip_avg_wait_sec: float
    avg_queue_length_vehicles: float
    peak_queue_length_vehicles: int
    timeseries: list[dict[str, Any]]
    signal_history: list[dict[str, Any]]


def _build_approach_signal_states(traci: Any, tls_id: str) -> dict[str, tuple[str, str]]:
    """Inspect controlled links on J0 to construct conflict-free G/y/r strings per approach."""
    links = traci.trafficlight.getControlledLinks(tls_id)
    n_links = len(links)
    if n_links == 0:
        raise RuntimeError(f"Traffic light '{tls_id}' has 0 controlled links.")

    states: dict[str, tuple[str, str]] = {}
    for approach, edge_id in EDGE_BY_APPROACH.items():
        green_chars = ["r"] * n_links
        yellow_chars = ["r"] * n_links
        matched = 0
        for idx, link_group in enumerate(links):
            if not link_group:
                continue
            incoming_lane = link_group[0][0]
            incoming_edge = incoming_lane.rsplit("_", 1)[0]
            if incoming_edge == edge_id:
                green_chars[idx] = "G"
                yellow_chars[idx] = "y"
                matched += 1
        if matched == 0:
            raise RuntimeError(
                f"No controlled signal links found for approach '{approach}' ({edge_id})."
            )
        states[approach] = ("".join(green_chars), "".join(yellow_chars))
    return states


def _query_traci_lane_telemetry(
    traci: Any, pcu_engine: PCUEngine
) -> tuple[dict[str, Any], dict[str, int]]:
    """Read live per-approach vehicles from TraCI and evaluate via GatiPulse PCUEngine."""
    detections: list[DetectedRoadObject] = []
    lane_areas_px2: dict[str, float] = {}
    halting_counts: dict[str, int] = {}

    synthetic_tid = 1
    for approach, edge_id in EDGE_BY_APPROACH.items():
        # Fixed 400m x 7.0m 2-lane arm physical scale -> normalized uniform area across approaches
        lane_areas_px2[approach] = 100_000.0
        halting_counts[approach] = int(traci.edge.getLastStepHaltingNumber(edge_id))

        veh_ids = traci.edge.getLastStepVehicleIDs(edge_id)
        for vid in veh_ids:
            vtype = str(traci.vehicle.getTypeID(vid))
            detections.append(
                DetectedRoadObject(
                    track_id=synthetic_tid,
                    class_name=vtype,
                    confidence=1.0,
                    bbox=(0, 0, 10, 10),
                    footprint=(5.0, 10.0),
                    lane=approach,
                )
            )
            synthetic_tid += 1

    lane_telemetry, _, _, _ = pcu_engine.evaluate_frame(
        detections=detections,
        lane_names=APPROACH_ORDER,
        lane_areas_px2=lane_areas_px2,
        frame_area_px2=400_000.0,
    )
    return lane_telemetry, halting_counts


def run_single_simulation(
    mode: str,
    sumo_bin: str,
    sumocfg_path: Path,
    seed: int,
    sim_seconds: int,
    traci: Any,
) -> SimulationRunResult:
    """Execute one 3600s SUMO simulation under either fixed baseline or GatiPulse adaptive timing."""
    tripinfo_path = RESULTS_DIR / f"tripinfo_{mode}.xml"
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    if tripinfo_path.exists():
        tripinfo_path.unlink()

    pcu_engine = PCUEngine(classes_json_path=BACKEND_DIR / "models" / "classes.json")

    sumo_cmd = [
        sumo_bin,
        "-c",
        str(sumocfg_path),
        "--seed",
        str(seed),
        "--waiting-time-memory",
        str(sim_seconds),
        "--tripinfo-output",
        str(tripinfo_path),
        "--no-warnings",
        "true",
        "--duration-log.disable",
        "true",
    ]
    traci.start(sumo_cmd)

    try:
        tls_id = "J0"
        approach_states = _build_approach_signal_states(traci, tls_id)

        current_greens = dict(BASELINE_TIMINGS)
        phase_idx = 0  # 0..3 index into APPROACH_ORDER
        in_yellow = False
        phase_elapsed = 0

        # Apply initial North Green state
        traci.trafficlight.setRedYellowGreenState(
            tls_id, approach_states[APPROACH_ORDER[0]][0]
        )

        total_wait_by_veh: dict[str, float] = {}
        spawned_count = 0
        arrived_count = 0
        queue_samples: list[int] = []
        timeseries: list[dict[str, Any]] = []
        signal_history: list[dict[str, Any]] = [
            {"t_sec": 0, **{f"{a}_green": current_greens[a] for a in APPROACH_ORDER}}
        ]

        for t in range(sim_seconds):
            traci.simulationStep()

            spawned_count += int(traci.simulation.getDepartedNumber())
            arrived_count += int(traci.simulation.getArrivedNumber())

            for vid in traci.vehicle.getIDList():
                if vid not in total_wait_by_veh:
                    total_wait_by_veh[vid] = 0.0
                if float(traci.vehicle.getSpeed(vid)) < 0.1:
                    total_wait_by_veh[vid] += 1.0

            step_halting_by_app = {
                app: int(traci.edge.getLastStepHaltingNumber(edge_id))
                for app, edge_id in EDGE_BY_APPROACH.items()
            }
            total_halting = sum(step_halting_by_app.values())
            queue_samples.append(total_halting)

            if t % 10 == 0 or t == sim_seconds - 1:
                timeseries.append(
                    {
                        "t_sec": t,
                        "mode": mode,
                        "total_queue": total_halting,
                        **{f"{a}_queue": step_halting_by_app[a] for a in APPROACH_ORDER},
                    }
                )

            # Advance phase timer
            phase_elapsed += 1
            active_approach = APPROACH_ORDER[phase_idx]
            target_duration = (
                YELLOW_CLEARANCE_SEC if in_yellow else current_greens[active_approach]
            )

            if phase_elapsed >= target_duration:
                phase_elapsed = 0
                if not in_yellow:
                    in_yellow = True
                    traci.trafficlight.setRedYellowGreenState(
                        tls_id, approach_states[active_approach][1]
                    )
                else:
                    in_yellow = False
                    phase_idx = (phase_idx + 1) % len(APPROACH_ORDER)
                    # End of full 4-approach cycle -> recompute adaptive green splits via GatiPulse
                    if phase_idx == 0 and mode == "adaptive":
                        lane_telemetry, _ = _query_traci_lane_telemetry(traci, pcu_engine)
                        plan = compute_adaptive_signal_plan(
                            lanes=lane_telemetry,
                            baseline_timings=BASELINE_TIMINGS,
                            cycle_length_sec=CYCLE_GREEN_BUDGET_SEC,
                            min_green_sec=MIN_GREEN_SEC,
                            max_green_sec=MAX_GREEN_SEC,
                        )
                        current_greens = dict(plan.recommended_green_splits)
                        signal_history.append(
                            {
                                "t_sec": t + 1,
                                **{
                                    f"{a}_green": current_greens[a]
                                    for a in APPROACH_ORDER
                                },
                            }
                        )

                    next_approach = APPROACH_ORDER[phase_idx]
                    traci.trafficlight.setRedYellowGreenState(
                        tls_id, approach_states[next_approach][0]
                    )

        residual_end = len(traci.vehicle.getIDList())
    finally:
        traci.close()

    # Parse official SUMO tripinfo output for completed trips
    completed_waits: list[float] = []
    if tripinfo_path.is_file():
        tree = ET.parse(tripinfo_path)
        for trip in tree.getroot().findall("tripinfo"):
            wt = trip.get("waitingTime")
            if wt is not None:
                completed_waits.append(float(wt))

    avg_wait_all = (
        sum(total_wait_by_veh.values()) / len(total_wait_by_veh)
        if total_wait_by_veh
        else 0.0
    )
    avg_wait_completed = (
        sum(completed_waits) / len(completed_waits) if completed_waits else 0.0
    )
    avg_queue = sum(queue_samples) / len(queue_samples) if queue_samples else 0.0
    peak_queue = max(queue_samples) if queue_samples else 0

    return SimulationRunResult(
        mode=mode,
        seed=seed,
        sim_seconds=sim_seconds,
        spawned_vehicles=spawned_count,
        vehicles_cleared=arrived_count,
        residual_queue_end=residual_end,
        avg_waiting_time_sec=round(avg_wait_all, 2),
        completed_trip_avg_wait_sec=round(avg_wait_completed, 2),
        avg_queue_length_vehicles=round(avg_queue, 2),
        peak_queue_length_vehicles=peak_queue,
        timeseries=timeseries,
        signal_history=signal_history,
    )


def save_outputs(
    baseline: SimulationRunResult, adaptive: SimulationRunResult
) -> pd.DataFrame:
    """Save CSV summary, timeseries CSV, and clean matplotlib comparison chart."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    wait_imp = (
        (baseline.avg_waiting_time_sec - adaptive.avg_waiting_time_sec)
        / max(baseline.avg_waiting_time_sec, 1e-6)
    ) * 100.0
    queue_imp = (
        (baseline.avg_queue_length_vehicles - adaptive.avg_queue_length_vehicles)
        / max(baseline.avg_queue_length_vehicles, 1e-6)
    ) * 100.0
    throughput_imp = (
        (adaptive.vehicles_cleared - baseline.vehicles_cleared)
        / max(baseline.vehicles_cleared, 1e-6)
    ) * 100.0

    rows = [
        {
            "metric": "Average Waiting Time (s/veh)",
            "baseline_fixed_30s": baseline.avg_waiting_time_sec,
            "gatipulse_adaptive": adaptive.avg_waiting_time_sec,
            "delta": round(
                adaptive.avg_waiting_time_sec - baseline.avg_waiting_time_sec, 2
            ),
            "pct_improvement": f"{wait_imp:+.2f}%",
        },
        {
            "metric": "Average Queue Length (vehicles)",
            "baseline_fixed_30s": baseline.avg_queue_length_vehicles,
            "gatipulse_adaptive": adaptive.avg_queue_length_vehicles,
            "delta": round(
                adaptive.avg_queue_length_vehicles
                - baseline.avg_queue_length_vehicles,
                2,
            ),
            "pct_improvement": f"{queue_imp:+.2f}%",
        },
        {
            "metric": "Total Throughput (vehicles cleared)",
            "baseline_fixed_30s": baseline.vehicles_cleared,
            "gatipulse_adaptive": adaptive.vehicles_cleared,
            "delta": adaptive.vehicles_cleared - baseline.vehicles_cleared,
            "pct_improvement": f"{throughput_imp:+.2f}%",
        },
        {
            "metric": "Peak Queue Length (vehicles)",
            "baseline_fixed_30s": baseline.peak_queue_length_vehicles,
            "gatipulse_adaptive": adaptive.peak_queue_length_vehicles,
            "delta": adaptive.peak_queue_length_vehicles
            - baseline.peak_queue_length_vehicles,
            "pct_improvement": (
                f"{((baseline.peak_queue_length_vehicles - adaptive.peak_queue_length_vehicles) / max(baseline.peak_queue_length_vehicles, 1e-6)) * 100.0:+.2f}%"
            ),
        },
        {
            "metric": "Residual Vehicles Still in Network at End",
            "baseline_fixed_30s": baseline.residual_queue_end,
            "gatipulse_adaptive": adaptive.residual_queue_end,
            "delta": adaptive.residual_queue_end - baseline.residual_queue_end,
            "pct_improvement": (
                f"{((baseline.residual_queue_end - adaptive.residual_queue_end) / max(baseline.residual_queue_end, 1)) * 100.0:+.2f}%"
            ),
        },
    ]

    summary_df = pd.DataFrame(rows)
    csv_path = RESULTS_DIR / "benchmark_comparison.csv"
    summary_df.to_csv(csv_path, index=False)

    ts_df = pd.DataFrame(baseline.timeseries + adaptive.timeseries)
    ts_df.to_csv(RESULTS_DIR / "benchmark_timeseries.csv", index=False)

    # Render clean 3-panel matplotlib chart
    fig = plt.figure(figsize=(14, 9), dpi=150)
    gs = fig.add_gridspec(2, 2, height_ratios=[1.0, 0.95], hspace=0.34, wspace=0.25)

    ax_bar = fig.add_subplot(gs[0, 0])
    ax_queue = fig.add_subplot(gs[0, 1])
    ax_splits = fig.add_subplot(gs[1, :])

    # Panel 1: Normalized comparison bars with exact raw value labels
    labels = [
        f"Avg Wait (s)\n({wait_imp:+.1f}%)",
        f"Avg Queue (veh)\n({queue_imp:+.1f}%)",
        f"Throughput (veh)\n({throughput_imp:+.1f}%)",
    ]
    base_vals = [
        baseline.avg_waiting_time_sec,
        baseline.avg_queue_length_vehicles,
        float(baseline.vehicles_cleared),
    ]
    adap_vals = [
        adaptive.avg_waiting_time_sec,
        adaptive.avg_queue_length_vehicles,
        float(adaptive.vehicles_cleared),
    ]
    # Scale each metric by max(base, adap) so all 3 fit cleanly side-by-side while printing real labels
    max_pair = [max(b, a, 1e-6) for b, a in zip(base_vals, adap_vals)]
    base_norm = [100.0 * b / m for b, m in zip(base_vals, max_pair)]
    adap_norm = [100.0 * a / m for a, m in zip(adap_vals, max_pair)]

    x = list(range(len(labels)))
    width = 0.35
    bars_b = ax_bar.bar(
        [i - width / 2 for i in x],
        base_norm,
        width=width,
        label="Baseline Fixed (30s)",
        color="#64748B",
    )
    bars_a = ax_bar.bar(
        [i + width / 2 for i in x],
        adap_norm,
        width=width,
        label="GatiPulse PCU-Adaptive",
        color="#1D4ED8",
    )
    for bar, raw_val in zip(bars_b, base_vals):
        ax_bar.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 2,
            f"{raw_val:.1f}" if raw_val < 500 else f"{int(round(raw_val))}",
            ha="center",
            va="bottom",
            fontsize=9,
            fontweight="bold",
            color="#334155",
        )
    for bar, raw_val in zip(bars_a, adap_vals):
        ax_bar.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 2,
            f"{raw_val:.1f}" if raw_val < 500 else f"{int(round(raw_val))}",
            ha="center",
            va="bottom",
            fontsize=9,
            fontweight="bold",
            color="#1E3A8A",
        )

    ax_bar.set_xticks(x)
    ax_bar.set_xticklabels(labels, fontsize=9, fontweight="bold")
    ax_bar.set_ylim(0, 134)
    ax_bar.set_ylabel("Relative Scale (% of Metric Peak)")
    ax_bar.set_title("SUMO 3600s Quantitative Comparison", fontweight="bold")
    ax_bar.grid(axis="y", alpha=0.25)
    ax_bar.legend(loc="upper center", ncol=2, frameon=True, fontsize=8)

    # Panel 2: Queue length time-series
    base_ts = pd.DataFrame(baseline.timeseries)
    adap_ts = pd.DataFrame(adaptive.timeseries)
    ax_queue.plot(
        base_ts["t_sec"],
        base_ts["total_queue"],
        label="Baseline Fixed (30s)",
        color="#DC2626",
        linewidth=1.8,
        alpha=0.85,
    )
    ax_queue.plot(
        adap_ts["t_sec"],
        adap_ts["total_queue"],
        label="GatiPulse PCU-Adaptive",
        color="#059669",
        linewidth=2.0,
    )
    ax_queue.set_xlabel("Simulation Time (s)")
    ax_queue.set_ylabel("Total Halting Queue (vehicles)")
    ax_queue.set_title("Morning Peak Queue Buildup vs Dissipation", fontweight="bold")
    ax_queue.grid(alpha=0.25)
    ax_queue.legend(loc="upper left", fontsize=8)

    # Panel 3: Adaptive green split evolution
    sig_df = pd.DataFrame(adaptive.signal_history)
    colors = {
        "North": "#1D4ED8",
        "East": "#D97706",
        "South": "#059669",
        "West": "#7C3AED",
    }
    for app in APPROACH_ORDER:
        ax_splits.step(
            sig_df["t_sec"],
            sig_df[f"{app}_green"],
            where="post",
            label=f"{app} Green (s)",
            color=colors[app],
            linewidth=2.0,
        )
    ax_splits.axhline(30, color="#64748B", linestyle="--", linewidth=1.2, label="Baseline Fixed (30s)")
    ax_splits.set_ylim(10, 66)
    ax_splits.set_xlabel("Simulation Time (s)")
    ax_splits.set_ylabel("Allocated Green Time (s)")
    ax_splits.set_title(
        "GatiPulse Adaptive Green-Light Splits Across Morning Peak Waves",
        fontweight="bold",
    )
    ax_splits.grid(alpha=0.25)
    ax_splits.legend(loc="upper right", ncol=5, fontsize=8)

    fig.suptitle(
        f"GatiPulse SUMO Mixed-Traffic Benchmark (Seed {baseline.seed}, {baseline.sim_seconds}s)",
        fontsize=13,
        fontweight="bold",
    )
    chart_path = RESULTS_DIR / "benchmark_results.png"
    fig.savefig(chart_path, bbox_inches="tight")
    plt.close(fig)

    return summary_df


def _format_markdown_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    rows = [[str(v) for v in row] for row in df.itertuples(index=False, name=None)]
    widths = [max(len(c), *(len(r[i]) for r in rows)) for i, c in enumerate(cols)]
    header = "| " + " | ".join(c.ljust(widths[i]) for i, c in enumerate(cols)) + " |"
    sep = "| " + " | ".join("-" * widths[i] for i in range(len(cols))) + " |"
    body = [
        "| " + " | ".join(r[i].ljust(widths[i]) for i in range(len(cols))) + " |"
        for r in rows
    ]
    return "\n".join([header, sep, *body])


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Benchmark fixed-time 30s signal vs GatiPulse PCU-adaptive signal in Eclipse SUMO."
    )
    parser.add_argument("--seed", type=int, default=42, help="SUMO PRNG seed (shared by both runs).")
    parser.add_argument("--duration", type=int, default=3600, help="Simulation duration in seconds.")
    args = parser.parse_args()

    sumolib, traci = _ensure_sumo_env()
    sumo_bin = sumolib.checkBinary("sumo")
    build_intersection_network(sumolib)

    print(f"Running Baseline Fixed-Time (30s/approach) for {args.duration}s (seed={args.seed})...")
    baseline_res = run_single_simulation(
        mode="baseline",
        sumo_bin=sumo_bin,
        sumocfg_path=SUMO_CONFIG_DIR / "baseline.sumocfg",
        seed=args.seed,
        sim_seconds=args.duration,
        traci=traci,
    )

    print(f"Running GatiPulse PCU-Adaptive for {args.duration}s (seed={args.seed})...")
    adaptive_res = run_single_simulation(
        mode="adaptive",
        sumo_bin=sumo_bin,
        sumocfg_path=SUMO_CONFIG_DIR / "adaptive.sumocfg",
        seed=args.seed,
        sim_seconds=args.duration,
        traci=traci,
    )

    summary_df = save_outputs(baseline_res, adaptive_res)

    print("\n### GatiPulse SUMO Benchmark Results (Measured)\n")
    print(_format_markdown_table(summary_df))
    print(
        f"\nSpawned vehicles (identical seed={args.seed}): "
        f"Baseline={baseline_res.spawned_vehicles}, Adaptive={adaptive_res.spawned_vehicles}"
    )
    print(
        f"Completed-trip avg wait: Baseline={baseline_res.completed_trip_avg_wait_sec}s, "
        f"Adaptive={adaptive_res.completed_trip_avg_wait_sec}s"
    )
    print(f"\nSaved CSV  : {RESULTS_DIR / 'benchmark_comparison.csv'}")
    print(f"Saved Chart: {RESULTS_DIR / 'benchmark_results.png'}")


if __name__ == "__main__":
    main()
