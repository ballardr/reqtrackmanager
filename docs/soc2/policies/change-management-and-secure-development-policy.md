# Change Management and Secure Development Policy

| | |
| --- | --- |
| Policy Owner | **[Name / Title]** |
| Approved By | **[Name / Title]** |
| Effective Date | **[YYYY-MM-DD]** |
| Review Cadence | Annually, and upon material change to the development process or tooling |
| Applies To | Engineering |

## Purpose

Satisfies CC8.1 (authorizes, tests, and approves changes to software and infrastructure) and the CC6.8/CC7.1 secure-development-adjacent expectations. See [trust-services-criteria-mapping.md](../trust-services-criteria-mapping.md) §CC8.

## Scope

Covers all changes to the ReqTrackManager application code, database schema, and infrastructure-as-code (`deployments/full/docker-compose.yml` and related config).

## Policy

1. **Changes are made in isolated environments before touching production.** A dedicated development/test Compose stack (`tests/container/`) is structurally separate from the production stack (`deployments/full/docker-compose.yml`) — this is not just a convention but an enforced separation, born from a real incident where a shared stack led to the test suite wiping a live database (see `docs/decisions.md`). No change should ever be validated by running test tooling against the production stack.
2. **Automated tests are required for new functionality and bug fixes**, and the existing suite must continue to pass. As of the last hardening pass this comprises 189 backend tests (`backend/tests/`) and a full browser-driven Playwright E2E suite (`tests/playwright/`) covering golden-path workflows, permission boundaries, and — specifically — adversarial "attempt to bypass a workflow guarantee" scenarios.
3. **Database schema changes go through Alembic migrations**, applied automatically (and only) on backend startup — never applied by hand against a running database.
4. **Security-sensitive changes get an explicit, structured security review** before being considered complete — this codebase's practice is a three-phase identify → independently re-verify (false-positive-filtered) → remediate process, documented for every pass in `docs/decisions.md`.
5. **Every significant design or security decision is recorded with its rationale** at the time it's made, in `docs/decisions.md` — not reconstructed after the fact. This gives CC8.1's "documents changes" requirement a genuine paper trail rather than relying on commit messages alone.
6. **Dependencies are pinned**, not left floating — `backend/requirements.txt` and `frontend/package-lock.json` fix exact versions, so a rebuild doesn't silently pull in a new (and unreviewed) dependency version.
7. **Changes are approved before being merged/deployed.** **[Company must define the actual approval mechanism — see Known Gaps.]**
8. **Contributions carry a licence grant.** A pull request is accepted only when every commit author is a maintainer, an automation account or has signed the contributor licence agreement (`CLA.md`, `.github/cla-signatories.json`), enforced by the `cla` CI job (`scripts/check_cla.py`). The maintainer and automation lists are read from the base branch, so a pull request cannot exempt itself. Control purpose: the provenance and the right to license each contribution under both of the product's licences.

## Diagram: change lifecycle

Read this left to right as the path a change takes from idea to production. The "Security review?" branch is a genuine decision point, not a formality — the two hardening passes recorded in `docs/decisions.md` are real instances of a change (a large new feature area) triggering exactly this branch and producing fixes before the change was considered complete.

```mermaid
flowchart LR
    Design[Design / requirement] --> Implement[Implement against tests/container stack]
    Implement --> Test[Automated tests: backend pytest + Playwright E2E]
    Test --> SecCheck{Security-sensitive change?}
    SecCheck -->|yes| SecReview[Structured security review: identify, verify, remediate]
    SecCheck -->|no| Record[Record decision + rationale in decisions.md]
    SecReview --> Record
    Record --> Approve[Approval]
    Approve --> Deploy[Deploy: docker compose build/up against production stack]
    Deploy --> Verify[Post-deploy verification: /health, /metrics, smoke test]
```

## Roles and Responsibilities

| Role | Responsibility |
| --- | --- |
| Engineering | Writes tests, follows the isolated-environment workflow, documents decisions |
| Reviewer/approver | Approves changes before deployment — **[Company must name this role]** |
| Information security owner | Determines which changes require a security review |

## Implementation in ReqTrackManager

This is one of the better-evidenced policies in this package precisely because the codebase's own working conventions already closely match what CC8.1 asks for — the gap was formalizing CI enforcement, not inventing a process from nothing. See `docs/decisions.md` for the running record and `docs/deployment.md`'s "Two separate Compose stacks" section for the environment-isolation rationale.

