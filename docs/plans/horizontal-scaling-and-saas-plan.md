# Horizontal Scaling and SaaS Operation — Plan

**Status:** planned 2026-12-28, not started. **Decision tags:** every decision says `Decided by: User` or `Decided by: Agent`. **Decided by: User** (2026-12-28): a plan for everything needed to run the product at scale as a hosted SaaS product, including pools of workers shared by several services and servers, and correct scaling in Kubernetes. Everything else below is **Decided by: Agent** (a proposal) until the user signs it off in Phase 0.

## Status / Resume Here

0 / 19 phases complete. Next: Phase 0, which needs the user's answers to section 4. Phases 21z and 21aa of [platform-review-2026-12-b-plan.md](platform-review-2026-12-b-plan.md) come first: Phases 2 and 11 extend them.

| # | Phase | Milestone | Status |
|---|-------|-----------|--------|
| 0 | Sign-off: targets, supported platforms and the open questions | - | [ ] |
| 1 | Process roles, and scheduled work that survives a restart | A | [ ] |
| 2 | Pools of workers on a durable queue, across servers | A | [ ] |
| 3 | Any replica can serve any request (backend, MCP server, files) | A | [ ] |
| 4 | Database connections: a pooler and connection budgets | A | [ ] |
| 5 | Upgrades without downtime | A | [ ] |
| 6 | Probes, shutdown and failure behaviour | A | [ ] |
| 7 | Kubernetes: Helm chart and a tested installation | B | [ ] |
| 8 | Automatic scaling of each pool | B | [ ] |
| 9 | Tracing, service levels and alerts | B | [ ] |
| 10 | The database and file storage as managed, highly available services | B | [ ] |
| 11 | Organisations as customers: provisioning, plans, limits, usage, leaving | C | [ ] |
| 12 | Several independent stacks (cells), and data residency | C | [ ] |
| 13 | Proof: load, failure and upgrade tests over several servers | B, C | [ ] |
| 14 | Operating the service: runbooks, availability controls, support access | C | [ ] |
| 15 | MCP verification with a fresh AI session | all | [ ] |
| 16 | Documentation website, README, architecture, SOC 2 check | all | [ ] |
| 17 | Security review | all | [ ] |
| 18 | Local CI review | all | [ ] |

**Milestones.** Each is useful alone, and the plan can stop after any of them (then run 13 and 15 to 18 for what was built).

- **A: many replicas are safe.** Helps every multi-server installation, with or without Kubernetes.
- **B: Kubernetes, scaled and observed.** One installation serves many customers.
- **C: a commercial service.** Customers are created, limited, measured and removed without an engineer.

```mermaid
flowchart LR
    Z["21z, 21aa<br/>background exports,<br/>work limits"] --> P1["1 Roles,<br/>schedules"]
    P0["0 Sign-off"] --> P1
    P1 --> P2["2 Worker pools"]
    P1 --> P3["3 Any replica"]
    P1 --> P4["4 Pooler"]
    P1 --> P5["5 Upgrades"]
    P1 --> P6["6 Probes"]
    P2 & P3 & P4 & P5 & P6 --> P7["7 Kubernetes"]
    P7 --> P8["8 Automatic scaling"]
    P7 --> P9["9 Observability"]
    P7 --> P10["10 Managed data"]
    P8 & P9 & P10 --> P13["13 Proof"]
    P2 --> P11["11 Customers"]
    P11 --> P12["12 Cells"]
    P12 -. "if built" .-> P13
    P13 --> P14["14 Operation"]
    P14 --> P15["15 to 18<br/>MCP, docs, security, CI"]
```

An arrow means "is needed before". Milestone A is Phases 1 to 6, whose order after Phase 1 is free.

## 1. What exists and what does not

Read from the code on 2026-12-28.

