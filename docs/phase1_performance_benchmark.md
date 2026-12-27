# Phase 1 CPU benchmark

Measurements on the Lenovo Windows laptop are local development evidence. Use them to size a single worker. They do not establish internet latency, availability targets or production capacity.

## Method

- Same 1,538,596-movie snapshot and Notebook 08 engine version `cinematch-08-ecc3331475380f9d`. CPU inference uses one Uvicorn worker, four OpenMP threads and one OpenBLAS/MKL thread. The engine shares its mapped embeddings and serializes ranking around FAISS state.
- Windows ran the same Python 3.13 HTTPX client for both stacks. Native used the compiled NestJS app, production React files via Vite preview, native PostgreSQL 17 and the pinned Python environment. Docker used the compiled NestJS app, unprivileged Nginx, PostgreSQL 17 and FastAPI over the Docker bridge. API calls bypass the frontend process. The container results include Windows-to-WSL forwarding.
- The baseline driver measures SQL and movie detail lookups, the first six-result prediction per route, direct FastAPI and NestJS HTTP timings. The first personal call follows the movie run. These are 100-call samples with a rotating set of 12 collaborative movies. Service timing is nested inside HTTP time.
- The separate load driver builds a reference from direct inference and PostgreSQL, warms each case, then repeats a fixed set of 12 seed IDs and 12 three-event histories ten times per level and route. It requests ten results. Every response is checked for correlation ID, version, finite scores, exact ID order, title, rank and strategy. This is a closed-loop workload with a shared connection pool, no think time and at most the stated number of in-flight requests. A 60-second mixed test follows. Throughput includes validation work and counts successful requests. Latencies end after HTTP body receipt. P50/P95/P99 use nearest ranks.
- Aggregate Windows CPU is sampled across all logical processors including other host activity. In Linux, cumulative cgroup CPU seconds divided by wall time measure cores consumed. Windows process memory is sampled RSS. PostgreSQL process sums can double-count shared buffers. Docker working set is cgroup v2 memory.current minus inactive_file. Active file cache can appear here. WSL used RAM is MemTotal minus MemAvailable. Host usage already includes VM memory. Sampling at approximately one to two seconds can miss short-lived peaks. Service-reported peak RSS and cgroup working set are different measures.

## Startup and baseline

The final comparison uses the WSL filesystem mount and both warm-up calls. Startup is elapsed process time through FastAPI initialization. Model load excludes warm-up. First baseline requests are the first per route in the driver, after startup checks. They can include first-touch costs for unseen IDs.

| Measurement | Native | Docker | Change |
| --- | ---: | ---: | ---: |
| Model load (s) | 57.76 | 66.08 | +14.4% |
| Warm-up (s) | 0.25 | 3.04 | +1094.8% |
| Worker startup (s) | 59.68 | 71.18 | +19.3% |
| Model peak RSS by baseline end (MiB) | 6503.34 | 6307.36 | -3.0% |
| RSS after load driver warm-up (MiB) | 4978.78 | 4917.09 | -1.2% |
| First baseline similar API call (ms) | 28.90 | 1047.30 | +3524.2% |
| First baseline personal API call (ms) | 33.67 | 401.07 | +1091.3% |

Serial baseline percentiles in milliseconds are P50 / P95 / P99. Each distribution is measured separately. Do not sum percentiles.

