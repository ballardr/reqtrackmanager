---
sidebar_position: 9
---

# Troubleshooting

**Every administrator is locked out (forgotten passwords, or a forced credential reset).** Print a single-use reset link for the server administrators from the host, with no application sign-in and even with email down: `docker compose exec backend python -m app.cli.credentials issue-link --server-admins`. See [Password resets and credential recovery](../workflows/password-reset-and-credential-recovery.md#command-line-when-nobody-can-sign-in).

**A `500` on every request, including login, with `relation "..." does not exist` in the backend log.** The database has no tables: usually a migration or test tool was run against the wrong `DATABASE_URL`. Restarting the backend creates the tables and the bootstrap administrator again, which restores the service but **does not recover the data**; restore a [backup](./backup-and-disaster-recovery.md) instead.

**`docker compose ps` shows a container `unhealthy` but the app works in the browser.** The health probe, not the app, is failing. On some hosts `localhost` inside a container resolves to `::1` (IPv6) first, and the service (nginx, for example) listens on IPv4 only, so a probe to `localhost` is refused for ever. The shipped probes use `127.0.0.1` and avoid this; if you see it on a custom image or an older version, run:

```bash
docker inspect --format '{{json .State.Health}}' <container>   # last probe outputs and errors
docker exec <container> getent hosts localhost                  # "::1 localhost" confirms the cause
docker exec <container> wget -qO- http://127.0.0.1:3000/health  # frontend; works when the probe address was the problem
```

The probes also have a start period (60 seconds; backend 120) so a slow first boot, which runs migrations, is not counted as failures. A monitor that probes `/health` through a reverse proxy needs that path exposed; see [TLS and reverse proxy](./tls-and-reverse-proxy.md).

**Users see "The server could not be reached" and it does not go away.** The browser could not get an answer from the backend: a network drop, a proxy or backend restart, or a request that timed out. One notice is shown for all such failures, it stays until dismissed, and the page checks `GET /health` in the background after 2, 4, 8 and 16 seconds and then every 30 seconds. When the server answers, the notice is replaced by "The server is reachable again." for four seconds; the page is not reloaded, so choose **Reload** to refresh what it shows. The notice is removed when the person signs out. If it stays, check the same `/health` address from the person's network (for example through the reverse proxy), then the proxy's and the backend's logs.

## Verifying a deployment

After `docker compose up -d`, confirm:

1. `curl http://localhost:8000/health` (or your production hostname) returns HTTP 200 with `{"status": "ok", "database": "ok"}` (HTTP 503 if the database is unreachable).
2. `curl http://localhost:8000/metrics` returns Prometheus-format metrics.
3. The frontend loads and you can log in with the bootstrap admin credentials you configured.
4. If using email notifications, trigger one (e.g. change your password) and confirm it arrives at your configured SMTP provider (or MailHog's UI in non-production environments).
5. `curl http://localhost:8100/health` returns `ok` — see [AI assistants (MCP) → Overview](../api-integrations/ai-assistants-mcp/overview.md) if you intend to use the MCP server, including from a remote client.

## Still stuck?

- Re-check the [Configuration reference](./configuration-reference.md) — most deployment issues trace back to a missing or mismatched environment variable.
- [Overview](./overview.md) has the full production-stack component diagram and startup order, useful for narrowing down which container to look at first.