| Area | Works across servers today | Gap | Phase |
|------|---------------------------|-----|-------|
| Web workers | Replicas share one database; startup is serialised and live updates reach every process through PostgreSQL | Several replicas have never been load tested | 13 |
| Scheduled work | One elected leader runs it (`process_coordination.py`) | The leader is a web worker. **The daily digest waits 24 hours from process start** (`DIGEST_INTERVAL_SECONDS`), so an installation that restarts or changes leader more often than daily never sends one. Nightly jobs are held in memory, so one due while no leader exists is skipped | 1 |
| Background work | A report queue in PostgreSQL | One job at a time for the whole installation, in a web worker (21z begins to fix this) | 2 |
| Notification email | Sent after the request on background threads | Held in memory and lost if the process stops (O28) | 2 |
| MCP server | Requests carry their own token | Protocol sessions are held in one process (FastMCP `stateless_http` is off), so a second replica rejects a session it did not start | 3 |
| Rate limits | Unauthenticated and expensive routes share counts in the database | Search and account creation count per process, so the limit rises with each replica | 3 |
| Files | Any S3-compatible store | Files pass through the backend, whole, in memory; the bundled store is one server; local disk cannot be shared; report fonts come from a mounted folder | 3, 10 |
| Database connections | Limits per worker | 17 per worker: 100 connections allow five workers at the defaults. A pooler is unsupported, since two connections need a session | 4 |
| Migrations | Applied by the first process to start | A schema change is live while older replicas still run | 5 |
| Health | `/health`, 503 when the database is unreachable | One address for both questions: used as a liveness probe, a short database fault would restart every replica at once | 6 |
| Kubernetes | Container images, non-root | No manifests, no chart, no test | 7 |
| Tracing | Tempo and Alloy are configured | The backend sends no traces | 9 |
| Customers | Organisation isolation, storage limit, suspension, a Platform subscription manager role | No plans, no usage history, no automated creation | 11 |
| Capacity | 100 to 200 active people per stack, about 1,000 registered; 200 to 250 requests a second at most | Beyond one stack is unmeasured | 13 |

## 2. Target shape

```mermaid
flowchart TB
    U["Browsers, API and MCP clients"] --> E["Ingress: TLS, request limits"]
    E --> FE["Frontend<br/>static files"]
    E --> W["Web pool<br/>API and live updates"]
    E --> M["MCP pool"]
    M --> W
    W --> PG["Pooler"]
    S["Scheduler<br/>one active, one standby"] --> PG
    L["Light pool<br/>email, notifications"] --> PG
    H["Heavy pool<br/>exports, reports, imports"] --> PG
    PG --> DB[("PostgreSQL<br/>primary and standby")]
    W -. "live updates, locks" .-> DB
    S -. "leader lock" .-> DB
    W & H --> O[("Object storage")]
    H --> C["Converter<br/>no network access out"]
```

Every backend box is the same image started in a different role. Solid lines to the database go through the pooler; dotted lines are the few connections that need a session and go direct. Pools take jobs from a queue table in the database, so a pool can run on any server that reaches it.

## 3. Principles

- **One small installation stays as simple as today.** A single host with Compose starts with one command and no new service; every role runs in the backend container unless told otherwise. Risk addressed: a self-hosting customer paying for scale they do not need.
- **PostgreSQL stays the queue, the lock and the message bus** until a measurement shows it is the limit. A broker is another service to run, secure and back up, and a job could then be queued for a change that was never stored. The queue has one interface, so a broker could replace it.
- **More replicas before more services.** Splitting the backend into separate services brings no capacity that roles do not, and costs a network boundary inside each transaction.
- **More stacks before a split database.** When one database is no longer enough, organisations are spread over independent stacks (Phase 12), not one database over shards.
- **Nothing depends on one cloud provider.** The chart takes a PostgreSQL address and an S3 address.
- **Isolation is never relaxed for scale.** Every job runs as the person who asked for it, with access checked again when it runs.

Kubernetes and SaaS operation are not in [requirements.md](../requirements.md) (I-M-01 asks for Docker and Compose). Only the user can add them there.

## 4. Open questions for Phase 0

None is answered. Ask before building.

