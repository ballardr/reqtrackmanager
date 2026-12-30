---
sidebar_position: 1
---

# Architecture overview

ReqTrackManager is a container-first, three-tier application: a React frontend, a Python (FastAPI) backend API, and a PostgreSQL database, with a small set of supporting services for file storage, email, and observability. This page is the high-level map — for the detailed *why* behind any one piece, follow the links throughout to the relevant Concepts, Core Features, Installation & Deployment, or Enterprise & Security page.

![Frontend, backend, and database as three connected boxes](../../static/img/figures/project-structure.svg)

## Goals

The architecture is guided by a small set of goals that show up throughout the rest of this page:

- A complete, formal requirements lifecycle — scoping through review, approval, completion, and archival — enforced by the backend, not left to convention.
- A simple deployment model to start: one frontend container, one backend container, one database, with an explicit, documented path to scale beyond that.
- Enterprise-style concerns — role-based access control, audit trails, SSO — built in rather than bolted on.
- A **temporal** data model, so requirement and change history can be queried and audited reliably, not just observed in its current state.
- Real operational visibility: health checks, metrics, logs, and traces, not just application logs.

## System context

```mermaid
flowchart LR
    User[User] --> UI[React Web Frontend]
    UI --> API[Python Backend API]
    API --> DB[(PostgreSQL)]
    API --> FS[(File Storage)]
    API --> Mail[Email Delivery]
    API --> Alloy[Grafana Alloy]
    Alloy --> Loki[Grafana Loki]
    Alloy --> Tempo[Grafana Tempo]
    Alloy --> Prom[Prometheus]
    Prom --> Grafana[Grafana Dashboard]
```

Users interact with the frontend, the frontend calls the backend API, and the backend stores data in PostgreSQL and files in a configurable storage backend. Observability data is collected by Grafana Alloy and routed to Loki (logs), Tempo (traces), and Prometheus (metrics).

## Core principles

- **Layered separation of concerns** — presentation, application services, persistence, and operational concerns are kept independent, so each can evolve on its own.
- **Domain-driven backend modules** — the backend is organised around business domains (organisations/projects, requirements, change requests, reviews, audit, reporting) rather than technical layers alone.
- **Container-first deployment** — the application runs in containers from local development through production, via Docker Compose.
- **Secure-by-default design** — authentication, authorization, audit logging, and data sanitisation are first-class platform concerns, enforced centrally rather than left to each feature to reimplement.

## Components

