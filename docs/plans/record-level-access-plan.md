# Participants-only access (record-level access in core) — Plan

**Status:** planned 2026-12-29, nothing is built. **Decision tags:** every decision says `Decided by: User` or `Decided by: Agent`.

**Source:** user request 2026-12-29 (**Decided by: User**): limit a sensitive record, such as a tender evaluation, to named people and groups. It is a core change, because core decides access by project, so a check in one module would leak through search, links, files, activity, exports and reports. First users: [Options comparison (MCA)](options-comparison-mca-plan.md), [Gap analysis](module-20-gap-analysis-plan.md) and [Investigations](module-19-investigations-plan.md); each adopts it when both exist, and none waits for it. Binding policies: [access control](../soc2/policies/access-control-policy.md) and [data classification](../soc2/policies/data-classification-and-confidentiality-policy.md).

## Status / Resume Here

0 / 10 phases complete. Phase 0 is next. Until this is built, a sensitive record belongs in a project with restricted membership.

| # | Phase | Status |
|---|-------|--------|
| 0 | Sign-off: confirm the Agent decisions in section 5 | [ ] |
| 1 | Inventory of every read path, and the guard test | [ ] |
| 2 | Core rule applied on every read path | [ ] |
| 3 | Access setting, participants and taking access | [ ] |
| 4 | Frontend: access panel, indicator and dialogs | [ ] |
| 5 | Adoption by the record types that exist by then, with bundles, reports and MCP tools | [ ] |
| 6 | Seeds, performance, docs and policies | [ ] |
| 7 | MCP verification with a fresh AI session | [ ] |
| 8 | Security review | [ ] |
| 9 | Local CI test review, run before the pull request | [ ] |

## 1. Design

```mermaid
flowchart TD
    Q["A person asks for a record<br/>through any path"] --> P{"Passes the project's<br/>own access check?"}
    P -- "no" --> N["Not found"]
    P -- "yes" --> A{"access"}
    A -- "project" --> Y["Readable"]
    A -- "participants" --> R{"Owner or participant?"}
    R -- "yes" --> Y
    R -- "no" --> N
```

- **It only narrows.** A participant still needs the project's own right to read that record type; being named never grants entry to a project. The picker offers only people and groups who have it.
- **Participants** are users or groups with `view` or `edit`. The owner is always included, and a type may add its own (the evaluators and moderator of an options comparison). Group membership is the effective membership `services/rbac.py` resolves.
- **Extension point:** `ModuleDefinition.record_access[type] = RecordAccessRule(...)`: a SQL condition for a person (lists, counts, search) and a bulk check by id (resolvers, files). The setting and participants are core tables keyed by artefact type and id, so a type adopts it by declaring it and not by adding columns. A type that does not declare it behaves as today. Core names no module.
- **Name:** "Access: Participants only". "Restricted" is a data classification in the SOC 2 policies and is not used.
- **A hidden record is indistinguishable from a missing one:** a 404, and absent from every list, count, link panel, search result, dashboard and message. The two exceptions below give a number or a bare statement and nothing else.

| Path | Behaviour for someone without access |
|------|--------------------------------------|
| Lists, counts, overview, health, search (comments included), pickers, link graph, traceability matrices | Absent |
| Files | 404, by record and not only by project |
| Activity, record history, comments, mentions, notifications | Absent; a notification goes only to people with access |
| Organisation audit log | The event with the record's code, never its title |
| A record that contains or cites a hidden one | Its own text, with "Not available" in place of the hidden record |
| Kept or scheduled reports, baselines | Never contain a participants-only record, since many people can read them later; the report says so. A participant can produce a report of one record as a download that is not kept |
| CSV and list export | The exporter's own access applies |
| Project bundle | The exporter's own access applies, and the export states **how many** records were left out, so that a move does not lose data silently (exception 1) |
| Decision approval advisory | "A linked record you cannot open is not concluded", with **no** code or title, so that an approver is not misled by silence (exception 2) |
| MCP and personal access tokens | As the owner of the token |

- **Taking access.** So that a record is never stranded when its owner leaves, a person who can manage the project may take access. It needs a reason, is audited, makes them a participant and notifies the owner and every participant (**Decided by: User**). A project manager has no access otherwise, and a server administrator has none at all (I-M-05). It never opens sealed scores.
- **Changing the setting.** The owner or an editor may limit access at any time. Widening is the owner's, needs a confirmation that names who will see the record, and is audited. Limiting does not recall what was already exported, reported or notified, and the dialog says so.
- **Copies and children** keep the access and participants of their source, so copying never widens access. Creating another record from a participants-only one (a Decision from a comparison) shows what text it will carry into a more widely readable record, to edit or leave out.
- **Bundles** carry the setting and participants through `principal_to_bundle`. On import, a record whose participants cannot be matched stays participants-only with the importer as owner; it never widens.

All rules are **Decided by: Agent** unless marked.

## 2. Challenges (read first)

- **One missed path is a disclosure.** The inventory and the guard test come before the rule. **Decided by: Agent.**
- **Hiding a record can mislead** (an incomplete export, an approval given unaware). The two exceptions exist for that and reveal no identity. **Decided by: Agent.**
- **Lists of every type pass through the changed code,** so a type without a rule must cost nothing more. **Decided by: Agent.**