| # | Question | Recommendation |
|---|----------|----------------|
| 1 | What size is the target in the first year (customers, active people, largest customer)? | 100 organisations, 2,000 active people at once, 99.9% available. Every sizing choice depends on this |
| 2 | How far does this plan go now? | Milestone A, then B when a hosted service has a date. C only with a commercial decision to sell one |
| 3 | Which Kubernetes platforms are supported? | Any conformant cluster, tested on `kind` in CI and on one managed service of the user's choice |
| 4 | Are PostgreSQL and object storage run inside the cluster? | No: managed services. The chart can start both for evaluation only |
| 5 | Is a hosted customer in a shared stack or a stack of its own? | Shared by default, with a dedicated stack as a paid option; the same chart serves both |
| 6 | Is a second layer of isolation in the database (row-level security) wanted? | Yes for a hosted service, after a trial that measures its cost: today one missing filter in a query is the only thing between two customers |
| 7 | Are payments built in? | No: publish plans, usage and events, and let a billing provider charge. Building payments brings card-data obligations |
| 8 | Is data residency (for example Australia and the EU) needed at launch? | Decide now even if it is built later, since it settles whether Phase 12 is needed |
| 9 | Does the SOC 2 scope gain Availability? | Yes once a service level is promised to a customer; it is out of scope today |
| 10 | Does each customer get its own web address or domain? | A subdomain at Milestone C; a customer's own domain later |

## 5. Phases

### Phase 0. Sign-off

- **Why:** the size of the target decides whether half of this plan is worth building. **Risk addressed:** building for a load that never comes. **Outcome:** section 4 answered in `docs/decisions.md`, with target figures (active people, requests a second, response times, availability, acceptable data loss and recovery time) that Phase 13 tests against.

### Phase 1. Process roles, and scheduled work that survives a restart

- **Why:** scheduled and background work runs inside a web worker, so it slows pages and stops when web replicas are scaled down. **Risk addressed:** missed digests and reviews in an installation that restarts often. **Outcome:** each kind of work runs where the operator puts it, and none is missed.
- One setting names the roles a process takes: `web`, `scheduler`, `worker` (with its pools), or all, the default. Same image, one entry point.
- A schedule table records when each job was last due and last run. A job missed during a restart runs once on return; a job never runs twice for one due time. The digest moves to it, as do the module jobs, without a change to how a module declares one.
- **The digest fault is a defect today, in any installation restarted daily.** It is fixed on its own first, as Phase 21ab of [platform-review-2026-12-b-plan.md](platform-review-2026-12-b-plan.md).
- **Tests:** a leader that dies before, during and after a job; a digest over several restarts in a day; daylight-saving changes; two schedulers at once.

### Phase 2. Pools of workers on a durable queue, across servers

- **Why:** heavy work needs its own capacity, and quick work such as email must not wait behind a one-minute export. **Risk addressed:** lost email, one customer's queue blocking others, a job lost with its server. **Outcome:** add a worker on any server and it takes jobs.
- Extends the queue of 21z with: named pools (`heavy`, `light`; a job kind names its pool, and a module registers its kinds); several workers for each pool; a lease renewed while a job runs, so a job whose worker died is found within a minute; retries with increasing delay for kinds that are safe to repeat, and a list of failed jobs an administrator can retry.
- Work is taken in turn between organisations and within the limits of 21aa.
- Notification email becomes a job stored with the change that caused it, so it is neither lost nor sent for a change that was not saved (closes O28). A message can be repeated after a crash, so each carries a stable identifier.
- **Server management** shows each pool: workers, waiting, running, oldest wait, failed. Counts only, no customer content.
- Large imports, health checks with every check and matrices over many projects are candidates; each moves only with a measurement and its own screen for progress.
- **Tests:** workers killed during each kind; two pools on two hosts; a fair order over many organisations; a full queue; statements to take a job stay flat as the queue grows.

### Phase 3. Any replica can serve any request

- **Why:** a load balancer sends each request anywhere. **Risk addressed:** faults that appear only with a second replica. **Outcome:** replicas can be added or removed at any time.
- The MCP server runs without protocol sessions if every tool works that way (checked with real clients); otherwise the ingress keeps a session on one replica, documented as a limit.
- Search and account-creation limits use the shared counters, with the cost of a search measured before and after.
- Report fonts and installed modules come from object storage or the image, not a folder on each server. The product warns when local file storage is used with more than one replica.
- Files are streamed in both directions, not held whole in memory. Direct links to object storage are considered only if the access check, audit record and content-type protection are kept.
- A guard fails when new state kept in a process has no stated reason, so this is not lost over time.
- **Tests:** the Playwright suite against two backend and two MCP replicas with no session affinity; live updates and access removal across replicas.