- **Presentation layer** — a React single-page application: project/requirement browsing and editing, change-request review, dashboards and reports, preferences and notifications. See [Core Features](../core-features/requirements-management.md) for what it actually does, and [Workflows](../workflows/signing-in.md) for how a user does it.
- **Application layer** — a Python REST API organised into discrete modules (auth/identity, organisations/projects, requirements, change requests, reviews/approvals, reporting, notifications, audit/history, file management). This is where the requirements lifecycle, RBAC, and every business rule is actually enforced. See [API & Integrations](../api-integrations/rest-api-overview.md) for calling it directly.
- **Data layer** — PostgreSQL is the sole transactional store: organisations, users, projects, requirements, change requests, roles, and audit history. Schema changes go through versioned migrations (Alembic).
- **File storage layer** — a pluggable backend (local filesystem or S3-compatible object storage, e.g. the bundled SeaweedFS service) for attachments and uploaded documents. See [Installation & Deployment → Configuration reference](../installation-deployment/configuration-reference.md) for `STORAGE_BACKEND` and related settings.
- **Observability layer** — Prometheus metrics, Loki log aggregation, Tempo distributed tracing, and Grafana Alloy shipping all three — see [Observability](#observability-and-operations) below.
- **AI integration layer** — a [Model Context Protocol](https://modelcontextprotocol.io) server exposes requirements/projects/organisations to AI assistants as a second, independent consumer of the same REST API the frontend uses. It holds no credentials of its own and performs no authorization itself — every request forwards the caller's own bearer token, so the backend's existing RBAC is the single point of enforcement regardless of whether the caller is a human or an AI assistant. See [AI assistants (MCP)](../api-integrations/ai-assistants-mcp/overview.md).

## Modular feature system

Large, optional capability areas — Compliance being the first — ship as **modules**: self-contained units of backend endpoints, database tables, RBAC roles, frontend pages, and optionally AI-assistant tools, gated per deployment (entitlement) and per organisation (enablement), rather than permanently-on core features. See [Modules → Overview](../modules/overview.md) for the full mechanism, including how a third-party module can be installed without a rebuild of either the frontend or backend image.

## Deployment architecture

The initial deployment model is deliberately simple — one frontend container, one backend container, one PostgreSQL container, plus optional observability services — suitable for local development, CI, and small production deployments alike. The same Docker Compose approach scales up later: multiple backend replicas behind a load balancer, separate worker services for background tasks, dedicated object storage, and additional services for search, caching, or queueing, once a single backend replica is no longer sufficient. See [Installation & Deployment](../installation-deployment/overview.md) for the full chapter, including the two separate Compose stacks (production vs. local development/evaluation) and [Scaling and adding modules](../installation-deployment/scaling-and-modules.md) for what's already built versus what remains a documented future step.

```mermaid
flowchart TD
    subgraph App[Application Stack]
        FE[Frontend Container]
        BE[Backend Container]
        DB[(PostgreSQL Container)]
    end

    subgraph Ops[Observability Stack]
        Alloy[Grafana Alloy]
        Prom[Prometheus]
        Loki[Grafana Loki]
        Tempo[Grafana Tempo]
        Grafana[Grafana]
    end

    FE --> BE
    BE --> DB
    BE --> Alloy
    FE --> Alloy
    Alloy --> Prom
    Alloy --> Loki
    Alloy --> Tempo
    Prom --> Grafana
    Loki --> Grafana
    Tempo --> Grafana
```

## Security architecture

Authentication supports native credentials and optional per-organisation SSO (OIDC); authorization is role-based at both the organisation and project level; every mutating action is audit-logged; and secrets (OIDC client secrets, SMTP passwords, TOTP secrets) are encrypted at the application layer, not left to infrastructure alone. See [Enterprise & Security](../enterprise-security/encryption-and-secrets-handling.md) for the full posture, and [API & Integrations → Single sign-on](../api-integrations/single-sign-on.md) for setting SSO up.

The diagram below is the one flow in the system where a third party (the identity provider) is trusted to assert who a user is — every other auth path only ever trusts the application's own database. Read it top to bottom; the two "Backend validates..." steps are the security-critical points.

```mermaid
sequenceDiagram
    participant Browser
    participant Backend as ReqTrackManager Backend
    participant IdP as Identity Provider (e.g. Keycloak)

    Browser->>Backend: GET /login/{org-slug}
    Backend-->>Browser: org branding + "Sign in with SSO" button
    Browser->>Backend: click SSO button
    Backend-->>Browser: 302 redirect to IdP authorize endpoint (signed state param)
    Browser->>IdP: authorize request
    IdP-->>Browser: IdP's own login form
    Browser->>IdP: submit credentials
    IdP-->>Browser: 302 redirect to backend callback with auth code
    Browser->>Backend: GET /auth/oidc/callback?code=...&state=...
    Backend->>IdP: exchange code for tokens
    IdP-->>Backend: access_token + id_token
    Backend->>Backend: validate id_token signature via IdP's JWKS, check issuer/audience
    Backend->>Backend: find-or-provision User, sync org role from IdP group claims
    Backend-->>Browser: 302 redirect to frontend with app access token
```

## Data and workflow model

The platform centres on a formal requirements workflow: a project is created within an organisation, its stages are configured, requirements are scoped and reviewed, a stage's approval baselines and locks them, and any further change to a locked requirement must go through a formal change request. See [Requirements, versions, and the lifecycle](../concepts/requirements-versions-and-lifecycle.md) and [Change requests and baselines](../concepts/change-requests-and-baselines.md) for the conceptual account.

The database is **temporal** rather than storing only latest state: a requirement's stable identity (project, component, category, generated ID) lives separately from its versioned content (name, description, status, custom field values), so a change never overwrites history — it closes the current version and opens a new one. This supports point-in-time queries ("what did this requirement say on a given date") for audit, reporting, and compliance review, without any code path that lets an approved requirement change without leaving a record.

The diagram below shows the core requirements and change-management schema — the part of the database every other feature (baselining, reporting, audit) ultimately reads from:

```mermaid
erDiagram
    ORGANIZATION ||--o{ PROJECT : contains
    ORGANIZATION ||--o{ PROJECT_STATUS_DEFINITION : defines
    PROJECT_STATUS_DEFINITION ||--o{ PROJECT : status_of
    PROJECT ||--o{ PROJECT_STAGE : has
    PROJECT ||--o{ PROJECT_COMPONENT : has
    PROJECT_COMPONENT ||--o{ PROJECT_CATEGORY : has
    PROJECT ||--o{ REQUIREMENT : contains
    PROJECT_COMPONENT ||--o{ REQUIREMENT : classifies
    PROJECT_CATEGORY ||--o{ REQUIREMENT : classifies
    REQUIREMENT ||--o{ REQUIREMENT_VERSION : has_history
    PROJECT_STAGE ||--o{ REQUIREMENT_VERSION : targeted_by
    REQUIREMENT ||..o{ ARTEFACT_LINK : relates_to
    REQUIREMENT ||--o{ REQUIREMENT_REVIEW : reviewed_in
    PROJECT_STAGE |o--o{ BASELINE : snapshot_of
    BASELINE ||--o{ BASELINE_ITEM : captures
    REQUIREMENT_VERSION |o--o{ BASELINE_ITEM : captured_as
    PROJECT ||--o{ CHANGE_REQUEST : has
    REQUIREMENT |o--o{ CHANGE_REQUEST : targets
    CHANGE_REQUEST ||--o{ CHANGE_REQUEST_VERSION : has_history
    CHANGE_REQUEST ||--o{ CHANGE_REQUEST_TASK : has
    CHANGE_REQUEST ||--o{ CHANGE_REQUEST_VOTE : has
    CHANGE_REQUEST |o--o{ REQUIREMENT_VERSION : produces
```

A line that starts with a circle (`|o--o{`) means the parent is optional: a change request that proposes a new requirement has no target yet, most requirement versions come from a direct edit instead of a change request, and a manual baseline has no stage. A dashed line is a reference without a database foreign key, because a link can join records of any type.

This is one of several diagrams. The repository's [`docs/solution-architecture.md`](https://github.com/ballardr/reqtrackmanager/blob/main/docs/solution-architecture.md) has the others and the list of every table, and [`docs/decisions.md`](https://github.com/ballardr/reqtrackmanager/blob/main/docs/decisions.md) records why the design is as it is. Both are written for contributors.

## Observability and operations

Every service exposes health endpoints for container orchestration. The backend exposes a Prometheus-compatible `/metrics` endpoint covering HTTP request rate/latency/error rate, database connection pool utilisation, requirement and change-request workflow counts, login/authentication activity, notification delivery, and storage usage. Logs and traces ship through Grafana Alloy to Loki and Tempo respectively. See [Installation & Deployment → Observability](../installation-deployment/observability.md) for setup.

## Non-functional considerations

- **Scalability** — see [Deployment architecture](#deployment-architecture) above: the initial single-container model has an explicit, documented path to more services once needed, rather than a rewrite.
- **Maintainability** — the domain-driven module structure and containerised, documented deployment model keep the codebase approachable for new contributors.
- **Extensibility** — SSO, external object storage, and multi-tenant enterprise features (per-organisation branding, SCIM, the module system) are already built, not just left extensible in the abstract. Scheduled work (digests, reminders, the disk-usage monitor) runs inside the backend container, in one process at a time, not in a separate worker service.

## Reports on the product itself

The repository holds reports that describe the version you are reading. They are written for contributors and evaluators.

| Report | What it shows |
| --- | --- |
| [Interface coverage](https://github.com/ballardr/reqtrackmanager/blob/main/docs/interface-coverage.md) | Each operation of the API and the screen that reaches it, or the reason no screen does. Generated from the code |
| [Consistency report](https://github.com/ballardr/reqtrackmanager/blob/main/docs/consistency-report.md) | Every module and record type compared on the same points: states, roles, search, export, AI tools. Its tables are generated from the code |
| [Usability report](https://github.com/ballardr/reqtrackmanager/blob/main/docs/usability-report.md) | Seventeen governance tasks carried out by a tester without prior knowledge of the product |

To find your way around governance in the product, start with [Governance overview](../modules/traceability-governance-module/governance-overview.md).

## Known limitations

The main limits of the current version; the [README](https://github.com/ballardr/reqtrackmanager#known-limitations) and each module's own **Known limitations** page hold the rest.

- **Provisioning API.** SCIM provisioning is available ([SCIM provisioning](../api-integrations/scim-provisioning.md)); a provisioning API on its own port is a documented design, not a feature.
- **Tracing.** The backend emits no OpenTelemetry traces. The Alloy and Tempo configuration is ready to receive them.
- **Scheduled work.** Digests, reminders and the disk-usage monitor run in the backend container and cannot be scaled separately from it.
- **Exports.** A project or organisation bundle leaves out secrets and project group membership; see [Zip export/import](../core-features/zip-export-import.md).
- **PDF scripts.** A PDF report prints Latin, Cyrillic and Greek text, but not Arabic, Indic or CJK scripts; use the Word format for those.

See [Enterprise & Security → SOC 2 compliance posture](../enterprise-security/soc-2-compliance-posture.md) for the fuller, ongoing catalogue of security-control gaps.

## Recommended stack

- **Frontend**: React
- **Backend**: Python, FastAPI, RESTful and OpenAPI-compliant
- **Database**: PostgreSQL
- **Containerisation**: Docker and Docker Compose
- **Observability**: Prometheus, Loki, Tempo, Grafana Alloy, Grafana

## Where this fits

- [Installation & Deployment](../installation-deployment/overview.md) — standing up and configuring a real deployment.
- [Modules → Overview](../modules/overview.md) — the modular feature system in full.
- [Enterprise & Security](../enterprise-security/encryption-and-secrets-handling.md) — the security posture this architecture is built to support.
- [Contributing](./contributing.md) — building and testing this codebase locally.