| Operation | Native | Docker | P95 change |
| --- | ---: | ---: | ---: |
| PostgreSQL lookup | 0.18 / 0.30 / 0.44 | 1.16 / 1.63 / 2.86 | +437.5% |
| Movie detail | 3.47 / 4.94 / 9.14 | 5.69 / 7.89 / 10.63 | +59.9% |
| similar · Direct HTTP | 12.01 / 40.62 / 72.36 | 58.58 / 104.91 / 464.58 | +158.3% |
| similar · NestJS HTTP | 29.53 / 53.70 / 56.29 | 69.33 / 84.72 / 110.83 | +57.8% |
| similar · Inside inference | 7.32 / 32.27 / 37.66 | 10.47 / 25.62 / 35.21 | -20.6% |
| similar · ML call less inference | 12.34 / 20.36 / 21.78 | 5.89 / 8.34 / 13.54 | -59.0% |
| similar · Enrichment | 1.30 / 2.02 / 2.88 | 2.18 / 6.19 / 15.02 | +206.1% |
| personal · Direct HTTP | 15.50 / 43.89 / 53.73 | 69.68 / 211.35 / 319.21 | +381.5% |
| personal · NestJS HTTP | 34.24 / 48.43 / 51.23 | 73.46 / 86.79 / 92.18 | +79.2% |
| personal · Inside inference | 15.49 / 24.18 / 25.02 | 19.56 / 30.23 / 31.37 | +25.0% |
| personal · ML call less inference | 14.01 / 20.73 / 21.31 | 5.36 / 6.84 / 7.35 | -67.0% |
| personal · Enrichment | 1.43 / 1.72 / 2.09 | 1.99 / 10.01 / 12.49 | +481.3% |

## Concurrency

Each pair lists Windows native first and Docker second. Latency columns give P50 / P95 / P99 in ms. RPS means successful requests per second. CPU is host percent. Changes use 100 × (Docker / native − 1). Positive latency changes mean slower responses. Negative rate changes mean lower throughput.

| Route × clients | Native ms | Docker ms | P95 change | RPS | RPS change | CPU % | Errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| similar × 1 | 29.29 / 55.85 / 67.88 | 71.56 / 86.47 / 92.50 | +54.8% | 30.91 / 14.45 | -53.3% | 12.8 / 20.2 | 0 / 0 |
| personal × 1 | 30.01 / 41.14 / 49.41 | 72.73 / 88.48 / 98.23 | +115.0% | 33.10 / 14.81 | -55.3% | 16.6 / 28.9 | 0 / 0 |
| similar × 2 | 28.74 / 71.62 / 80.54 | 66.85 / 90.80 / 137.40 | +26.8% | 53.94 / 29.63 | -45.1% | 21.2 / 29.6 | 0 / 0 |
| personal × 2 | 35.35 / 46.77 / 51.39 | 65.33 / 81.47 / 106.31 | +74.2% | 55.46 / 31.79 | -42.7% | 34.5 / 37.5 | 0 / 0 |
| similar × 4 | 62.89 / 128.10 / 170.34 | 78.00 / 124.74 / 170.85 | -2.6% | 51.09 / 47.50 | -7.0% | 27 / 33.8 | 0 / 0 |
| personal × 4 | 59.20 / 90.06 / 103.16 | 68.60 / 93.77 / 105.70 | +4.1% | 64.81 / 56.87 | -12.3% | 30.9 / 29.5 | 0 / 0 |
| similar × 8 | 184.22 / 247.78 / 259.09 | 148.74 / 212.67 / 216.91 | -14.2% | 43.38 / 51.21 | +18.0% | 40.6 / 30.8 | 0 / 0 |
| personal × 8 | 107.03 / 129.47 / 139.79 | 173.41 / 236.77 / 251.37 | +82.9% | 71.52 / 44.14 | -38.3% | 22.3 / 45.8 | 0 / 0 |
| similar × 16 | 283.68 / 375.20 / 433.94 | 292.73 / 356.31 / 380.41 | -5.0% | 53.54 / 52.00 | -2.9% | 22.8 / 27.2 | 0 / 0 |
| personal × 16 | 216.26 / 250.77 / 260.08 | 293.15 / 394.80 / 411.64 | +57.4% | 72.14 / 52.06 | -27.8% | 23.4 / 33.8 | 0 / 0 |
| mixed × 4 | 51.23 / 100.65 / 126.51 | 71.95 / 110.51 / 131.89 | +9.8% | 62.42 / 52.32 | -16.2% | 18.8 / 28 | 0 / 0 |

