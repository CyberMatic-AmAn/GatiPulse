# GatiPulse — Indian Mixed-Traffic Congestion Co-Pilot

End-to-end computer vision, adaptive signal timing, and command-room platform designed for Indian urban mixed traffic (two-wheelers, auto-rickshaws, cars, buses/trucks) and Integrated Command and Control Centres (ICCCs).

### Measured 3600s SUMO Results (`seed=42`)

| Metric | Baseline Fixed (30s) | GatiPulse PCU-Adaptive | Delta | % Improvement |
| --- | ---: | ---: | ---: | ---: |
| Average Waiting Time (s/veh) | 89.90 | 34.24 | -55.66 | +61.91% |
| Average Queue Length (vehicles) | 38.11 | 14.51 | -23.60 | +61.93% |
| Total Throughput (vehicles cleared) | 1468.0 | 1475.0 | +7.0 | +0.48% |
| Peak Queue Length (vehicles) | 108.0 | 36.0 | -72.0 | +66.67% |

![GatiPulse SUMO Mixed-Traffic Benchmark](benchmark/results/benchmark_results.png)

## Quickstart

See [backend/README.md](backend/README.md), [frontend/README.md](frontend/README.md), and [benchmark/README.md](benchmark/README.md) for exact environment setup, tests, and run commands.