### Phase 4. Database connections

- **Why:** connections run out at five to seven workers, before processors do. **Risk addressed:** refused connections as replicas are added. **Outcome:** hundreds of web slots on tens of database connections.
- A separate direct address for the connections that need a session (live updates, startup and leader locks); all else can use PgBouncer in transaction mode. Session-level settings and locks elsewhere are found and guarded.
- One listener for each container instead of each worker. A connection budget for each role, and a start-up warning when the total can exceed the database's limit.
- This takes over the pooler part of Phase 3 of [resource-profiling-follow-ups-plan.md](resource-profiling-follow-ups-plan.md); its database memory settings stay there.
- **Tests:** the whole backend suite through the pooler; capacity at 8, 12 and 24 workers with and without it.

### Phase 5. Upgrades without downtime

- **Why:** in a rolling upgrade two versions run against one schema. **Risk addressed:** errors for everyone during each release, or a lock on a large table that stops the service. **Outcome:** customers do not notice a release.
- Migrations can run as a separate step before the new version starts. Applying them at start stays the default for a single host.
- A rule for released schemas: add first, move the data in batches, remove a release later. A check fails a migration that drops or renames what the previous release uses, or locks a large table.
- The previous release's backend is tested against the new schema in CI. Clients are told to reload when their version is too old, and saved work is kept.
- **Tests:** upgrade from the last release under load with no failed request; rollback of the application without rollback of the schema.

### Phase 6. Probes, shutdown and failure behaviour

- **Why:** an orchestrator acts on what a process reports about itself. **Risk addressed:** a one-minute database failover that becomes an outage because every replica was restarted. **Outcome:** replicas are replaced only when that helps.
- Separate addresses: alive (the process answers, no database), ready (it can serve, and is not stopping) and started (migrations and syncs are done). `/health` keeps its behaviour.
- On a stop: leave the load balancer, finish requests, close live connections so that clients reconnect at random intervals, return unfinished jobs. The time allowed is a setting; today it is 8 seconds.
- Behaviour with the database, storage, mail relay or converter unavailable is defined and tested; a retry never repeats a change.
- **Tests:** each dependency stopped and restored under load; a stop during a request, an upload and a job.

### Phase 7. Kubernetes: Helm chart and a tested installation

- **Why:** without a supported chart every operator writes and mistakes their own. **Risk addressed:** insecure or unreliable installations. **Outcome:** `helm install` gives a working, secured system.
- One chart: web, MCP, frontend, scheduler and each worker pool as separate deployments; migration job; ingress with live updates and a read timeout of at least 180 s; IPv4 and IPv6; a disruption budget and spread over zones for each pool.
- Secure defaults: non-root, read-only file system, no added capabilities, no service account token, network policies that deny by default (the converter has no way out, as in Compose), secrets from the cluster's secret store and never in chart values.
- Backup as a scheduled job where the database is not managed. Example values for small, medium and large.
- Published and signed with the images, and versioned with the product.
- **Tests in CI:** chart lint and schema validation, a policy scan, and an install, upgrade and smoke test on `kind` with two replicas of each pool. Neither `kind` nor `k3d` is installed on the development Mac.

### Phase 8. Automatic scaling of each pool

- **Why:** load follows the working day, and exports arrive in bursts. **Risk addressed:** paying for idle servers, or slow pages at nine in the morning. **Outcome:** capacity follows demand within stated limits.
- Web replicas follow requests in progress and waiting time, with processor use as a second signal; memory is not a signal, since a worker does not give it back. Worker pools follow the age of the oldest job, down to none for `heavy` if the operator accepts the start delay.
- One worker for each web container is compared with several: smaller containers scale and fail in smaller steps but share less memory.
- A maximum on each pool that the connection budget of Phase 4 can carry. Scaling down never ends a running job.
- Start-up time is measured, since it limits how fast scaling can respond.
- **Tests:** a step from 10% to 100% of the target load, and back, with response times held.

### Phase 9. Tracing, service levels and alerts

