# Query Engine (saved queries, multiple queries and joins) — Plan

**Status:** planned 2026-12-29, nothing is built. **Decision tags:** every decision says `Decided by: User` or `Decided by: Agent`.

**Source:** the user's request of 2026-12-29 during the Phase 21 review of [platform-review-2026-12-b-plan.md](completed/platform-review-2026-12-b-plan.md) (**Decided by: User**): add a query engine like Azure DevOps has (a query editor of And/Or clauses over field, operator and value, run to a result list), so a person can make up queries to find records: by component, by project stage, across nested projects. In addition (a Grafana-style idea the user raised): **several queries can be run and then joined or transformed**. The user expects it to be large and to span several phases. Added the same day (**Decided by: User**): **dashboard components that visualise a query's output** (counts, pie charts and the like, by a column) and **time-based queries**, so a person can see how something changes over time. Added the same day (**Decided by: User**): **organisation-level queries**, not only project ones, in two kinds (shared organisation queries and cross-project queries), and **folders** for queries, as Azure DevOps has.

## Status / Resume Here

0 / 16 phases complete. Phase 0 (design sign-off) is next; nothing else starts before it.

| # | Phase | Status |
|---|-------|--------|
| 0 | Design sign-off: the questions in section 4, and a spike comparing the four existing field catalogues and the sources of history | [ ] |
| 1 | Query model and executor: one definition, validated, run for the caller over any registered type (project, nested-project and organisation scope; the organisation scope reads across the projects the caller can open and the records the organisation owns); owners and where each is offered as in section 3 | [ ] |
| 2 | Saved queries: storage, tiers, sharing, folders, hide and restore, bundles, copy, search, codes | [ ] |
| 3 | Query editor and results screen (the ADO-shaped editor, run, columns, save), in a project **Queries** page (project, inherited organisation and personal queries) and an organisation **Queries** page (cross-project: My queries and Organisation queries) | [ ] |
| 4 | "Open as query" from every list's filters, and Save as query | [ ] |
| 5 | Queries across links (records and what they link to), not only one type | [ ] |
| 6 | Several queries in one set, with join and transform steps | [ ] |
| 7 | Non-visual consumers: export (CSV, PDF, Word), report layouts, MCP tools | [ ] |
| 8 | Visualisation: a query as a source for counts and charts (tile, bar, pie or donut, stacked bar, table) in the project and organisation dashboards, and a Chart view on the query | [ ] |
| 9 | Time, part 1: group by a date field in buckets (created, updated, review and target dates; events from the audit trail) and line, area and column charts over time | [ ] |
| 10 | Time, part 2: history that does not exist yet (a stored series taken on a schedule, and "as at" for types that keep versions) | [ ] |
| 11 | Performance: probes, generators, cost limits, scenarios at T2 and T3 | [ ] |
| 12 | Seeds, demo queries and dashboards, Storybook, Playwright, docs website, close-out | [ ] |
| 13 | MCP verification with a fresh AI session | [ ] |
| 14 | Security review (dependency and scan findings, and the identify, verify, remediate review of access control and data exposure) | [ ] |
| 15 | Local CI test review, run before the pull request | [ ] |

## 1. What exists already (read before designing; checked 2026-12-29)

A search of `docs/plans/` found **no query engine, saved query or Grafana-style multiple-query plan**. What exists and must be reused, not copied:

| Existing piece | What it already gives | Where |
|----------------|----------------------|-------|
| Report field registry | `ModuleDefinition.report_fields[type]`: opt-in fields (label, kind, getter), batch loading, traversal over links with one authorisation point (`link_graph`; hidden nodes counted, never named) | `docs/modules.md` §4m, `services/report_layout_tree.py` (blocks `each`, `table`, `sheet`, up to 5 joins) |
| Search providers | Searchable text fields per type, opt-in; the search API is a POST and never logs the text | §4j |
| Record tables | Columns of every list, with filters; export and import | §4l |
| Rule conditions | A validated `all`/`any`/`not`/condition tree over registered fields (record type, sub-type, status, component, category, tag, rank), limits depth 4 and 25 nodes | `modules/traceability/rule_tree.py`, `rule_fields.py` |
| List filters and scope | `project_scope` (this project, parents, children), tags, component and category placements, status | `services/project_hierarchy.py`, `TagFilter` |

