# Performance findings

The commands that produced these figures are in [perf/README.md](../perf/README.md), "Run recipes"; running them on a server
(tmux so a dropped connection does not end a run, and the `sudo` fix for an empty commit hash) is in
[Running on a server](../perf/README.md#running-on-a-server-tmux-and-sudo).

What the profiling runs (`perf/`, how-to in [perf/README.md](../perf/README.md)) found about how the product scales,
and what was done. One entry per finding, latest state only. Each section states its host, commit and date, and "Hosts
measured" below says what each host had available (the early findings were made on Docker Desktop on a Mac), so **statement
and row counts are exact and latencies are indicative**: untouched endpoints differed by 2-10x between two otherwise
identical runs on a shared host, so a latency difference alone is never taken as a
finding or as proof of a fix.

```mermaid
flowchart LR
    R["Tier runs + profiles"] --> F["Finding<br/>(evidence, cause)"]
    F --> X["Fix + guard test<br/>(statements, rows read)"]
    X --> V["Re-run same tier:<br/>before / after"]
    V -->|"counts fall"| C["Closed"]
    V -->|"still over budget"| F
```

## Cross-host results (commit d01093e, T0 to T4, full runs; the one-worker comparison on a common commit is in "One worker across hosts" below)

| Host | Workers | Page of 50, T0 / T4 (4 users, p95) | Single record, T4 | Backend peak memory, T4 |
|------|---------|------------------------------------|-------------------|-------------------------|
| Linux server (16 cores, 30 GiB, shared with production) | 4 | 22 ms / 94 ms | 16 ms | 4.4 GiB |
| Dell workstation (WSL2, Docker Desktop) | 4 | 37 ms / 100 ms | 24 ms | 4.4 GiB |
| Raspberry Pi 5 (8 GiB, NVMe) | 1 | 200 ms / 2.0 s | 390 ms | 1.4 GiB |

- The paged list, the single record, search, comments, links and the dashboard are flat or near-flat from 30 to 20,000
  requirements on both x86 hosts; the Pi shows the same shape at 5-20x the latency, with CPU the limit (four users on
  one worker).
- A worker costs about 530 MiB private (no sharing) up to 1,000 requirements, and peaks near 1 GiB at 5,000 and
  20,000 because the report, export and bundle scenarios hold the whole project (open item O7).
- The work that is still linear in project size is the work that touches every record on purpose: the unpaged list
  (4-8 s at 20,000), CSV export (3.5 s), PDF report (39 s), project export (12 s) and project import (115 s Linux,
  186 s Dell at the run's commit; faster after F8, not re-measured).

## Minimum requirements, choosing a size and the hosts measured

The smallest configuration that was measured, and not a floor below which it is known to fail: `BACKEND_WORKERS=1` on a Raspberry Pi 5 (4 cores, 8 GiB, NVMe) with the stack held to **2 cores and 2.7 GiB**, running projects from 30 to 20,000 requirements without a failed request (the backend peaked at 1.4 GiB at 20,000 requirements).

| | Minimum | Why |
|---|---|---|
| Processor | 2 cores, 64-bit (amd64 or arm64) | One worker is about one core of the API; the database, storage and frontend share the rest |
| Memory | 4 GiB | The stack idles at about 0.7 GiB with one worker (backend 0.42, database about 0.12, storage 0.06, frontend and MCP server 0.07); a project of up to 1,000 requirements takes the worker to 0.6-0.9 GiB on a heavy request, and the operating system needs about 1 GiB |
| Disk | 10 GiB free, SSD or NVMe | About 2 GiB of images; the database was 0.07 GiB at 1,000 requirements, 0.2 GiB at 5,000 and 0.7 GiB at 20,000 (test data, one project); attachments and backups are extra. The x86 servers measured here ran on hard disks as detected; the Pi on NVMe |
| Software | Docker with Compose 2.23.1 or newer | The stack is Compose-based; images are published for amd64 and arm64 |

A Raspberry Pi 5 with one worker serves about 40-80 people active at once on small projects. Below 4 GiB, below 2 cores, and four workers on a Pi were not measured.

### Choosing a size by number of people

Size by how many people are **active at once**, not how many have accounts. The table assumes a third of the people who can sign in are active at any moment, and that an active person makes a request every 5-10 seconds (a page view fires a few requests together and the person then reads). Both are guesses: replace the third with your own usage. It uses a conservative **30 requests per second per worker**, the rate measured with the other record types and links in the mix (about 45-60 for browsing alone).

| People with accounts | Active at once | Requests per second | Workers | Cores | Memory | Notes |
|----------------------|----------------|---------------------|---------|-------|--------|-------|
| Up to 100 | about 35 | 3-7 | 1 | 2 | 4 GiB | A Raspberry Pi 5 (8 GiB) is enough for light use |
| Up to 300 | about 100 | 10-20 | 1-2 | 4 | 8 GiB | Two workers for headroom and for one heavy request at a time |
| Up to 1,000 | about 330 | 33-67 | 4 (default) | 8 | 8-16 GiB | The default configuration |
| Up to 3,000 | about 1,000 | 100-200 | 6 | 12 | 16 GiB | Six workers, three cores for the database; near the most one stack delivered |
| More than 5,000 | 1,700 or more | 170-340 | More than one stack | | | Beyond what was measured: several backend replicas against a larger database |

- **Cores** are the workers, plus about half as many for the database, plus one for the frontend and the system. **Memory** is the backend limit from the formula below, plus the database (0.4-0.9 GiB), storage (up to 0.9 GiB with attachments), the frontend and MCP server (about 0.1 GiB) and about 1 GiB for the system, rounded up. These are planning figures built from the measurements, not separately measured configurations.
- **Bigger projects need the next row.** At 5,000 requirements per project a stack delivers about 40% fewer requests per second and each worker needs about 1.3 GiB instead of 0.8; at 20,000 each needs 2.4 GiB or more and the database 2-3 GiB.
- **Heavy work** (a report, a project or organisation export, a bundle import) takes one worker for seconds, so a deployment that runs several at once needs spare workers.
- **People per request interval:** if your people click faster than every 5 seconds, or run many exports, size one row up.

### Hosts measured and what each had available

| | Linux server | Dell workstation | Raspberry Pi 5 |
|---|---|---|---|
| Processor | AMD, 16 cores | Intel, 16 cores | Arm Cortex-A76, 4 cores |
| Memory | 30.4 GiB | 31.1 GiB visible to Docker | 7.8 GiB |
| Storage (as detected) | hard disk | hard disk | NVMe |
| Operating system | Linux | Windows, Docker Desktop (WSL2 virtual machine) | 64-bit Ubuntu 24 |
| Other load | Shared with a production stack | Dedicated to the run | Dedicated to the run |
| Capacity runs: the stack's budget | 12 cores, 7.6 GiB (backend 6 cores and 4.4 GiB, database 3 cores and 1.9 GiB) | 12 cores, 26.4 GiB (backend 6 cores and 15.3 GiB, database 3 cores and 6.6 GiB) | **2 cores, 2.7 GiB** (backend 1 core and 1.1 GiB, database half a core) |
| Memory sweep (4 and 6 workers) | 12 cores, 16 GiB (backend 6 cores and 9.3 GiB, database 3 cores and 4 GiB) | not run | not run |
| One-worker comparison | 8 cores, 7.6 GiB (backend 4 cores and 4.4 GiB, database 2 cores and 1.9 GiB) | not run | 4 cores, 4 GiB (backend 2 cores and 2.3 GiB, database 1 core and 1 GiB) |

- **The budgets are caps the test put on the stack, not what the host could give.** A cap that is not reached does not shape a result: none of the runs shown here reached its memory cap except at 20,000 requirements, where the backend stopped at the 9.3 GiB cap (the figures say so).
- **The Raspberry Pi's capacity figure understates the board.** Its capacity run was held to half of it (2 of 4 cores), so about 8 requests per second is for that budget; the later one-worker comparison used all four cores with a 4 GiB budget but measured latency, not capacity.
- **The Linux server was shared with a production stack**, so its latencies are, if anything, pessimistic.
- The Dell workstation's CPU time per request is about 1.4 times the Linux server's, and it scales worse past four workers: a property of that host and of WSL2, not of the application.

## Sizing: memory per service (Linux server, full mix, 4 and 6 workers, commit f93d8abb, 2026-10-29)

Memory is what the stack needs on a host and what `deployments/full/docker-compose.yml` caps ([deployment.md](deployment.md#sizing-and-memory-limits)). Peaks are the
largest `docker stats` sample of any scenario at that tier, from one run of every scenario in order (22 scenarios, 3 repeats) with a 30-minute soak
per tier, at 4 and at 6 workers (a worker sweep: one database pool of 4 + 10 for both). The backend's cap was 9.5 GiB, the database's 4 GiB.
Per worker is the largest private memory of any worker after any scenario.

| Service | Idle | T0 (30 requirements) | T1 (100) | T2 (1,000) | T3 (5,000) | T4 (20,000) | Default limit |
|---------|------|----------------------|----------|------------|------------|-------------|---------------|
| Backend, 4 workers | 1.7 GiB | 2.2 GiB | 2.6 | 3.2 | 5.0 | 9.5 (at its cap) | 5 GiB |
| Backend, 6 workers | 2.5 GiB | 3.3 | 3.3 | 4.2 | 6.6 | 9.5 (at its cap) | 5 GiB |
| One worker, largest (4 / 6 workers) | 0.42 GiB | 0.60 / 0.61 | 0.67 / 0.61 | 0.91 / 0.84 | 1.50 / 1.32 | 2.4 / 3.2 | |
| Database (4 / 6 workers) | | 0.35 / 0.39 GiB | 0.40 / 0.42 | 0.73 / 0.93 | 0.86 / 0.88 | 2.7 / 2.1 | 3 GiB |
| Object storage (4 / 6 workers) | | 0.85 / 0.86 GiB | 0.85 / 0.86 | 0.77 / 0.74 | 0.53 / 0.69 | 0.26 / 0.39 | 2 GiB |

- **A worker's memory is a high-water mark, not a per-request cost.** A worker starts at 0.42 GiB and does not give memory back after a heavy
  request: it stays at the largest request it has served (O22). The backend therefore needs about **workers x the high-water of the heaviest
  request a worker will serve**: 0.8 GiB at 1,000 requirements, 1.3 GiB at 5,000 and 2.4-3.2 GiB or more at 20,000, plus the parent process.
  The totals above fit it: 4 workers 3.2 / 5.0 GiB at T2 / T3, 6 workers 4.2 / 6.6.
- **The backend hit its 9.5 GiB cap at T4 with both worker counts**, so 9.5 is a floor for 20,000 requirements, not the need. Failures were
  only there: both organisation exports failed twice at T4, and at 6 workers one project import (the container was at its cap).
  At T0-T3 no request failed.
- **No leak:** the backend's memory trend over the 30-minute soak, after warm-up, is within a few tens of MiB per hour on about 3-6 GiB at every tier and both worker
  counts (4 workers: -2, +6, -9, -235 and -90 MiB/h at T0 to T4; 6 workers: +38, +21, +7, -26 and +12). The two large negative values are a step down of 0.1 GiB part way through, not
  a trend. (An earlier reading of this sweep gave -90 to -640 MiB/h for T0-T3: those slopes included the new container's start-up that follows each tier's last scenario, because
  the stack restarts between tiers; the analysis now cuts the trace at that gap, `analyse.soak_trace`.)
- **Against the previous full run (4 workers, 4.5 GiB cap, commit 38efb504):** T2 backend peak 4.4 to 3.2 GiB, a T2 worker 1.67 to 0.91 GiB, a T3 worker 2.33 to
  1.50 GiB. The record export and import batching (F22) and the streaming exports (F23) account for it. The reports (T3 worker 1.1 GiB, set by the first
  heavy scenario) were not the largest cause by this run.
- **Object storage peaked at 0.85 GiB at T0 and T1** under sustained attachment uploads, and the database at **2.7 GiB at T4** at the default
  `shared_buffers`, so the defaults of 1 GiB and 2 GiB were too small and are now 2 GiB and 3 GiB. With the recommended `shared_buffers` 512 MB and `work_mem`
  16 MB the database needs more again (1.7-2.7 GiB at T3 in the capacity runs).
- **Six workers under the mixed capacity load** (ten projects, T2): backend 2.7-3.1 GiB, database 0.97-1.06 GiB.
- **Raspberry Pi 5, one worker** (2.7 GiB budget): backend 0.58 GiB (T0), 0.63 (T2), 0.79 (T3), 1.38 (T4); database 0.12-0.46 GiB. The Pi did not
  run the heavy scenarios, whose high-water would add to these.
- **Not measured:** frontend and MCP server are not part of the perf stack; their limits come from a one-off idle `docker stats` (about 11 and 57 MiB) with generous
  headroom. Boards under 8 GiB, and four workers on a Pi, are unmeasured.
- **Re-measure** with `perf/run_baseline.sh` and compare with `perf/compare.py`; when a number here moves, change the default limits in `deployments/full/docker-compose.yml`
  and the table in [deployment.md](deployment.md#sizing-and-memory-limits) in the same change.

## Capacity by worker count and host (T2, ten projects, commits 38efb504 and 874d93b9, 2026-10-28)

The same climb (levels 32, 64, 128, 192, 256, 384 connections; the dataset with every record type; pool 4 + 10) on three hosts. **Usable** is the
highest level that delivered 90% of the offered rate with p95 under 1 s and under 1% failures, judged level by level; **peak** is
the most requests per second any level delivered. A connection is one simulated client making about one request a second (see above);
active people use 5-10 s per request. No run failed a request.

| Host (backend cores / database cores) | Workers | Usable (plain) | Peak (plain) | Usable (mixed with the other types) | Peak (mixed) |
|------|---------|----------------|--------------|-------------------------------------|--------------|
| Linux server (6 / 3 cores; shared with production) | 1 | 64 connections, 62 req/s | 63 req/s | 32, 31 req/s | 37 |
| | 2 | 64, 63 req/s | 124 | 32, 31 | 58 |
| | 4 | 128, 125 req/s (625-1,250 active people) | 202 | 64, 62 | 121 |
| | 6 | **192, 188 req/s (940-1,880 active people)** | 233 | **128, 124 req/s (620-1,240)** | 163 |
| Dell workstation (WSL2, same caps) | 1 | 32, 31 req/s | 50 | 32, 30 | 31 |
| | 2 | 64, 62 | 91 | 32, 31 | 58 |
| | 4 | 64, 63 | 139 | 64, 63 | 76 |
| | 6 | 64, 63 | 120 | 64, 62 | 90 |
| Raspberry Pi 5 (1 / 0.5 cores of its 2.7 GiB budget) | 1 | 8 connections, 8 req/s (40-80 active people) | 14.5 | below the lowest level (8 connections: 88% delivered, p95 1.4 s) | 10 |
| Linux, T3 (ten projects of 5,000), 6 workers, `shared_buffers` 512 MB | 6 | 64, 63 req/s | 143 | | |
| Dell, T3, same | 6 | 64, 62 req/s | 103 | | |

- **Throughput scales with workers on the Linux server up to about four, then flattens**: 62 req/s per worker for one or two, 50 for
  four, 39 for six. Beyond four the stack is CPU-bound on the backend (563% of its 600% cap with six workers in the mixed run) and
  on the database (3 cores), and 91 of 97 database connections are held (O9, O15).
- **The other types cost a third to half of the capacity**: with them in the mix the usable level halves (six workers: 192 to 128
  connections, 233 to 163 req/s at the peak), because lists, link reads, exports and search of 15 more types are in the mix.
- **The Dell is about 1.4x more expensive per request and gets worse past four workers**: 22-27 ms of backend CPU per request at
  64 connections against 16-20 ms on the Linux server, and six workers deliver less than four (120 against 139 req/s, usable level
  64 at every worker count from two up). Same core count and caps, so the difference is the host (WSL2, an Intel CPU, and more
  contention among workers); it is a result about that host, not about the code (O23).
- **The Pi serves about 8 requests a second of this mix for one worker**: 40-80 active people, a tenth of a one-worker Linux
  server. The CPU limits it (its caps give the backend one core of a 2.7 GiB budget); it is a small-team host, and a project with
  the other record types in heavy use is beyond its first level.
- **A larger project cuts the ceiling by about 40%** (T3 against T2 on the Linux server: 143 against 233 req/s at the peak), as in the earlier T3 run (O12).
- People figures follow the earlier assumption (one request per 5 s for a busy person, per 10 s for a relaxed one, a third of the signed-in
  people active); replace it with your own usage.

## One worker across hosts (commit f299c390, 2026-10-31)

The same nine light scenarios (browse, unpaged and filtered lists, search, links, edit, and the by-type lists, links and search), tiers T0-T4, one worker, default
pool (5 + 10), three repeats, on the Linux server (shared with production, 4 backend cores and 2 database cores) and on the Raspberry Pi 5 (8 GiB, NVMe,
dedicated, a 4 GiB budget: 2 backend cores, 1 database core). Mean latency in milliseconds, one simulated user; the ratio is Pi over Linux.

| Request | T0 Linux / Pi | T2 | T3 | T4 | Ratio, T0-T4 |
|---------|---------------|----|----|----|--------------|
| Page of 50 requirements | 18 / 56 | 23 / 70 | 36 / 96 | 61 / 185 | 2.7-3.1x |
| One requirement | 12 / 37 | 12 / 47 | 12 / 37 | 12 / 39 | 3.1-3.9x |
| Project dashboard | 36 / 120 | 37 / 120 | 43 / 138 | 69 / 196 | 2.9-3.3x |
| A requirement's links | 12 / 37 | 12 / 36 | 11 / 35 | 11 / 35 | 3.1-3.2x |
| Project list | 16 / 49 | 15 / 47 | 16 / 51 | 16 / 53 | 3.1-3.3x |

- **The Pi is about 3x slower per request, and that does not depend on the project size or the request.** The ratio stays between 2.7 and 3.9 at one user across five
  request classes and all five tiers, which is what a CPU-bound service on a slower core looks like. With four simulated users on one worker it narrows to
  1.5-2.8x at T0-T3 (the Linux server's own latency also rises, as the one worker queues) and grows to 4.2x for the page of 50 at T4 (74 / 309 ms).
- **The shape is the same on both hosts.** The single record, the links, the comments and the project list are flat from 30 to 20,000 requirements on both; the page of 50 and the dashboard
  grow together (Linux 18 to 61 ms, Pi 56 to 185 ms for the page), the O12 shape: the cost follows the project's size, and the Pi pays three times as much for it.
  Nothing failed on either host.
- **Memory does not depend on the architecture.** One worker holds the same on arm64 with 16 KB pages as on amd64: private memory 523 / 528 MiB (T0), 568 / 566 (T2), 785 / 781 (T3) and 1.32 /
  1.51 GiB (T4), Pi / Linux. The database differs only by what its settings keep cached (0.43 / 0.72 GiB at T3).
- **Limits of the comparison.** The Linux server is shared with production and the Pi was dedicated, so latency is not strictly comparable (the Linux figures are, if anything,
  pessimistic). The two budgets differ (Linux 8 cores and 7.6 GiB, Pi 4 cores and 4 GiB), but a single worker uses about one core and neither run touched its memory cap,
  so the caps do not shape the result. The load generator shares the Pi's four cores and takes more of its capacity than it does on the Linux server. The Dell workstation was not run.

## Capacity (T2, 1,000 requirements; the `capacity` scenario)

A **connection** here is one simulated client making about one API request a second (the browse mix, with about one
request in five a write). It is not a person: an active person makes a request every 5-10 seconds on average (a page view
fires a few calls together, then the person reads), so one connection stands for 5-10 active people. A level is judged on
the delivered rate (at least 90% of offered), failures (at most 1%) and the request-weighted p95 (at most 1 s).

**What the usable numbers mean in people** (assumption: one request per 5 s for a busy person, per 10 s for a relaxed one;
"signed in" assumes a third of signed-in people are active at any moment, a guess to replace with your own usage):

| Stack (Linux server, 1,000-requirement project) | Usable rate | Active people at once | Signed-in people |
|--------------------------------------------------|-------------|-----------------------|------------------|
| 2 workers | 63 req/s | 315-630 | about 950-1,900 |
| 4 workers | 125 req/s | 625-1,250 | about 1,900-3,750 |
| 6 workers, 6 cores (a floor: not yet saturated) | 126 req/s usable, 242 delivered at 256 connections | 1,210-2,420 | about 3,600-7,300 |


| Host | Workers | Usable level | At the next level | Backend CPU at the knee |
|------|---------|--------------|-------------------|-------------------------|
| Linux server (16 cores, shared with production), after the request limit | 4 | 128 connections (124 req/s delivered, p95 0.87 s, no failures) | 256 connections: 188 of 256 req/s (73%), 0.7% failures, p95 1.75 s | 322% of the 400% cap |
| Mac (Docker Desktop), before the request limit | 1 | 8 connections | 32 connections: 61-70% delivered; 96 connections: **nothing completed** (F10) | 115% |
| Mac, after the request limit | 1 | 8 connections | 96 connections: 22% delivered, no failures (saturated, not stalled) | 116% |
| Linux server, 2 workers | 2 | 64 connections (63 req/s, p95 0.79 s) | 128 connections: 96% delivered but p95 1.05 s; 256: 48% | 209% (cap 400%) |
| Linux server, 4 workers (second run) | 4 | 128 connections (125 req/s, p95 0.84 s) | 256 connections: 79% delivered, p95 1.9 s | 381% (cap 400%) |
| Linux server, 6 workers on the same 4-core backend cap | 6 | 128 connections (126 req/s, p95 0.77 s) | 256 connections: 74% delivered, p95 2.2 s | 367% (cap 400%) |
| Linux server, 6 workers with 6 cores (`--max-cpus 12`) | 6 | 128 connections (126 req/s, p95 0.77 s) | 256 connections: **94% delivered (242 req/s), p95 1.1 s, not yet saturated** | 499% (cap 600%) |

- **A worker is about one core of Python, so throughput scales with workers until the backend's cores run out.** Two
  workers peak at 123 req/s using 209% CPU (one core each), four at 203 req/s using 381%, and six workers add nothing
  (190 req/s, 367%) because the stack's CPU budget capped the backend at four cores in all three runs (`--max-cpus` was not
  raised on a server shared with production). Per core the peak is steady at 51-61 req/s. Sizing rule: one worker per core
  the backend may use, about 50 requests per second per core, or roughly 250-500 active people per core.
- **Confirmed with six cores:** six workers with six backend cores delivered 242 req/s at 256 connections (94% of offered, 499% CPU),
  against 190 req/s on four cores: about 48 req/s per core of CPU used, the same rate as two and four workers. 256 connections did
  not saturate it, so 242 is a floor, not the peak; the next levels (384, 512) find the knee (O9).
- **The database connection limit is the next wall.** At 256 connections the six-worker run held 91 of the 97 connections
  PostgreSQL allows clients (6 workers x (4 + 10 + 2) = 96 possible). Each further worker needs about 16 more, so beyond six
  workers of this pool the database refuses connections before the CPU runs out: a smaller pool per worker (the request
  limit follows it), a higher `max_connections`, or a pooler such as PgBouncer is required.
- No run failed a request at 256 connections: the request limit queues instead, so overload shows as lower delivered rate and
  p95 above 2 s, not as errors.
- The Linux server scales linearly (16, 32, 64, 128 connections deliver 97-98% of the offered rate) and then runs out of
  CPU, not of anything else: the load generator used 16% of its cap, the database cache hit rate stayed at 98.6-98.9%
  and no connection pool was exhausted. About 17 ms of backend CPU per request (322% CPU for 188 req/s), so a worker
  serves roughly 45-55 requests a second per core on this mix.
- Planning rule from these numbers: usable requests per second is about 50 times the number of workers (one core
  each); divide by how often a person makes a request (5-10 s) to get active people.

**Writes spread over ten projects** (Linux server, 6 workers, 6 backend cores, 3 database cores; 256 / 384 / 512 connections):
delivered 220 / 237 / 230 req/s with **no failed request at any level**, backend CPU 480-508% of 600%, database CPU 237% on
average and 314% at peak against its 300% cap. The counter-lock wait fell from 1,149 ms to 12.7 ms on average (the create queue of
a single project, O11, is gone), and the ceiling stayed at about 235 req/s because the **database CPU is now the limit**,
with the backend close behind. For sizing, count the database's cores as well: about 26 req/s per core of the whole stack
(6 + 3 cores) here, against 34 for four workers (4 + 2 cores); the database share grows with the stack.

**After F12** (same command): delivered 200 / 250 / 241 req/s at 256 / 384 / 512 connections, no failures, backend CPU 414-539%,
database CPU 227% mean and 312% peak. The total-count statement left the slow list (it was 54 s of database time), yet the
ceiling stayed at about 250 req/s: the database is still at its cap and the list page itself (9.6 ms, 73 s) and the
activity timeline's three audit queries (8-11 ms each, 63 s, sequential scans) now lead the database time. F13 indexes the
audit trail; the remaining list cost is O12.

**After F13** (the audit indexes; same command): delivered 231 / 237 / 242 req/s at 256 / 384 / 512 connections, no failures. The
activity timeline's audit statements now use a bitmap index scan and take 2.9-3.6 ms instead of 8-11 ms (about 63 s of database time
over the run down to about 16 s). The ceiling did not move because **both halves of the stack are now at their CPU caps**:
the backend peaks at 615% of its 600% (436% on average) and the database at 310% of its 300% (217% on average). That is what
a CPU-bound, balanced stack looks like. At this mix a request costs about 27 ms of CPU, 18 ms in the backend and 9 ms in the
database, so the stack serves about 27 req/s per core of its 9 cores (about 240 req/s, 1,200-2,400 active people). More
throughput now needs more cores, in the same two-to-one split, or a cheaper request (O12); the 97-connection limit
(91 held) is the wall for adding workers.

**Same climb at T3** (ten projects of 5,000 requirements, 50,000 in all; 6 workers, 6 + 3 cores): delivered 142 and 149 req/s at
256 and 384 connections (about 40% below T2's 240), no failed request, p95 3.2-3.8 s, about 700-1,500 active people. The backend
was not at its cap (282% average) and the database was (247% average, 312% peak), and **the buffer cache hit rate fell to 73%** with
the default `shared_buffers` of 128 MB against a 335 MB database. The page-of-50 statement averaged 212 ms (9 ms at T2) and
read 3,445 blocks per call. So the capacity ceiling does depend on project size at this scale, through the database: its
working set no longer fits `shared_buffers`, and the default ordering reads the whole project for each page (below).

**Why the page costs more at T3, tested.** The page query joins the 5,000 requirements to their current versions, and the planner
scans all 50,000 current versions of the database's ten projects to do it (8,852 buffers, 34 ms warm on a replica of this
data). A partial index on current versions (`requirement_id WHERE valid_to IS NULL`) did **not** change the plan or the time (45 ms
either way): probing 5,000 times costs about as much as scanning 50,000 rows, and the default order needs every row of the
project to sort. The cost per page is therefore linear in the project's size by construction, and in cache misses once the
database outgrows `shared_buffers`. The next experiment is the buffer size, not an index.

**The same T3 climb with `shared_buffers` 512 MB and `work_mem` 16 MB:** the buffer cache hit rate went from 73% to 99.99%
and the page query read no blocks from outside the cache (11.4 million before); that statement fell from 212 ms to 117 ms.
Delivery rose only from 142 / 149 to 154 / 159 req/s at 256 / 384 connections (about 8%), with no failures and the database
still at its CPU cap (244% average, 316% peak). The climb stopped at 384 because it delivered under half the offered rate, so
512 is skipped by design. The buffer size is worth setting (the cache misses were real cost and the hit rate is now
healthy), but it is not the lever for throughput: at 5,000 requirements per project the page statement is the wall, and its
cost is the default ordering reading the whole project for every page.

## Other record types and the links between them (Linux server, commit 8b8a5161, 2026-10-27)

Four runs on the shared Linux server (`linux-server`, 4 workers; 6 for the climb), dataset v3 with every registered type and a
1,000-link hub per type pair. All publishable, none aborted, no request failed. T2 is 1,000 requirements per project (105,505
rows, 65 MiB), T3 5,000 (444,337 rows, 205 MiB). Means are over three repeats at one simulated user; each request class has
only 2-50 samples per tier, so p95 is noisy and the means are the fair number.

| Request | T2 mean | T3 mean | Budget | Reading |
|---------|---------|---------|--------|---------|
| Another type's unpaged list (15 types) | 15-135 ms | 22-477 ms | 1 s | Within budget at T3. Grows with the data (x1.5 to x10 for 5x the records); the risk list (3,000 rows, 477 ms) and pain points (265 ms) are the largest |
| A record, its comments | 12-18 ms | 16-22 ms | 300 ms | Flat |
| Link graph, depth 2 from a 1,000-link hub | 151 ms | 188 ms | 1 s | Flat in project size, as hoped |
| Link graph, depth 3 from a hub | 208 ms | 164 ms | 1 s | Flat |
| Activity timeline (hub) | 65 ms | 71 ms | 300 ms | Flat (F17) |
| Link candidates / browse | 30-48 ms | 80-282 ms | 1 s | Grow with the size of the searched type (x2 to x8); worst: decision browse 282 ms, risk 264 ms at T3 |
| Search (all types in a project; every project) | 96 / 99 ms | 144 / 141 ms | 1 s | x1.4 for 5x the data |
| One type's CSV export / import preview | 30-170 / 50-480 ms | | 30 s | Seconds at most |
| Project bundle export (T2, ~6,000 records; the later, larger dataset is under "A governance policy in force") | 4.2 s | | 30 s | Within budget |
| Organisation bundle export, one T2 project / 31 T1 projects | 4.5 s / 14.6 s | | 30 s | Within budget; was 215 s before F16 |

| Capacity (6 workers, ten projects, T2, 4 + 10 pool) | Delivered | p95 | Backend CPU |
|-----------|-----------|-----|-------------|
| `capacity`, 256 connections | 157 req/s (61%) | 2.6 s | 548% of 600% |
| `capacity`, 384 connections | 161 req/s (42%) | 3.9 s | 548% |
| `capacity_mixed`, 256 connections | 122 req/s (48%) | 3.3 s | 572% |

Reading: the stack saturates near 160 req/s with this dataset, against about 240 in the earlier recipe on a much smaller one;
the mixed workload (other types and link reads in the mix) delivers 22% less than the plain one. Nothing failed: it saturates
by queueing. Worker memory stays under 640 MiB private (idle 417), peaking in the bundle exports (640 MiB); the bundle exports
spilled about 500 MiB of temporary files each (`work_mem` 4 MB, O20). The cache hit rate was 92% in `capacity` and 88% in
`capacity_mixed` (`shared_buffers` 128 MB; O13 found 512 MB lifts it above 99%). The run found F20.

### Second server run (commit a9014996) against the first (8b8a5161)

The same four profiles after F20. Nothing else changed measurably: lists, records, comments, link graph, candidates, browse, search and the exports are within noise of the first run (single-user means), as expected since F20 does not touch them. Capacity is the change.

| Capacity (6 workers, ten projects, T2) | 256 connections | 384 | 512 | CPU |
|---|---|---|---|---|
| `capacity` before | 157 req/s, p95 2.6 s | 161, 3.9 s | | 548% of 600% |
| `capacity` after | **225 req/s, p95 1.7 s** | 231, 2.6 s | 237, 2.9 s | 502-546% |
| `capacity_mixed` before | 122 req/s, p95 3.3 s | | | 572% |
| `capacity_mixed` after | **150 req/s, p95 2.8 s** | 148, 4.1 s | | 570% |

Neither run has a level that meets the 1 s p95 budget, because the lowest level run (256 connections) is already past the knee; a lower level (for example 128 or 192, `--capacity-users`) is needed to name a usable capacity, which is a Phase 5 measurement. What limits it now, from `pgstat.csv`: the page-of-50 requirement list (80 s of database time in `capacity`, 10.5 ms a call: O12), the project counter lock (37 s: O11), the dashboard's status count (19 s), and in `capacity_mixed` a cache hit rate of 96% (`shared_buffers` 128 MB: O13). Failures: none.

## Traceability and governance (Docker Desktop on a developer Mac, 6 GiB cap, 4 workers, 2026-11-30)

The scenarios are listed in [perf/README.md](../perf/README.md#traceability-and-governance). One repeat, 1-2 users, so
latencies are indicative; statement counts are exact. "First" is the first completed measurement, taken after the module
availability memo and the ids-only baseline read, so the improvement over untuned code is larger still.

| Request, p50 | First, 1,000 | 100 | 1,000 | 5,000 | 20,000 | Budget |
|--------------|--------------|-----|-------|-------|--------|--------|
| A record's traceability status | 100 ms | 64 ms | 65 ms | 74 ms | - | 300 ms |
| List page: statuses of 50 records | 250 ms | 96 ms | 87 ms | 130 ms | 320 ms | 300 ms |
| List page: link columns of 50 records | 570 ms | 220 ms | 260 ms | 240 ms | - | 300 ms |
| Status of a whole type (API, files) | 4.4 s | - | 0.56 s | 2.8 s | - | 1 s to 1,000 |
| Record status table, first page of 100 | (whole type) | - | 0.17 s | 0.39 s | - | 1 s |
| Record status filtered by status | (whole type) | - | 0.52 s | 3.0 s | - | 30 s |
| Orphan filter, a page | 2.6 s | 0.1 s | 0.51 s | 2.6 s | 18 s | 1 s to 1,000 |
| Matrix page, three levels | 4.6 s | 0.2 s | 1.5 s | 4.9 s | 21 s | 30 s |
| Coverage (before: one request; after: the two parts together) | 16.9 s | 0.7 s | 4.3 s | 22 s | 88 s | 30 s |
| Baseline check preview | 2.3 s | 0.2 s | 1.6 s | 5.2 s | 22 s | 30 s |
| Governance health on demand, every check on | 7.3 s | 0.4 s | 1.7 s | 9.3 s | 41 s | advised to 4,000 records |
| Governance health snapshot read | 120 ms | 83 ms | 86 ms | 77 ms | - | 300 ms |
| Approve a record the checks judge | 120 ms | 120 ms | 90 ms | 50 ms | - | 300 ms |

| Records in a project (all types) | 800 | 7,700 | 38,000 |
|----------------------------------|-----|-------|--------|
| Health on demand with every check | 0.4 s | 1.7 s | 9.3 s |

A parent over 31 projects (3 levels, 5 children each), before and after the nested fixes (F31, F33, F34):

| Request, p50 | 31 x 100 | 31 x 1,000 before | 31 x 1,000 after | Budget |
|--------------|----------|-------------------|------------------|--------|
| A record's status | 63 ms | 170 ms | 210 ms | 300 ms |
| List page: link columns of 50 records | 0.44 s | 0.9 s | 0.52 s | 300 ms |
| Record status table, first page | 0.85 s | 21 s (the whole type) | 1.9 s | 1 s |
| Record status filtered by status | 2.5 s | 21 s | 18 s | 30 s |
| Coverage, record types and matrices | 0.9 s + 1.1 s | 5.6 s + 10 s | 4.2 s + 7 s | 30 s |
| Matrix page, three levels | 5 s | 58 s | 48 s | 30 s |

31 projects of 5,000 requirements were not measured: the dataset does not fit this host.

```mermaid
flowchart LR
    A["Rule, matrix column,<br/>coverage type, check kind"] --> M["memoised read<br/>(one request)"]
    M --> L["a record's links, read once<br/>as plain rows"]
    M --> S["a record's summary,<br/>columns only, once"]
    M --> P["modules, rights, chain,<br/>policy, once"]
```

## A governance policy in force, and two organisations on one server (Docker Desktop on a developer Mac, 6 GiB cap, 4 workers, 2026-12-28)

`perf/run_governance.sh mac-after`: the same records with no policy, with the product traceability policy (11 rules) and with
that policy grown to 100 rules. "Before" is commit 954c54d2 with the measuring tools only. One or two repeats and 1-2 users, so
latencies are indicative; statement counts are exact. Median times; the tier's records are 1,000 (T2) or 5,000 (T3) requirements
with the other types in proportion.

| Request | No policy, before | 11 rules, before | 100 rules, before | No policy, after | 11 rules, after | 100 rules, after | Budget |
|---------|------|------|------|------|------|------|------|
| Health with every check, T2 | 2.2 s | 3.6 s | 2.9 s | 1.0 s | 1.3 s | 1.3 s | 1 s (over) |
| Health with every check, T3 | 18 s | 24 s | 25 s | 6.1 s | 8.4 s | 6.8 s | none at T3 |
| Orphan filter, a page, T2 | 0.48 s | 1.4 s | 0.66 s | 0.21 s | 0.24 s | 0.27 s | 1 s |
| Orphan filter, a page, T3 | 3.0 s | 5.6 s | 5.2 s | 0.81 s | 1.2 s | 0.99 s | none at T3 |
| Link a decision to a requirement, T3 | 140 ms | 210 ms | 230 ms | 110 ms | 120 ms | 89 ms | 300 ms |
| Approve a decision whose rules are met, T2 | 120 ms | 210 ms | 210 ms | 120 ms | 230 ms | 200 ms | 300 ms |
| Resolve an open question with its rule check, T2 | 57 ms | 90 ms | 94 ms | 54 ms | 82 ms | 87 ms | 300 ms |
| Statuses of a 50-record page, T2 | 97 ms | 290 ms | 170 ms | 95 ms | 120 ms | 210 ms | 300 ms |
| Policy file: apply a new one, T3 | - | 0.26 s | 1.4 s | - | 0.38 s | 1.3 s | 30 s |
| Page panels of a 1,000-link requirement, T2 | 340 ms | 420 ms | 440 ms | 270 ms | 390 ms | 370 ms | 300 ms (over) |

- Going from 11 to 100 rules costs nothing measurable on a write; both run the same statements for a link (50 at most) and
  within one or two for an approval (`test_policy_statement_counts.py`).
- Ten projects with the policy on three of them: a link 110 ms (120 without), an approval 260 ms (150), health 1.4 s (1.2).
- A parent over 30 nested projects of 100 requirements: a matrix page 4.7 s and coverage 1.1 to 1.6 s (30 s budget).

| Export | T2 before | T2 after | T2 after, 11 rules | T3 before | T3 after | T3 after, 11 rules | Budget |
|--------|------|------|------|------|------|------|------|
| Project bundle | 30 s | 15 s | 15 s | 105 s, 1 of 6 failed | 66 s, none failed | 67 s | 30 s (over at T3) |
| Organisation bundle | 29 s | 15 s | 16 s | 2 of 2 failed | 66 to 74 s | 71 s | 30 s (over at T3) |
| Statements, project bundle | 5,167 | 635 | - | 18,938 | 667 | - | flat |

**Two organisations.** Capacity is the same for one organisation of ten projects and for two organisations: 16 requests a second
delivered in full (about 80 to 160 active people), and past it at 32, with no failure. The people of one organisation, four
requests a second:

| The other organisation | Mean response | Against alone |
|------------------------|---------------|---------------|
| Idle | 121 ms | |
| As busy | 189 ms | x1.6 |
| Exporting without pause, four people | 778 ms | x6.4 |

Every request for a project of the other organisation was refused. Data is separate; processor time is not: an export occupies
one worker for its whole length, and nothing reserves a share for each organisation (O31).

### The same runs on a Linux server (commit 2ed9af31, 2026-12-28)

`perf/run_governance.sh linux-server --max-cpus 6`: 16-core AMD host with hard disks, shared with other programs, native Docker.
The stack had 6 cores as on the Mac, but 7.6 GiB of memory instead of 6 (backend 4.4 GiB instead of 3.5). Two repeats
throughout; the Mac read runs had one. No request failed. The columns compare whole hosts, so the difference is not
attributable to the processor, the disk or Docker Desktop separately.

| Request, median | Mac, 11 rules | Linux, no policy | Linux, 11 rules | Linux, 100 rules | Budget |
|---------|------|------|------|------|------|
| Health with every check, T2 | 1.3 s | 0.42 s | 0.53 s | 0.53 s | 1 s |
| Health with every check, T3 | 8.4 s | 3.3 s | 3.7 s | 3.7 s | none at T3 |
| Orphan filter, a page, T3 | 1.2 s | 0.36 s | 0.35 s | 0.34 s | none at T3 |
| Link a decision to a requirement, T3 | 120 ms | 38 ms | 38 ms | 39 ms | 300 ms |
| Approve a decision whose rules are met, T2 | 230 ms | 51 ms | 79 ms | 83 ms | 300 ms |
| Statuses of a 50-record page, T2 | 120 ms | 39 ms | 54 ms | 58 ms | 300 ms |
| Page panels of a 1,000-link requirement, T2 | 390 ms | 95 ms | 99 ms | 99 ms | 300 ms |
| Policy file: apply a new one, T3 | 0.38 s | - | 0.11 s | 0.53 s | 30 s |
| Project bundle, T2 / T3 | 15 s / 67 s | 7.4 s / 34 s | 7.5 s / 34 s | - | 30 s (over at T3) |
| Organisation bundle, T2 / T3 | 16 s / 71 s | 7.7 s / 34 s | 7.9 s / 34 s | - | 30 s (over at T3) |

- Most requests take 2.2 to 3 times less time than on the Mac. The policy costs about 30 ms on an approval on this host.
- A parent over 30 nested projects: a matrix page 2.1 s, coverage 0.4 to 0.5 s.

| Capacity, ten projects at T2 | 16 requests/s | 32 | 64 |
|---|---|---|---|
| Mac, one / two organisations: delivered | 98% / 100% | 73% / 76% | 36% / 31% |
| Linux, one / two organisations: delivered | 96% / 100% | 100% / 100% | 101% / 101% |
| Linux, mean response | 111 / 141 ms | 170 / 306 ms | 165 / 236 ms |
| Linux, backend processor use (limit 300%) | 41% / 47% | 87% / 95% | 160% / 179% |

64 requests a second was the highest level run and the server was not full, so this host's limit is not known.

| The other organisation | Mac, mean | Linux, mean | Linux, against alone |
|------------------------|------|------|------|
| Idle | 121 ms | 37 ms | |
| As busy | 189 ms | 74 ms | x2.0 |
| Exporting without pause, four people | 778 ms | 304 ms | x8.2 |

**Memory.** In run 5 the backend reached its 4.4 GiB limit during the organisation export at T3 and a process in it was killed;
no recorded request failed. A worker rises from about 550 MiB to 1,340 to 1,430 MiB with its first T3 export and keeps it, so
four workers that have each served one need more than that limit. This is the known behaviour behind the 5 GiB advised for
four workers at 5,000 requirements. A faster server does not change it.

## Write paths: creating records and moving them through their states (Docker Desktop on a developer Mac, 2026-12-05 and 06)

"Before" is commit 9661376c; "after" is the change made on it. Perf runs use two workers and a 6 GiB cap, with the
`write_steps` and `edit` scenarios ([perf/README.md](../perf/README.md)), three repeats at T2 and two at T3. Single-process
figures call the application inside the test client, 16 records a type, with lookup reuse off and on in the same code.
Statement counts are exact; latencies are indicative.

```mermaid
flowchart LR
    C["Client<br/>one call per step"] --> R["Write request"]
    R --> L["Lookups: roles, modules,<br/>lifecycle, vocabularies<br/>(read once, F35)"]
    R --> W["Record, version, audit,<br/>notification rows"]
    W --> K["Commit"]
    K --> A["Response"]
    A --> M["Notification email<br/>(background, F36)"]
```

### Where the time went

| Cause | Measured |
|-------|----------|
| The same lookup rows read many times in one request (F35) | One decision approval ran 120 statements and read its project row 34 times |
| Time split | Application time (building and mapping statements) is about the same as database time: for a decision approval 68 ms against 75 ms |
| Notification email sent inside the request, before the commit (F36) | A change request submission notifying five people: 312 ms with a working relay, 2.3 s with a slow one, 300 s with an unreachable one, with the request's row locks held |
| The seed's client: a new HTTP client for every call (F37) | A health request 13.7 ms, against 4.7 ms on a reused client (from inside the backend container) |
| Several calls per decision | Create, tag, propose, submit and approve are five requests, each authenticating and authorising again (O26) |

Single-process medians, lookup reuse off then on:

| Step | Statements | Database ms | Application ms | Wall ms |
|------|------------|-------------|----------------|---------|
| Decision create | 32 to 31 | 22.5 to 21.8 | 30.2 to 30.5 | 52.7 to 52.1 |
| Decision tags | 58 to 43 | 39.7 to 30.1 | 42.9 to 37.3 | 82.6 to 67.0 |
| Decision propose | 54 to 36 | 34.1 to 25.4 | 36.2 to 34.2 | 70.2 to 59.7 |
| Decision submit for review | 54 to 36 | 34.7 to 25.2 | 36.6 to 34.5 | 71.1 to 60.1 |
| Decision approve | 120 to 65 | 74.6 to 45.2 | 67.6 to 58.3 | 142.8 to 103.6 |
| Requirement create | 43 to 36 | 31.4 to 26.3 | 38.0 to 32.8 | 69.4 to 59.1 |
| Requirement tags | 52 to 38 | 36.6 to 27.6 | 41.2 to 35.1 | 77.3 to 62.8 |

Where a request repeats nothing, keeping and checking the lookups costs 0.3 to 1.8 ms (1 to 5%).

### Under load (T2 and T3)

Statements per request at T2 (T3 is within one statement), and p50 in ms, before to after. No request failed in either run.

| Step | Statements | T2, 1 user | T3, 1 user | T2, 4 users | T3, 4 users |
|------|------------|------------|------------|-------------|-------------|
| Decision create | 32 to 31 | 52 to 53 | 52 to 53 | 81 to 91 | 83 to 114 |
| Decision tags | 56 to 41 | 78 to 66 | 75 to 66 | 130 to 110 | 125 to 135 |
| Decision propose | 54 to 36 | 64 to 56 | 62 to 54 | 120 to 92 | 104 to 120 |
| Decision submit for review | 54 to 36 | 63 to 57 | 62 to 56 | 130 to 91 | 102 to 114 |
| Decision approve | 120 to 65 | 120 to 97 | 120 to 96 | 250 to 150 | 190 to 170 |
| Requirement create | 43 to 36 | 76 to 63 | 73 to 66 | 130 to 110 | 140 to 120 |
| Requirement edit | 44 to 37 | 66 to 59 | 65 to 60 | 110 to 95 | 125 to 115 |
| Requirement approve | 114 to 64 | 120 to 88 | 120 to 91 | 200 to 150 | 190 to 175 |
| Requirement complete | 21 to 21 | 31 to 33 | 32 to 33 | 49 to 54 | 51 to 60 |
| Requirement comment | 24 to 24 | 43 to 45 | 43 to 44 | 74 to 72 | 105 to 84 |
| Change request create | 39 to 33 | 65 to 54 | 64 to 54 | 95 to 86 | 110 to 102 |
| Change request submit | 93 to 61 | 120 to 95 | 120 to 94 | 210 to 150 | 195 to 190 |
| Change request decide | 198 to 102 | 210 to 140 | 200 to 140 | 420 to 230 | 325 to 285 |

With one user, every step that repeats lookups is 9 to 33% faster at both tiers, and the steps with nothing to reuse move
by 2 to 6% (1 to 2 ms). With four users at T2 the same steps gain up to 45%. **At T3 with four users the result is mixed**
(-27% to +37% over two repeats, in both directions on steps with fewer statements), so no latency claim is made there (O27).

### Notification email

A change request submission notifying five people, median wall time:

| Mail relay | Before | After |
|------------|--------|-------|
| Working (local catcher) | 312 ms | 117 ms |
| Slow (0.2 s greeting and 0.2 s acceptance) | 2.3 s | 94 ms |
| Refusing the connection | 178 ms | 98 ms |
| Unreachable | 300 s | 115 ms |
| Delivery disabled | 143 ms | 98 ms |

### Every record type

Statements, then wall ms (single process, 8 records each way), lookup reuse off to on. Import is per created row.

| Type | Create | Tags | A state or edit step | Import, per row |
|------|--------|------|----------------------|-----------------|
| architecture_connection | 93 to 67; 125 to 102 | 60 to 44; 90 to 73 | status: 102 to 63; 127 to 95 | 38 to 20; 46 to 25 |
| architecture_diagram | 79 to 55; 106 to 82 | 60 to 44; 86 to 71 | status: 100 to 61; 125 to 90 | - |
| architecture_element | 99 to 71; 133 to 104 | 62 to 45; 87 to 70 | status: 105 to 66; 130 to 98 | 31 to 13; 34 to 16 |
| architecture_state | - | 63 to 46; 92 to 73 | - | - |
| architecture_state_machine_diagram | 77 to 53; 104 to 80 | 62 to 45; 88 to 74 | status: 101 to 62; 126 to 93 | - |
| change_request | 40 to 33; 68 to 55 | 53 to 39; 78 to 68 | decide: 177 to 91; 205 to 136 | - |
| compliance_evidence | 29 to 28; 50 to 49 | 57 to 42; 82 to 66 | revalidate: 24 to 23; 43 to 45 | 20 to 10; 23 to 12 |
| decision | 32 to 31; 54 to 53 | 58 to 43; 82 to 68 | approve: 121 to 66; 142 to 104 | 22 to 10; 27 to 13 |
| engagement | 44 to 36; 70 to 60 | 57 to 42; 85 to 67 | - | 22 to 12; 25 to 15 |
| enhancement_request | 124 to 98; 155 to 139 | 60 to 44; 87 to 73 | transition: 133 to 93; 172 to 132 | 59 to 23; 65 to 30 |
| guiding_principle | 34 to 32; 55 to 54 | 60 to 44; 84 to 69 | approve: 115 to 62; 134 to 91 | 21 to 11; 23 to 13 |
| open_question | 32 to 30; 53 to 50 | 60 to 44; 84 to 70 | investigate: 63 to 37; 85 to 61 | 20 to 10; 22 to 11 |
| pain_point | 45 to 35; 71 to 57 | 61 to 45; 87 to 73 | accept: 112 to 50; 133 to 80 | 24 to 12; 29 to 14 |
| persona | 47 to 38; 74 to 61 | 63 to 46; 89 to 74 | activate: 73 to 49; 98 to 74 | 22 to 11; 27 to 14 |
| requirement | 69 to 58; 98 to 87 | 53 to 39; 80 to 64 | approve: 114 to 64; 146 to 94 | 42 to 24; 47 to 30 |
| requirement_action | 33 to 26; 55 to 47 | 52 to 38; 76 to 63 | update: 28 to 21; 54 to 43 | 20 to 11; 23 to 12 |
| research_finding | 46 to 36; 69 to 58 | 58 to 43; 79 to 68 | - | 27 to 14; 29 to 16 |
| risk | 79 to 62; 100 to 93 | 61 to 45; 89 to 74 | transition: 117 to 78; 150 to 111 | 22 to 12; 48 to 15 |
| stakeholder | 50 to 41; 73 to 63 | 63 to 46; 86 to 73 | activate: 72 to 48; 96 to 74 | - |
| stakeholder_group | 45 to 36; 73 to 61 | 58 to 42; 82 to 67 | - | 22 to 12; 25 to 14 |
| stakeholder_need | 41 to 32; 68 to 56 | 60 to 44; 84 to 68 | activate: 68 to 44; 90 to 67 | 21 to 11; 24 to 13 |
| strategy | 34 to 32; 55 to 54 | 60 to 44; 84 to 71 | approve: 115 to 62; 135 to 92 | 21 to 11; 24 to 13 |
| traceability_exception | 228 to 84; 263 to 124 | 63 to 46; 86 to 69 | approve: 310 to 113; 355 to 167 | 104 to 12; 108 to 17 |
| compliance_requirement | 15 to 15; 28 to 29 | - | - | - |
| compliance_required_action_assessment | - | - | update and complete: 24 to 23 statements | - |
| project_compliance_requirement | - | - | assessment update: 62 to 45; 82 to 71 | - |

A Strategy's create, tag and state moves include the reads of its type (the type row, a project's hidden types and the code prefix), which is why its write ceilings (38 create, 44 tags, 47 to 69 per move) are above the other approval types'; its Future state type adds no further statements, since a Future state is a Strategy.

On every linkable type, adding a link falls from 58-69 to 43-51 statements and 85-103 to 69-84 ms. Adding a comment is
unchanged on most types (23 to 31 statements) and falls from 50-60 to 37-39 on architecture types and traceability
exceptions.

| Left unchanged | Reason |
|----------------|--------|
| Create of a decision, strategy, future state, guiding principle, open question and compliance evidence; compliance requirement and compliance required action (17 to 17 statements) | Each lookup is already read once: what remains is the record's own rows, its number, and the audit event |
| Requirement complete, compliance evidence revalidation, most comments | Single reads, nothing repeated |
| No create figure: architecture state | A state is drawn in its diagram's editor and has no create endpoint of its own |
| No import figure: diagrams, states, change requests | Not importable |
| No import figure: stakeholder | The export omits the personal-data name column, so its own file cannot create a record |

### Memory

Each write request keeps at most `LOOKUP_CACHE_MAX_ENTRIES` results (128) holding at most `LOOKUP_CACHE_MAX_ROWS` rows
(500), released when its transaction ends; `0` entries switches reuse off. A decision approval keeps at most 33 results of
13 rows, about 160 KB; 128 single-row results are about 0.65 MB; the ceiling is about 1.5 MB a request, or about 23 MB a
worker with 15 requests in flight. Peak private memory per worker in the write runs was not higher after (T2 566 to
546 MiB, T3 558 to 540 MiB).

### Demonstration seed

| Run of `seed_demo_data.py` on the local stack | Time |
|-----------------------------------------------|------|
| Before | 709 s |
| After, everything | 462 s (-35%) |
| After, `--for-testing` (what the browser tests and documentation screenshots use) | 79 s (-89%) |

## Closed

| # | Symptom | Cause | Fix | Before to after (T2, 1,000 requirements) | Guard |
|---|---------|-------|-----|------------------------------------------|-------|
| F1 | A "page of 50" request cost as much as the whole project: 1.3 s at 5,000 requirements and 5.2 s at 20,000 (p95) | The list loaded and serialised every requirement, then sliced. Once the per-row lookups were paged, the remaining cost was reading all 19,031 rows: 59% of CPU, nearly all of it psycopg2 turning six UUID columns per row into Python objects, plus building a mapped entity per row | The database applies every filter, the order (component, category, manual; or one column, `COLLATE "C"` to match Python's order) and the page; one UUID column per row; the full records, versions, people, tags and counts are loaded for the returned page only. A keyword filter (tag names) still narrows in Python; a scope widened over related projects still reads each project whole to order them together | Rows read per request (1,000 requirements): versions 946 to 50, tags 1,151 to 61, comment counts 672 to 36. p95 at 20,000: page of 50 5.2 s to 0.75 s (same as at 5,000, so flat in project size); status + sort 5.4 s to 0.63 s; text search 5.7 s to 0.68 s; has comments 6.3 s to 0.30 s | `test_requirements_page_cost_does_not_grow_with_the_project` (versions and records read), `test_requirements_sorted_page_matches_the_full_sorted_list`, `test_requirements_list_filters_and_default_order_are_unchanged`, `test_requirements_sql_filters_and_sort_match_what_python_would_return` (accents, punctuation, every sort column) |
| F2 | Project overview ran 282 statements | A module-availability lookup (5 statements) repeated for each of about 20 record types; counts read every requirement id back and sent them in `IN (...)` lists | Module state read once per module for the request; counts and stage progress are database aggregates | Statements per request 282 to 96 (flat in the data) | `test_project_metrics_query_count_does_not_grow_with_the_project` |
| F3 | A record's link list ran 57 statements at 100 requirements and 170 at 1,000 | Two lookups per link (the other record and its current version) | Link types, other records and their names loaded once for the whole list | Statements 57 / 170 to 16 / 16 | `test_requirement_links_query_count_does_not_grow_with_the_link_count` |
| F4 | Every requirement list counted comments with a sequential scan | No index on the comment target | Migration 0107 adds an index on the comment target (now `ix_record_comments_record` on `record_comments`) | Planner cost 1,856 to 454; no measurable time change at 1,100 comments | `test_record_comment_index.py` |
| F5 | Found by a full run on a Linux server (T3-sized project): project export ran one `SELECT email` per requirement (4,363), the requirements report one version and one tag query per requirement (1,777 and more), and a record import update four structure queries and two person lookups per row (3,554) | Per-row lookups of a person, a version, a tag list and the type's structure | Export reads each person or group once (`principal_to_bundle` memoised for the request); the report reads versions and tags in one statement each; the import finds the named records and prepares them once for the whole file | 40 requirements: export 106 to 67 statements, report 99 to 21, record import 399 to 126 (the remaining 40 are one lookup per named record) | `test_export_report_and_record_import_statements_do_not_grow_with_the_requirements` |
| F6 | A comment thread cost three statements per comment (reaction count, my reaction, attachments) | `comment_to_out` queried per comment | `comments_to_out` reads authors, reaction counts, my reactions and attachments in one statement each; the requirement, action and change request lists use it | Statements for a thread of 12: flat with the thread length | `test_requirement_comments_statements_do_not_grow_with_the_thread` |
| F7 | Creating a requirement took 30-45 ms up to 1,000 requirements and 430-570 ms at 5,000 and 20,000, on all three hosts (Pi: 1.1-3.3 s). **Verified on the Linux server: 440 to 34 ms at 5,000 and 533 to 39 ms at 20,000 (p95, one user)** | Numbering the new record read every id of the project back to count them (20,424 rows per create) | The count is `COUNT(*)` in the database (also in the change request approval path) | Rows read per create: project size to 0 | `test_creating_a_requirement_does_not_read_the_projects_requirement_ids` |
| F8 | Project import ran about 14 statements per requirement (115-186 s at 20,000) | Each record re-read the organisation role of the importer and the tag list of the project (3 statements plus 2 parent-project lookups) | An import reads each organisation role once and each scope's tag list once, adding to the list the tags it creates | 576 statements for 40 requirements to under 9 per requirement. **Verified on the Linux server: import 33 s to 22 s at 5,000 and 115 s to 80 s at 20,000 (still over the 30 s heavy budget at 20,000: O6)** | `test_project_import_statements_per_requirement_stay_small` |
| F9 | `analyse.py` reported 12 workers for a 4-worker backend and a total above the container's cap | `processes.csv` has one snapshot per user level with the same scenario and repeat, and they were merged | Snapshots are told apart by a repeated process index | Linux T4: 4 workers x 1,043 MiB private, 4.2 GiB total | `test_worker_memory_tells_snapshots_at_different_user_levels_apart` |
| F10 | **A worker stalled completely under load.** With one worker, 96 simulated connections completed no request in 55 s (the backend 9% busy, all 15 connections `idle in transaction`, then `QueuePool limit ... connection timed out`) | A request takes a database connection in its first dependency and keeps it until its handler and session cleanup have run, and each step needs a thread from a pool of 40. With more requests in flight than connections, every thread waits for a connection held by a request that is waiting for a thread, until the pool's 30 s timeout, and new requests refill it | Each worker admits at most as many requests as it has connections (`MAX_CONCURRENT_REQUESTS`, default 15); the rest wait in the event loop and get `503` + `Retry-After` after `REQUEST_QUEUE_TIMEOUT_SECONDS` (30); `/health`, `/metrics` and WebSockets are exempt; `requests_shed_total` counts refusals | 96 people: 0 requests completed to 22% of the offered rate delivered, 0 failures; 192 people: 12%, 0 failures (graceful saturation, 1 worker on a Mac) | `tests/test_concurrency_limit.py` (ceiling, queue, timeout, exemptions, slot freed on failure, default equals pool capacity) |
| F11 | **Writers queued behind one lock, capping six workers at about 240 req/s with the CPU 25% idle.** At 256, 384 and 512 connections the stack delivered 224, 220 and 237 req/s (flat), backend CPU 379% of 600%, and the statement `SELECT projects.id ... FOR UPDATE` (taken by every create to number the record) averaged 897 ms; the audit insert averaged 39 ms and 76 connections sat idle in a transaction | The lock was `FOR UPDATE`, which also conflicts with the `KEY SHARE` lock that every foreign-key check on `projects` takes, so while one request held it every other insert for the project (audit events, comments, versions) waited too: the lock was a project-wide write lock | The serialising locks (`lock_project_for_update`, `lock_organization_for_update`, `lock_row_for_update`, and the organisation lock in `services.codes`) are `FOR NO KEY UPDATE`: still exclusive between lockers, so numbering and the last-manager guards are as safe as before, but they no longer block foreign-key checks | Measured on the Linux server (six workers, 256-512 connections): the audit insert fell from 39 ms mean (255 s in total over the run) to below the top-15 list, so writes are no longer queued behind the lock. The ceiling barely moved (peak 242 to 257 req/s) because the remaining wait is creators queuing on each other for the counter (see O11) | `tests/test_lock_levels.py` (an insert referencing the project proceeds while the lock is held; a second lock waits; the test fails with `FOR UPDATE`) |
| F12 | The page-of-50 list cost two heavy statements per request at 1,000 requirements: the page (8.9 ms) and the total count (7.1 ms), 122 s of database time over the ten-project run and the largest single share | The total was counted through the same joins as the page (versions, components, categories), though only the page needs them, and it was counted even when the rows already said how many there were | The total is counted from the requirement table alone unless a filter reads the version (status, stage, text), and not counted at all when the page is short or the list is unpaged | Statement time to be re-measured on the Linux server | `test_requirements_total_count_is_right_for_every_page_shape` (first, full, short last, past-the-end, unpaged, filtered) |
| F13 | A record's activity timeline ran three sequential scans of `audit_events`, 8-11 ms each, about 63 s of database time over a capacity run, growing with the trail (the table had no index besides its key, and it gains a row with every write) | No index on the columns the timeline, the project change feed and the `SET NULL` of a deleted project filter on | Migration 0108: `ix_audit_events_entity (entity_type, entity_id)` and `ix_audit_events_project_type (project_id, entity_type, created_at)` | Verified on the Linux server: planner scan sequential to bitmap index scan; per call 8-11 ms to 2.9-3.6 ms; about 63 s to 16 s of database time over a capacity run | `test_audit_event_indexes.py` (both indexes exist and the planner uses each for its filter) |
| F14 | **A module record's comment thread cost one statement per comment** for eleven types (decision, future state, open question, engagement, guiding principle, pain point, persona, risk, stakeholder, need, strategy): 20 to 24 statements for the thread of a record as its comments went from 2 to 6 | The author and the attachments were looked up for each comment (the shape F6 fixed for requirements, actions and change requests) | `services.module_attachments.comments_out` reads the authors and the attachments of a whole thread in two statements; the shared kit, the Context & Strategy routers and the Decision router all use it | Statements per thread: flat in the comment count (guard compares 2 and 6 comments) | `test_scaling_shapes.py` (every type, `comments`), `test_batched_list_helpers.py` |
| F15 | **Nine types' lists issued statements in proportion to their rows**: change requests +3 per row (a subscription, a comment count, the proposed links), personas +3 (weights, overrides, visibility), pain points +2 (type names), and +1 per row for future states, guiding principles, risks, stakeholders, needs, strategies (the current version) and compliance evidence (its links). Going from 3 to 9 records: change requests 24 to 42, personas 31 to 49, pain points 27 to 39, risks 32 to 38 | Each row's version, counts, weights, type name or links were fetched by a call made inside the loop that builds the response | `services.current_versions.current_versions` (one statement for a list's versions), `resolve_persona_weights`, `pain_point_type_names`, `engagement.subscribed_ids`, `build_evidence_outs`, and the change request list reads only each request's latest version with its proposed links loaded together | Statements per list request: flat in the number of records, for all twenty probed types | `test_scaling_shapes.py` (`KNOWN_GROWING` is now empty), `test_batched_list_helpers.py` (the batched answers equal the per-record ones) |
| F16 | **The project and organisation exports issued thousands of statements per project.** A project of 100 requirements and about 1,200 records of other types ran **3,345 statements in 6.2 s** to export; the organisation export of 31 such projects took **215 s** for one request (13.8 MB; concurrent requests piled up). Found by a smoke run of the new scenarios. About three statements per record, in every module's export | Each module's export looked a record's tags, attachments, current version, links, type name, pain point scores, engagement facilitators and prompts, and a persona's weight up one record at a time (the shape F5 fixed for requirements); the organisation route also lacked the read-only cache block the project route has | An export reads the tags, attachments, current versions and links of all its records of a type in one statement each (`prime_record_tag_names`, `prime_file_links`, `prime_current_versions`, `prime_links`, answered inside the read-only block); the pain point, risk, engagement, group, evidence and persona exports read their satellites in bulk; vocabulary and link-type lookups are cached for the export; the organisation route uses the same block | One project: 3,345 to 326 statements (6.2 s to 1.5 s in-process, one worker). Statements no longer depend on the number of records in any probed type | `test_scaling_shapes.py` (`export` check for every probed type, and the organisation bundle), `test_module_*_export_import` round trips unchanged |
| F17 | A record's activity timeline read every generic link event of its project and compared two JSON fields per row, so its cost grew with the project's total links (92,000 link events in one project at 5,000 requirements) | No index on the ids kept in the link events' `detail` | Migration 0109: partial expression indexes `ix_audit_events_link_source` and `ix_audit_events_link_target` on `(detail ->> 'source_id')` and `(detail ->> 'target_id')` where `entity_type = 'artefact_link'`; the timeline's query is unchanged and matches them | Planner scan to index lookup proved on an empty table; timings to be re-measured on the Linux server at T3 | `test_audit_event_indexes.py` (both indexes exist and the planner uses each) |
| F18 | **The link graph, the activity timeline and the link-type list resolved access once per project and record.** On a nested tree of 31 projects (T1) a depth-2 graph from a hub ran **960 statements** (1,092 from a requirement hub), the activity timeline **719**, and `link-types` **117** (35 identical lookups, one per seeded link type). The runner's N+1 check flagged them | Each project the graph reaches had its roles, module state and organisation looked up again for each record; `ensure_org_seeds` looked up every seeded link type one by one | The three read-only routes run inside the request-scoped lookup caches the project export uses, `related_projects` preloads the roles of the ancestors and of each level of descendants in bulk, and the seed check reads the organisation's link types once | Statements: link graph 960 to 312 (353 from the requirement hub, from 1,092), activity 719 to 216, `link-types` 117 to 73. What remains is about ten statements per related project (module roles and custom-role grants, read per project) | `test_scaling_shapes.py` (`activity` check), `test_batched_list_helpers.py` (seeds are one lookup) |
| F19 | **The risk, persona and stakeholder lists named each row's type with two lookups per row** (risks 117 statements for 43 typed rows, stakeholders 76), and the exports looked up each project's type vocabulary one row at a time. The probes created untyped records, so the guard did not see it; the runner's N+1 check did | `display_name` was called per row, and the exports resolved each project type row and its organisation type separately | `TypeVocabulary.display_names` names a whole list's types in two statements, the exports prime them (and which are project-local) for the block, and the probes now create typed records round robin | Risks 117 to 33, stakeholders 76 to 30, personas 40 to 28; organisation export of 31 projects 7,037 to 5,492 statements (what remains is a fixed cost per project) | `test_scaling_shapes.py` (typed records for risk, persona, stakeholder, pain point and decision) |
| F20 | **The server run's capacity profile showed three costs that scale with the data, not with the request.** With every record type loaded (about 75,000 rows per project) the six-worker climb delivered **157 req/s** (61% of 256 connections) against about 240 in the earlier recipe, backend CPU 548% of 600%, and the database spent most of its time in: (1) the activity timeline's two audit queries, **20 ms and 15 ms per call, 1.9 million blocks read** over the run; (2) the dashboard, which **built every module type's whole default list** to count its records (1,012 calls each loading all pain points and all decisions); (3) the page-of-50 requirement list (O12) | (1) `_legacy_link_entries` matched `entity_type LIKE '%_link'` (no index) and searched each row's JSON as text, and a record's change history filtered a project's events by record id with no matching index; (2) only the three core types had a `count` hook on their record-table provider, so the other fourteen fell back to `list_records` | (1) a closed list of the four legacy link event types, so the project and type index applies, and migration 0110 `ix_audit_events_project_entity (project_id, entity_id)`; (2) a `count` hook (one `COUNT(*)`) for every project-owned module type | **Verified on the Linux server (commit a9014996, same recipe):** `capacity` at 256 connections **157 to 225 req/s** (384: 161 to 231; 512: 237), p95 2.6 s to 1.7 s, cache hit rate 92% to 99.7%; `capacity_mixed` 122 to 150 req/s. The two audit statements fell from 20 and 15 ms to about 4 ms each, the dashboard from 2.5 s to 1.2 s mean at 256 connections, and the dashboard's list-building statements left the top of `pgstat.csv`. Back at the earlier recipe's 240 req/s on a dataset about ten times larger | `test_audit_event_indexes.py` (both indexes used; every legacy link event type listed), `test_every_overview_type_has_a_count_hook` and `test_every_overview_count_equals_the_rows_of_the_types_default_list` |
| F21 | **The attachment and record-import-preview scenarios measured refusals, not the work.** About half of attachment uploads failed at every tier on every host (238 of 480 at T0 on the Linux server), and the T3 requirement import preview failed 165 of 165 | The attachment scenario uploaded to a random generated requirement and about half of those are approved, which answers `409` by design (a direct attachment is refused once a requirement is locked); the preview sent the project's whole export, which at 5,000 requirements exceeds the import's 5,000-row and 5 MB cap and answers `413` by design | The attachment scenario creates a draft requirement and uploads to it; the preview scenario cuts the exported CSV to 4,000 rows and 4 MB | Scenario change only, no product change; the 143 MiB object-storage peak and the upload latencies measured before were of the accepted half. **Verified on the Linux server (commit 963ba7c0): 0 failures in 450 attachment uploads at T2 and at T3, 0 in the T2 and T3 import previews** | None (a scenario fix); the failure counts in a bundle show a return |
| F22 | **A type's own CSV export and import preview issued statements in proportion to the records.** `GET /records/{type}/export` ran 71 statements per request at T0 and 708 at T4, and `POST /records/{type}/import` (the preview) 101 at T0 and 1,946 at T3, in the full run; the guard showed one extra statement per record in the import of every one of 16 types and two per distinct type in the risk, persona and stakeholder exports. The scaling guard did not cover them | The import looked up each named record by its own `find`; the three tables named each row's type with a lookup per type (the shape F19 fixed for the lists) | `RecordTableProvider.find_many` (one statement per 500 codes) for every project and organisation provider, used by the import for the codes in the file; `TypeVocabulary.display_names` in the risk, persona and stakeholder tables, the risk and stakeholder reports and the stakeholder type filter | Statements going from 3 to 9 records, before then after: requirement import 91 to 103, then flat; risk export 91 to 103, then flat; risk import 113 to 131, then flat; persona and stakeholder export 76 to 88, then flat; no check of any type grows now. **Verified on the Linux server (commit 963ba7c0):** statements per request now flat across tiers: the type export 66.9 (T2) and 68.2 (T3), against 98 and 304 (708 at T4) before; the import preview 91.4 (T2) and 94.5 (T3), against 457 and 1,946 before | `test_scaling_shapes.py` (`record_export` and `record_import` for every type; the export imports back with no failed row and an unknown code is still an error) |
| F23 | **Project and organisation exports held the whole bundle several times in the worker.** One organisation export left a worker 263 MiB larger than idle on a 1,000-requirement project (446 to 709 MiB, one worker, Mac), and it stayed there | The export built every project's data at once, serialised each document to one string (twice its size with indentation), wrote the zip into memory and copied it again (`getvalue()`) before the response | Each project's data is written into the zip as soon as it is collected and dropped; each JSON document is written a piece at a time (`write_json_entry`); the zip is built in a spooled file (memory up to 4 MiB, then a temporary file) and the response streams it in 1 MiB chunks with its length, closing the file on every path | Worker growth after the same four exports: 263 MiB to 178 MiB (437 to 614 MiB, against 446 to 709), outside the 222-263 MiB spread of three unchanged runs. What remains is the project's data itself, held while it is collected. **Verified on the Linux server (commit f93d8abb, 4 workers, a run of 7 scenarios, so not like-for-like with the 21-scenario full run):** per-worker private memory T2 organisation export 1,668 to 622 MiB, project export 806 to 600, project import 862 to 651; T3 import preview 2,327 to 1,088, organisation export 1,525 to 1,108; backend container peak T2 4.39 to 2.75 GiB, T3 4.51 (at its cap) to 4.38; no failed request | `test_bundle_streaming.py` (valid zip with its length, file closed at the end and when the client stops reading, spill to disk, boundary sizes); the export, import and merge suites unchanged |
| F24 | Traceability and governance reads issued hundreds to thousands of statements at any size: 1,700 for coverage and 360 for a list page's link columns at 30 requirements | Module availability, rights, the ancestor chain, applicable profiles and policies were resolved again for every record type, rule and column | The request memo is opened for these reads (`services.request_memo`) and by the baseline check runner; the chain, profiles, project-wide policy and effective permissions are kept in it | Coverage 1,712 to 270 statements, column read 356 to 113, record status 307 to 54 (30 requirements) | `modules/traceability/tests/test_traceability_statement_counts.py` |
| F25 | Coverage 17 s, matrix pages 3-5 s, whole-type status 4.4 s at 1,000 requirements | Every rule, column and type built the same links and record versions as ORM objects again (330,000 instances for one coverage read) | Links are read as plain rows once per record (`relationships.link_rows_by_record`); summaries select only their columns and are read once per memoised read | Coverage to 4.3 s, matrix to 1.2 s, whole type to 0.5 s | as F24 |
| F26 | Baseline previews, refused baselines and health built every architecture record's full content to learn its id | The snapshot provider contract had only a content capture | `BaselineSnapshotProvider.ids`; content is built only when a baseline is stored | See F27 | `tests/test_baseline_checks.py`, `test_architecture_baselines.py` |
| F27 | Health on demand with checks 7.3 s at 1,000 requirements, and advised against above 300 records | F24 to F26, and the same checks run once per kind of baseline reading everything again | One memoised block across the kinds | 7.3 s to 1.7 s; guidance 4,000 records | `test_governance_health.py` |
| F28 | Approving one record read the type's whole list for the required-fields check | The check read the record table's list and filtered it | An approval reads the record by its code (`find_many`) | Independent of project size | `test_governance_baseline_policy.py` |
| F29 | The orphan filter took 2.6 s at 1,000 requirements and 8.5 s at 5,000 | It read every far record of every link to prove each existed | One existing far record settles a record; far records are read a few links at a time | 2.6 s to 0.6 s; 8.5 s to 3.0 s | `test_traceability_record_lists.py` |
| F30 | Behind a default nginx a list of about 170 rows or more lost its link columns, orphan badges and traceability status (414), and placement and reference columns sent every row id in one request | Record ids in the query string, up to 500 or unbounded | At most 100 ids a request, four at a time (`utils/idBatches`) | 414 at 175 ids to none | `utils/idBatches.stories.tsx` |
| F31 | A parent project's matrix and list columns asked each of 31 projects in turn for every linked record, and read the same summaries once per project (296 times in one request) | The resolver did not use the project the link names, and core summaries were not kept | The linked project is asked first (`ArtefactResolver.resolve(homes=)`), module switches are prefetched for those projects, and core summaries are kept in the memoised read | List columns over 31 projects of 1,000: 0.9 s to 0.52 s | `modules/traceability/tests/test_traceability_record_lists.py`, `test_traceability_cross_project.py` |
| F32 | The performance dataset could not be generated, and a nested tier of 1,000 requirements a project failed on a duplicate link | The generator acts as people it creates, who must change their password; cross-level links were drawn with no duplicate check | The perf stack turns the forced change off; links are deduplicated; a scenario whose setup fails stops the run | Generates at every tier | `test_perf_runner.py`, `test_perf_dataset.py` |
| F33 | A widened matrix built one matrix per project, each resolving every related project and expanding records the others had reached | One naming scope and walk per project | The walks share the request project's naming scope; a record whose expansion cannot differ between walks is expanded once | 58 s to 48 s at 31 x 1,000; outputs identical | `test_traceability_cross_project.py`, `test_traceability_matrices.py` |
| F34 | The record status table loaded every record of the type: 2.8 s at 5,000 requirements, 21 s and about 11 MB across 31 projects | No paging; the browser filtered and sorted | The server filters, orders and pages; a page by code judges only its own records | First page 0.39 s at 5,000; 1.9 s across 31 x 1,000 | `test_traceability_status.py`, `RecordStatusView.stories.tsx` |
| F35 | A write request read the same configuration, membership and module rows again and again: a decision approval ran 120 statements and read its project row 34 times; a requirement approval 114, a change request decision 198, a traceability exception approval 310 | Each check of a write step (permission, module state, lifecycle, approval policy, terminology, vocabulary) looked its rows up for itself, and only read requests had a request cache | Write requests keep the results of lookups of tables marked `RequestCached` and the answers of `lookup_memo` functions, dropped by any write that reaches those tables, by a guarding lock and at the end of the transaction; bounded in entries and rows ([solution-architecture](solution-architecture.md), "Requests: reused lookups and work after the commit") | Statements: decision approval 120 to 65, requirement approval 114 to 64, change request decision 198 to 102, traceability exception approval 310 to 113, import per row down 40 to 55% on most types | `test_write_ceilings.py` (every probed type's create, tags and state moves held to its declared statement ceiling; all 24 types fail it with reuse off) and `test_lookup_cache.py` (reuse, every invalidation, cascades and triggers against the database, limits, and the decision write steps with the same audit events) |
| F36 | A request that notified people waited for the mail relay: 312 ms to 2.3 s with five recipients, and 300 s with an unreachable one, holding its transaction and locks open | `notify` sent each message inside the request, before the commit | The email is queued on the transaction, released by its commit and sent on a background thread after the response; nothing is queued where delivery is disabled | 312 ms, 2.3 s and 300 s to 117, 94 and 115 ms | `test_after_commit.py` |
| F37 | The demonstration seed took 709 s on the local stack, and screenshot and browser-test runs paid all of it | A new HTTP client (TLS context and connection) for each of about 6,000 calls, and data no test or screenshot reads | The seed scripts share one client (`app.seeding.http.web`); `--for-testing` leaves out the project of this product's own records, the further example templates, the sample notifications and the service users | 709 s to 462 s, and 79 s with `--for-testing` | `test_demo_setup.py`, `test_seed_*` run the scripts; the CI end-to-end shards seed with `--for-testing` |
| F38 | **A project screen failed 1 in 3 under three concurrent users: the module list ran 2,150 statements (3.2 s)** and its neighbours 146 to 538 | The module-state questions (organisation, entitlement, server setting, project and sub-component switches) were asked once per module and sub-component, and lookup reuse was open only for write requests | `LookupReuseMiddleware` opens reuse for every HTTP request ([solution-architecture](solution-architecture.md), "Requests: reused lookups and work after the commit") | Statements: module list 2,150 to 73 (3.2 s to 0.1 s), definition control 538 to 62, enabled modules 345 to 110, code prefixes 219 to 88, group role options 193 to 55, navigation names 146 to 70; the spec that failed 1 in 3 passed 9 of 9 at three workers | `tests/test_read_request_lookups.py` (a statement ceiling per read with every module on) and `tests/test_lookup_cache.py` (every method reuses) |
| F39 | **Governance health took 18 to 25 s at 5,000 requirements and the orphan filter 3 to 5.6 s; making a link under a policy ran over 100 statements** | A rule was judged again for each kind of baseline, and records at the far end of links were found by scanning a list; the orphan filter read every link of every record; the link guard weighed rules that can never refuse a link; a project row was read again on every lookup, because a column shares a table's name; three link-type reads committed, which emptied the request's kept lookups | Each rule is judged once and far ends are shared between rules; a few links per record settle an orphan; only a rule with a maximum is weighed when linking; reads commit only when they created something | Table above | `test_policy_statement_counts.py`, `test_traceability_statement_counts.py`, `test_lookup_cache.py`, `test_combined_reads.py` |
| F40 | **A project export at 5,000 requirements took 105 s, ran 18,938 statements and failed 3 times in 8 with the organisation export** | Each stakeholder and persona at the end of a link was read by itself (a session keeps a row only while something refers to it); the history and links were loaded as mapped objects; indented JSON is written by the slow Python encoder. The failed runs had the backend at its memory limit (3,562 MiB) | The far ends are read together and held (`prime_records`, `prime_artefact_summaries`); history and links are read as columns; the bundle's JSON has one record to a line | 30 s to 15 s; T3 105 s to 66 s; backend peak 3,304 MiB at T3 | `test_scaling_shapes.py` (`test_exports_of_linked_records_do_not_grow_with_the_records`) |

## What has and has not been measured

Everything above is about **requirements and the records that hang off them** (links, comments, tags, actions, audit events,
search, the dashboard, export, report and import). The dataset generator now also writes every other registered type
(change requests, risks, decisions, personas, pain points, strategies, stakeholders and their needs and groups,
engagements, research findings, open questions, future states, guiding principles and the four compliance types), with
their versions, comments, tags and links to other types (2026-10-27; a T2 project holds about 75,000 rows). Those types
are **generated but not yet measured**: no scenario runs against them, so every number in the register above is still a
requirements number. Organisation-owned records and attachments are not generated.

What carries over to every type without further work: the request limit, the lock level (every versioned record takes
`lock_row_for_update`), the audit indexes, the pool settings and `shared_buffers`. What does **not** carry over: the fixes
made in each type's own list, comment, link, export and import code.

### Static review of the other types and the link system

Written 2026-10-27 by reading the code (Phase 4c step 1, **Decided by: User**); nothing here is measured. Every row is a
hypothesis until a generator and a run exist (O3, O14). Paths are under `backend/app/`. "Per row" means a statement issued
once for each returned record; "unpaged" means the endpoint takes no `limit` or `offset`, so a page costs the whole project.

| Type | List | Per-row work in the list | Rest of the list's cost |
|------|------|--------------------------|-------------------------|
| requirement action | `routers/actions.py:92`, unpaged | none (comment counts and assignees batched) | whole project read per call |
| change request | `routers/change_requests/core.py:445`, builds every row then slices (`:523`) | one comment-count statement (`_to_out`, `:107`) | `latest_versions` reads every version of every request, not the latest only |
| risk | `modules/risk_management/project_router.py:221`, unpaged | current version (`:242`) | owners, treatment counts and ratings batched; treatment counts walk each link for liveness |
| strategy, guiding principle | `modules/context_strategy/project_router.py:384`, `:2014`, unpaged | current version (`:395`; `_shared.py:550`) | owners batched |
| future state | same file `:841`, unpaged | current version (`:852`) | |
| pain point | same file `:1449`, unpaged | type name, bounded by the number of distinct types (identity map), not rows | owners batched |
| open question | same file `:2514`, unpaged | none | owners batched |
| decision | `modules/decisions/project_router/core.py:85`, unpaged (a stated assumption that sets are small) | none (`_decisions_to_out` batches owners and decision makers) | filters and search in Python after the read |
| stakeholder, persona, need | `modules/stakeholders/stakeholder_project_router.py:267`, `project_router.py:218`, `need_project_router.py:95`, unpaged | current version (`_stakeholder_shared.py:174`, `_shared.py:144`, `_need_shared.py:115`) | owners, groups and last-engaged batched; group filter in Python |
| stakeholder group | `group_project_router.py:74`, unpaged, flat | not read in full | |
| engagement | `engagement_project_router.py:89`, unpaged | none (facilitators and counts batched) | |
| research finding | `research_project_router.py:170`, unpaged | none | |
| compliance evidence | `modules/compliance/project_router/evidence.py:181`, unpaged | one link query per row (`service.py:1044`, `build_evidence_out`) | |
| compliance: assigned standards and their requirements | `project_router/assignment.py:62`, `applicability.py:45`, unpaged | not read in full | bounded by the standards assigned, not by records |

| Path | Shape found by reading | File |
|------|------------------------|------|
| Detail and comments (modules) | `comment_to_out` queries the author and the attachments once per comment (the shape F6 fixed for requirements) | `services/module_attachments.py:71` |
| Links list of a decision, strategy, future state, pain point, guiding principle, open question | One `db.get` of the link type and one lookup of the far record (and its current version, for a requirement) per link (the shape F3 fixed) | `modules/decisions/project_router/relationships.py:66`; `modules/context_strategy/_shared.py:764` |
| Links list of a risk | Batched through `ArtefactResolver`; not a finding | `modules/risk_management/treatment.py:133` |
| Link graph | The resolver looks up every neighbour of the frontier before the 150-node cap applies (`:397-414`), so a hub of 1,000 links resolves 1,000 records to show 150; one lookup per scope project per module type, and a permission lookup per scope project (`:195`) | `services/link_graph.py` |
| Related projects | Per ancestor and per descendant level: a role lookup and a project load; a nested tree multiplies the statements | `services/link_nesting.py:184` |
| Link candidates and browse (module types) | A type with no `filter` on its summary provider reads every unarchived record of the type in the project, then filters and sorts in Python (`_facet_summaries`, `_records_matching`); only compliance supplies a `filter` | `services/link_browse.py:258`, `:483`; `modules/compliance/summaries.py:288` |
| Activity timeline, link events | The project's link events are selected on `entity_type` and `project_id` and then matched on two JSON fields row by row (no index on `detail`), so it grows with the project's link events | `services/record_activity.py:81` |
| `artefact_links` indexes | Forward lookup (`uq_artefact_links_typed`), reverse (`ix_artefact_links_target`) and cross-project (partial) exist; there is no index for a project's links (the table has no project column for a same-project link) | `models/relationship.py:117` |
| Project bundle, links | Loads every requirement of the project to map codes for each module's export; a risk export reads one record's links per risk (`get_all_links`, `:153`, `:213`) | `services/bundle_links.py:79`; `modules/risk_management/export.py` |
| Search | Generic, with a row cap per type; not a finding | `services/search.py` |
| Reports (risk) | Batched (owners, counts, tags, one rating context per project); not a finding | `modules/risk_management/reports.py:165` |

The scaling-shape guard (2026-10-27) tested the list, detail, comments and depth-1 link graph at 3 and 9 records for every
type with a probe: the per-row lookups above were confirmed for lists and comments and fixed (F14, F15); the link graph's statements
are flat in the number of linked requirements for every type; the compliance types have no probe yet.

What this predicts, to be confirmed or refuted by the Phase 4c runs: the other types' lists cost a whole project per page, so
the cost grows with the project; the per-row version, comment-count and link lookups are the same shapes as F3 and F6; the
link graph and the finder cost more with a hub's degree than with the project; and the activity timeline is the one path
whose cost grows with the total number of link events in the project.

## Open

| # | Observation | Evidence | Next step |
|---|-------------|----------|-----------|
| O1 | The page-of-50 list is 0.75 s at p95 at T3 and T4, above the 300 ms budget; the count over the whole project is the remaining database work | `latency.csv` T3/T4, four users on one worker on a shared host | Re-measure on a dedicated host before changing anything further |
| O2 | `link-candidates` (1.1-1.3 s), `link-graph` for a hub (1.5-1.9 s) and a hub's link list (0.7 s) are flat between T3 and T4, so they depend on the hub's degree, not the project size | `latency.csv` | Profile with `--profiling cpu` on a hub; the link list is already 16 statements |
| O6 | Project import is 30% faster after F8 but still 80 s at 20,000 requirements (about 4 ms per requirement); what remains is per-record writes (versions, audit events, tags) and a record import's one lookup per named record | Linux T4 close-out run | Needs bundle-scoped caches (the tag list changes as the import creates tags, and the organisation-role lookup shares a memo with project roles that the import creates), so it is its own change with its own tests |
| O3 | Other modules list links and comments with the same per-row lookups as F3 and F6 (decisions, context and strategy, stakeholders: their own `comment_to_out` and `_link_to_out`) | Fixed as F14/F15 (statements no longer grow with rows); generators now exist | Measure at T2 and T3 |
| O9 | Six workers saturate at about 240 req/s: backend and database are both at their CPU caps (615% of 600%, 310% of 300%), so the stack is CPU-bound as configured, about 27 ms of CPU per request | Linux, 6 workers, ten projects, after F13 | Nothing to fix; size by cores (backend and database in a two-to-one split). Open for Phase 5: a pooler or `max_connections` before adding workers (91 of 97 held), and the same climb at T3 (`--capacity-tier T3`) |
| O12 | **The wall at large projects.** (A partial index on current versions was tested and changes nothing, see the T3 paragraph.) The default ordering reads every row of the project for each page: 9 ms at 1,000 requirements, 35-45 ms warm and 117 ms under load at 5,000, so a six-worker stack delivers about 240 req/s at 1,000 and about 155 at 5,000 | Replica of the T3 data, `EXPLAIN (ANALYZE, BUFFERS)` | Structural: keep a page's sort keys on one indexed table (for example the order held on the requirement), or page by a stored position; only if large single projects matter, since the cost is a page every few seconds per user |
| O11 | (Measured with the writes spread over ten projects: the lock wait fell to 12.7 ms, so this is only the single-project hotspot.) Creates in one project serialise on its counter lock: a create runs 46 statements while holding it, so one project sustains about 14 creates per second (the test's single project, 5.7% creates at 250 req/s); the wait averaged 1.1 s, and the waiting creators held 79 connections and request slots, which starved the reads | `pgstat.csv`, `pgdb.csv`, capacity run after F11 | No change for real use (no team creates 800 requirements a minute in one project; a bulk import is serial by nature). If it ever matters: allocate the number in a short separate transaction (a failed create then leaves a gap in the numbers, a decision for the product owner), or cut the statements run after the lock. First measure with the writes spread over ten projects |
| O10 | At 20,000 requirements the page-of-50 list spilled 1.3 GB of sorts to disk over the browse run (518 temporary files, `work_mem` 4 MB). The cause is deep paging: a random offset up to 19,950 makes the database sort `offset + 50` rows, which exceeds 4 MB. It costs 69 ms of database time on average and the request still answers in 90-110 ms | `pgdb.csv`, `pgstat.csv`, Linux T4 | Re-run `browse` at T4 with `work_mem` 16 MB and 32 MB before advising a setting; keyset paging is the structural fix if deep pages matter |
| O13 | (Tested.) `shared_buffers` 512 MB lifts the T3 hit rate from 73% to 99.99% and cuts the page statement from 212 to 117 ms, but delivery rises only about 8% (154-159 req/s at T3) | T3 capacity runs, default and 512 MB | Advise `shared_buffers` of at least the database's size (a quarter of RAM is the usual starting point); the throughput lever is O12 |
| O19 | The link graph, activity timeline and other reads that cross nested projects still cost about ten statements for each related project (module roles and custom-role grants are read per project by `get_effective_permissions`): 312 statements for a depth-2 graph across 31 projects. Bounded by the number of related projects (capped), not by records | Local profile of a nested 3x5 tree at T1 | Batch the module-role and custom-grant reads for a set of projects in `services/rbac.py` (access-control code: needs its own review against the access-control policy and tests of the batched answers against the per-project ones); measure first whether it matters at the server's tree sizes |
| O20 | The project and organisation bundle exports spill about 500 MiB of temporary files each at T2 (`work_mem` 4 MB) and peak at 640 MiB per worker. They finish in 4-5 s, so it costs little, but it is disk I/O on a shared server | `pgdb.csv`, run 2 | Re-run the exports with `--pg-work-mem 16MB` and `32MB` and record the change before advising a setting |
| O21 | A single slow request of 400-700 ms appears in almost every request class in the first repeat of each scenario (the mean is 15-50 ms), independent of type; likely the first request each of the four workers serves after warm-up (imports, caches, connection) | `latency.csv` max_ms, run 1 | Check whether it is the first request per worker: a longer warm-up, or logging the first request's time. Not yet explained |
| O22 | **Partly fixed (F22, F23). A worker never gives memory back, so the backend needs workers x the heaviest request's high-water.** What caused the largest spikes is fixed: the 2.3 GiB a worker held after a T3 record export or import came from the per-record statements of F22 (after it, a T3 import preview worker peaks at 533 MiB, the by-type exports at 536; commit 963ba7c0), and the bundle exports now stream (F23, 263 to 178 MiB of growth at T2). **Server check (commit f93d8abb, 7 heavy scenarios, T2 and T3): a T3 worker now sits at 1.09-1.26 GiB, set by the first heavy scenario of the run; `report_pdf` (1,123 MiB) and `report_docx` (1,088) added nothing above it, so the reports are no longer the largest cause. Still open:** the project data collected for a bundle and the retained fragmentation, and a like-for-like full run (21 scenarios) before the limits are changed; the 7-scenario run is not comparable with the old full run. Reports are being rebuilt on another branch. Original finding: A worker is 0.42 GiB at idle and stays at the largest it has ever been: 0.8-0.9 GiB after one organisation bundle export at T0, 1.1-1.6 GiB at T2, 2.3 GiB after a requirement import preview at T3, 2-3 GiB at T4. Four workers reach 4.4-4.6 GiB at T2 and 8.3-11.4 GiB at T3-T4 on the Dell; the Linux server's 4.5 GiB cap was hit at T3-T4 and workers were probably killed. **Tested on the Mac (one worker, T2, organisation export then three more exports): idle 446 MiB, 709 after the exports; with `MALLOC_ARENA_MAX=2` 671 (idle 437); with a full garbage collection plus `malloc_trim` after every request over 2 s 660 (idle 438); the differences are inside the run-to-run noise, so neither lowers the high-water.** A memray heap profile after the same exports showed 572 MiB live against 415 MiB after a browse-only run: about 160 MiB of live Python objects (SQLAlchemy instances and rows, psycopg2 buffers, UUIDs) plus fragmentation that CPython does not return, not per-thread allocator pools | `processes.csv`, `samples.csv`, the Linux and Dell full runs; Mac runs of 2026-10-28/29 (`--malloc-arena-max`, `--profiling heap`) | The two cheap knobs are ruled out. **Worker recycling (`LIMIT_MAX_REQUESTS`, uvicorn `--limit-max-requests`, passed through by `deployments/full/docker-compose.yml`, off by default) was tested on the Linux server (2 workers, T2, 200 requests, against the same run without it): a worker is recycled to 400 MiB, but one organisation export puts it straight back at 650-670 MiB, the same peak as the control (two workers 649-688 MiB in both). Recycling lowers the average between heavy requests and costs a restart; it does not lower the peak a limit has to cover, and latencies were unchanged (mean 4.2-4.3 s for the bundle exports in both, no failures).** So it is not a sizing fix. In an isolated run a worker peaks at 0.65 GiB after the exports; the full run's 1.1-1.6 GiB at T2 came from many different heavy requests in turn, each lifting the worker further. The structural fix is to stream the exports and the bundle build and to import in chunks instead of holding the project (O7), its own change with tests. Until then size memory with the formula in the sizing section |
| O23 | On the Dell workstation the backend spends 22-27 ms of CPU per request at 64 connections against 16-20 ms on the Linux server, and six workers deliver less than four (120 against 139 req/s) | `run.json` notes, capacity runs | Likely WSL2 and the CPU rather than the code; repeat on a second Linux host before concluding. Does not change the sizing on Linux |
| O14 | (Planned as Phase 4c in `docs/plans/completed/resource-profiling-plan.md`, with the links between types as its main subject.) Other record types are unmeasured and, by reading the code, likely carry the shapes fixed for requirements (list builds every row then slices; no paging on the module lists; one lookup per row for versions, comments and links) | `TRACKED_GAPS`, code review | A follow-up phase: a registry-driven scaling-shape test (statements and rows read at two sizes, per type) in the main suite, generators for the highest-volume types (change requests, risks, decisions, pain points), then the capacity climb with their lists in the mix |
| O15 | PgBouncer (or any pooler) is the usual way past the 97-connection limit but is untested and unsupported: the live-update `LISTEN` and the startup advisory lock use the request engine and need a direct connection | `services/pubsub.py`, `services/process_coordination.py` | Add a direct URL setting for those two, then measure; documented as untested in `docs/deployment.md` |
| O4 | At 20,000 requirements the buffer cache hit rate falls to 86% (attachment) and 66% (soak) with the default `shared_buffers` of 128 MB; every other scenario stays above 99%, and no scenario wrote a temp file or deadlocked | `pgdb.csv`, Linux and Dell T4 | Re-run the soak at `shared_buffers` 512 MB and 1 GB and record the change before advising a setting |
| O7 | The PDF report takes 39 s at 20,000 requirements (over the 30 s heavy budget) and the Word report 15 s; report, project export and project import hold the whole project, so each backend worker peaks near 1 GiB at 5,000 and 20,000 requirements | `latency.csv`, `processes.csv` | Stream or chunk the document build; until then size memory for the heavy requests (worker peak above, times the workers that may run one at once) |
| O8 | `link-graph` for a hub record takes 0.5-0.6 s at 5,000 and 20,000 requirements on the x86 hosts (1.3 s on the Pi), and `link-candidates` 1.0-1.3 s at 16 users | `latency.csv` | Profile with `--profiling cpu` on a hub; the cost follows the hub's link count |
| O5 | Four workers hold about 400 MiB each with almost nothing shared | Memory profile | A pre-fork server is its own change; the user decides whether to pursue it |
| O24 | At 20,000 requirements Coverage takes 53 s (record types) and 35 s (matrices), health on demand with every check 41 s, and the orphan filter 18 s: over the 30 s and 1 s budgets of smaller tiers; the statuses of a 50-record list page take 320 ms (300 ms) | Perf run, T4 | Storing computed coverage and health figures; health already offers snapshot modes |
| O25 | Over 31 projects of 1,000 requirements a matrix page takes 48 s (30 s budget), the first page of record statuses 1.9 s (1 s) and list link columns 0.52 s (300 ms) | Perf run, nested-3x5 at T2 | Aggregating matrices in the database; counting and ordering a widened status list without reading every record's summary; resolving rights for many projects at once (with O19) |
| O26 | A decision loaded through the API is still five requests (about 210 statements and 345 ms in one process), against about 10 statements and 13 ms for a row of an import, which creates drafts only. Each request authenticates, resolves permissions and commits for itself | Single-process figures above | A call that creates and walks a record would remove the repeated preamble (estimated 25 to 30%, not measured). No new endpoint: the existing calls only |
| O27 | At T3 with four users the write steps moved -27% to +37% at p50 in both directions, on steps that run a third to a half fewer statements | `write_steps`, two repeats, Docker Desktop on a developer Mac | Re-run `edit,write_steps` at T2 and T3 on the Linux server |
| O28 | Email queued behind an unreachable relay waits in memory, each message holding one of a worker's two sending threads for the connection timeout, and is not sent if the process stops first. The notification itself is stored | Design of the deferred delivery (at most once, no retry) | A stored outbox with retries if delivery has to be guaranteed |
| O29 | A project or organisation export at 5,000 requirements takes 66 to 74 s on the Mac and 33 to 35 s on the Linux server (30 s budget), holds one worker throughout and leaves it about 800 MiB larger. No single part dominates: 44% of the document is the audit history, and the rest is spread over every module | Runs 4 and 5 of `run_governance.sh` | Built: an export over 50,000 history rows (about ten seconds) is prepared by a process of its own, with a lower CPU priority, which ends when the queue is empty and so returns the memory. Page times beside such an export are not measured yet |
| O30 | Within budget on the Linux server (0.53 s and 99 ms); on the Mac, health with every check takes 1.3 s at 1,000 requirements (1 s budget), above the 4,000 records on-demand health is advised for; the page panels of a requirement take up to 450 ms, and 390 ms at 1,000 links (300 ms) | Runs 1 to 7; the profile shows each rule and record judged once, and 123 ms of the panels in judging the rules of 1,000 links | A stored health snapshot (offered today, under 0.1 s); storing a record's rule results |
| O31 | One organisation exporting without pause makes another's pages 6.4 times slower on the Mac (121 to 778 ms) and 8.2 times on the Linux server (37 to 304 ms) | Run 11 | Built: a limit on the large operations each organisation runs at once (server default and value per organisation). Its effect is not measured yet: run 11 with `--work-limit 1` and `2` |