- **CI enforcement**: `.github/workflows/ci.yml` — `frontend` (lint/type-check/build/Storybook tests), `backend-tests` (the real `tests/container/docker-compose.yml` stack; pytest with coverage and a failing threshold, JUnit reporting; the tests that read the whole repository, run with the checkout mounted; `ruff check`), `e2e-tests` (the full Playwright suite), `dependency-scan` (`pip-audit` on the backend and mcp-server requirements, `npm audit --omit=dev` at high on the frontend and Playwright lockfiles), `licences` (the licence guard: every shipped dependency judged against `scripts/licence_policy.json`; see the vendor policy, point 11), `image-scan` (production images built and scanned with Trivy for fixable HIGH/CRITICAL findings, started with the test jobs so a finding fails the run early) and `docker-build` (needs all of the above; builds each production image for `amd64` and `arm64` on a native runner, smoke tests and Trivy-scans the `arm64` images, and pushes untagged digests to ghcr.io on `main` only; a pull request never pushes) and `docker-publish` (on `main`, only after every `docker-build` leg passed, assembles the tags as multi-arch manifests). The documentation site's `npm audit` gates as well.
- **Coverage threshold**: `--cov-fail-under=93.2`, the published backend figure (95.2% on 2026-10-22) minus two points. It is raised when coverage rises and never lowered to make a run pass.
- **What reaches a running demonstration**: only images published by CI from a passing `main` build, pulled by `scripts/demo.sh --pull` (a failed pull keeps the current images; an unhealthy new image stops the run with the previous images retained under `:previous`; no automatic rollback across a migration). Developer and test runs build the working tree and never load the published-image overlay.
- **Code owners**: `.github/CODEOWNERS` names the reviewer GitHub requests on every pull request.
- **Report layouts (customer content)**: a layout changes only through numbered, immutable versions, each publish audited (`version_saved`, with the author and tree hash); the working copy a person edits before that is a shared draft that nothing reads, whose individual autosaves are deliberately not audited (see the system operations, monitoring and logging policy's audit-scope exception). Discarding a draft is audited.

```mermaid
flowchart LR
    PR[Pull request] --> T[frontend, backend-tests, e2e-tests]
    PR --> D[dependency-scan]
    PR --> I[image-scan: build, Trivy scan]
    T --> B[docker-build]
    D --> B
    I --> B
    B -->|main only| M[docker-publish: multi-arch tags]
    M --> P[ghcr.io]
```

Read left to right: a vulnerable dependency or image stops the job before anything is published.

## Branch protection checklist (Company action)

The "Main Branch" ruleset (Settings → Rules → Rulesets) was applied on 2026-10-23: it is **Active** and the five CI jobs below are required. The approvals count is deliberately left at 0 (accepted exception, Known Gap 2). Only a repository admin can change it; the agent does not. Read back from GitHub on 2026-10-23:

| Setting | Found (2026-10-22) | Set to / state now | Why |
| --- | --- | --- | --- |
| Enforcement status | Disabled | **Active** (applied) | A disabled ruleset enforces nothing. |
| Required status checks (applied) | `Backend tests, coverage & E2E`, `Build production container images (not published)`, `Build, version, and push production container images` | `Frontend lint, build & test`, `Backend tests & coverage`, `E2E (Playwright) suite`, `Dependency vulnerability scan`, `Build, version, and push production container images` | The first two found names no longer exist (the job was split and renamed), so enabling them as they are would block every merge forever; the frontend job was not required at all. A name must match a job's `name:` exactly. The last name is reported by the `images-gate` job, which passes only when the version job, every image build leg and (on main) the manifest job passed; splitting the original job into a matrix had left it reporting nothing, so pull requests waited on it forever. |
| Required status check `CLA` | Not present | **Add (repository admin action, pending)** | The check runs on pull requests only; as a required check it keeps an unsigned contribution from merging. |
| Require branches up to date | On (strict) | Keep | A merge result is the one that was tested. |
| Required approvals | 0 | **Kept at 0 (User decision, 2026-10-23).** There is one maintainer and no second person who can approve. Revisit when a second reviewer exists: then 1 approval | A sole owner cannot approve their own pull request, so 1 with no bypass blocks every merge. With a bypass the owner can merge their own change; the bypass is itself an auditable ruleset event. |
| Require review from Code Owners | On | Keep (needs `.github/CODEOWNERS`, now present) | Without the file the rule has nobody to ask. |
| Bypass actors | None | None. Not needed at 0 approvals; with 1 approval and a sole maintainer the owner would need to be one | Keeps an emergency path without disabling the rule. |
| Block deletions, block force pushes | On | Keep | Protects history. |

This checklist is complete as far as it can be today; what remains is Known Gap 2.

## Known Gaps / Exceptions

1. ~~No CI pipeline~~ — **resolved.** `.github/workflows/ci.yml` runs on every push/PR to `main`; every job above is gating. See Implementation above.
2. **Accepted exception: no reviewer approval before merge (Decided by: User, 2026-10-23).** The "Main Branch" ruleset is Active, requires a pull request and the five CI jobs with strict up-to-date merging, so a failing job blocks a merge. It requires 0 approvals because the project has one maintainer and nobody else can approve; GitHub does not let an author approve their own pull request, so 1 approval would block every merge. There is therefore no segregation of duties between author and merger; the compensating controls are the CI gates, the decisions log and the security-review pass in this policy. Close it by raising the count to 1 when a second reviewer exists, then update this section and the control matrix (CC8.1).
3. ~~No automated dependency/container vulnerability scanning~~ — **resolved.** `dependency-scan` and the Trivy step in `docker-build` fail on fixable findings; existing findings were fixed by upgrades (FastAPI 0.111.0 → 0.136.3 with Starlette pinned at 1.9.0 for seven Starlette advisories; the nginx base images 1.27 → 1.30 for about 58 fixable Alpine findings; `follow-redirects` and `launch-editor` in the documentation site lockfile). The documentation site's audit gates with the others: the one finding it had been reported for (a `braces` advisory) was withdrawn by its publisher on 2026-10-23, and the audit reports nothing. Findings with no released fix are excluded from the image scan and shown again on every run. Dependency scanning does not cover the third-party images in the Compose files (PostgreSQL, SeaweedFS, Keycloak, MailHog).
4. ~~No coverage threshold~~ — **resolved.** See Implementation: `--cov-fail-under=93.2`. Frontend coverage is reported only, because the Storybook figure excludes the page logic the Playwright suite covers.
5. ~~Container images are built but not published~~ — **resolved.** `docker-build` and `docker-publish` push the backend, backup, frontend, mcp-server and docs images to ghcr.io on every push to `main` as multi-arch (`amd64` and `arm64`) manifests, tagged with the GitVersion SemVer, the commit SHA and `latest`, after the scans pass; the `arm64` images are also smoke tested and scanned before their digest is pushed.
6. **Pre-release migration convention:** during initial development, schema changes are folded into the single baseline migration rather than issued as incremental Alembic revisions (documented in `docs/decisions.md`). This is appropriate before a first production release but must stop once real production data exists — every schema change after that point needs its own forward migration, since the baseline-squash convention would otherwise require a destructive `down -v` against live data.

7. ~~No static analysis, secret scanning or dynamic scan~~ — **resolved.** `static-analysis` runs Bandit (high severity) and Semgrep (error severity; Python, TypeScript, React) and `secret-scan` runs Gitleaks over the whole history and the working tree; both gate `docker-build` and fail on a high finding with no baseline or ignore list (a reasoned `nosemgrep` marks the disaster-recovery DDL and the data migrations whose SQL is built only from literals in the code, and `.gitleaks.toml` names eight earlier commits holding fake test credentials). `.github/workflows/dynamic-scan.yml` runs OWASP ZAP weekly against the Compose test stack: passive checks of the front end and every API operation, and attacks on the operations that take a request without a bearer token. It fails on a high-risk alert or an incomplete scan. From 2026-11-23 to 2026-12-28 no weekly run completed (each was cancelled at the job's time limit as the API grew); the corrected scan was run locally on 2026-12-30 with no high-risk alert, and its first scheduled run follows the merge. Every third-party action is pinned to a commit SHA, Dependabot alerts flag vulnerable dependencies and updates are made in a reviewed change (version-update pull requests are off), and publishing runs only on `main` and in the `release` environment (whose branch rule is a repository setting the maintainer applies).

## Related Documents

[risk-assessment-policy.md](risk-assessment-policy.md), [system-operations-monitoring-and-logging-policy.md](system-operations-monitoring-and-logging-policy.md), `docs/decisions.md`, `docs/deployment.md`.