**The Phase 0 spike must compare these four catalogues** (report fields, search fields, record-table columns, rule condition fields) and choose one as the query field source, or an adapter over them. A fifth, query-only catalogue is the failure mode this project's module rules warn about: each type would have to declare its fields a fifth time.

## 2. A decision already made that this plan must respect

The Platform review of November 2026 settled with the user (**Decided by: User**) that dashboard widgets use **a bounded metric catalogue, not an open query builder, to stay fast and safe**. A query engine reopens that, so the design must show how it stays bounded. The proposed reading (**Decided by: Agent, to confirm in Phase 0**):

- A query is **data, not SQL**: a validated structure over the registered field catalogue, parameterised, with no raw expression, no function call and no table name from the author.
- It is bounded by explicit limits (clauses, link hops, queries per set, rows read and returned, run time) checked when it is saved and when it runs, in the way rule trees and report layouts already are.
- Dashboard widgets keep their bounded metric catalogue (`overview_metrics`, a batch of at most 24 references with a time budget, `docs/modules.md` §4l5). A saved query becomes **one more entry in that catalogue** (`query:<id>`, with a declared breakdown column or date bucket) in Phase 8, under a row cap and the same batch time budget, so a widget never runs an ad hoc query: it asks for a saved, validated one.

## 3. Shape

```mermaid
flowchart LR
    CAT["Field catalogue<br/>(registered by each module)"] --> Q["Query<br/>type, scope, clauses"]
    Q --> RUN["Executor<br/>caller's view rights, limits"]
    RUN --> RES["Result table"]
    Q1["Query A"] --> SET["Query set"]
    Q2["Query B"] --> SET
    SET --> TR["Transforms<br/>join, filter, group, sort, limit"]
    TR --> RES
    RES --> USE["Screen, export, report, widget, MCP tool"]
```

- **Query:** a record type (or "any"), a scope, a clause tree (`and`/`or`/`not` over field, operator, value) and a column list with a sort. Scope means: this project; with parents; with children; the whole nested tree; the organisation. Clause fields include component, category, tag, status, project stage, owner (a person or a group, on parity), dates (a person's calendar date, with the caller's day), and the type's own fields.
- **Folders (Phase 2, screens in Phase 3):** saved queries are filed in a tree of folders, as in ADO, in every place a query is listed: a project's Queries page, the organisation's shared queries (resources) and the cross-project page (My queries, Organisation queries). A query can be moved between folders, a folder can be created, renamed, moved and deleted (its contents move up one level, nothing is deleted with it), and the list can be searched and filtered across folders. Folders hold only queries of the same owner, so a folder never mixes the personal, project and organisation tiers. Bundles carry folders. The project already has two folder mechanisms (report folders: a path of up to three levels with the shared `FolderTreeList`; architecture folders: rows with a parent), so Phase 0 chooses one and does not add a third.
- **Across links (Phase 5):** "records, and records they link to", with the link type and direction, as the ADO "tree of work items" query does. The link walk reuses `link_graph` and its one authorisation point.
- **Visualising a result (Phase 8):** a result is shown as a **count tile**, a **bar** or **stacked bar** (count or sum by a column, and by a second column for the stack), a **pie or donut** (count by a column, limited to a few slices with "Other"), or a **table** (top N). The widget is an ordinary overview widget (12-column grid, project and organisation dashboards, hide and move as any other), configured with a saved query, a visual and the column to group by; every chart has a text alternative table, a legend that does not rely on colour alone, and the shared chart palette (the `dataviz` and style guide rules). A chart's query runs as the viewer, so two people can see different numbers on one dashboard; a widget says when rows were omitted for access.
- **Time (Phases 9 and 10):** three different questions, which need different data, so they are separate:
  1. *When did things happen?* Group a **date field** into day, week, month or quarter buckets (created, updated, review date, target date), or count **events** from the audit trail (status changes, approvals). Needs no new storage.
  2. *How many were open each week?* The count **at a past moment** is not stored today (the governance health snapshot keeps only the latest row). Phase 10 adds **a series stored on a schedule** for a saved query's figure (a number or a breakdown, counts only, never titles or codes, one row per time and query), so a trend exists from the day it is switched on; the job runs through the module `job_kinds` mechanism and the stored schedule, not a private sweep.
  3. *What did it look like on that date?* An **as at** view, only for types that keep versions or an audit trail from which a state can be rebuilt (decisions, requirements, workflows). Not promised for every type.
