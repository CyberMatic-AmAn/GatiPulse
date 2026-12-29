# GatiPulse SUMO Mixed-Traffic Benchmark

Quantitative Eclipse SUMO (`traci`) simulation comparing a fixed-time 30s-per-approach Indian junction signal against **GatiPulse's** PCU-weighted adaptive signal optimizer (`backend/app/signal_advisor.py` + `backend/app/pcu_engine.py`).

## Folder Layout

```text
benchmark/
  sumo_config/
    nodes.nod.xml          # 4-way signalized junction geometry
    edges.edg.xml          # 400m 2-lane urban approaches (N/S/E/W)
    intersection.net.xml   # Compiled SUMO road network (built via netconvert)
    routes.rou.xml         # Non-uniform morning peak Indian mixed traffic (motorcycle, autorickshaw, car, bus)
    baseline.sumocfg       # 3600s fixed-time simulation config
    adaptive.sumocfg       # 3600s adaptive simulation config
  results/
    benchmark_comparison.csv
    benchmark_timeseries.csv
    benchmark_results.png
  run_benchmark.py
  requirements.txt
```

## Setup & Execution

```bash
cd benchmark
pip install -r requirements.txt
python run_benchmark.py --seed 42 --duration 3600
```
