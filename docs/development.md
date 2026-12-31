# Development Guide

This guide covers running ReqTrackManager locally to try it out or hack on it, plus the day-to-day contributor workflow: backend/frontend setup outside Docker, running the test suites, linting, and CI. For deploying a real instance, see [deployment.md](deployment.md); for the product itself, see the [README](../README.md) and [user-guide.md](user-guide.md).

## Quick start — local development / evaluation

Use the dedicated dev/test stack, **not** the `deployments/full/docker-compose.yml` (that one is production-oriented and requires real secrets — see [deployment.md](deployment.md)):

```bash
cd tests/container
docker compose up --build -d
```

This starts Postgres (its own `reqtrack_test` database, isolated from any production instance), the bundled `storage` service (S3-compatible file storage, via SeaweedFS), MailHog (SMTP catcher), Keycloak (a real OIDC provider, for testing per-organisation SSO end-to-end), the backend, and the frontend. On first boot the backend automatically runs database migrations and creates a bootstrap **server admin** user and default organisation.

Once healthy:

- **Frontend UI**: http://localhost:3000
- **Backend API / Swagger UI**: http://localhost:8000/docs
- **Backend OpenAPI schema (JSON)**: http://localhost:8000/openapi.json
- **Health check**: http://localhost:8000/health
- **Prometheus metrics**: http://localhost:8000/metrics
- **MCP server** (AI-assistant access to requirements — see [mcp-server.md](mcp-server.md)): http://localhost:8100/mcp
- **MailHog UI** (view sent notification emails): http://localhost:8025
- **Converter** (EPS and PDF logos to SVG, and Mermaid diagrams to SVG; internal network only, no published port): `docker compose exec converter python -m unittest discover -s tests` runs its tests against the real Ghostscript, poppler and diagram renderer (about two minutes: every diagram type is drawn in a process of its own). The backend's real-conversion tests (`tests/test_report_converter.py`, `tests/test_report_diagram.py`) skip when it is not reachable, so run them in the container: `docker compose exec backend python -m pytest tests/test_report_converter.py tests/test_report_diagram.py`. The diagram corpus and the reference of what each type draws are `converter/tests/diagram_corpus.json` and `diagram_reference.json` (with copies in `frontend/src/utils/`, held equal by a test); after changing the corpus or the Mermaid version run `node scripts/generate-diagram-reference.mjs` in `frontend/` and commit the three files.
- **Docs site preview** (see [Documentation website](#documentation-website) below): http://localhost:3001/reqtrackmanager/ — the app's header **Help** link opens this local copy in this stack (`HELP_URL` in `tests/container/docker-compose.yml`; set `HELP_URL` in your shell to override). A real deployment keeps the public-site default.

Default bootstrap admin login: `admin@example.com` / `ChangeMe123!`.

**Never point this stack at the internet, and never confuse it with the production stack** (`deployments/full/docker-compose.yml`) — see [deployment.md](deployment.md#two-separate-compose-stacks) for why they're kept deliberately separate.

### Demo data

To populate the running stack with a realistic, presentable dataset (a fictional drone-inspection company, two projects at different lifecycle stages, requirements at varied statuses, an approved and a pending change request, discussion threads, custom fields, and a branded report template):

```bash
cd tests/container && docker compose exec backend python scripts/seed_demo_data.py
```

Add `--for-testing` for only what the browser tests and the documentation screenshots use (about a minute and a half instead of eight): the project of this product's own records, the further example templates, the sample notifications and the service users are left out.

The demo organisation also has the custom reports a reviewer needs to see working: among them **Project overview with logo** (the white product logo, uploaded from `backend/scripts/data/logo.svg`, in front of a plate in the layout's own `plate` colour, with its own colour scheme, a serif body, sans headings, an italic footer, and the document details and document review and control snippets inserted) and the **Project Workbook** starter (one sheet per record type).

The organisation also holds **ReqTrackManager (this product)**, a project built from this repository's own documents: the requirements (`docs/requirements.md`), 480 decisions from `docs/decisions.md` (those attributed to the user, and the original design choices, Approved; decisions the agent made for the user to veto Under review; findings, bug notes and process remarks are not loaded), the SOC 2 Security and Confidentiality criteria with their assessed status, the policies as evidence and the open known gaps as risks (`docs/soc2/`), and the core architecture principles as guiding principles. Every demo account can see it. It loads from the committed fixture `backend/scripts/data/repo_demo.json`, generated by `backend/scripts/extract_repo_demo.py`; `--write` regenerates it, `backend/scripts/data/repo_demo_curation.json` holds the hand-reviewed exclusions and title rewrites, and `--check` fails when a decision, requirement or SOC 2 entry it holds was edited or removed in the documents (`backend/tests/test_repo_demo_fixture.py` runs the same check). New decisions do not count as drift, so regenerate occasionally to include them. Loading its decisions takes several minutes. On an organisation seeded earlier, `python scripts/seed_repo_demo.py` adds only this project (`--skip-gaps` leaves the known gaps out).

**Traceability & Governance** is shown at work on **Falcon-3 Inspection Drone**: its own baseline policy beside the Enforced profile's, a Preliminary Design baseline taken under both, and one draft requirement with no description that fails the Required fields check. The Governance health tab of Project status shows the check results without a refresh (the demo administrator is the check runner), and **Preview a baseline** under Project administration names the record. Falcon-3 also requires an assigned compliance standard at the Warning level (**Configuration requirements** under Governance), so the status table shows how it stands.

Six **template projects** are seeded (tick **Show templates** in the project list): Product Design and Project Management, and four from `backend/scripts/seed_template_projects.py` — Software delivery, Compliance readiness, Research and discovery, and Hardware design (an IoT data logger). Each has its own enabled modules, stage workflow with status types, component statuses switched on, Pain Point, action, decision and risk types, an overview dashboard and starter drafts (requirements, and the decisions, risks, actions, personas or engagements that fit). A template is a plain `TemplateSpec`, so another is data, not new code. On an organisation seeded earlier, `python scripts/seed_template_projects.py` adds only the templates that are missing.

Idempotent (skips if already seeded) and API-driven, same as the E2E persona dataset (`scripts/seed_e2e_dataset.py`) — this is a separate script with separate, screenshot-friendly content, not a variant of the E2E fixtures. Login as `demo.admin@example.com` / `DemoDemo123!` afterward; see the script's own docstring for the other seeded personas and their roles. This is also the dataset the README's screenshots are captured from.

### Demonstration setup and daily reset

`scripts/demo.sh` sets the stack up as a demonstration (seed, sign-in details on the login page), `--reset` starts again, and a daily reset is available either as an opt-in service or as a host timer that first pulls the latest published images (the default; `--no-pull` builds the working tree, `--sso` adds Keycloak). The demonstration is served over HTTPS by a Caddy proxy at `https://localhost` (a public host name gets a real certificate); developer and test runs of the stack keep their direct ports. Commands, options, variables, guards, HTTPS, usage metrics (collected in Prometheus and bundled with `--export-metrics`) and Microsoft Clarity are in [demo.md](demo.md).

## Backend

```bash
cd tests/container
docker compose up -d db   # needs the dev/test Postgres running (reqtrack_test)

cd ../../backend
python3.12 -m venv .venv && source .venv/bin/activate   # Python 3.12 or newer: the code uses 3.12 syntax and a 3.11 venv fails on import (SyntaxError); the backend and converter images run Python 3.15, which CI and the compose stack test
pip install -r requirements.txt
export DATABASE_URL=postgresql://reqtrack:reqtrack@localhost:5432/reqtrack_test
uvicorn app.main:app --reload --port 8000
```

Migrations run automatically on startup. To run them manually, or to create a new one: `python scripts/db.py upgrade head` / `python scripts/db.py revision -m "..."` (from `backend/`, venv active) — not bare `alembic <command>`. A first-party module's own migrations live colocated with the rest of that module's code (e.g. `app/modules/compliance/migrations/`, not the flat `backend/alembic/versions/` every module used to share) rather than in one place, and Alembic's own static `alembic.ini` config can't see that dynamically — the wrapper is what actually resolves every registered module's migration directory before dispatching to Alembic, so it still walks the full chain correctly. See [docs/modules.md](modules.md)'s own migration section for the full module-authoring convention.

**Backend tests** live under `backend/tests/` (core/cross-cutting) and, for a first-party module, colocated at `backend/app/modules/<key>/tests/` instead (Compliance's own tests are there, not in `backend/tests/`, as of a plans/completed/compliance-module-plan.md Phase 11 follow-up) — `pytest` from `backend/` discovers both automatically, no separate invocation needed. They run against their own dedicated `reqtrack_pytest_test` database, never `reqtrack_test` (the dev/demo database the stack above and Playwright use) — `backend/tests/conftest.py` unconditionally rewrites whatever `DATABASE_URL` it's given to that database name (same host/port/user/password, just a different name) before any test runs, and creates it automatically if it doesn't exist yet. This is deliberate: the suite drops and recreates the entire schema at the start of every session and truncates every table after every test, which used to make `reqtrack_test` unsafe to run pytest against while also using it for manual/demo testing (see `docs/decisions.md`) — pointing pytest at its own database removes that conflict entirely, regardless of what `DATABASE_URL` you pass it. `tests/conftest.py`'s own `*_test`-suffix guard still applies as a backstop (it refuses to start against a database not ending in `_test`).

**Storage canary.** If the file storage the stack uses is full or unreachable (the Docker VM disk filling with build cache is the usual cause, and shows up as unrelated upload specs failing with a 500), the backend test `tests/test_storage_health.py::test_real_configured_storage_accepts_writes` and the Playwright `globalSetup` (`tests/playwright/global-setup.ts`, via `GET /api/v1/system/storage-health`) fail up front naming the cause. Free space with `docker builder prune -af`.

```bash
cd tests/container && docker compose up -d db mailhog   # db: reqtrack_test and reqtrack_pytest_test; mailhog: test mail on localhost:1025
cd ../../backend && source .venv/bin/activate
DATABASE_URL=postgresql://reqtrack:reqtrack@localhost:5432/reqtrack_test pytest -n 4 -q   # actually runs against reqtrack_pytest_test_gw0..gw3
```

Run the full suite with `-n 4`, as CI does (`pytest-xdist`, in `requirements.txt`): each worker gets its own database (`reqtrack_pytest_test_gw0`, `_gw1`, ...), so they never interfere. The full suite takes about 31 minutes that way on a 12-core host (CI: about 26 on its four-core runner with coverage) and about 95 minutes without `-n`. For a quicker loop leave out the slowest tests with `-m "not slow"` (114 tests, about a tenth of the work: the files and tests that take ten seconds or more are marked `slow`); CI and the pull-request check always run all of them. Use plain `pytest -q` for a single file or test, and never start a second pytest run while one is going: two runs share the same databases.

Memory, not cores, limits the worker count: a pytest worker holds about 0.5 GB and the stack's own API runs four processes of about 0.4 GB each, so on an 8 GB Docker VM `-n 4` is the ceiling. A worker killed by the out-of-memory killer fails whichever test it was running (`worker 'gwN' crashed`). Start the stack with `BACKEND_WORKERS=1 docker compose up -d backend` when only pytest will use it (CI does) to free about 1.5 GB. After copying files into the container with `docker compose cp`, run `docker compose exec -u root backend chown -R app:app /app/tests`, otherwise pytest cannot cache its rewritten test modules and each worker spends about a minute recompiling them.

Or run them inside the dev/test stack's own backend container:

```bash
cd tests/container && docker compose exec backend pytest -n 4 -q
```

Because pytest never touches `reqtrack_test`, running it doesn't disturb the dev/test stack's own manually-seeded data, demo data, or bootstrap admin user — no restart or reseed needed afterward, and it's safe to run pytest and use the UI/Playwright against the same running stack at the same time.

**Linting** (N-E-04): `ruff` is configured in `backend/pyproject.toml` — `ruff check app` (or `tests`) from `backend/`. `B008` (function calls in argument defaults) is deliberately disabled since FastAPI's `Depends(...)` dependency-injection idiom is exactly that pattern.

**Type checking**: `mypy` (configured in `backend/pyproject.toml`; the stub packages for boto3, psycopg2, qrcode, reportlab, openpyxl and lxml are pinned in `backend/requirements.txt`) is run with `python scripts/check_mypy.py` from `backend/` (a few seconds on a warm cache). There is no baseline, so the check fails on any error: fix it in the code (narrow the `Optional`, correct the annotation) and do not add `# type: ignore`, a `cast` to silence it, or a looser setting in `pyproject.toml`. Shared helpers keep the fixes short: `services.lookups` (`get_or_404`, `project_or_404`, `present`) in the application and `tests/db_helpers.py` (`must_get`, `must_scalar`, `audit_detail`, `registered_module`) in tests. Run it with the project virtualenv (`.venv/bin` first on `PATH`), not a global mypy, which lacks the dependencies.

## Frontend

```bash
cd frontend
npm install
npm run dev      # http://localhost:3000, proxies to VITE_API_BASE_URL (default http://localhost:8000)
npm run build    # type-checks with tsc, then builds; fails on a chunk size breach (vite-plugins/bundleBudget.ts)
npm run lint     # ESLint (N-E-07): TypeScript + React Hooks + Fast Refresh rules
npm run storybook       # component explorer at http://localhost:6006, with a light/dark theme toggle
npm run build-storybook # static Storybook build
npm run test-storybook  # runs every story as an automated test (real Chromium via Playwright), both themes included
npm run test-storybook -- --coverage   # same, plus a v8 coverage report (frontend/coverage/) — needs `npx playwright install --with-deps chromium` first if you haven't run Storybook/its tests before
```

Coverage today only reflects the files actually exercised by a story (`*.stories.tsx`) — most page-level logic is instead covered by the Playwright E2E suite below, which this number doesn't measure, so don't read a low frontend-coverage % as "untested."

### Changing frontend dependencies

CI (`ci.yml`) and `frontend/Dockerfile` both install with Node 26; `frontend/.nvmrc` pins the same major version for local use (`nvm use` from `frontend/`, or let `nvm`'s shell integration auto-switch on `cd`). Keep all three in lockstep if Node is bumped again in future — a locally-installed Node on a different major version bundles a different npm major version, which can resolve transitive optional dependencies differently and write a `package-lock.json` that *looks* complete but that a different npm version's `npm ci` rejects with "Missing: `<pkg>` from lock file" — the lockfile is valid, just for a different npm version. See [decisions.md](decisions.md) for a real instance of this.

Playwright is the exception to "caret ranges are fine": `playwright` (`frontend/`) and `@playwright/test` (`tests/playwright/`) are pinned to exact versions, and the matching `mcr.microsoft.com/playwright:vX.Y.Z-noble` image tags in `ci.yml` must be bumped in the same change (the npm package and browser build must be the same release, or the browser fails to launch and the run executes zero tests). `scripts/check-playwright-image-sync.py` enforces this: it runs as the first step of the `frontend-shard` and `e2e-tests` CI jobs and in the pre-commit hook when `ci.yml` or either lockfile is staged.

After adding, removing, or bumping any dependency in `frontend/package.json`, regenerate the lock file with:

```bash
frontend/scripts/sync-lockfile.sh                    # sync package-lock.json to the current package.json
frontend/scripts/sync-lockfile.sh some-package@1.2.3  # add/bump a package — args pass through to npm install
```

It refuses to run if the active Node's major version doesn't match `frontend/.nvmrc`, then reinstalls from scratch and re-verifies the result with `npm ci`.

A pre-commit hook also backstops this automatically: `npm install` in `frontend/` wires up `core.hooksPath` to the repo's tracked `.githooks/` directory (via the `postinstall` script), and `.githooks/pre-commit` runs `npm ci --dry-run` (fast, writes nothing to disk) whenever `frontend/package.json` or `package-lock.json` is staged, blocking the commit if they're out of sync — the same hook also covers `docs/website/package.json`/`package-lock.json` (see [Documentation website](#documentation-website) below).

**What the pre-commit hook runs, and how long it takes.** `.githooks/pre-commit` reads the staged file list once and runs only the checks whose guarded files are staged (a test, `backend/tests/test_pre_commit_hook.py`, runs the real hook against stub checks to pin which check fires for which file). On a typical commit it takes about one second; a commit that stages a dependency file adds `check_licences.py` (about 0.5 s) and `npm ci --dry-run` (2 to 3 s per project). The documentation-link check runs as `check_doc_links.py --staged`, which scans only the staged files, because a change to one file can only break the references that file makes; it scans the whole repository when the commit deletes or renames a file, adds a plan or edits the checker itself (anything that can break another file's references), and CI's `docs` job always scans everything. `check_health_probes.py` and `check_licences.py` read the file list from git instead of walking `node_modules`.

**Module file ownership.** `scripts/check_module_ownership.py` (pre-commit when a source file is staged, CI `docs` job, `backend/tests/test_check_module_ownership.py`) fails a tracked file outside a module's directories whose imports, module addresses or file name make exactly one module its subject: move it to `backend/app/modules/<key>/tests/`, `tests/playwright/tests/modules/<key>/` or the module's `seed_demo.py` / `seed_e2e.py`, or add a `module-ownership-ok: <reason>` line when the file is a core mechanism that uses the module as one fixture. `python3 scripts/check_module_ownership.py --write-inventory` rewrites `docs/module-file-ownership.md`, which lists each such file with its reason. A module's sample data is added through `ModuleDefinition.seed_hooks`, never by editing a seed script (`docs/modules.md` §4l26).

**Module screen coverage.** `scripts/check_route_specs.py` (pre-commit when a module registration or a specification is staged, CI `docs` job, `backend/tests/test_route_specs.py`) fails a screen a module registers (a route, an administration section or an organisation resource section) that no Playwright specification opens. Add the visit to the module's specification (a settings section goes in its `settings-screens.spec.ts` through `expectScreenOpens`), or put `route-spec: <address>` in a specification that reaches the screen by a click (`docs/modules.md` §4l33).

**Interface coverage.** `python scripts/interface_coverage.py --write` (project virtual environment) regenerates `docs/interface-coverage.md` and `.json`; `--check` (and `backend/tests/test_interface_coverage.py`, about 70 s) fails a backend operation that no screen reaches and that has no `no_screen` or `interface_gaps` declaration, and a declaration that matches nothing. `tests/playwright/tests/interface-coverage-walk.spec.ts` opens each screen the report names (`docs/modules.md` §4l44).

**Consistency report.** `docs/consistency-report.md` compares every module and record type on fixed dimensions; `python scripts/generate_consistency_report.py` (from `backend/`, project virtualenv) rewrites its generated matrices and `--check` fails when they are stale. Re-run it when a module's lifecycle, roles, navigation, vocabularies or registrations change.

**Table inventory.** `python scripts/generate_table_inventory.py` (from `backend/`, project virtualenv) rewrites the list of every table, grouped by the model file or module that defines it, in `docs/solution-architecture.md`; `--check` and `backend/tests/test_table_inventory.py` fail when a table is missing from it. Run it when a model adds, renames or removes a table.

**Comment style.** `scripts/check_comment_style.py` (pre-commit as `--staged`, which reads only the staged files and never the rest of the repository; CI `docs` job, `backend/tests/test_comment_style.py`) fails a source comment or docstring that refers to a conversation or review, carries a date, narrates history (`previously`, `no longer accepts`) or cites a plan phase, so comments state what the code does now; history belongs in `docs/decisions.md` and git. A comment that must keep such a word in its domain meaning carries `comment-style-ok: <reason>`. `--candidates` also lists comment blocks over three lines and module docstrings over ten lines, which are judged in review and never fail the check.

**Query order.** `scripts/check_query_order.py` (pre-commit as `--staged`, CI `docs` job, `backend/tests/test_query_order.py`) scans `backend/` and fails a query that can return several rows and has no `ORDER BY`, because Postgres gives no defined order without one and a list, an export or an asserted sequence then passes on one run and fails on another. It follows a `select(...)` through a local variable and flags a result read as a sequence (`.all()`, iteration, `list(...)`, an index, `.first()` of an unordered query); aggregates, single-row reads, subqueries and results read through `set`, `sorted`, `len`, a dict or a set comprehension pass. A deliberate exception carries `query-order-ok: <reason>` on a line of the statement or the line above it. `--summary` counts the findings per directory. A statement built in one function and run in another, or by a helper that takes the statement as a parameter, is not seen.

## Documentation website

The public documentation site lives at [docs/website/](../docs/website/) (Docusaurus), covering everything in [docs/plans/completed/docs-website-plan.md](plans/completed/docs-website-plan.md)'s "Site structure." To preview it locally with live reload:

```bash
cd docs/website
npm install
npm start   # http://localhost:3000 (a separate dev server — stop the app's own frontend dev server first, or pass --port)
```

`npm run build` produces the static site in `docs/website/build/` and fails on any broken internal link or anchor (`onBrokenLinks`/`onBrokenAnchors: 'throw'` in `docusaurus.config.ts`) — this is what CI's `docs` job runs. `npm run serve` serves that production build locally (what the `docs` service in the dev/test Compose stack below also does, so a container-based preview exercises the same static output GitHub Pages will).

The build does not check diagrams, because Docusaurus draws them in the browser. `node scripts/check_mermaid.mjs` (repository root, after `npm ci` in `docs/website`; CI `docs` job) parses every Mermaid block of every Markdown file and names the file and line of one that is not valid.

For a preview that doesn't need a local Node install, or to see it alongside the rest of the running stack, the dev/test Compose stack above also runs it as the `docs` service (`docker compose up --build -d docs` from `tests/container/`) — see [Quick start](#quick-start--local-development--evaluation) above for the URL. It has no `depends_on`: the docs site is fully static and independent of `db`/`backend`/everything else in that stack.

Changing `docs/website/package.json` follows the same lockfile-sync discipline as the frontend: run `docs/website/scripts/sync-lockfile.sh` (it refuses to run under the wrong Node major version, per `docs/website/.nvmrc`) rather than a bare `npm install`.

### Documentation screenshots

The images in `docs/website/static/img/screenshots/` are taken by a script, never manually, so every image shows the same demonstration data and is refreshed in one run when the interface changes.

```mermaid
flowchart LR
    S["scripts/docs-screenshots.sh"] --> C["Throwaway Compose project docs-shots<br/>(ports 13000 and 18000, own volumes)"]
    C --> D["seed_demo_data.py --for-testing<br/>(about two minutes)"]
    D --> P["Playwright: manifest files,<br/>one entry per image"]
    P --> I["docs/website/static/img/screenshots/"]
    P --> X["Stack removed (unless --keep)"]
```

```bash
scripts/docs-screenshots.sh                    # build, start, seed, take every image, remove the stack
scripts/docs-screenshots.sh --keep --only requirements-list,risk-matrix   # a few images; the stack stays for the next run
scripts/docs-screenshots.sh --list             # images in the folder that have no entry in the manifest
scripts/docs-screenshots.sh --down             # remove the stack and its volumes
python3 tests/playwright/docs-screenshots/compare.py <dir-of-new-images>   # which images differ most from the committed ones
```

- **It never touches the development stack.** The stack is its own Compose project with its own database, so the data of earlier test runs cannot leak into an image. Use `--out <dir>` to write elsewhere and compare with `compare.py` before replacing the committed images.
- **An entry** in `tests/playwright/docs-screenshots/` (`manifest.ts`, `manifestPages.ts` or, for reports, `manifestReports.ts`) is a file name and the steps that open the page or dialog: `ctx.project`, `ctx.rail`, `ctx.open`, `ctx.admin`, `ctx.orgAdmin`, `ctx.scrollTo` and `ctx.shot`. An entry states the record-type names it needs (`terms`): the demonstration project's own "Spec" and "ECR", or the product's names, which the run sets once.
- **Add an image**: append an entry, run it with `--only`, read the image, then reference it from the page of `docs/website/docs/` that shows it. The images are 1440 x 900 unless the entry asks for the whole page.
- **Every image has an entry**: `--list` names any that does not. Entries that change data (the organisation's project policy control) put it back before they end.
- It uses the Playwright library directly; the MCP browser tools are not involved. Dismiss the demonstration notice before an image (the helper does).

## Performance profiling

[perf/README.md](../perf/README.md) describes the portable profiling runner (`perf/run_profile.sh <host-label> --plan|--quick|--full`): an isolated Compose project, dataset tiers from 30 to 20,000 requirements per project, Locust scenarios, and anonymised results bundles under `perf/results/`. It is run manually on the hosts that matter; CI never runs timed performance tests, only the tests that pin its safety and the dataset generator (`backend/tests/test_perf_runner.py`, `test_perf_dataset.py`).

To see where the backend's memory, CPU or database statements go, add `--profiling cpu|heap` to a run or merge `docker-compose.profile.yml` over the development stack (the `profile` image target with memray and py-spy, and `PROFILE_MODE`, which writes per-route statement counts as files and adds no endpoint); see "Profiling the backend" in [perf/README.md](../perf/README.md). The tests that pin it are `backend/tests/test_profiling.py` and `test_perf_runner.py`.

## End-to-end tests

Requires the dev/test stack running:

```bash
cd tests/container && docker compose up --build -d

cd ../playwright
npm install
npx playwright install --with-deps chromium
npm test
```

**Writing specs that survive a shared, growing database.** The e2e data
persists between runs and grows with every disposable project/requirement a
spec creates, so:

- Open seeded projects and requirements with `openProject`,
  `openRequirementByName` or `openRequirementByCode` (in
  `tests/e2e-workflows/helpers.ts`). They search first, so they work no
  matter which page of a paginated list the row lands on. Never click a
  name you assume is on page one.
- Clean up shared state you change with `onCleanup(fn)` plus
  `installCleanupHook()` at the top of the `describe`. Use API calls with
  `apiHeaders(request, email)`, never `page`. This runs in `afterEach`,
  which still runs when a test times out; a `finally` in the test body
  doesn't get the chance, because the page is already closed.
- A scenario that needs more than about 12 seconds on an idle host is split
  into a `test.describe.serial` group, because each test has its own 30-second
  limit. The group makes its disposable organisation once in `beforeAll` on a
  page from `browser.newContext()`, calls `holdCleanupsForGroup()` after the
  setup and `installCleanupAfterAll()` in the group, so the organisation
  survives the per-test hook until the group ends. A time budget in a test
  scales with the host's measured speed or compares two sizes
  (`frontend/src/testing/timeBudget.ts` for stories); a fixed wall-clock limit
  fails on a busy host.
- If a test writes to a project in bulk or changes its structure (imports,
  exports, stage approval, renames), use its own project from
  `createDisposableProject`, which archives it afterwards. Likewise, never
  deactivate, ban or re-prefer (view mode, collapsed sections) a shared
  persona that other specs log in as. Create a throwaway account, or set
  the preference explicitly and reset it in `onCleanup`.
- Await a save before reloading (`clickAndAwaitSave`), or the reload can
  cancel it.
- Keep each test well inside its 30s budget, aiming for under about 60%
  locally, since CI runners are slower. Split long journeys, and do setup
  that isn't under test through the API.

## Quick loop for a change in progress

The full suites are what CI and the pull-request check run; while working, run only what the change can affect.

| Area | Command | Notes |
|------|---------|-------|
| Backend, the files you changed | `docker compose exec -T backend python -m pytest -n 2 tests/test_x.py -q` | Add `-m "not slow"` to a wider run to leave out the 114 slowest tests. |
| Backend, any order | `pytest -n 4 --shuffle-seed 1` | Runs the tests in a random order fixed by the seed (the same on every worker); a failure that appears only shuffled is a test that depends on another. |
| Playwright, the specs you changed | `cd tests/playwright && npx playwright test --project=default --no-deps --workers=2 e2e-workflows/x.spec.ts` | Two workers are what CI runs per shard and what a 12-core host with the stack on it runs reliably; four make the longest specs exceed their 30-second limit under load. The `global-state-mutators` project is the serial one: run it with `--project=global-state-mutators`. |
| Storybook, the stories you changed | `cd frontend && npx vitest run --project=storybook src/path/X.stories.tsx` | The full run is about 14 minutes on a 12-core host; CI splits it over three jobs. |
| Git hooks | automatic | About one second on a typical commit (see above). |

After copying files into a running container with `docker compose cp`, correct their owner (`docker compose exec -u root backend chown -R app:app /app/tests`); see the backend section above for why.

## Continuous integration

`.github/workflows/ci.yml` runs on every push/PR to `main` (and on demand via `workflow_dispatch`):

- **`frontend-shard`** (three jobs) and **`frontend`** — the Storybook/Vitest suite above is split into three shards (`vitest run --project=storybook --coverage --shard=i/3 --reporter=blob`); shard 1 also runs the lint, the type-check and build and the lazy-loading check. The `frontend` job (named `Frontend lint, build & test`, the check the repository requires) downloads the shards' blob reports, merges them into the one coverage report and JUnit file (`vitest --merge-reports`), fails if a shard did not report, if a story failed or if no story ran, and reports the result as a check via the JUnit report plus a job-summary percentage and a downloadable HTML report.
- **`backend-tests`** — the full backend pytest suite with coverage (check + job-summary percentage + downloadable HTML report) against the real dev/test Docker Compose stack (`tests/container/`), the same one you run locally, then `ruff` lint and the `mypy` check. Fails if line coverage drops below the `--cov-fail-under` figure in `ci.yml` (the published figure minus two points; raise it when coverage rises, never lower it to pass a run).
- **Backend tests that read the whole repository** — a step of `backend-tests`. The backend image holds only `backend/`, so a test that reads the front end's sources, a check script or a workflow file skips itself there. The step runs exactly those tests again with the checkout mounted (`scripts/checkout_tests.py select` reads them from the first run's JUnit report) and fails if one still finds no repository. A new test of that kind needs only a `skipif` with a reason such as "repository checkout not available".
- **Finding flaky tests** — the `backend-tests` job runs the suite in a random order seeded by the run id (printed in the step; reproduce with `pytest -n 4 --shuffle-seed <seed>`), so a test that depends on another or on an unordered query fails on its pull request. The scheduled `flake-hunt` workflow (nightly, or run it from the Actions tab) runs every story shuffled with every CPU busy. A failure is a race or an order dependence to fix at its cause, never with a retry, a longer timeout or a skip. The recurring causes and their shared remedies: a stateful fake built once in `meta.args` (use `testing/freshArgs`); a first download of lazily loaded editor code (the preview preloads it for every story through `testing/lazyEditors`); work with no time bound of its own, such as encoding a PNG (await the result, as `nextDownload` does). The preview empties the product's browser storage before every story.
- **`e2e-tests`** — three shards, each with the full dev/test stack of its own (so a spec that changes deployment-wide settings cannot reach another shard). Shard 1 also runs the mcp-server's own pytest suite and `ruff` lint, checks that every Playwright test is in exactly one shard (`scripts/check_playwright_shards.py`) and runs the serial `global-state-mutators` project once; every shard then runs its third of the parallel project (`--project=default --no-deps --shard=i/3`). The **`e2e-suite`** job (named `E2E (Playwright) suite`, the check the repository requires) passes only when every shard passed.
- **`dependency-scan`** — `pip-audit` on `backend/requirements.txt` and `mcp-server/requirements.txt` (resolves transitive packages too) and `npm audit --omit=dev --audit-level=high` on the frontend, Playwright and documentation site lockfiles. A finding is fixed by upgrading the package; there is no ignore list. To reproduce locally: `pip install pip-audit && pip-audit -r backend/requirements.txt`, and `npm audit --omit=dev` in the folder.
- **`licences`** — `scripts/check_licences.py --live`: the licence guard (see [Licence guard](#licence-guard)). Gates `docker-build`.
- **`cla`** — pull requests only: `scripts/check_cla.py` requires every commit author to be a maintainer, an automation account or a signatory of the current [CLA.md](../CLA.md) (see [CONTRIBUTING.md](../CONTRIBUTING.md)). Maintainers and automation are read from the base branch's copy of `.github/cla-signatories.json`, so a pull request cannot exempt itself. The ruleset's required checks include it.
- **`static-analysis`** and **`secret-scan`** — security-specific scans that gate `docker-build` (see [Security scanning](#security-scanning)).
- **`publish-badges`** — runs after both jobs above (`needs:`), regardless of whether they passed (best-effort; never fails the pipeline). Turns each side's coverage/JUnit output into the four `shields.io` endpoint badges at the top of the README (backend tests + coverage, Storybook tests, frontend coverage), and pushes them to a dedicated `badges` branch. A dedicated job rather than a step inside `frontend`/`backend-tests` specifically because those two run in parallel — either publishing its own badges independently would force-push over the other's files nondeterministically depending on which finished last.
- **`image-scan`** — no `needs`, so it runs alongside the test jobs and fails within minutes rather than after the ~40 minute suites. Builds the production backend/frontend/mcp-server/converter/docs-site images (the docs image with a `/docs/` base path, smoke tested) and scans every image with [Trivy](https://trivy.dev): a HIGH or CRITICAL finding whose fix the image can install fails the job (a finding with no released fix, or an Alpine fix not yet published for the image's architecture, is printed as a warning and counted again on the next run). To reproduce, `python3 scripts/image_scan_gate.py --trivy-image ghcr.io/aquasecurity/trivy:0.77.0 <image>`. A base-image finding is fixed by moving the base image or running `apk upgrade` in the Dockerfile, never an ignore file.
- **`version`** — computes the [GitVersion](https://gitversion.net/) SemVer (`GitVersion.yml`, `mode: ContinuousDeployment` — see that file's own comment for why not `Mainline`, which GitVersion 6 removed) and the build date once, so every image leg tags and labels identically.
- **`docker-build`** — gated on `frontend`, `backend-tests`, `e2e-suite`, `dependency-scan`, `licences`, `image-scan`, `restore-test`, `static-analysis`, `secret-scan` and `version` passing. A matrix of the six production images (`backend`, `backup`, `frontend`, `mcp-server`, `converter`, `docs`) × `amd64` and `arm64`, each leg on a native runner of its architecture (`ubuntu-latest`, `ubuntu-24.04-arm`) rather than under QEMU. Every leg builds on every run, pull requests included, so an architecture-specific build break fails the PR. The `arm64` legs also load the image and run [`scripts/smoke_test_image.sh`](../scripts/smoke_test_image.sh) (the backend starts against a throwaway PostgreSQL, runs migrations, logs in and lists projects; the others start and answer on their health/static endpoints) and the same Trivy gate as `image-scan`; only a leg that passes pushes its digest (untagged), and never on a pull request. An image that names no release (`mcp-server`, `converter`, `docs`: the `reuse` flag in the matrix) first checks whether `ghcr.io/<owner>/<repo>-<image>:src-<tree>` exists, where `<tree>` is the git tree of its build directory; if it does, the leg still builds, smoke tests and scans, but pushes nothing. Run the smoke test yourself on any Docker host with `scripts/smoke_test_image.sh backend <image> [expected-arch]`. Unit, backend and Playwright tests stay `amd64`-only; the smoke test is the `arm64` gate.
- **`docker-publish`** — runs on `main` only, after every `docker-build` leg passed. Assembles each image's two digests into one multi-arch manifest list tagged with the SemVer, the commit SHA and `latest` (and, for a `reuse` image, `src-<tree>`; an unchanged `reuse` image has no digests and gets the same three tags on the image that already carries `src-<tree>`, so its digest does not change and a host pulls nothing new), pushes to `ghcr.io/<owner>/<repo>-{backend,backup,frontend,mcp-server,converter,docs}`, and fails if either platform is missing from a result. See [deployment.md](deployment.md#obtaining-container-images) for how to point `deployments/full/docker-compose.yml` at a published image instead of building locally.

### Security scanning

Run these locally with Docker (the same commands CI uses); each fails on a high finding and has no baseline or ignore list:

```bash
# Python: high severity
pip install bandit==1.9.4
python3 -m bandit -r backend/app mcp-server/server.py converter/converter.py converter/diagram_worker.py scripts --severity-level high -x '*/tests/*' -q
# Python, TypeScript and React: error severity
docker run --rm -v "$PWD:/src" semgrep/semgrep:1.190.0 semgrep scan \
  --config p/python --config p/flask --config p/jwt --config p/javascript --config p/typescript --config p/react \
  --severity ERROR --error --metrics=off --exclude tests --exclude node_modules --exclude storybook-static --exclude dist --exclude coverage \
  /src/backend/app /src/mcp-server /src/converter /src/scripts /src/frontend/src /src/frontend/docker
# Secrets: the whole history, then the working tree
docker run --rm -v "$PWD:/repo" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --config /repo/.gitleaks.toml --redact --no-banner --exit-code 1
docker run --rm -v "$PWD:/repo" ghcr.io/gitleaks/gitleaks:v8.30.1 dir /repo --config /repo/.gitleaks.toml --redact --no-banner --exit-code 1
```

Fix a finding in the code. The only exceptions are a documented false positive (a `# nosemgrep: <rule>` comment with the reason on the line above, as in `backend/app/services/dr_restore.py`, or in the module documentation where one reason covers the file) and the eight earlier commits `.gitleaks.toml` names, which hold fake test credentials or a line mistaken for a key, and which history cannot change. `.github/workflows/dynamic-scan.yml` runs OWASP ZAP weekly (or on demand) against the Compose test stack only, never a shared or public environment, and fails on a high-risk alert or an incomplete scan. It checks the front end and every API operation passively, and attacks the operations that take a request without a bearer token (`scripts/unauthenticated_openapi.py`). Third-party GitHub Actions are pinned to a commit SHA with the tag in a comment; Dependabot (`.github/dependabot.yml`) opens no pull requests (`open-pull-requests-limit: 0`); updates are made in a reviewed change instead. To publish images the repository needs a `release` environment limited to the `main` branch (Settings → Environments), so a branch that edits the workflow cannot reach the registry.

See the [README's Code Quality Rules](../README.md#code-quality-rules) for the conventions all of the above is expected to follow.

### Licence guard

The shipped application must never link a GPL, AGPL or source-available (SSPL, BUSL, Elastic) dependency, because that would close off offering the product under other terms. `scripts/check_licences.py` enforces this against the policy in `scripts/licence_policy.json`:

```mermaid
flowchart LR
    L["Lockfiles: frontend, docs site"] --> I["scripts/licence_inventory.py"]
    R["requirements.txt: backend, mcp-server"] -->|"installed in a throwaway environment"| I
    D["Dockerfiles: apt and apk packages, base images"] --> I
    P["licence_policy.json"] --> I
    I --> C["check_licences.py (CI, pre-commit)"]
    I --> G["generate_third_party_notices.py"]
    G --> N["frontend/public/licences/: notices and texts"]
```

| Class | Licences | Result |
| --- | --- | --- |
| Permissive | MIT, ISC, BSD, Apache-2.0, Zlib, PSF, OFL and the like | Pass |
| File-level copyleft | MPL, EPL | Pass, flagged for its notice and source terms |
| Library copyleft | LGPL | Pass only for a package named in the policy with its reason (`svglib`, `psycopg2-binary`: used unmodified and replaceable) |
| Strong copyleft, source-available, unknown | GPL, AGPL, SSPL, BUSL, Elastic, no licence found | Fail |
| Operating-system package | Any, including GPL and AGPL | Only as a separate program or build tool (Ghostscript and poppler run in the converter container), with the reason in the policy |

- `python3 scripts/check_licences.py` (offline) judges the committed inventory, checks it against the lockfiles and the pinned requirements, and checks that every operating-system package and base image a Dockerfile uses is named in the policy. `--live` also installs each requirements file afresh and judges everything that resolves now, so a transitive dependency that changed licence fails before an image is built.
- After a change to a lockfile, a requirements file or a Dockerfile package, regenerate with `python scripts/generate_third_party_notices.py` (needs network and `npm ci` in `frontend/` and `docs/website/`) and commit `frontend/public/licences/`. The generator's `--check` mode (also run by `check_licences.py`) reports a stale inventory.
- A failure is fixed by replacing the dependency. A reviewed exception goes into the policy with its evidence (`overrides` for metadata that does not state the licence, `library_copyleft_named` for LGPL), never into the script.
- Python transitive versions float between image builds, so the inventory records the versions resolved when it was generated; the guard gates licences, never versions.
- Optional observability services (Grafana, Loki, Tempo, Alloy, cAdvisor, Prometheus) are pulled from their publishers and are not redistributed here.

### Testing the pipeline locally with `act`

[`act`](https://github.com/nektos/act) (`brew install act`, or see its own install docs) runs GitHub Actions workflows locally against your own Docker daemon — useful for catching a broken workflow file (bad YAML, a wrong step reference, a job that only fails under CI's actual environment) without pushing and waiting on a real run. This project's CI has genuinely been debugged this way before — see `ci.yml`'s own comments on the `continue-on-error` steps and the demo-data seeding fix, both found via local `act` runs surfacing a real gap that individual local testing hadn't.

```bash
act -l                                                              # list every job act sees in ci.yml
act push -j frontend -P ubuntu-latest=catthehacker/ubuntu:act-latest
act push -j backend-tests -P ubuntu-latest=catthehacker/ubuntu:act-latest
```

A few things worth knowing before you run it:

- **The `-P ubuntu-latest=...` flag avoids an interactive prompt.** The very first time `act` runs, it asks you to pick a runner-image size (Large/Medium/Micro) and hangs waiting for input if stdin isn't a real terminal (e.g. run from a script or an agent). Pinning `catthehacker/ubuntu:act-latest` (the "Medium" image, ~500MB, matches most of what real `ubuntu-latest` provides) up front skips the prompt entirely; add `-P ubuntu-latest=...` to every invocation, or run `act` once interactively first and let it write your choice to `~/.actrc`.
- **`frontend`'s Playwright/Chromium step needs a bigger `/dev/shm`.** `act` runs your job as a plain `docker run` container on top of your own Docker daemon (unlike a real GitHub-hosted runner, which is a full VM, not a nested container) — a plain container's default 64 MB `/dev/shm` is too small for headless Chromium, which crashes on launch and leaves the test step hanging indefinitely rather than failing outright. Add `--container-options "--shm-size=2gb --init"` (the `--init` also fixes a related symptom: without a real init process reaping zombie children, a crashed browser's defunct process can leave the parent `vitest` process hanging even after it's already finished and written its report). **Neither flag is needed in the real `ci.yml`** — this is purely an artifact of how `act` simulates a runner, not something that affects actual GitHub Actions runs, so don't add either to the workflow file itself:

  ```bash
  act push -j frontend -P ubuntu-latest=catthehacker/ubuntu:act-latest --container-options "--shm-size=2gb --init"
  ```

- **`backend-tests` and `e2e-tests` need Docker-in-Docker.** They run `docker compose` itself (the real dev/test stack) from inside the job container, so `act` needs to give it access to your host's Docker socket — pass `-v /var/run/docker.sock:/var/run/docker.sock` (already the default for most `act` setups; only worth troubleshooting if you see a "Cannot connect to the Docker daemon" error inside the job).
- **`docker-build` and `docker-publish` aren't meaningfully runnable under `act`.** They need a real `GITHUB_TOKEN` with `packages: write` to push to `ghcr.io`, an `arm64` runner for half the matrix, and GitVersion (in `version`) needs real commit history — the push steps fail without genuine registry credentials (expected, not a bug to chase). Test the image itself with `scripts/smoke_test_image.sh` instead.
- **`dorny/test-reporter` and `actions/upload-artifact` fail under `act` for an unrelated reason**: they need a real `ACTIONS_RUNTIME_TOKEN`, which `act` doesn't provide. This is exactly why those steps (and the equivalents in `frontend`) have `continue-on-error: true` — the real pass/fail signal for each job is always the actual test command's own exit code, not these reporting/artifact conveniences layered on top.