Native validated 4,968 timed responses, including 3,768 in 60.368 seconds of mixed traffic. Worker RSS went from 3586.11 MiB immediately before that minute to 3396.06 MiB at the end (-190.05 MiB change).

Docker validated 4,344 timed responses, including 3,144 in 60.093 seconds of mixed traffic. Worker RSS went from 5122.28 MiB immediately before that minute to 5114.39 MiB at the end (-7.89 MiB change).

## Why the Docker client is slower

A diagnostic used 30 warm requests for movie 0 per case. In a container on the same bridge, median HTTP time was 19.36 ms for one item and 16.75 ms for ten. NestJS logged 18 and 15 ms respectively. Through Windows loopback forwarding, NestJS logged about 65 ms for both payloads. A later Windows client check measured 68.24 and 66.44 ms for the same sizes. The gap appears on the forwarded request path even with a small response. These observations do not isolate a particular TCP setting. Keep the loopback binding and budget for this cost when using the Windows UI.

Concurrency hides some of that fixed cost. The engine holds a lock during ranking, so additional callers eventually queue. At 16 clients, similar P95 was 356.31 ms on the final run and 681.74 ms in the earlier Windows-backed run. Differences across runs also reflect load, cache and scheduler variation. Use one to four simultaneous clients for an interactive demonstration. The larger runs test limits. Each 120-request P99 depends on very few observations.

## Memory and CPU

The Docker startup window is the complete stopped-to-healthy start. The sustained window follows the subsequent full restart and benchmark warm-up. The native window starts with the ML process, with PostgreSQL already running, and ends with the first sample after all three application processes are up. An idle WSL VM was releasing memory early in the native startup window. The Docker application was stopped. A dash indicates a component outside that deployment. Measurements are rounded to MiB. The UI server column covers static file delivery and excludes the browser renderer. Short-lived build processes are outside these windows.

| MiB | Native startup max | Native mixed median / max | Docker startup max | Docker mixed median / max | Docker CPU cores, mixed |
| --- | ---: | ---: | ---: | ---: | ---: |
| PostgreSQL | 96 | 186 / 188 | 45 | 144 / 151 | 0.064 |
| NestJS | 106 | 126 / 128 | 119 | 167 / 175 | 0.460 |
| FastAPI | 5976 | 3530 / 3547 | 6504 | 5826 / 5844 | 1.078 |
| UI server | 74 | 65 / 65 | 9 | 5 / 9 | 0.005 |
| Docker daemon | — | — | 134 | 109 / 109 | 0.094 |
| containerd | — | — | 105 | 100 / 105 | 0.069 |
| WSL Linux used RAM | — | — | 6643 | 5816 / 5863 | — |
| WSL swap occupied | — | — | 1448 | 2028 / 2029 | — |
| WSL VM on host | — | — | 7330 | 4060 / 5443 | — |
| Windows used RAM | 13926 | 13092 / 13342 | 14238 | 13431 / 14104 | — |
| Windows page file use | 160 | 159 / 159 | 162 | 158 / 159 | — |

Swap occupancy came within 20 MiB of the WSL limit. During the final mixed minute Linux paged in 1.28 MiB and out 7.84 MiB, with no OOM kills. There was little active swap traffic in that interval. Sustained operation is feasible for this short workload with one worker. The narrow swap margin makes a second worker or concurrent replay risky. After the stack stopped, Linux reported 684 MiB used and 136 MiB swap occupied. Windows working set changes reflect memory pressure and reclamation as well as allocation. A smaller RSS alone does not prove a smaller model or a leak fix.

## Startup, pressure and recovery

