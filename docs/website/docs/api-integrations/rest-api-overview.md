---
sidebar_position: 1
---

# REST API overview

Everything the web UI does, it does by calling the same REST API documented here — there is no separate, more-capable internal API. A script, a CI job, or an AI assistant (see [AI assistants (MCP)](./ai-assistants-mcp/overview.md)) can call it directly, subject to the same authentication and per-organisation/per-project RBAC the UI itself is bound by.

This page explains the conventions the API follows. It is not a schema reference — for the exact, always-current shape of every endpoint, request body, and response model, use the live instance's own interactive documentation:

- **`/docs`** — Swagger UI, browsable and callable from the browser (see [Common API tasks](./common-api-tasks.md) for a worked example using it).
- **`/openapi.json`** — the raw OpenAPI 3 schema, for generating a client or feeding into other tooling.

A statically-written schema page on this site would drift out of date the moment an endpoint changed; the running instance's own `/docs` never can.

## Base URL and versioning

Every endpoint is mounted under `/api/v1/...`. Most routes are further scoped by the resource they belong to:

| Prefix | Covers |
| --- | --- |
| `/api/v1/auth` | Login, signup, password/2FA management, OIDC callback |
| `/api/v1/me/pats` | The caller's own Personal access tokens |
| `/api/v1/orgs/{organization_id}/...` | Organisation-scoped resources — users, groups, branding, SSO/SCIM configuration |
| `/api/v1/projects/{project_id}/...` | Project-scoped resources — requirements, change requests, reports, files, actions |
| `/api/v1/system/...` | Server-admin-only deployment-wide settings |

A module (e.g. the Compliance module) contributes its own endpoints under the same `/api/v1/orgs/{organization_id}/modules/<key>/...` and `/api/v1/projects/{project_id}/modules/<key>/...` shape — see below. There is only one API version today; a future breaking change would introduce `/api/v2/...` alongside `/api/v1/...` rather than break existing callers in place.

## Module-contributed endpoints and tools

A [module](../modules/overview.md) isn't limited to what ships in the core application: it can contribute its own REST endpoints (the URL shape above) and its own MCP tools, automatically prefixed with the module's key and registered alongside the hand-written ones (see [AI assistants → Overview](./ai-assistants-mcp/overview.md#module-contributed-tools)). The Compliance module, documented in [Modules → Compliance module](../modules/compliance-module/overview.md), is the working example of both. For the contract a module implements to do this — the `ModuleDefinition` shape, how a router gets mounted, how an MCP tool is declared and mechanically constrained — see [Modules → Building your own module](../modules/building-your-own-module.md).

## Request and response conventions

- **JSON in, JSON out.** Request bodies for `POST`/`PUT`/`PATCH` are JSON objects; every response body is JSON (except a file download, a generated PDF/Word/CSV report, or a plain-text health check).
- **Field names are `snake_case`**, matching the Pydantic schemas the backend is built from — the same shape the frontend consumes.
- **IDs are UUIDs**, serialised as strings.
- **Timestamps are ISO 8601, UTC** (e.g. `"2026-09-15T03:42:37.401458Z"`).
- **Authentication** is a bearer token on every authenticated request — see [Authenticating](./authenticating.md).

## Files and request size

- **Downloading a file.** Send the token in the `Authorization` header like any other call. A browser `<img src>` cannot do that, so the web app puts a **media token** in the URL instead: `POST /api/v1/auth/media-token` (interactive sign-in only) returns one that lasts 15 minutes and can load files and open the live-update WebSocket, nothing else. A session token or a personal access token in a `?token=` query string is refused, because a URL is written to server logs and browser history.
- **Size limits.** A single uploaded file may be at most 50 MB and any other request body at most 52 MB (the answer is `413`); bundle and spreadsheet imports may be up to 200 MB. An operator changes the first two with `MAX_UPLOAD_BYTES` and `MAX_REQUEST_BODY_BYTES`.

## Your calendar day

A few derived values depend on whether a date has "happened yet", for example a Stakeholder's last-engaged date. The web app sends its own calendar day in an optional **`X-Client-Date`** request header (`YYYY-MM-DD`), so a contact logged this morning in Sydney counts straight away rather than after UTC midnight. A script can send the header too; it is used only when it is within a day of the UTC date, and otherwise (or when omitted) the UTC date applies.

## Pagination

List endpoints (e.g. `GET /api/v1/projects/{project_id}/requirements`, `GET /api/v1/projects/{project_id}/change-requests`) accept optional `limit`/`offset` query parameters:

- **Omitting both returns every matching row** — no implicit page size is ever imposed. This preserves the pre-pagination behaviour for any existing script or integration that doesn't ask for a page.
- **When `limit` is given**, the response is sliced to that page, and two response headers report counts computed *before* the slice:
  - **`X-Total-Count`** — how many rows match the current filters/search, in total (so a client can tell whether more pages remain).
  - **`X-Total-Unfiltered-Count`** — how many rows exist in the broader, unfiltered scope (the project, minus only the default archived-visibility rule), before any search/filter/status narrowing is applied — the number behind a "12 matching · 57 total" style UI.

```bash
curl -s -D - "http://localhost:8000/api/v1/projects/$PROJECT_ID/requirements?limit=2&offset=0" \
  -H "Authorization: Bearer $TOKEN" | grep -i x-total
# x-total-unfiltered-count: 11
# x-total-count: 11
```

This is the general convention across list endpoints, but not every one necessarily exposes it identically — check the specific endpoint's parameters in `/docs` before assuming a header is present.

## Error format

A rejected request follows FastAPI's default shapes:

- **A normal error** (404, 403, 401, 409, ...) — `{"detail": "<message>"}`:

  ```json
  {"detail": "Project not found."}
  ```

- **A rejected token** — a `401` with `WWW-Authenticate: Bearer` and a stable `code`, `invalid_token`, beside the usual `detail`. It means the token itself is no longer accepted (expired, revoked, or replaced by a password change) and is the same for every cause, so a caller cannot tell which; the caller should obtain a new token rather than retry. A `401` for a wrong password or a wrong two-factor code has no `code`:

  ```json
  {"detail": "Could not validate credentials.", "code": "invalid_token"}
  ```

- **A 422 validation error** — `{"detail": [...], "message": "..."}`. `detail` is an array of Pydantic error objects, each with `type`/`loc`/`msg`/`input`; `message` says the same in sentences to show to a person:

  ```json
  {"detail": [
    {"type": "missing", "loc": ["body", "password"], "msg": "Field required", "input": "***"}
  ], "message": "Password: a value is required."}
  ```

  **Names and titles** are stored without the spaces around them. A blank one, or one longer than its limit, is refused with this error (`"Name can have at most 100 characters."`).

  Worth knowing if you're scripting against this: a 422 on a field named `password`, `new_password`, `totp_secret`, `code`, `smtp_password`, or `oidc_client_secret` has its echoed `input` redacted to `"***"` rather than reflecting back whatever value was submitted — a deliberate hardening measure (see `backend/app/main.py`'s `redact_sensitive_validation_errors`) so a failed-validation response body never leaks a submitted secret.

## Where this fits

- [Authenticating](./authenticating.md) — how to get a token to put in the `Authorization` header.
- [Common API tasks](./common-api-tasks.md) — worked `curl` examples using everything above.
- [AI assistants (MCP)](./ai-assistants-mcp/overview.md) — a higher-level way to reach the same API from an AI assistant.