- **Query set (Phase 6):** several named queries, then a pipeline of transforms over their result tables: **join** (inner, left, outer) on a field, or on a link between the two result sets; filter; group and count; calculate; sort; limit; union. The result is one table. Transforms are a closed list, each with declared inputs and limits.

### Who owns a query, what it reads and where it is offered (Decided by: User, 2026-12-29)

Where a query is **saved** (its owner) is separate from what it **reads** (its scope), and the owner decides **where it is offered**. There are three kinds, and they must not be mixed:

| | Project query | Shared organisation query | Cross-project query |
|---|---|---|---|
| Purpose | A query about one project's own records | A definition projects reuse, like the other organisation resources | Metrics and details across many projects, for a person or the organisation's administrators |
| Owner | The project (a project-based query), or a person for a private one in that project | The organisation | A person ("My queries"), or the organisation as an analysis query for its administrators |
| Scope it reads | This project, or its nested tree (parents, children) | One project at a time: it runs as a **template** on each project's own records | Several projects: every project the caller can open in the organisation |
| Offered in projects | Yes, on that project's Queries page and project dashboards; a child project with none of its own falls back to the nearest ancestor's | **Yes**, on each project's Queries page, hidden and restored there like other organisation defaults | **No**: never listed on a project page and never a project dashboard source |
| Offered on | The project's Queries page | Organisation resources (managed), project Queries pages (used) | An organisation-level **Queries** page (My queries, and Organisation queries for those who may manage them); organisation dashboards (Phase 8) |

A project query is saved with the project, travels in its bundle and is removed with it; a project's query never reads beyond the project tree its author can open.

For a cross-project query:

- **Scope "Organisation":** every project of the organisation the caller can open, plus the records the organisation itself owns (types an organisation can own, `docs/modules.md` §4l). Results carry a **Project** column ("Organisation" for an organisation-owned record) and can be filtered and grouped by project, project stage kind, component, owner and tag. A person can also narrow it to chosen projects.
- **Access:** the caller's own rights decide, project by project; an organisation administrator sees only what their role grants in each project (inherited roles follow `role_inheritance_mode`), never more because the query is organisation-wide. A project the caller cannot open, or one with the module off, contributes no rows and is counted as withheld, never named. A server administrator who is not a member of the organisation gets no data.
- **Project stages differ per project** (free names over a closed vocabulary of kinds), so an organisation-wide condition on a stage uses the **stage kind**, never the name.
- **Cost:** it is the largest read the engine makes. It is paged by project, subject to the per-organisation heavy-work limit, and measured at T3 (Phase 11); a query over its limits is refused at save with the reason.
- **Charts and trends** work the same way (Phases 8 to 10): a chart on an organisation dashboard or a person's own page, and a stored series for an organisation query.

## 4. Questions for Phase 0 (each with a recommendation)