## 3. Phase specs

### Phase 0 — Sign-off
- **Why:** these are security rules. **Risk:** a control the User did not intend. **Outcome:** section 5 confirmed or changed. **Tests:** none.

### Phase 1 — Inventory and guard test
- **Why:** nobody can protect a path they have not listed. **Risk:** a leak through a forgotten route. **Outcome:** a recorded inventory of read paths (routes, MCP tools, jobs, reports, exports, emails), and a guard that registers a test type with a rule, creates a hidden record holding a unique marker text, and calls every read route and MCP tool as a person without access.
- **Tests:** the guard itself; a new route is covered without editing it, or fails it. It is expected to fail until Phase 2.

### Phase 2 — Core rule
- **Why:** one rule applied once. **Risk:** slower lists; a leak through an aggregate. **Outcome:** `RecordAccessRule` applied in `ArtefactResolver` and summaries, search, record tables and counts, overview and health, files, activity and history, comments and mentions, notifications, reports, baselines, bundles, copy and MCP reads.
- **Tests:** the guard passes; statement counts unchanged for types without a rule and flat with one.

### Phase 3 — Setting, participants and taking access
- **Why:** people need to manage it. **Risk:** a stranded record; access that outlives a membership. **Outcome:** core tables with a migration, endpoints, audit events, notifications, group deletion handling through `PrincipalReference`.
- **Tests:** the permission matrix (owner, viewer, editor, member through a nested group, project manager, organisation administrator, server administrator, personal access token) for read and write; leaving a group removes access at once; naming a person without project access grants nothing; taking access needs a reason and notifies; an archived owner; widening is the owner's only.

### Phase 4 — Frontend
- **Why:** a person must see who can read a record. **Risk:** a record believed private that is not. **Outcome:** a core access panel on record pages of adopting types, the indicator on page and list, the widen, limit and take-access dialogs. Follows the `frontend-ui` skill.
- **Tests:** Storybook for each component; Playwright: limit a record and confirm that another member finds it in neither the list, search nor a linked record; take access with a reason.

### Phase 5 — Adoption
- **Why:** the mechanism is useful only where declared. **Risk:** a type's own endpoints bypassing the rule. **Outcome:** each existing first user declares its rule and extra participants, and its bundles, reports, copy, templates and MCP tools follow section 1. A type built after this plan adopts it in its own plan.
- **Tests:** every row of the path table for each adopting type; bundle round trip that never widens; sealed scores unaffected by taking access.

### Phase 6 — Seeds, performance, docs and policies
- **Why:** a control must be documented to be relied on. **Risk:** policies describing something else. **Outcome:** seeds with a participants-only record; affected performance scenarios measured again at T2 and T3; access control policy and control matrix updated; `docs/modules.md`, `docs/solution-architecture.md`, docs website.
- **Tests:** seed scripts run; docs build and link check.

### Phase 7 — MCP verification with a fresh AI session
- **Why:** an assistant must neither see nor hint at a hidden record. **Risk:** a tool that names it in an error. **Outcome:** two fresh AI sessions with local seeded data and temporary tokens (revoked afterwards), one a participant and one not, carry out the same plain-language tasks; result per tool in `docs/decisions.md`.

### Phase 8 — Security review
- **Why:** this is an access control. **Risk:** disclosure. **Outcome:** the inventory walked again, since paths may have been added; identify, verify and remediate review; Dependabot, CodeQL, `pip-audit`, `npm audit`, Bandit, Semgrep, Gitleaks and image scan findings fixed; outcome in `docs/decisions.md`.

### Phase 9 — Local CI test review
- **Why:** the pipeline is expected to pass on its first run. **Risk:** a red pipeline left for the next session. **Outcome:** every runnable job in `.github/workflows/` passes locally before the pull request, each failure fixed at its cause, each skipped job listed with its reason.

## 4. Standing checklist per phase

As in [the MCA plan](options-comparison-mca-plan.md) section 5, and the policies named above are consulted before each phase.

## 5. Decisions

| # | Question | Decision | Decided by |
|---|----------|----------|------------|
| A1 | Limit a record to named people and groups | Yes | User |
| A2 | Project manager taking access | Allowed, with a reason, audited and notified | User |
| A3 | Where it is built | A generic core mechanism that a type adopts | Agent, to confirm |
| A4 | What someone without access learns | Nothing, apart from the two exceptions of section 1 | Agent, to confirm |
| A5 | Kept reports and baselines | Never contain a participants-only record | Agent, to confirm |
| A6 | Widening | The owner only | Agent, to confirm |

## 6. Risks

| Risk | Mitigation |
|------|------------|
| A leak through a missed path | Inventory, marker guard test, second walk in Phase 8 |
| A record stranded when its owner leaves | Taking access |
| Data lost silently on a project move | The export states how many records were left out |
| Slower lists for every type | No extra statement without a rule; measured again |

When the table reads 10/10: move this file to `docs/plans/completed/` and run `scripts/check_doc_links.py` (see `CLAUDE.md` "Plan Lifecycle").