- **Why:** with many replicas nobody can find a slow request by reading one log. The project's standing rules ask for tracing, which does not exist yet. **Risk addressed:** faults that customers report first. **Outcome:** an operator is told before the customer notices and can see the cause.
- OpenTelemetry in the backend, workers and MCP server, with one trace from request to job. No record content, search text, names or addresses in a trace.
- Service levels for page reads, writes, jobs and sign-in, with alerts on how fast the allowed failures are being used. Dashboards for each pool, the queue, the pooler and the database.
- Usage for each organisation is kept in the database (Phase 11), not as a metric label on the unauthenticated metrics address.
- **Tests:** a trace crosses all processes; a test that no span carries content; alert rules have unit tests.

### Phase 10. The database and file storage as managed, highly available services

- **Why:** everything else can be replaced in seconds; the database cannot. Today up to 24 hours of work can be lost, and there is no recovery to a point in time. **Risk addressed:** loss of customers' records. **Outcome:** recovery within the targets of Phase 0.
- Supported set-up with a standby, automatic failover and point-in-time recovery, and object storage with versioning; encrypted connections with certificates verified. The backup tool is checked against managed services, and database and files are restored to a consistent point.
- Tables that grow without end (audit events, notifications, sign-in history, jobs) get a size forecast, then partitions or retention where the forecast calls for it. Audit retention follows the policy.
- Read replicas only if Phase 13 shows reads are the limit: a person must see their own change at once, so routes would opt in one by one.
- Row-level security, if question 6 is agreed: a trial on the largest tables, measured, and tested with the pooler since both depend on the transaction.
- **Tests:** failover under load, with the time lost recorded; a restore to a chosen minute.

### Phase 11. Organisations as customers

- **Why:** a hosted service that needs an engineer for each new customer does not scale, however well its servers do. **Risk addressed:** uneven treatment, unpaid use, incomplete removal of data. **Outcome:** a customer is created, changed and removed through the product or its API.
- **Plans:** a named set of modules, people, storage and work limits. An organisation has a plan and may have its own value for any limit; it builds on module entitlement, the storage limit and 21aa rather than replacing them. No plan limits the number of projects, requirements or change requests (C-G-05).
- **Provisioning:** one repeatable request creates the organisation, its first administrator, plan and region. Trial, active, suspended and closing are states with stated effects; a suspended customer can still export.
- **Usage:** daily figures for each organisation (active people, storage, jobs, requests), visible to its administrators and exported for billing. Counts only.
- **Leaving:** export, a waiting period, removal from the database and files, and a record that it was done; what remains in backups and for how long is stated.
- **Fair use:** request limits for each organisation and token, beside 21aa.
- Server administrators still have no access to a customer's content (I-M-05).
- **Tests:** the full life of a customer; limits at their edge; isolation between two customers on every new route.

### Phase 12. Several independent stacks (cells), and data residency

- **Why:** one database is one limit and one point of failure for every customer. **Risk addressed:** a fault or a bad release that reaches everyone, and laws on where data is kept. **Outcome:** growth by adding stacks of a known, tested size.
- A cell is a full installation. A small directory says which cell holds an organisation; it stores no content. Sign-in and addresses lead to the right cell.
- Moving an organisation uses the organisation bundle. It does not carry everything today (codes are numbered afresh, and settings owned by the operator are left out), so an exact move is a separate mode with its own checks. A read-only period during a move is accepted.
- Releases reach one cell first. A person who belongs to organisations in two cells (C-U-15) needs a design, signed off before this phase is built.
- **Build only when** the target exceeds what one stack is proven to carry, residency is needed, or a customer buys a dedicated stack.
- **Tests:** move an organisation and compare every record, link, file and code; a cell that is down does not affect another.

### Phase 13. Proof: load, failure and upgrade tests over several servers

- **Why:** a design for scale is a claim until it is measured. **Risk addressed:** finding the limit with customers on it. **Outcome:** a sizing table for replicas and servers, and proof of the targets.
- The performance tooling gains a cluster profile, keeping its safety rules (no target address, generated data only, anonymised results).
- Capacity at 2, 4 and 8 web replicas until the database is the limit; 50 organisations of mixed sizes; one customer misusing the service; a day's pattern with automatic scaling.
- Under load: remove a pod, a server, a zone and the database primary; roll out a release; fill the queue. Each has an expected result written before the run.
- Anything that misses a target is fixed, with a measurement before and after. Results go to `docs/performance.md`. This needs cloud servers, at a cost the user approves before the run.