1. **Is a saved query a record type** (a code `QRY-001`, searchable, copyable, placeable, linkable, in bundles, with a scaling probe), or a lighter stored definition like a report layout? Recommended: a record type, so it can be cited, linked from a decision and found in search; the cost is the full list of per-type obligations in `CLAUDE.md`.
2. **Who can own one:** a person (private, in one project or across projects), a project, an organisation (shared with its projects, hidden and restored like other organisation defaults). Recommended: all three, as report layouts have; the three kinds and where each is offered are in section 3.
3. **Field source** (section 1): which of the four catalogues. Recommended: the report fields, extended with a `queryable` flag, because it already has kinds, labels, batch loading and traversal.
4. **What "join" means.** In this product the natural join is **through a link** (a Decision and the Pain Points it addresses), or **on a shared field** (owner, component, project, tag). Recommended: both, with the join key chosen from a list of fields that can be joined (same kind), never typed.
5. **Limits** (starting values, measured in Phase 8): 25 clauses, 3 link hops, 5 queries per set, 10 000 rows read per query, 2 000 rows returned, 10 seconds. Confirm or change.
6. **Read-only or also bulk edit:** ADO can edit results in the grid. Recommended: read-only in this plan; a result can be charted, exported or opened in the existing bulk-edit grid of one type only if a later phase asks for it.
7. **What a person cannot see:** rows of a type they may not view are omitted and counted, never named (as reports do); a joined result never exposes a column the caller may not read.
8. **Time:** a query's date conditions use the caller's calendar date (`X-Client-Date`), never the server's UTC day, and relative dates ("in the last 7 days") are resolved at run time.
9. **Where it appears in the menu:** a project **Queries** page; the organisation's own queries in Organisation resources; "Open as query" on each list (Phase 4).

10. **Which visuals** are in the first set: count tile, bar, stacked bar, pie or donut, table, and (with time) line and column over time. Recommended: those, no scatter or map; a pie is offered only for a column with at most eight values, otherwise a bar.
11. **Dates and buckets.** A plain calendar date (a due or review date) is bucketed exactly, as a date has no zone. An instant (created, an audit event) is stored in UTC, and the server never converts a past instant to a person's zone (`CLAUDE.md`, Time and Dates). So an instant is bucketed **in UTC and labelled so**, or the browser asks for hourly UTC buckets and regroups them to local days. Recommended: UTC buckets labelled "UTC" first (a bucket can be off by up to a day at the edges for a person far from UTC), and the browser regroups only if a measured need appears. This is a **question for the user**, since it is a visible compromise.
12. **How long a stored series is kept** and who may read it: a series is as readable as its query's records; it is counts only; a retention setting per organisation with a default, and deleted with the query or the project. Recommended: 2 years, weekly by default, daily as an option, with the series size shown in the usage table.
13. **Audit retention.** If the audit trail is pruned (`docs/soc2/policies` data retention), a trend built from events cannot go further back than what is kept; the screen says the earliest date it can show. Confirm that is acceptable, or that Phase 10's series is the way to keep a long history.
14. **Scope names and the editor control.** Recommended: "This project", "This project and its parents", "This project and its children", "Nested projects (whole tree)", "Organisation". Confirm the wording.
15. **Who may save which kind.** Shared organisation queries (templates for projects) and organisation analysis queries: a new permission through the fine-grained access control (organisation queries: manage), held by organisation administrators by default. Personal cross-project queries: any member, about their own access. A project-owned query reads this project or its tree only, never the organisation scope. A query can never read beyond what its author, and then each viewer, can open.
16. **Organisation scope and the records that are not in a project** (organisation-owned types): include them by default, with the Project column showing "Organisation". Recommended: yes, with a switch to leave them out.
17. **Organisation series and dashboards:** a stored series (Phase 10) for an organisation query records totals and a per-project breakdown by project code only; a person who later loses access to a project sees the series without that project's rows. Recommended: store totals and the breakdown, filter by the viewer's access when read.
18. **Who sees an organisation analysis query's results:** the viewer's own access applies, so two viewers can see different rows. Does an administrator also need a **shared, fixed view** (for a report the whole leadership sees the same)? Recommended: no, as it would need a stated reason to bypass access; use a report with its own access rule.
19. **A person in several organisations:** organisations are isolated, so a personal query is saved and run inside one organisation (My queries for that organisation). A single view across a person's organisations is not offered, for tenant isolation. Confirm, or say the cross-organisation view is wanted and why.
20. **Folder model.** Recommended: the report folders' mechanism (a path string, a stored row for an empty folder, the shared `FolderTreeList` and the same rename and delete rules) over a new table of rows, so queries and reports behave alike; depth up to three levels as reports have, or deeper like ADO (confirm).
21. **Folder permissions.** ADO lets a folder carry its own permissions. Recommended: none in this plan; a query's owner tier and the new manage permission (question 15) decide, and a folder gives no access of its own, so there is no second access model to keep consistent. Confirm, or say folder-level control is needed.

