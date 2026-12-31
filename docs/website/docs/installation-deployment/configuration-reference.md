---
sidebar_position: 4
---

# Configuration reference

Backend environment variables, set via `deployments/full/docker-compose.yml`, a `.env` file, or your process manager. The "Required in prod?" column reflects the `deployments/full/docker-compose.yml`, which refuses to start without them — the dev/eval stack fills in dev-friendly defaults for all of these instead.

:::note
This table is ported from the project [README](https://github.com/ballardr/reqtrackmanager#configuration) and kept in sync with it — if you're reading a copy of this site that's fallen behind, the README is the fallback source of truth.
:::

| Variable | Default | Required in prod? | Purpose |
| --- | --- | --- | --- |
| `DATABASE_URL` | `postgresql://reqtrack:reqtrack@localhost:5432/reqtrack` | — | SQLAlchemy connection string |
| `POSTGRES_PASSWORD` | `reqtrack` | Recommended | Postgres password, shared by the `db` service and the backend's `DATABASE_URL` |
| `JWT_SECRET` | `change-me-in-production` | **Yes** | Access token signing secret |
| `APP_SECRET_ENCRYPTION_KEY` | `change-me-in-production` | **Yes** | Encrypts SSO client secrets, per-org SMTP passwords, and TOTP secrets at rest (application-layer, distinct from `JWT_SECRET` so the two can be rotated independently) |
| `APP_SECRET_ENCRYPTION_KEY_PREVIOUS` | — | During rotation | Earlier key values (comma-separated) kept only so stored secrets stay readable while the key is rotated; run `scripts/rotate_secret_key.py`, then remove them |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | **Yes**, behind a proxy | The proxy addresses whose `X-Forwarded-For` and `X-Forwarded-Proto` the backend and the MCP server believe; without it every client shows as the proxy |
| `REQUIRE_EMAIL_CONFIRMATION` | `true` | — | A public sign-up must open an emailed link before the account can sign in |
| `FORCE_PASSWORD_CHANGE_ON_ADMIN_SET` | `true` | — | An account whose password an administrator typed must change it at first sign-in |
| `LOGIN_DELAY_WINDOW_MINUTES` / `LOGIN_DELAY_FREE_ATTEMPTS_ACCOUNT` / `LOGIN_DELAY_FREE_ATTEMPTS_ADDRESS` / `LOGIN_DELAY_BASE_SECONDS` / `LOGIN_DELAY_MAX_SECONDS` | `15` / `5` / `30` / `5` / `300` | — | The progressive sign-in delay after repeated failures |
| `LOGIN_LOCK_WAIT_SECONDS` | `5` | — | How long a sign-in waits for another attempt on the same account to finish before it is answered 429; `0` refuses at once |
| `AUDIT_RUNTIME_ROLE` / `DATABASE_MIGRATION_URL` | — | Recommended | Make the audit trail append-only for the application's database role; see Deployment → Database roles |
| `BACKEND_BIND_ADDRESS` / `MCP_BIND_ADDRESS` / `OBSERVABILITY_BIND_ADDRESS` | `127.0.0.1` | — | The host address the backend, the MCP server and the observability ports are published on |
| `MCP_SERVER_PUBLIC_URL` | `http://localhost:8100` | Behind a proxy | The address a browser uses for the MCP server; the sign-in page shows `<address>/mcp`, and the backend uses it as the single sign-on return address. See [Deploying for remote clients](../api-integrations/ai-assistants-mcp/deploying-for-remote-clients.md) |
| `GRAFANA_ADMIN_PASSWORD` | — | With the observability profile | Grafana does not start without it |
| `CSP_SCRIPT_SRC_EXTRA` / `MODULE_FRAME_ALLOWED_ORIGINS` | — | — | Origins the front end's Content-Security-Policy allows for federated modules and module frames |
| `JWT_ALGORITHM` | `HS256` | — | JWT signing algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `720` | — | Access token lifetime |
| `SERVER_ADMIN_ENABLED` | `true` | — | Whether to bootstrap the server-admin user |
| `SERVER_ADMIN_EMAIL` | `admin@example.com` | — | Bootstrap server-admin login |
| `SERVER_ADMIN_PASSWORD` | `ChangeMe123!` | **Yes** | Bootstrap server-admin password |
| `SERVER_ADMIN_CREATE_ORG` | `true` | — | Also create a default org with the admin as org admin |
| `MODULES_DEFAULT_AVAILABLE` | `true` | — | A fresh install starts with every module available to every organisation and on for new projects; an upgrade is never changed. Set `false` to keep each module's own opt-in default. Server administrators change the defaults under Server Management → Modules |
| `CORS_ORIGINS` | `http://localhost:3000` | Recommended | Comma-separated allowed frontend origins |
| `STORAGE_BACKEND` | `local` (Compose default: `s3`) | — | File storage backend: `local` (filesystem) or `s3` (S3-compatible) |
| `STORAGE_LOCAL_DIR` | `./data/files` | — | Filesystem directory used by the `local` storage backend |
| `STORAGE_S3_BUCKET` / `STORAGE_S3_ENDPOINT_URL` / `STORAGE_S3_ACCESS_KEY` | see `deployments/full/docker-compose.yml` | — | Connection details for the `s3` storage backend |
| `STORAGE_ACCESS_KEY` / `STORAGE_SECRET_KEY` | `minioadmin` / — | **Yes** | The one S3 identity of the bundled storage service, limited to the application bucket; the backend uses the same pair. Earlier `STORAGE_ROOT_USER` / `STORAGE_ROOT_PASSWORD` still work. See [Production deployment](./production-deployment.md#hardening-the-bundled-storage-further) |
| `SMTP_HOST` | — | **Yes** | Outgoing SMTP host — a real provider in production, MailHog in the dev/eval stack |
| `EMAIL_DELIVERY` | `smtp` | No | `smtp` sends mail through the SMTP settings; `disabled` sends none at all (every send is refused before a connection is made), for a copy of the platform that must never reach real recipients, such as a restore test |
| `SMTP_PORT` / `SMTP_USE_TLS` / `SMTP_USERNAME` / `SMTP_PASSWORD` / `SMTP_FROM_ADDRESS` | see `deployments/full/docker-compose.yml` | Recommended | Remaining SMTP connection details |
| `DEPLOYMENT_NOTIFICATION_EMAIL` | unset | — | Address notified of deployment-level events such as low disk space |
| `DISK_USAGE_WARNING_THRESHOLD_PERCENT` | `90` | — | Disk usage monitor threshold for the `local` storage backend |
| `STORAGE_HEALTH_CHECK_ENABLED` / `STORAGE_HEALTH_CHECK_INTERVAL_SECONDS` | `true` / `300` | — | Periodic write probe of the file storage (alerts server admins when it stops accepting writes). Each probe is one write, read and delete, so set `false` (or raise the interval, minimum 60) to avoid request charges on a metered S3 provider |
| `STORAGE_HEALTH_FAILURES_BEFORE_ALERT` | `2` | — | Consecutive failed storage probes before server admins are alerted (minimum 1), so one dropped write is not reported as an outage |
| `WEBSOCKET_ENABLED` | `true` | — | Whether the optional live-update WebSocket interface is mounted at all |
| `LINK_REFUSAL_LOG_ENABLED` | `true` | — | Whether a link refused by a traceability rule writes one application log line (project, link type, record types, rule and counts; never record content). Set `false` to write none; the refusal is still returned to the person |
| `BACKEND_WORKERS` | `4` | — | Backend worker processes per container (CPU cores the API can use). Workers coordinate via PostgreSQL; see the deployment guide's scaling section for connection/memory sizing |
| `BACKEND_WORKER_HEALTH_TIMEOUT` | `30` | — | Seconds a backend worker may take to answer its parent's health check before it is replaced, which drops the requests it holds. Lower it to replace a hung worker sooner; raise it on a slow or heavily shared host. Not used with one worker |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `5` / `10` | — | Database connections each backend worker keeps / may add under load. A worker holds at most `DB_POOL_SIZE + DB_MAX_OVERFLOW` plus four dedicated connections (19 by default), so `BACKEND_WORKERS × replicas × 19`, plus 3 for the background process, must stay under PostgreSQL's `max_connections` (100 by default, 3 reserved) |
| `MAX_CONCURRENT_REQUESTS` / `REQUEST_QUEUE_TIMEOUT_SECONDS` | `0` / `30` | — | Requests one backend worker serves at once (`0` = the database pool's capacity, `DB_POOL_SIZE + DB_MAX_OVERFLOW`), and how many seconds an extra request waits for a slot before a `503` with `Retry-After`. The limit keeps requests from holding every connection while waiting for a thread; raise it only together with the pool. `/health` and `/metrics` are never held |
| `BACKGROUND_JOB_PROCESSES` | `1` | — | Processes the backend starts, while work is waiting, to prepare large exports and background reports outside the web workers. `0` starts none: run `python -m app.job_worker` from the same image in a container of its own |
| `EXPORT_BACKGROUND_ROWS` / `EXPORT_BACKGROUND_FILE_BYTES` | `50000` / `104857600` | — | A project or organisation export with more history rows, or more bytes of attachments, than these is prepared in the background and the person is notified; a smaller one downloads at once |
| `DEFAULT_ORGANIZATION_WORK_LIMIT` | `2` | — | Large operations (exports, imports, reports, governance checks) each organisation may run at once, set on a fresh install only (`0` = no limit). Afterwards a server administrator changes it under Server management; an upgraded installation starts with no limit |
| `HEAVY_WORK_WAIT_SECONDS` | `5` | — | How long a large operation waits for a place when its organisation is at that limit, before a `429` with `Retry-After` |
| `PAIRWISE_MAX_ITEMS` | `200` | — | Items that one pairwise comparison may hold (at least 2). A larger set is refused, because the calculation grows with the cube of the number of items |
| `ASSESSMENT_MAX_ITEMS` | `1500` | — | Options that one options comparison may hold (at least 1). A larger number is refused, so that one request or import cannot exhaust the server |
| `ASSESSMENT_MAX_CRITERIA` | `100` | — | Evaluation criteria that one options comparison may hold (at least 1) |
| `ASSESSMENT_MAX_EVALUATORS` | `100` | — | Evaluators that one options comparison may have (at least 1) |
| `LOOKUP_CACHE_MAX_ENTRIES` / `LOOKUP_CACHE_MAX_ROWS` | `128` / `500` | — | What one request that changes data may keep of its configuration, module and permission lookups, so that each is read from the database once: the number of results, and the number of rows they hold together. The memory is released when the request commits. `LOOKUP_CACHE_MAX_ENTRIES=0` switches the reuse off |
| `BACKEND_MEM_LIMIT` / `DB_MEM_LIMIT` / `STORAGE_MEM_LIMIT` / `FRONTEND_MEM_LIMIT` / `MCP_MEM_LIMIT` | `5g` / `3g` / `2g` / `128m` / `256m` | — | Memory limit of each always-on Compose service (`0` removes it). Defaults come from measured peaks; raise the backend's with the worker count and project size, see the [sizing guide](./scaling-and-modules.md#memory-limits-and-sizing) |
| `GEOIP_LOOKUP_ENABLED` | `false` | — | Whether login events resolve an approximate location for the client IP via a third-party lookup. Off by default since it's an external network dependency; login is never blocked by it regardless |
| `GEOIP_LOOKUP_EXCLUDE_CIDRS` | private/loopback ranges | — | Comma-separated CIDR ranges never sent to the geolocation lookup, even when enabled |
| `PUBLIC_BACKEND_URL` | `http://localhost:8000` | Recommended if SSO is used | This backend's own externally-reachable base URL — must exactly match the redirect URI registered on any OIDC identity provider |
| `FRONTEND_BASE_URL` | `http://localhost:3000` | Recommended if SSO is used | The frontend's base URL, used to redirect back to the UI once an OIDC login completes |
| `OIDC_INTERNAL_BASE_URL_OVERRIDE` | unset | — | Dev/test-only escape hatch for a containerized identity provider whose public URL isn't reachable from inside the backend's own container. Leave unset in production. |
| `OIDC_ALLOW_PRIVATE_NETWORK_TARGETS` | `false` | — | Set `true` only if every organisation on this deployment runs its own trusted, internally-hosted identity provider with no public IP. Disables the SSRF guard that otherwise rejects an org's `oidc_issuer_url` resolving to a private/internal address. Leave `false` on any deployment serving mutually-untrusted organisations. |
| `ORG_SMTP_ALLOW_PRIVATE_NETWORK_TARGETS` | `false` | — | Set `true` only if every organisation on this deployment uses an internal mail relay with no public address. By default an organisation's own SMTP host (used by its "send test email" action) must resolve to a public address, so an organisation administrator cannot aim the server at its own network |
| `REQUIRE_STRONG_SECRETS` | `false` (Compose default: `true`) | Recommended | Refuse to start while `JWT_SECRET` is a placeholder or under 32 characters, `APP_SECRET_ENCRYPTION_KEY` is the placeholder, or the S3 secret is the bundled store's default. A weak value is logged as a warning either way |
| `REPORT_IMAGE_MAX_BYTES` / `REPORT_IMAGE_MAX_PIXELS` / `REPORT_IMAGE_MAX_TOTAL_BYTES` | `52428800` / `100000000` / `209715200` | — | Largest picture in a report-image library (never above `MAX_UPLOAD_BYTES`, so raise both together), most pixels of one picture (the memory an embed needs, about four bytes a pixel) and most bytes of pictures one report run embeds |
| `REPORT_FONTS_DIR` | empty (Compose: `/app/report-fonts`) | — | Directory of extra `.ttf` report fonts the server administrator provides, mounted read-only (Compose mounts `REPORT_FONTS_HOST_DIR`, default `./report-fonts`). Empty means only the four bundled fonts. See Server management → Report fonts |
| `MAX_UPLOAD_BYTES` / `MAX_REQUEST_BODY_BYTES` | `52428800` / `54525952` | — | Largest single uploaded file (413 beyond it) and largest request body of any other endpoint; bundle and spreadsheet imports have their own 200 MB ceiling. Set a reverse proxy's `client_max_body_size` to the same order of magnitude |
| `SEARCH_RATE_LIMIT_BURST` / `SEARCH_RATE_LIMIT_PER_MINUTE` | `60` / `120` | — | How fast one person may search, counted in requests (each pause in typing in the live dropdown is one, so a query is several): a token bucket that starts full and refills at the per-minute rate, so the burst is not a time window; over it the search answers 429 and the UI asks them to wait. Each backend worker process keeps its own bucket, so a person's real ceiling is the limit times the number of workers. `0` for the burst turns the limit off |
| `CREDENTIAL_RESET_TOKEN_MINUTES` | `60` | — | How long an emailed password-reset link works, from 5 to 1440 minutes. A link printed by the command line (`python -m app.cli.credentials issue-link`) may ask for longer, up to 1440, with `--ttl-minutes`. See [Password resets and credential recovery](../workflows/password-reset-and-credential-recovery.md) |
| `PUBLIC_AUTH_RATE_LIMIT_BURST` / `PUBLIC_AUTH_RATE_LIMIT_PER_MINUTE` | `10` / `10` | — | How fast one client address may call the signed-out "forgot password" and "reset password" endpoints: a token bucket kept per backend worker process; over it the request answers 429. `0` for the burst turns it off |
| `PUBLIC_ANNOUNCEMENT_RATE_LIMIT_BURST` / `PUBLIC_ANNOUNCEMENT_RATE_LIMIT_PER_MINUTE` | `30` / `60` | — | How fast one client address may read the messages shown on the login pages (one request per login page view) and, in a bucket of its own, the published server policies: a token bucket kept per backend worker process; over it the request answers 429 and the page shows no messages or policies. `0` for the burst turns it off |
| `CREDENTIAL_RESET_SEND_RATE_LIMIT_BURST` / `CREDENTIAL_RESET_SEND_RATE_LIMIT_PER_MINUTE` | `20` / `30` | — | How fast one administrator may send reset links to other people, as a token bucket per administrator and per worker process. `0` for the burst turns it off |
| `USER_CREATE_RATE_LIMIT_BURST` / `USER_CREATE_RATE_LIMIT_PER_MINUTE` | `20` / `30` | — | How fast one server admin may add users from Server Management → Add user (accounts and invites together): a token bucket per administrator, kept per backend worker process. Over it the request answers 429. `0` for the burst turns the limit off |
| `HELP_ENABLED` / `HELP_URL` | `true` / the public docs site | — | The header Help link opens `HELP_URL` in a new tab; `HELP_ENABLED=false` removes the link (and `/help` shows "Help is not configured"). Point `HELP_URL` at an internally hosted copy for air-gapped installs — see [Hosting the documentation internally](./production-deployment.md#hosting-the-documentation-internally) |
| `IMAGE_TAG` / `GHCR_IMAGE_PREFIX` | `latest` / `ghcr.io/ballardr/reqtrackmanager` | — | Which published container image tag `deployments/full/docker-compose.yml` pulls (a SemVer, a commit SHA, or `latest`) and from where — see [Obtaining container images](./production-deployment.md#obtaining-container-images) |

## Backup variables

Read by the `backup`, `backup-scheduler` and `restore` services, not the application. The full list, with defaults, is in the [disaster-recovery runbook](https://github.com/ballardr/reqtrackmanager/blob/main/docs/disaster-recovery.md#configuration).

| Variable | Default | Required | Purpose |
|----------|---------|----------|---------|
| `BACKUP_REPO_PASSWORD_FILE` | — | **Yes** | File holding the repository password. Losing it makes every backup unreadable |
| `BACKUP_DESTINATIONS` | unset | Recommended | Comma-separated off-host repositories each backup is copied to (`s3:`, `sftp:`, `azure:` or a path). Without one, backups stay on this host |
| `BACKUP_SECRETS_MODE` | `config` | — | `config` also stores the `.env`, encrypted to `BACKUP_CONFIG_AGE_RECIPIENT`; `none` keeps all key material out of the backup |
| `BACKUP_SCHEDULE` / `BACKUP_SCHEDULE_TIMEZONE` | unset / `UTC` | — | For the `backup-scheduler` service: `HH:MM` daily in the named IANA zone, or `every Nh` |
| `BACKUP_KEEP_DAILY` / `_WEEKLY` / `_MONTHLY` | `7` / `4` / `12` | — | Retention. Erased records stay in older sets until these expire |
| `BACKUP_STATUS_VOLUME` | `reqtrack_backup_status` | — | Where status files and metrics are written; the observability stack reads them from here |

## Frontend configuration

`VITE_API_BASE_URL` (build-time, via `frontend/.env`) or its container-runtime equivalent `PUBLIC_API_BASE_URL`, passed to `deployments/full/docker-compose.yml` and injected into a generated `env-config.js` at container startup — the same built frontend image can point at different backends without a rebuild.

Set `PUBLIC_API_BASE_URL` to an **empty** value (not left unset) to make the frontend call the API via relative paths against its own origin, instead of an absolute URL — this is the setting behind same-origin subpath deployment, see [TLS, reverse proxy, and same-origin deployment](./tls-and-reverse-proxy.md#one-hostname-routed-by-path-avoiding-cors) for the full recipe.