### Phase 14. Operating the service

- **Why:** customers buy an operated service, not a chart. **Risk addressed:** long outages and support staff with uncontrolled access. **Outcome:** a person who did not build it can run it.
- Runbooks for each alert, failover, restore, key rotation, a customer who overloads the service, and a security incident. A practice of each.
- A status page and maintenance notices, using the announcement feature where it fits. Support access to a customer's data only by that customer's invitation, for a limited time, and audited.
- Vendors (hosting, mail, billing) are assessed under the vendor policy. If question 9 is agreed, the availability controls and capacity reviews are written and mapped.

### Phase 15. MCP verification with a fresh AI session

- **Why:** Phase 3 changes how clients connect, and Phases 2 and 11 may add tools. **Risk addressed:** tests that pass while a client cannot connect. **Outcome:** a fresh AI session, with local data and a temporary token, completes plain-language tasks against two MCP replicas. Results for each tool in `docs/decisions.md`; the token is revoked.

### Phase 16. Documentation website, README, architecture, SOC 2 check

- **Why:** an operator can use only what is documented. **Outcome:** installation on Kubernetes, choosing a size, worker pools, upgrades, observability and the customer life cycle; glossary terms (worker pool, cell, plan); the architecture diagram of section 2 as built; the SOC 2 policies and matrix for access, change, operations, retention and vendors; the statements "PgBouncer is not supported" and "one leader runs all background work" corrected.

### Phase 17. Security review

- **Why:** this plan adds network paths, credentials and work that runs away from the request that asked for it. **Risk addressed:** a control that held on one host and does not hold on many. **Outcome:** Dependabot, code-scanning, dependency, image and chart findings fixed by upgrade or in code, and an identify, verify, remediate review of: job isolation between organisations, network policies, secrets, the pooler (no state shared between customers), provisioning rights, the cell directory, and support access. Recorded in `docs/decisions.md`.

### Phase 18. Local CI review

- **Why:** the pipeline should pass on its first run. **Outcome:** every job in `.github/workflows/` run locally, including the new chart and cluster jobs, each failure fixed at its cause; skipped jobs listed with reasons.

## 6. Do now, whatever is decided

- **The digest fault:** Phase 21ab of the review plan. It affects today's single-server customers and is a small change on its own.
- **21z is built with Phase 2 in mind:** a job names its kind and organisation, workers are started by a role setting, and nothing assumes one worker. This costs little now and avoids a rewrite.
- **Released migrations follow the rule of Phase 5** from now on, since a schema cannot be made compatible afterwards.

## 7. Standing checklist per phase

- The single-host Compose installation still starts with one command, and its tests pass; a new setting has a default that changes nothing.
- Work that moves to a queue keeps its permission checks, audit events and time limits.
- A new process, port or credential: least privilege, IPv4 and IPv6, a health probe, a documented setting, a backup decision.
- Core and module boundary: roles, job kinds, pools and limits are registered, never listed by module in core.
- Statement and write ceilings hold; anything on a hot path is measured before and after.
- SOC 2 policies consulted for access, operations, retention, encryption and vendors; decisions tagged and recorded.
- The user commits.

## 8. Risks

| Risk | Mitigation |
|------|------------|
| Building for scale that is not needed | Phase 0 targets, three milestones, and stated conditions for Phases 11 and 12 |
| Self-hosted customers get a harder product | First principle; the Compose tests stay in CI |
| PostgreSQL as queue, lock and message bus becomes the limit | Measured in Phase 13; the queue has one interface |
| A pooler returns one customer's session state to another | Transaction mode only, session settings guarded, reviewed in Phase 17 |
| Work is done twice after a crash | Only kinds that are safe to repeat are retried; schedules run once for each due time |
| Costs of cloud tests | An approved budget before each run, and removal of the servers afterwards |
| The project now maintains two ways to deploy | One image and one set of settings; both are tested in CI |

When the table reads 19 / 19: move this file to `docs/plans/completed/` and run `scripts/check_doc_links.py` (see `CLAUDE.md`, "Plan Lifecycle").