We kept the WSL limit of 7,531 MiB and swap of 2,048 MiB. Startup samples use a full Compose start with the existing database. Four health checks passed together after about 88 seconds. The subsequent restart took about 78 seconds including a successful API check and health polling. These are process restarts with cached layers. Image preparation, copy, import and historical replay are separate. Native startup took 64.51 s from the worker launch to UI readiness with the database already up. This includes 60.38 s to reach model information, then 2.96 s to start NestJS and 1.17 s to start the UI. Compilation is excluded. Docker starts services concurrently and waits for health probes, so the two boot windows differ.

The original Windows-backed Docker mount took 161.08 s to load and 162.83 s to start the worker. With the private Linux mount and startup warm-up the model loaded in 80.63, 73.41 and 66.08 s across replacement, start and restart. This is roughly 50–59% less loading time, with a one-time copy cost of 89 s and 5.14 GiB additional disk use. This observational comparison includes cache and paging effects. The application still hashes the release and runs one engine. The initial Windows mount delivered 55.14 mixed requests/s at 105.07 ms P95 with zero errors in 4,512 requests including all concurrency levels. The mount change primarily targets boot time.

The earlier Windows-mounted replay reached about 7,296 MiB Linux memory used. It paged about 1,065 MiB in and 1,236 MiB out. The Linux-mounted full start moved 358 MiB in and 1,801 MiB out. The following restart moved about 112 MiB in and 1,949 MiB out. These are material startup costs. A shakedown native run overlapping other setup activity took about 89 seconds to load. It is excluded from the comparison. The [24 December figures](phase1_completion_report.md) used an earlier session and workload.

## Reproduce

Use the [deployment instructions](phase1_docker_verification.md) first. Never benchmark two loaded stacks at once. Use PowerShell from the repository root with the existing private Python environment. Use unique output filenames. Sampling scripts exit on the requested duration or a matching .stop file in place of the .jsonl extension.

```powershell
$py = ".\artifacts\cpu-env\Scripts\python.exe"
# In a separate terminal before boot
& $py scripts/resources.py reports/local/host-new.jsonl --seconds 1200
```

Run the Linux sampler in another Ubuntu terminal before Compose boot. It needs access to Docker and the systemd cgroup hierarchy.

```bash
sudo python3 scripts/resources.py reports/local/linux-new.jsonl --project cinematch --seconds 1200
```

Select the appropriate host connection in the client terminal. The first block is specific to the existing private WSL setup. Keep the password out of command output and logs.

```powershell
$pass = (wsl.exe -d Ubuntu -- sed -n 's/^POSTGRES_PASSWORD=//p' /home/nandan075/.config/cinematch/phase1.env).Trim()
$env:DATABASE_URL = "postgresql://cinematch:$pass@127.0.0.1:5432/cinematch"
$env:ML_SERVICE_URL = "http://127.0.0.1:8000"
$env:VITE_API_BASE_URL = "http://127.0.0.1:3000/api/v1"
$label = "compose"
```

For native comparison use the [native database and model commands](phase1_completion_report.md#j-final-verdict-and-independent-verification). Set NODE_ENV to production for the backend. Compile both JavaScript projects. From the frontend directory run `node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 15173 --strictPort`. The native benchmark used ports 18080, 13010 and 15173 for ML, API and UI. Set PORT, ALLOWED_ORIGINS and the frontend build URL to match before starting. Set the following in the client terminal.

```powershell
$env:DATABASE_URL = (Get-Content artifacts/pg-release08/.env -Raw).Trim().Substring(13)
$env:ML_SERVICE_URL = "http://127.0.0.1:18080"
$env:VITE_API_BASE_URL = "http://127.0.0.1:13010/api/v1"
$label = "native"
```

After readiness, run each driver once per deployment from the project root. Start with fewer clients if memory is tight. Do not continue to 16 clients if memory pressure or errors appear.

```powershell
$py = ".\artifacts\cpu-env\Scripts\python.exe"
& $py scripts/benchmark.py --requests 100 --report "reports/local/$label-base-new.json"
& $py scripts/loadtest.py --clients 1 2 4 8 16 --repeats 10 --sustain 60 --report "reports/local/$label-load-new.json"
```