## 5. Rules this plan must follow (checked against `CLAUDE.md`)

- **Modular boundary:** no module's field or type named in core. A module registers what is queryable through `ModuleDefinition`; core consumes it generically.
- **Every item type obligations** apply if question 1 is a record type: code, search, copy, placement, export and import, perf probe and generator, bundles with a round-trip test, long-text declaration, MCP skill update.
- **Search text and field values are never logged, audited or traced;** audit events carry counts and keys only. A personal-data or Restricted field is never queryable.
- **Users and groups on parity** in every owner or person condition; group membership is the effective membership `services/rbac.py` resolves.
- **Nested projects:** a project's saved queries fall back to the nearest ancestor's when it has none, as Action Types do (decision recorded in Phase 0); organisation queries can be hidden and restored per project.
- **Performance:** each phase declares its statement ceiling and adds its scenarios (`perf/`), because a query reads arbitrary combinations of records; a query that exceeds its limits is refused at save time, with the reason.
- **Organisation scope is organisation-isolated:** an organisation query never reads another organisation's data, a group from another organisation is rejected, and a server administrator has no pass on it; tests for each.
- **Formal wording** in every label (field, operator, join names).

## 6. Risks

| Risk | Handling |
|------|----------|
| An open query reads data the caller may not see | One authorisation point for every read; tests that a person with a narrower role gets a subset and a count, never a name |
| A user-made query takes the server down | Limits at save and at run; the per-organisation heavy-work limit applies (`services.heavy_work.begin`); a run is cancellable; the T2 and T3 measurements |
| A fifth field catalogue | The Phase 0 spike; a test that fails for a queryable field not drawn from the chosen catalogue |
| Join semantics surprise people | The editor shows the first rows of each step; join keys come from a list; a join that multiplies rows past the limit stops with a message |
| A trend shows a false history | A series starts the day it is switched on and says so; as-at only for types that can rebuild a state; the earliest available date is always shown |
| A dashboard of many queries is slow | The widget batch limit and time budget apply; a widget over its row cap shows "too large", not a partial figure; identical references run once |
| A third, differently behaving folder mechanism | Phase 0 reuses the report folders' model and the shared tree component; a test that queries and reports share the folder rules (rename, delete moves contents up) |
| A cross-project query is offered in a project, or a project template reads across projects | The three kinds are different owners and scopes (section 3); a test that a cross-project query is absent from every project list and dashboard picker |
| Organisation scope reads every project and is slow, or leaks a project the caller cannot open | Paged by project, the heavy-work limit, T3 measurement; projects the caller cannot open or with the module off are counted as withheld, never named |
| Scope creep into a reporting tool | Section 2 and the read-only decision; consumers (reports, widgets) take a result, never define their own queries |

## 7. Standing checklist per phase

Backend test per behaviour, Playwright spec per UI feature, Storybook stories per component, seeds (`seed_demo_data.py`, `seed_e2e_dataset.py`) kept in step, bundle round-trip, the docs website judged, `scripts/check_*.py` and `mypy` clean, backend `pytest` one invocation at a time, and the user commits.

When the table reads 16/16: move this file to `docs/plans/completed/` and run `scripts/check_doc_links.py`.
