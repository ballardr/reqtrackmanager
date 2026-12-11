# Module 16 — Workflow Capture (BPMN and Service Blueprints) — Plan

**Status:** planned 2026-10-22; Phase 0 signed off (section 6); current/proposed design added 2026-10-23 (3.9), diagram drawing decided 2026-12-08 (section 6). Phase 1 (registration skeleton) built 2026-12-02; Phase 2 (records, API and read-only screens) built 2026-12-07; Phase 3 (lifecycle, approval and versions) built 2026-12-07; Phase 4 (written outline editor), Phase 5 (BPMN editor core), Phase 6 (BPMN files, pools and layout), Phase 7 (flow validation) and Phase 8 (service blueprints) built 2026-12-08; Phase 9 (calls and publishing), Phase 10 (lane actors), Phase 10a (current and proposed), Phase 11 (reports, bundles and MCP tools) and Phase 12 (seeds, Storybook and Playwright) built 2026-12-09; Phase 13a (the one-step-set design, no code) written 2026-12-09; Phase 13b1 (backend core) built 2026-12-09; Phase 13b2 (backend views), Phase 13c (frontend), Phase 14 (page structure), Phase 15 (Proposals tab), Phase 16 (steps outline), Phase 17 (canvases), Phase 17a (side panel scroll fault) and Phase 18 (canvas editors) built 2026-12-10; Phase 22 (BPMN drag fault), Phase 23 (tree rows) and Phase 24 (Configuration tab) and Phase 25 (step numbers and the connections card) built 2026-12-11; review phases 16 to 17a added 2026-12-10; review phases 18 to 20 added 2026-12-10 (the tail renumbered 21 to 24); review phases 21 to 24 added 2026-12-10 (the tail renumbered again, now 25 to 28); review phases 25 to 30 added 2026-12-11 (the tail renumbered, now 31 to 34). **Decision tags:** every decision says `Decided by: User` or `Decided by: Agent`.

**Source:** user request 2026-10-22 (**Decided by: User**): a module to document how stakeholders use a system, so workflows can be linked to pain points and requirements. A workflow can be written, drawn, or both. The drawing uses standard BPMN 2.0 styling and each activity/step is linkable. The module also captures service blueprint diagrams. Each workflow has title, purpose and description.

**Addition 2026-10-23 (**Decided by: User**):** capture a workflow as **current**, record pain points and issues against it, then write one or more **proposed** workflows that aim to solve them, and produce a report showing current and proposed together for discussion (3.9).

**Addition 2026-10-23 (**Decided by: User**):** a project workflow can be **published to the organisation** as an org-owned copy (3.11).

**Addition 2026-12-09 (**Decided by: User**):** review items raised after Phase 12 and scoped as Phases 13a to 13c (the step-set model); a second review of the finished screens on 2026-12-10 is scoped as Phases 14 to 17 (page structure, Links panel tabs, outline, canvases). The user starts each. The same review changed the model: a workflow is one set of steps shown through several views (Phase 13, D53).

**Addition 2026-12-11 (**Decided by: User**):** seven review items on the finished outline, BPMN, Service blueprint and Configuration screens are scoped as Phases 25 to 30, ahead of the docs phase (see "Review items of 2026-12-11").

## Status / Resume Here

30 / 39 phases complete (Phase 0, the sign-off, is not counted). 221 decisions recorded (section 6 and `docs/decisions.md`). Phases 22 to 25 are built and their account is in `docs/decisions.md` ("Phase 22", "Phase 23", "Phase 24", "Phase 25"). Phases 26 to 30 (review items of 2026-12-11, see "Review items of 2026-12-11") come next, then Phase 31 (docs); the user starts each (see the phase notes for what Phase 31 inherits).

| # | Phase | Status |
|---|-------|--------|
| 0 | Design sign-off (section 6) | [x] Complete (2026-10-22) |
| 1 | Module skeleton: registration, entitlement, RBAC, sub-components | [x] Complete (2026-12-02), see Phase 1 notes |
| 2 | Tables and migration, workflow, diagram and step records: project and organisation API, codes, links, search, tags, attachments, audit, bundle sections, template classification, probes and generators, read-only screens | [x] Complete (2026-12-07), see Phase 2 notes |
| 3 | Lifecycle, approval setting (organisation default, project override) and version history | [x] Complete (2026-12-07), see Phase 3 notes |
| 4 | Written form: narrative plus ordered step outline (accessible baseline) | [x] Complete (2026-12-08), see Phase 4 notes |
| 5 | BPMN editor core: shared `GraphCanvas` (React Flow), BPMN shapes, palette, step sync | [x] Complete (2026-12-08), see Phase 5 notes |
| 6 | BPMN XML import/export, lanes and pools, edge routing, auto-layout, server SVG drawing with SVG and PNG download | [x] Complete (2026-12-08), see Phase 6 notes |
| 7 | Flow validation: failure paths, default failure mode, Check workflow, activation gate | [x] Complete (2026-12-08), see Phase 7 notes |
| 8 | Service blueprint designer and viewer | [x] Complete (2026-12-08), see Phase 8 notes |
| 9 | Reuse: call a diagram from another workflow (organisation, project, project tree); publish a project workflow to the organisation | [x] Complete (2026-12-09), see Phase 9 notes |
| 10 | Linking: lane actors, the links they keep and the *Lane labels* setting | [x] Complete (2026-12-09), see Phase 10 notes |
| 10a | Current and proposed: derive, related-records panel, adopt, compare view | [x] Complete (2026-12-09), see Phase 10a notes |
| 11 | Reports (incl. current vs proposed), export/import bundle, MCP tools and skill | [x] Complete (2026-12-09), see Phase 11 notes |
| 12 | Seeds, Storybook, Playwright | [x] Complete (2026-12-09), see Phase 12 notes |
| 13a | Design sign-off for one step set per workflow: tables, mapping from today's model, the list of code that names a diagram, recorded in `docs/decisions.md`; no code | [x] Complete (2026-12-09), see Phase 13a notes; awaiting the user's review |
| 13b1 | One step set, backend core: tables and migration 0220, step attributes and inheritance, outline resolution, API, flow check, calls to a workflow, versions, restore, derive, publish and republish, bundle and template, probes and generators | [x] Complete (2026-12-09), see Phase 13b1 notes |
| 13b2 | One step set, backend views: layout, server drawings, BPMN export and import, reports, MCP tools and skill, seeds | [x] Complete (2026-12-10), see Phase 13b2 notes |
| 13c | One step set, frontend: summary page with a tab per view and hiding, outline tree, BPMN view with saved position overrides, pools, import and export, blueprint view, server drawings, stories and Playwright specs | [x] Complete (2026-12-10), see Phase 13c notes |
| 14 | Workflow page structure: Details first tab, version beside the title (chevron and popover) in place of the Revision and Versions cards, Configuration tab | [x] Complete (2026-12-10), see Phase 14 notes |
| 15 | Aside tabs: `extraTabs` gain an order and a default tab; Proposals move into a tab beside Links (organisation pages get the aside too) | [x] Complete (2026-12-10), see Phase 15 notes |
| 16 | Outline: default hidden columns (Type, Calls, Code; Pool and Lane when uniform), child-step guide line, connections popover in place of the Connections section | [x] Complete (2026-12-10), see Phase 16 notes |
| 17 | Canvases: BPMN gestures (two-finger pan, pinch zoom), Blueprint zoom, both taller | [x] Complete (2026-12-10), see Phase 17 notes |
| 17a | Side panel scroll fault: opening a step from the outline scrolls the application frame out of view | [x] Complete (2026-12-10), see Phase 17a notes |
| 18 | Canvas editors: no panel beside the diagrams (the Configuration tab holds the settings); the step, connection, lane and stage editors open in a popover on the clicked element, so each diagram is full width | [x] Complete (2026-12-10), see Phase 18 notes |
| 19 | Blueprint toolbar and layout: zoom beside Add and Export, review of the line names, overlap check in the layout | [x] Complete (2026-12-10), see Phase 19 notes |
| 20 | Flow check on the issues-button mechanism of the state machine editor (a shared button and popover) in place of the card above the tabs | [x] Complete (2026-12-10), see Phase 20 notes |
| 21 | Connection routing: connections in opposite directions never overlap, and a line leaves a shape from a different face than the one a line arrives on (BPMN and Service blueprint, browser and server) | [x] Complete (2026-12-10), see Phase 21 notes |
| 22 | BPMN fault: dragging a shape pans the view instead of moving the shape | [x] Complete (2026-12-11), see Phase 22 notes |
| 23 | Tree rows: one shared tree row for the steps outline and for pools and lanes; the guide line reaches the chevron, the chevron has no button outline, the child-count badge is removed | [x] Complete (2026-12-11), see Phase 23 notes |
| 24 | Configuration tab UI review: very long fields and a layout that reads badly; review with the user, then rebuild on the shared settings patterns | [x] Complete (2026-12-11), see Phase 24 notes |
| 25 | Outline: a Step number column first, and the connections popover with incoming first and each connection as reason, direction and step | [x] Complete (2026-12-11), see Phase 25 notes |
| 26 | Outline: drag a step to reorder or move it, in place of Move up and Move down | [ ] |
| 27 | BPMN boundary events: drawn on the outside of the box, a symbol that means what it says, and no text behind them | [ ] |
| 28 | Service blueprint: text placement that reads the free space around a line and wraps | [ ] |
| 29 | Configuration tab rows: tree lines that end at the last row and meet the controls, and the row menu beside the controls | [ ] |
| 30 | BPMN: choose connections when adding and editing an element, and no silent placement after an end event | [ ] |
| 31 | Docs website, README, architecture doc, decisions log, SOC 2 check | [ ] |
| 32 | MCP verification: a fresh AI session exercises every tool Phase 11 adds against a locally seeded stack | [ ] |
| 33 | Security review: dependency, code-scanning and image findings, and identify, verify, remediate for every area the plan touched | [ ] |
| 34 | Local CI review: every pipeline job run locally against the branch and made to pass, before the pull request | [ ] |

```mermaid
flowchart LR
    P0["0 Sign-off"] --> P1["1 Skeleton"]
    P1 --> P2["2 Records and API"]
    P2 --> P3["3 Lifecycle, approval, versions"]
    P2 --> P4["4 Written form"]
    P4 --> P5["5 BPMN core"]
    P5 --> P6["6 XML, lanes, routing"]
    P3 --> P7["7 Flow validation"]
    P6 --> P7
    P4 --> P8["8 Blueprint"]
    P7 --> P9["9 Reuse"]
    P8 --> P9
    P9 --> P10["10 Linking UI"]
    P10 --> P10a["10a Current and proposed"]
    P10a --> P11["11 Reports, bundles, MCP"]
    P11 --> P12["12 Seeds and tests"]
    P12 --> P13a["13a Design sign-off"]
    P13a --> P13b1["13b1 Backend core"]
    P13b1 --> P13b2["13b2 Backend views"]
    P13b2 --> P13c["13c Frontend"]
    P13c --> P14["14 Page structure"]
    P13c --> P15["15 Aside tabs"]
    P13c --> P16["16 Outline"]
    P13c --> P17["17 Canvases"]
    P13c --> P17a["17a Side panel scroll fault"]
    P17 --> P18["18 Canvas editors"]
    P18 --> P19["19 Blueprint toolbar and layout"]
    P13c --> P20["20 Flow check button"]
    P19 --> P21["21 Connection routing"]
    P18 --> P22["22 BPMN drag fault"]
    P16 --> P23["23 Tree rows"]
    P14 --> P24["24 Configuration tab review"]
    P23 --> P24
    P16 --> P25["25 Outline numbers and connections"]
    P23 --> P25
    P25 --> P26["26 Outline drag to reorder"]
    P23 --> P26
    P22 --> P27["27 BPMN boundary events"]
    P19 --> P28["28 Blueprint text placement"]
    P21 --> P28
    P23 --> P29["29 Configuration tab rows"]
    P24 --> P29
    P18 --> P30["30 BPMN connections on add and edit"]
    P25 --> P30
    P26 --> P30
    P25 --> P31
    P26 --> P31
    P27 --> P31
    P28 --> P31
    P29 --> P31
    P30 --> P31
    P17a --> P31["31 Docs"]
    P14 --> P31
    P15 --> P31
    P16 --> P31
    P19 --> P31
    P20 --> P31
    P21 --> P31
    P22 --> P31
    P23 --> P31
    P24 --> P31
    P31 --> P32["32 MCP verification"]
    P32 --> P33["33 Security review"]
    P33 --> P34["34 Local CI review"]
```

## 1. Challenges to the request (read first)

- **Name clash with Module 15 (resolved).** Module 15 is a record-creation engine; "workflow" also names requirement/decision approval lifecycles. This module is **Workflow Capture** (key `workflow_capture`); Module 15's user-facing name becomes **Automations** (**Decided by: User**, 2026-10-22).
- **"Written and/or visual" needs one source of truth, or the two forms drift.** Design (section 3.2): the **steps are the shared model**; the written outline and the diagram are editors of it, never two copies.
- **BPMN 2.0 is large; "standard styling" is the real ask.** This module documents, it does not execute. Support the BPMN 2.0 **notation and interchange format** with the palette people draw stakeholder workflows with: pools/lanes, start/intermediate/end events, tasks (user, service, manual, send/receive), call activity, gateways (exclusive, parallel, inclusive), sub-process, sequence/message flow, data objects, annotations. No execution semantics. It does validate the *structure* of a workflow, chiefly that every activity has a known failure path (3.7) (**Decided by: User**, 2026-10-22).
- **Editor: build our own, no watermark (resolved).** `bpmn-js` was rejected because its licence requires the bpmn.io watermark to stay visible and forum answers indicate no exception is granted; JointJS's BPMN editor is commercial (**Decided by: User**, 2026-10-22). Approach: **React Flow** (`@xyflow/react`, MIT, verified 2026-10-22) for the canvas, with our own BPMN shapes drawn as SVG to the spec's notation, and **`bpmn-moddle`** (MIT, verified 2026-10-22; no watermark clause in its licence) to read and write standard BPMN 2.0 XML. `bpmn-auto-layout` (MIT) lays out imported or written-only workflows. React Flow's own attribution link is a default UI option (`proOptions.hideAttribution`), not a licence condition: its licence is plain MIT. Fallback if the canvas proves inadequate: `@maxgraph/core` (Apache-2.0).
- **Honest cost of building our own.** Hard parts: orthogonal edge routing with waypoints that survive import/export; resizable pools and lanes containing nodes; preserving BPMN elements we do not draw (kept as-is in the parsed XML model, never dropped on save); keyboard operation of the canvas. Mitigation: documentation-level palette only (about 15 elements), phased as 5 then 6 (flow validation is separate, Phase 7), with round-trip tests on real files from other tools.
- **Service blueprints are not BPMN.** A blueprint is a swim-lane grid over time separated by the lines of interaction, visibility and internal interaction. It gets a purpose-built grid editor (3.5) sharing the step records, links and written form.
- **"Each step linkable" means a step is a record, not a position in XML.** The link system is a polymorphic `(type, id)` table with no sub-reference, and every registered artefact type needs a code, search provider and tags. So a step is its own artefact type, `workflow_step` (`STP-001`), kept in step with its diagram.
- **Validation is a gate on a state, not on editing.** Drafts are never blocked, so people can sketch freely; the checks run on demand in draft and block only submitting for review and activating (3.7).
- **Multiple diagrams per workflow and reuse add a dependency graph.** A workflow holds several diagrams, and a step can call another diagram, so diagrams form a graph that can cross projects. This needs cycle detection, "used by" lists, delete/archive blocking, and visibility checks on every hop (3.6).
- **Organisation-owned from the start (user decision) roughly doubles surface area** (org routes, org admin UI, org-qualified codes, org search, org bundle) and creates cross-project visibility questions the project-only version avoids. Accepted (**Decided by: User**); built in the same record APIs through the existing scope-discriminator pattern (`Persona`, `organization_id` xor `project_id`), not as a second implementation.
- **Lanes and pools are actors, not steps.** A lane can name a Persona, Stakeholder, Stakeholder Group or architecture element (only while its module is enabled), which links the workflow and that record (3.8).

## 2. Where it fits

```mermaid
flowchart TB
    subgraph WC["Workflow Capture (this module)"]
        WF["Workflow (project or organisation)<br/>WFL-001: title, purpose, description, status"]
        DG["Diagram<br/>kind: written, bpmn, blueprint"]
        ST["Step<br/>STP-001: name, description, type"]
        LN["Lane / pool<br/>actor reference"]
        WF --> DG
        DG --> ST
        DG --> LN
        ST -. "call activity" .-> DG2["Another diagram<br/>(org, project, nested chain)"]
    end
    ACT["Persona, stakeholder, stakeholder group<br/>or architecture element"] -. actor of .- LN
    PP["Pain Point<br/>Module 1"] -- "occurs at" --> ST
    RQ["Requirement<br/>core"] -- "supports / changes" --> ST
    ANY["Any other record type"] -. links .- ST
    PP -. links .- WF
```

Soft dependencies only: every link target is offered when its module is enabled. Hard dependency: Module 0 (link system, codes, tags, search, reports).

## 3. Key designs

### 3.1 Records

> The tables below are the model through Phase 12. Phase 13a replaced it with one step set per workflow (`workflow_diagrams` removed, steps, pools and lanes, areas, stages and connections owned by the workflow); the new shape is in `docs/decisions.md`, "Phase 13a", and sections 3.1 to 3.11 are rewritten as 13b1 to 13c land.

| Table | Purpose |
|-------|---------|
| `workflow` | Registered type `workflow`. `title`, `purpose`, `description` (markdown), `perspective` (`current`, `proposed`; default `current`), `derived_from_workflow_id` (optional; the sources 3.9 allows), `published_from_workflow_id` (optional; set on an org copy made by 3.11, may point at a project workflow, `NULL` if the source is deleted), `active_version_id` (optional `workflow_version`; set only while a revision of an active workflow is pending, 3.4), `adopted_at` (UTC, set when a proposal is adopted), `status` (`draft`, `in_review`, `active`, `archived`; `in_review` used only when the project requires approval; named to avoid clashing with the `proposed` perspective), owner (principal reference: user or group), `default_failure_description` (text) and `default_failure_step_id` (optional step in one of its diagrams), `unique_code` (`WFL-nnn`, org-qualified when org-owned), `row_version`. Scope: exactly one of `organization_id` / `project_id` (the `Persona` pattern). |
| `workflow_diagram` | Child of a workflow (not an artefact type; links go to the workflow or its steps, recorded in `docs/decisions.md`). `name`, `kind` (`written`, `bpmn`, `service_blueprint`), `position`, `is_primary`, `diagram_xml` (BPMN only), `row_version`. |
| `workflow_step` | Registered type `workflow_step`. Child of a diagram. `unique_code` (`STP-nnn`), `name`, `description`, `step_type` (task, user task, service task, manual, event, gateway, call activity, sub-process, data object, annotation, or a blueprint cell type), `position` (outline order), `lane_id`, `diagram_element_id` (BPMN id) or `grid_row`/`grid_col` (blueprint), `called_diagram_id` (call activity only), `removed_at`. |
| `workflow_lane` | Pool/lane or blueprint row. `name`, `kind`, `position`, optional `actor_type`/`actor_id` (a Persona, Stakeholder, Stakeholder Group or architecture element), `diagram_element_id`. Not an artefact type (reason recorded in `docs/decisions.md`, as for the compliance 1:1 children exemption). |
| `workflow_flow` | Directed edge between two steps: `source_step_id`, `target_step_id`, `flow_kind` (sequence, message, association, **failure**), `label` (e.g. a gateway condition in words). A `failure` flow is the exception route out of an activity; in BPMN XML it is an error boundary event attached to the activity plus its outgoing sequence flow. |
| `workflow_file` | A file attached to a workflow (**Decided by: User**, 2026-12-07). |
| `workflow_version` | Immutable snapshot of the whole workflow (fields, every diagram's XML or rows, lanes, flows) taken on each lifecycle transition, before a republish (3.11) and on an explicit "Save version" with a comment; `version_no`, `created_by`, `created_at` (UTC); optional `source_workflow_id` and `source_version_no` when the version came from a publish. `workflow_diagram`, `workflow_lane` and `workflow_step` each also carry an opaque `publish_key` (copied by a publish, used only to match on republish). Restore creates a new draft from a snapshot (3.4). |

Time shape: all timestamps are past instants in UTC. No scheduled or calendar-date fields.

**Each table and column arrives with the phase that writes it (**Decided by: User**, 2026-12-07).** Phase 2 created `workflow`, `workflow_diagram`, `workflow_lane`, `workflow_step`, `workflow_flow` and `workflow_file`; a step also has `row_version`. A later phase adds the rest to the same unreleased migration (0220), with its export, import and tests:

| Phase | Adds |
|-------|------|
| 3 | `workflow_version`, `active_version_id` |
| 5, 6 | `diagram_xml`, `diagram_element_id` (step and lane) |
| 7 | `default_failure_description`, `default_failure_step_id` |
| 8 | `grid_row`, `grid_col` (and where stage names are stored) |
| 9 | `called_diagram_id`, `publish_key`, `published_from_workflow_id` |
| 10 | Lane `actor_type`, `actor_id`; workflow `lane_label` |
| 10a | `adopted_at` |

### 3.2 One model, three editors

```mermaid
flowchart LR
    OUT["Written outline editor<br/>(accessible, always available)"] <--> MODEL["Steps, lanes, flows<br/>(database)"]
    BPMN["BPMN editor (shared GraphCanvas + bpmn-moddle)"] -- "save: diagram XML, sync" --> MODEL
    MODEL -- "render" --> BPMN
    GRID["Blueprint grid editor"] <--> MODEL
```

- A `written` diagram has steps and flows but no drawing; "Convert to BPMN" auto-lays it out with `bpmn-auto-layout`, stores the XML and switches `kind` (one way; the user chooses).
- A `bpmn` diagram stores `diagram_xml` as the **canonical drawing** (shape, position, labels, waypoints). The step, lane and flow rows are a **projection** of that XML, rebuilt on every save. The outline view shows the projection and edits to a name write back into the XML; description, links and tags live on the row because BPMN does not hold them.
- A `service_blueprint` diagram has no XML; rows are canonical and the grid is the view.
- Imported `.bpmn` (from Camunda, Signavio, etc.) becomes a new `bpmn` diagram. Export writes standard BPMN 2.0 XML with no proprietary extension elements. Elements we do not draw are kept in the XML and shown as a generic grey box, so a round-trip never drops them.

### 3.3 Step sync rules (the risky part)

- Match on `diagram_element_id`. A new flow node creates a `workflow_step` with a fresh code; a renamed element updates the name and keeps code and links; a moved element changes nothing in the row.
- **Deleting an element that has links or comments does not silently delete the step.** The save is rejected with the list of affected steps and the user chooses *delete step and its links* or *keep as unplaced step*. Reason: a link to a pain point or requirement is evidence someone recorded; losing it while tidying a diagram is the defect class this rule exists for. A step with no links is soft-deleted; its code is never reused.
- Sync runs server-side in the same transaction as the save, with the diagram's `row_version` check, so two editors cannot overwrite one another.
- The XML is parsed with a parser that forbids external entities and DTDs, is size-capped and element-count-capped. Uploaded BPMN is untrusted input.

### 3.4 Approval (per project, organisation default) — **Decided by: User**

- Setting `workflow_approval_required`: an organisation admin sets the **default** (on/off, off when unset) for the organisation and may lock it; each project can otherwise override it, and a nested project follows its nearest parent's choice (**Decided by: User**, 2026-12-07). Follow the style guide's settings-hierarchy and platform-default-override-visibility patterns (the project page shows the inherited value and that it is overridden). It is stored in the module's own `workflow_approval_settings` table.
- **Approval covers the whole workflow, all diagrams together.** Lifecycle with approval on: `draft` → `in_review` → `active` (or back to `draft` with a comment); editing an `active` workflow reopens it as `draft`. Whether the creator may approve follows the platform's approval separation setting, with a Self-approved mark (**Decided by: User**, 2026-12-07). Approval is a permission a role holds, not implied by edit. An edit while `in_review` returns the workflow to `draft` (**Decided by: User**, 2026-12-07).
- With approval off: `draft` ↔ `active` directly, and the create form offers **Save and activate** (`activate: bool` on the payload, own manage gate and own transition in one commit, two audit events). With approval on it is not offered. A row for this type goes in the review table in `docs/decisions.md`.
- An organisation-owned workflow uses the organisation's setting (there is no project to override). Switching the setting does not retroactively un-approve anything; switching on leaves existing `active` workflows active (**Decided by: Agent**).
- **Version history (**Decided by: User**, 2026-10-22).** Restoring replays the snapshot's XML/rows through the normal step sync (3.3). A step soft-deleted since then is revived by matching `diagram_element_id`, keeping its code; links removed with it are not brought back (stated in the restore confirmation). Restore always lands as `draft`, so approval and validation apply again. Audit records the restore with ids and version numbers, never content.
- **Revising a live workflow keeps serving its last active version (**Decided by: User**, 2026-10-23).** Editing an `active` workflow, restoring a version into it or republishing into it (3.11) reopens it as `draft` and sets `active_version_id` to the snapshot taken at activation. While that pointer is set, callers (3.6), reports, the compare view and read-only views resolve the workflow through the snapshot, and the editor works on the live rows. The detail page shows "Revision of v4, which is still active". Why: otherwise editing a widely used workflow turns every caller's called diagram into a draft for the whole review period. Risk addressed: a revision in progress breaking, or leaking half-finished content to, the projects that rely on the workflow. Outcome: a revision reaches callers only when it is approved and activated.
  - **Activating the revision** takes a new snapshot, sets it as the active version and clears the pointer; the previous active snapshot stays in history.
  - **Discard revision** restores the live rows from the active snapshot through the 3.3 sync, returns the workflow to `active` and clears the pointer. Links added to steps since are kept; steps created only in the revision are soft-deleted under the 3.3 rule.
  - **Same in both approval modes** (**Decided by: Agent**): with approval off the revision is activated by one click (Save and activate), so a half-finished edit never reaches callers either.
  - Archiving a workflow with a pending revision archives it and clears the pointer; the "used by" block (3.6) still applies.
- Calls (3.6) may only target an `active` workflow when the caller's project requires approval; a workflow with a pending revision counts as active (it has a serving version). A `current` workflow may not call a `proposed` one (3.9).

### 3.5 Service blueprint

- Default lane set (editable names): Physical evidence, Customer actions, Frontstage actions, Backstage actions, Support processes. Columns are named, ordered stages. A step sits in one lane/column cell; flows are arrows between steps; the three lines are fixed between the standard lanes.
- A pain point on a step is a **link to a Pain Point record**, shown as a marker, not a column. A "fail point" or "moment of truth" is a tag.
- Built as an SVG/CSS grid with keyboard-operable selection and arrow-key movement.

### 3.6 Reuse: calling another diagram — **Decided by: User**

A call-activity step references a diagram; it renders as a collapsed `[+]` box that opens the called diagram. Allowed targets:

| Caller | May call |
|--------|----------|
| Project workflow | Diagrams in the same project; organisation-owned workflows of its organisation; workflows in any project in the **same project tree** (ancestors, descendants, siblings and other relatives sharing a root via `Project.parent_project_id`), where the viewer can open that project |
| Organisation workflow | Other organisation-owned workflows only (an org item must not depend on one project's private content) |

- Visibility check on every hop at **view time** and at **pick time**, through `link_nesting.can_open_project` (applies the token's project scope); a called diagram the viewer cannot open renders as a locked box with the step name only, never its content.
- No cycles: a call that would create a cycle is rejected at save (graph walk, depth-capped).
- "Used by" list on each diagram; deleting or archiving a called diagram is blocked while in use (the list names the callers the viewer may see and a count of the rest).
- A bundle export of a project that calls a diagram outside it carries the reference as information only and the importer re-resolves or marks it unresolved (consistent with how links to outside records are handled).
- "Nested chain" means the whole project tree under a common root, not just the direct line (**Decided by: User**, 2026-10-22). Projects in a different tree are not reachable except via an organisation-owned workflow. The tree walk is cycle-safe and capped, as in `project_hierarchy`.

### 3.7 Flow validation (**Decided by: User**, 2026-10-22)

Why: a documented workflow that shows only the happy path hides the failures that generate pain points and requirements. Risk addressed: undocumented failure behaviour in an approved workflow. Outcome: an active workflow states what happens when any activity fails.

- **Failure-capable steps are activities only:** tasks (all kinds), call activities and sub-processes. Events and gateways need no failure path.
- **A failure path** is a `failure` flow from the activity to another step (an error boundary event with an outgoing route in BPMN; a flow marked *failure* in the outline).
- **Default failure mode:** every workflow has `default_failure_description` (what happens to any failure not otherwise handled) and optionally `default_failure_step_id` (a handler step it routes to). An activity with no explicit failure path inherits the default. The check fails an activity only when it has no failure path **and** the workflow has no default.
- **Other structural checks** (errors unless marked): exactly one start event per process diagram (a warning for a sub-diagram that is only ever called), at least one end event, every non-end step has an outgoing flow, every step is reachable from the start, an exclusive or inclusive gateway's outgoing flows are labelled (a warning), a call activity's target exists and is visible, no call cycles. Blueprint diagrams check only that every step sits in a lane and column. A `written` diagram is checked the same way as a drawn one.
- **When it runs:** a **Check workflow** button is available in `draft` and on demand at any time; it lists problems with a link to each step and never blocks anything. **Submitting for review and activating (including Save and activate) run it and block on errors**; warnings never block (**Decided by: User**). An active workflow may be saved with new errors; its detail page shows a "no longer valid" badge from the last check, and the next transition re-runs it. Reason: drafts must stay free for sketching, and the gate sits on the state that other people rely on.
- **One validator, three callers:** a single service function returns `[{severity, code, step_id, message}]`, used by the check endpoint, the transition guard and the MCP tool. It reads the stored rows, not the XML, so written and drawn workflows share it. Messages never include step description text, only names and codes.
- **Called diagrams:** a call activity is failure-capable like any activity; the called diagram's own failures are validated in that diagram and handled inside it by its own workflow's default. The caller is not re-validated when a callee changes (the callee's own state governs); the "used by" list lets its owner see who relies on it.

### 3.8 Linking

- **Every record type can be linked** to a workflow or a step; the seeded types below name particular relationships and do not limit what can be linked (*Addresses* alone is restricted, 3.9).
- A step's **Links panel** is the existing shared panel (`QuickLinkField` on create; link types seeded through `link_type_seeds`). Seeded types: *Pain Point occurs at Step*, *Requirement implements/changes Step*, *Step performed by Persona/Stakeholder/Stakeholder Group/architecture element*, and generic related-to.
- Clicking a step in any diagram opens a `SidePanel` (style guide) with name, description, type, actor, tags, links and comments, so linking never leaves the picture.
- **Lane actors (**Decided by: User**, 2026-12-09):** a Persona, Stakeholder, Stakeholder Group or architecture element. **No users or groups**: a Stakeholder or Stakeholder Group stands for people, so the users and groups parity rule does not apply. An organisation-owned workflow names only organisation-owned records, including architecture elements, each shown only to a reader who may view it.
- **Naming an actor keeps a link (**Decided by: User**):** an ordinary link between the workflow and the record (*Involves* / *Is involved in*), shown in the standard Links panel on both pages with the lane names beside it, and changed or removed only by changing the lane. There is no separate list.
- **Lane labels (**Decided by: User**):** each workflow chooses *Lane name* (the default), *Lane name and actor* or *Actor* for what its drawings write; a report may override it (Phase 11).
- **Downloads (**Decided by: User**):** a Stakeholder actor is written by its code unless the organisation's personal-data policy and the export permission allow the name. Screens are unchanged.

### 3.9 Current and proposed workflows (**Decided by: User**, 2026-10-23)

Why: the working practice is to capture how a process runs today, collect pain points and issues against it, then design a proposed workflow that aims to fix them. Risks addressed: a proposal that claims to fix pain points it does not, a proposal mistaken for how work is really done, and a meeting that has to compare two documents by hand. Outcome: a proposal is traceable to the pain points it answers by explicit links, several proposals can compete, and one report puts current and proposed side by side.

```mermaid
flowchart LR
    CUR["Current workflow<br/>perspective: current"] -- "Derive proposal" --> P1["Proposal A<br/>perspective: proposed"]
    CUR -- "Derive proposal" --> P2["Proposal B<br/>perspective: proposed"]
    PP["Pain points and issues<br/>linked to current steps"] -. "shown in panel" .-> P1
    P1 -- "user links: addresses" --> PP
    P1 -- "Adopt" --> CUR2["Becomes current<br/>(adopted_at set)"]
    CUR2 -. "user chooses: archive old current" .-> CUR
    CUR --> RPT["Current vs proposed<br/>compare view and report"]
    P1 --> RPT
    P2 --> RPT
```

- **Separate records, not variants or versions.** A proposal is a `workflow` with `perspective = proposed` and `derived_from_workflow_id` pointing at the current workflow. It has its own owner, lifecycle, approval, links, tags and version history. Version history (3.4) is one workflow over time; this is two workflows side by side. The two perspectives otherwise share every table and endpoint.
- **Derive proposal** is an action on a current workflow. It clones the workflow's diagrams, lanes, flows and steps into a new draft with fresh `STP` codes and **no step-level lineage** (**Decided by: User**): proposals commonly remove, combine and add many steps, so a step-to-step mapping would be wrong as often as right and no diff is attempted. Links, comments and tags are not copied. A proposal may also be started empty. The source may be a workflow in the same project, in an **ancestor or descendant project** (via `Project.parent_project_id`), or, for a project proposal, an organisation-owned workflow of its organisation (**Decided by: User** for ancestor/descendant, 2026-10-23; the organisation source is **Decided by: Agent**); an organisation-owned proposal derives only from organisation-owned workflows. The viewer must be able to open the source (`link_nesting.can_open_project`) at derive time, and the clone belongs to the deriving scope. Where the source lies in another project, "Derived from" renders as a locked reference for a viewer who cannot open it, and a current workflow's list of proposals, the compare view and the report include only proposals the viewer can open.
- **Several proposals per current workflow are supported** (**Decided by: User**). The current workflow's page lists them; each proposal shows "Derived from" and a badge.
- **Related-records panel, no automatic "addressed" (**Decided by: User**).** While editing a proposal, a docked `SidePanel` lists the records linked to the source workflow and to each of its steps, through the generic link system. It defaults to Pain Points and has a type filter (Pain Points, Requirements, Risks, Personas, everything linked). Each row shows the code, title, the source step it sits on and whether this proposal already has an `addresses` link to it. Actions on a row: link to the whole proposal, link to a chosen step of the proposal (the selected step is the default), or leave it. Nothing is ever linked or marked on the user's behalf, and a removed step is never counted as addressing anything. A search box offers any other record the shared link finder offers. Rows the viewer cannot open are omitted (`link_nesting.can_open_project`).
- **Link type:** the shared *Addresses* link type, from a workflow or step to a Pain Point or a Risk (**Decided by: User**, 2026-12-08: a further target would be open to every other source of the shared type). The existing *Requirement implements Step* link covers the requirements a proposed step needs; other records use *Related to*.
- **Adopt** is a transition on an `active` proposal: it sets `perspective = current` and `adopted_at`. Whether the previous current workflow is archived is **the user's choice** in the adopt dialog (**Decided by: User**), a checkbox that is unchecked by default (**Decided by: Agent**); when ticked, the archive runs through the normal archive transition in the same commit, with its own gate and audit event, and is blocked while the "used by" rule (3.6) says it is in use. Other proposals derived from the old current are left alone. With approval on, adopting needs the approver permission; audit records the adoption and any archive with ids only.
- **Reuse rule:** a `current` workflow may not call a `proposed` one (it would describe today's reality using an unadopted design); a proposal may call current or proposed workflows (**Decided by: Agent**). The check runs at save and when a called workflow's perspective changes.
- **Compare view (screen):** pick a current workflow and one or more of its proposals; each shows read-only side by side (diagram, or the outline for a written workflow, or the grid for a blueprint) with purpose, description and the linked pain points under each. Export of the view is SVG and PNG from the server's drawing, as elsewhere (3.10).
- **Report "Current vs proposed workflow"** (a `ReportDefinition`, Phase 11): parameters are the current workflow (required) and the proposals to include (default: all derived from it). Contents for each workflow: title, purpose, description, status, owner, lane table, ordered step outline (code, name, type, lane, description), failure paths and the linked requirements and personas by code. Then a **pain-point matrix**: one row per pain point linked to the current workflow or its steps (code, title, score if Module 1 scoring is on), one column per proposal, each cell the code of the proposal step it is linked to, "Whole workflow", or "No addressing link recorded". That wording states only what was recorded and never claims a pain point is unaddressed or solved. Blueprint diagrams appear as a lane-by-stage table. Diagram images are the server's SVG drawing (3.10).
- **Validation (3.7)** applies unchanged to a proposal.

### 3.10 Fit with the report library (Module 10) and framework

A diagram is drawn twice, as in System Architecture (**Decided by: User**, 2026-12-08): the browser draws what is on screen and the server draws what leaves it. The report framework ([Module 10](completed/module-10-reporting-and-analysis-plan.md)) carries SVG.

```mermaid
flowchart LR
    Data["Diagram data\npositions and waypoints"] --> Canvas["Browser: GraphCanvas\neditor and read-only views"]
    Data --> Svg["Server: SVG drawing"]
    Svg --> File["SVG download, PNG"]
    Svg --> Report["Reports"]
    Cases["Shared test cases"] -.-> Canvas
    Cases -.-> Svg
```

The two drawings read the same data; the dotted edges are the test cases that keep them in step.

- **Screen.** The editor, the workflow page and the compare view draw on the shared `GraphCanvas`, read-only where nothing may change. The server SVG is not shown on screen: it would not remove the second drawing (the editor must still match), and would need its own selection, keyboard handling and dark theme.
- **Files and reports.** One server renderer per diagram kind produces the SVG download and the report picture; a PNG is that SVG drawn in the browser. The BPMN renderer is built with Phase 6 and the blueprint renderer with Phase 8, each with its shared test cases. BPMN stores shape bounds and line waypoints, so the layout computed twice is mainly label wrapping and shape outlines.
- **Division of responsibility (**Decided by: Agent**).** This module renders a diagram to SVG (it owns BPMN geometry and blueprint layout). The framework owns what happens to it per format (`Image.svg` in `services/report_model.py`: sanitised, vector in PDF and HTML, a PNG in Word). This module imports no PDF engine and no rasteriser, and needs no core change for diagram pictures.
- **Beside every drawing, a table of what it shows,** because a picture alone is not readable by assistive technology and CSV carries none.
- **Text in diagrams.** Both drawings wrap labels by the same rule and the server writes explicit line breaks, held by the shared test cases. Glyph shapes can differ slightly between a browser's fonts and the container's.
- **Fits as a report, then as a widget.** "Current vs proposed workflow" is an ordinary `ReportDefinition` with `ReportParamDefinition`s, so it appears in the catalogue and MCP, takes branding and content tiers, and a custom report layout embeds it as `[[widget.…]]` with no work here. It lists `workflow`, `workflow_step`, `pain_point` in `record_types`.
- **Field registry.** `workflow` and `workflow_step` declare `report_fields`; no field holds a person's name, and diagram XML is not reportable.
- **Layouts, not code, for variants.** Document-shaped variants (a workshop pack, a process specification) are Module 10 starter layouts that embed this report as a widget; this module does not grow bespoke document reports beyond the ones listed in Phase 11.

### 3.11 Publish a project workflow to the organisation (**Decided by: User**, 2026-10-23) — kept by D58; Phase 13b1 moves it onto the one-step-set model (no diagram matching).

Why: a workflow worked out in one project is often useful to every project, and an organisation-owned workflow can be called (3.6) or derived from (3.9) by all of them. Today the only route is to rebuild it by hand. Risks addressed: leaking private project content (links, comments, project-scoped actors) to the whole organisation, and an org item depending on private project records (the 3.6 rule). Outcome: one explicit action that produces an independent, reviewable org-owned copy.

```mermaid
flowchart LR
    SRC["Project workflow<br/>(unchanged)"] -- "Publish to organisation<br/>preview, then confirm" --> CPY["Org-owned draft copy<br/>new WFL code, fresh STP codes"]
    CPY -- "org approval setting, validation" --> ACT["Active org workflow"]
    ACT -. "call (3.6) or derive (3.9)" .-> OTH["Any project in the organisation"]
    CPY -. "published_from_workflow_id" .-> SRC
```

- **A copy, not a move or a live share.** The source stays in its project, untouched and independent; editing or deleting either never affects the other. Deleting the source clears `published_from_workflow_id` and is never blocked by it.
- **What is copied:** workflow fields, diagrams, lanes, flows and steps, with fresh codes (org counter; `default_failure_step_id` re-pointed to the copy). Links, comments and tags are **not** copied, as in Derive (3.9). `perspective` is kept; `derived_from_workflow_id` is cleared (it must stay same-scope).
- **What cannot cross, and is shown in a preview before anything is written** (reject-and-choose, as in 3.3):
  - a call activity whose target is not org-owned (an org workflow may call only org workflows): the user chooses *publish those steps as plain tasks* or cancels;
  - a lane actor that is a project record: the lane keeps its name and the actor is cleared; organisation-owned records are kept.
- **Lands as `draft`** in the organisation, with the publisher as owner (**Decided by: Agent**). The org's approval setting (3.4) and validation (3.7) apply unchanged before it can be activated, so a project cannot push content straight into the org's catalogue.
- **Permission:** the caller must be able to view the source workflow **and** hold create at organisation scope for the module. No new permission (**Decided by: Agent**). Audit: one event with source id, new id and counts of dropped calls and actors, never content. The confirmation warns that diagram and step text will be visible to every organisation member who can open the module.
- **Provenance:** the org copy shows "Published from" (a locked reference for a viewer who cannot open the source project); the source lists the org copies a viewer can open.
- **Republish is a new version of the org copy (**Decided by: User**, 2026-10-23).** On a source that already has an org copy, the action offers *Publish as a new version of WFL-nnn* (default) or *Publish as a separate copy*. A source feeds at most one org copy as versions.
  - **Source snapshot first.** Publishing saves a version of the source (comment "Published to organisation"), so the provenance names an exact source version and the source can be compared later.
  - **Org copy is revised in place, through the 3.3 step sync.** Its steps, lanes and diagrams are matched to the source's by `publish_key` (an opaque id every diagram, lane and step gets at creation and keeps in a publish copy; not a reference to a record, so it crosses no scope). Matched steps keep their code, links, comments and tags; new source steps get fresh codes; a step gone from the source that has links or comments on the org side is **not** silently deleted: the preview lists it and the user chooses *delete step and its links* or *keep as unplaced step*.
  - **Nothing is lost.** Before replacing, the org copy is snapshotted as a version, so any edits the organisation made since the last publish are restorable (3.4). The preview states how many org-side versions exist since the last publish, so the overwrite is never a surprise. The new version's snapshot records `source_workflow_id` and `source_version_no` (ids only, no content).
  - **Lifecycle:** the revised org workflow follows 3.4 exactly as an edit does: it reopens as `draft` with its last active version still served to callers (3.4), needs the org's approval setting and validation (3.7), and the publisher cannot approve it. Needs view on the source and manage (not only create) on the target. Audit: one event with both ids, version numbers and counts.
  - **Same limits as a first publish:** the preview also lists non-org calls and project-scoped actors; the target must not have been archived and its `row_version` is checked.
- **Reach:** the MCP tool and the bundle follow the same rules; a bundle carries `published_from_workflow_id` as information only.

## 4. Module boundary and shared obligations (checklist)

- **Boundary:** module code lives only in `backend/app/modules/workflow_capture/` and `frontend/src/modules/workflow_capture/`. `bpmn-moddle` is imported only there. React Flow is not imported by this module: it draws through the shared `GraphCanvas` in `frontend/src/components` (Module 18 Phase 6; only `GraphCanvasView.tsx` may import `@xyflow/react`, enforced by `scripts/check_graph_canvas_imports.py`), which already provides selectable nodes and edges, attach points, bend points, nesting (`container`/`parentId`, as a pool holds lanes), multi-line edge labels, snap to grid, Undo/Redo history, comment pins and keyboard operation; BPMN-specific shapes and routing are passed to it as node and edge content, and a missing generic capability is added to `GraphCanvas` for every consumer. No core file edits; a needed generic extension point (nav entry, org-admin section, settings entry) uses the existing declarative fields or becomes a new generic field.
- **Data boundary check:** no value added to a core enum/column. `artefact_types=("workflow", "workflow_step")`; link types via `link_type_seeds`; accent colour via `TierAModuleDefinition.entityAccentColor`.
- **Every artefact type:** `unique_code` via `generate_unique_code` (`WFL`/`STP`; org-owned passes the `Organization`), shown with `RecordCode`/`ScopedRecordCode`; search providers (`name`, `purpose`, `description`), `organization_subcomponent` and `orgArtefactPaths` for the org surface, `artefactPaths` for projects; tags (`TagField`, `useCommitTags`, `TagFilter`); `QuickLinkField`; `ProjectScope` nested-project filter; field `help`; required markers; label maps for `status`, `perspective`, `kind`, `step_type` (Principle 12).
- **Nested projects:** the module adds no project-scoped vocabulary table (lane and stage names are per diagram), so no ancestor fallback applies (**Decided by: Agent**). Reuse across the chain is the separate mechanism in 3.6.
- **Org defaults a project can hide:** n/a (no org-tier vocabulary).
- **Users and groups parity:** `owner` is a principal reference (user or group). A lane actor is a record, never a user or group (3.8, D45).
- **Gating/visibility:** three levels (entitlement, org enabled, project); defaults via the server default row, never `default_enabled`.
- **Audit:** every mutation through `services/audit.py`; diagram XML is **never** logged, audited or put in a URL; audit detail carries ids, counts and sizes only. A workflow may name real people, so free text never goes to logs or traces.
- **Security of the canvas:** labels render as text (no HTML injection); XML is parsed server-side before it is stored; the SVG drawing is made by the server with every user-supplied value escaped, served with the download headers the architecture drawings use, and each download is audited as an export.
- **Performance:** the editor is a lazy-loaded chunk so lists and detail pages do not pay for it.
- **Dependencies:** adding `@xyflow/react`, `bpmn-moddle` and `bpmn-auto-layout` uses `frontend/scripts/sync-lockfile.sh`; licences re-verified at install.
- **Docs/skills:** `mcp_guidance.md` plus `generate_mcp_module_tools_reference.py`; docs website page with a Mermaid diagram; `docs/solution-architecture.md`, `docs/modules.md`, the index row.

## 5. Phase specs

Each phase states **Why**, **Risk addressed**, **Outcome** and its **tests**.

| Phase | Why / risk / outcome | Tests |
|-------|----------------------|-------|
| 1 Skeleton | Why: nothing can be gated without registration. Risk: a module enabled for the wrong org, or switched on by upgrade. Outcome: `ModuleDefinition` (`implemented=False`, no tables), roles (Workflow Author and Approver at project and organisation scope), sub-components; the fresh-install default comes from the existing server default seeding. Tables, migration and their bundle hooks move to Phase 2 (**Decided by: User**, 2026-12-02: a new table ships with its bundle, template, probe and generator registrations in the same change). | Registration facts; role grants and revocation through the shared endpoints; organisation module list shows the module unavailable. |
| 2 Records and API | Why: steps must be real records to be linkable. Risk: orphan or duplicate codes, cross-project or cross-org leaks, a table with no export. Outcome: the tables of 3.1 that have a writer, in one migration (0220), registration of both artefact types, `implemented=True`, the frontend module file and navigation entry, bundle hooks and template classification, scaling probes and dataset generators, and CRUD for workflow, diagram, step, lane, flow at project and organisation scope; codes, links, tags, search, audit, row locks; `perspective` and `derived_from_workflow_id` on the workflow with same-scope validation; the seeded *addresses* link type. | Per-endpoint behaviour, code race, org/project isolation, audit rows. |
| 3 Lifecycle, approval, versions | Why: some projects need a gate, others do not, and people need to recover earlier diagrams. Risk: segregation bypass, silent default flips, restore resurrecting invalid state. Outcome: org default plus project override, lifecycle, Save and activate only when off, snapshots and restore-as-draft, and a pending revision that keeps serving the last active version (`active_version_id`, discard revision). | Approval separation applies when turned on; setting inheritance and lock; activate when approval is on is rejected; restore revives soft-deleted steps with their codes and lands as draft; editing an active workflow leaves callers and reports on the old version until the revision is activated; discard returns to the active content; archive clears the pointer. |
| 4 Written form | Why: accessibility and the "written" half. Risk: outline and diagram diverging. Outcome: markdown narrative plus a full step/lane/flow outline editor. | Reorder, link, delete; axe check. |
| 5 BPMN core | Why: the standard-styling half. Risk: step loss on delete, version overwrites. Outcome: canvas, BPMN shape set, palette, selection, connect, undo/redo, keyboard operation, server-side sync per 3.3. | Sync add/rename/delete-with-links; version conflict. |
| 6 XML, lanes, routing | Why: interchange and layout are what make it "BPMN". Risk: malicious XML, losing unknown elements, broken waypoints. Outcome: import/export through bpmn-moddle, lanes and pools with resize, orthogonal routing, auto-layout, unknown elements preserved, server SVG drawing with SVG and PNG download (3.10). | XXE and oversize XML rejected; round-trip of samples from other tools; unknown element survives; shared drawing cases pass in browser and server; markup in a label stays text. |
| 7 Flow validation | Why: the user wants every failure to have a known path. Risk: undocumented failure behaviour in approved workflows; draft sketching blocked. Outcome: the single validator (3.7), Check workflow in the UI, `failure` flow in the outline and BPMN editor (error boundary event), default failure mode fields, activation guard. | Each rule has a passing and failing case; draft never blocked; activate blocked on errors, not warnings; default failure satisfies the check; error boundary event round-trips to a `failure` flow. |
| 8 Blueprint | Why: the second diagram type. Risk: a drag-only inaccessible grid. Outcome: grid editor, lines, stages, keyboard use, server SVG drawing with SVG and PNG download (3.10). | Keyboard placement; step moves keep links; shared drawing cases pass in browser and server. |
| 9 Reuse and publish | Why: shared sub-workflows, and a route from a project's workflow to the organisation (3.11). Risk: cycles, visibility leaks across projects, dangling calls, private project content (links, actors, calls) reaching the organisation. Outcome: call activity, picker, used-by, block on delete, locked box for unreadable targets; Publish to organisation with preview, copy-without-links, draft landing, provenance. | Cycle rejected; unreadable target shows no content; org, same-tree sibling and different-tree cases; token project scope; publish copies structure but no links, comments or tags; project-scoped call and actor listed in the preview and handled as chosen; needs source view plus org create; lands as draft; audit has counts only; source deletion clears provenance; hidden source shows locked reference; republish keeps matched steps' codes and links, adds new steps, rejects-and-asks for a removed step with org-side links; org copy snapshotted before replacement and restorable; republish lands as draft and approval separation applies to the publisher; needs manage on target; stale `row_version` rejected; "separate copy" makes a second workflow. |
| 10 Linking | Why: the purpose of the module. Risk: a workflow that names a record is invisible from that record; a name or a personal-data value reaches a reader or a file that may not have it. Outcome: lane actors, the links they keep (3.8), the *Lane labels* setting and the architecture element target on *Performed by*; the step panel and quick links are already built. | Link shown from both records with lane names; unreadable actors named only as unavailable; disabled-module records not offered; deleting a record clears the lane; bundle round-trip; organisation workflow rejects a project record; downloads follow the personal-data policy. |
| 10a Current and proposed | Why: the module's working practice is current, then pain points, then proposals (3.9). Risk: a proposal claiming to fix pain points it does not, an unadopted design read as reality, two records drifting with no way to compare. Outcome: Derive proposal (clone, fresh codes, no step lineage), related-records panel with explicit linking, several proposals per current, Adopt with the archive choice, `current`-cannot-call-`proposed` rule, compare view. | Derive copies structure but no links; panel lists source links only and never writes without a click; hidden-project rows omitted; adopt leaves old current untouched unless ticked; archive blocked while in use; current calling proposed rejected; two proposals from one current. |
| 11 Reports, bundles, MCP | Why: evidence that travels. Risk: hand-formatted codes, XML in logs. Outcome: reports (current vs proposed workflow with its pain-point matrix (3.9), steps with no requirement, pain points by step, workflows with unlinked steps, workflows relying on the default failure mode), project/org bundle with diagrams, MCP tools and skill; reports carry the diagram drawings. | Report record-code test, current-vs-proposed matrix states (linked to step, whole workflow, none recorded), bundle round-trip including `derived_from_workflow_id`, MCP skill tests. |
| 12 Seeds and tests | Why: standing requirement. Outcome: demo and e2e seeds, Storybook for each component, Playwright (write, draw, link a step, blueprint, call a diagram, publish to the organisation, delete-with-links, approval, validation, restore a version, derive a proposal and link a pain point from the panel, adopt with and without archiving, compare view). | Idempotent e2e specs. |
| 13a Design sign-off | Why: a model change this large needs its tables and mapping agreed before code (D53 to D72; the design is D73 to D92). Risk: building on a model the user has not seen. Outcome: a short design in `docs/decisions.md`: the tables and columns for steps (with parent, pool, lane, area, stage, called workflow, saved position), the lists of values (D63), connections and the outline-order rule (D57), how versions, derive, publish, bundle, reports and MCP name views, and the full list of code, routes, tools, reports, stories, specs and seed data that name a diagram and change; the user reviews it before 13b starts. | The design is read by the user; no code. |
| 13b1 Backend core | Why: the model is the foundation of every view. Risk: a half-moved model leaves versions, bundles or publishing reading a table that no longer holds the data. Outcome: the tables of the Phase 13a design (a workflow owns its steps, pools, lanes, areas, stages and connections; the unreleased migration 0220 is edited in place and a local database is reset, stated in the change), outline resolution (effective values and implied connections), API, flow check, calls to a workflow, versions, restore, derive, publish and republish (matched by `publish_key`), bundle and template, search, record tables, probes and generators; `mypy` and the backend suite pass. | An unset attribute reads from the previous sibling or the parent; the implied-connection rule cases; moving a step keeps its links and tags; the flow check reads the resolved graph; call cycle, used-by and visibility cases; publish and republish step-matching and snapshot cases; bundle round-trip; scaling probe and generator flat; write ceilings. |
| 13b2 Backend views | Why: the views and what leaves the system must be drawn from the new model. Risk: the two layout implementations drifting, or a file and a screen disagreeing. Outcome: the layered layout in Python (D75), the server drawings, BPMN export and import with its preview (D74, D88), reports and MCP tools and their skill reference on views, the demonstration seed; the backend suite and `mypy` pass. | Shared layout and resolution cases; import preview lists dropped elements; export then import round-trips the steps; XXE and oversize XML rejected; report matrix unchanged; MCP skill tests; seed test. |
| 13c Frontend | Why: the model change is only useful once a person can use it, with the page of D62. Risk: the three views drifting apart, a drag losing a position, a hidden view losing data, or a shared story or spec left on the old model. Outcome: the summary page with a tab per view and hiding (D64); the outline as a tree of steps with child steps and the hybrid drop-downs (D63); the BPMN and Blueprint views as editors inside their tabs, the panel showing the selection or, with none, the workflow's settings (D78); the BPMN view with automatic layout, saved position overrides, pools and lanes, collapsed sub-processes, import and export; the blueprint view; the server drawings kept in step by the shared cases; stories (with `LongText`) and Playwright specs rewritten for each; Pain Point markers, lane actors and the Score column follow D69. | A step edited in any view is the same record in the others; a dragged BPMN position survives a re-flow; a hidden view keeps its data; keyboard operation of the tree, the canvas and the grid; shared drawing cases pass in browser and server; Storybook and Playwright pass. |
| 14 Page structure | Why: the workflow page stacks many cards (details, Revision, Versions, settings, structure) and the version is hard to find. Risk: a pending revision's actions become unreachable, or settings are lost behind a tab. Outcome: *Details* is the first tab; the version is a chevron and popover beside the title (switch, restore, discard revision) on `EntitySwitcher` (extended for versions), replacing the Revision and Versions cards; a *Configuration* tab holds pools, lanes, areas, stages and the workflow settings; the page keeps the default card order and one actions menu. | Story per changed view with a `LongText` variant; Playwright: reach, switch and restore a version from the title, activate and discard a pending revision, change a setting on the Configuration tab; every action of the old cards is still reachable; `check_detail_card_order.py`. |
| 15 Aside tabs | Why: proposals are related records and belong beside Links, and other pages will want the same. Risk: a per-module import in a core component, an empty tab on every page, organisation workflows losing their proposals. Outcome (changed by the user from a `TierAModuleDefinition` registry field to the existing `extraTabs`, D130): the aside's tabs take an `order` and a `defaultOpen`; the workflow page passes *Proposals* (Derive proposal and Compare stay reachable in the tab and the actions menu); a tab with nothing to show is absent; an organisation workflow gets the aside (D131). | Stories for tab order and the default tab, the panel and the page (project and organisation, with and without proposals); Playwright: proposals appear in the tab, open the Compare page, and are absent on a workflow with none; the module-boundary check passes. |
| 16 Outline | Why: the outline is read by name and position; type, call, code and a uniform pool or lane are noise, nesting is hard to see and the Connections section repeats the order. Risk: hiding Code on a list of stand-alone records would remove their identity from view (the rule allows it only for sub-records); a hover-only popover excludes keyboard and touch. Outcome: the hidden-by-default columns, the guide line for child steps, the Connections section removed and a connections popover on hover, focus and activation; the sub-record rule for Code is recorded and checked. | Stories (`LongText` included); Playwright: columns hidden until chosen, a saved choice wins, uniform and mixed pool and lane, popover by hover and by keyboard; sort, Export and Import keep every column. |
| 17 Canvases | Why: a person cannot see or navigate a whole diagram on a trackpad, and the Blueprint cannot zoom out. Risk: a pinch that zooms the page or drags a step; a Blueprint zoom that breaks keyboard placement. Outcome: generic pan and pinch on `GraphCanvas`, zoom controls and gestures on the Blueprint, both views filling the available height. | Stories and Playwright with synthetic wheel and `ctrlKey` events; keyboard placement still works zoomed; the shared drawing cases are unchanged. |
| 17a Side panel scroll fault | Why: opening a step code from the outline shows the side panel but the page behind loses the application's top navigation and its cards, and the navigation rail shifts up (user screenshot, address `…/workflow_capture/<id>?step=<id>`). Risk: a person loses the navigation and their place; every dialog that scrolls an element into view while the page is locked may do the same. Outcome: reproduce it; confirm the cause; fix it in the shared component where the cause is shared; check every other `scrollIntoView` caller and every list that opens a side panel. | A regression story and a Playwright spec that opens a step code, then asserts the top navigation, the page's cards and the panel are all present and that closing the panel returns to the page. |
| 18 Canvas editors | Why: with nothing selected the panel beside each canvas repeats the Configuration tab (visible views, lane labels, failure handling, pools, lanes, areas, stages), and a selected element's editor takes a column from the diagram. Outcome wanted by the user: clicking a step, connection, lane or stage opens its editor in a popover on that element, so the diagram is full width. Risk: a popover anchored to a canvas element must follow it through pan, zoom and drag or close, or it points at nothing; keyboard and screen-reader users need the same route (Enter on the focused element opens it, Escape closes it and returns focus to the element); the step editor is long (links, actor, calls, failure, connections) and holds pickers and dialogs of its own, so a nested picker must not close the popover and the popover must stay within the viewport and scroll inside itself; a click that ends a drag must not open it; removing the empty panel strands a control the Configuration tab does not hold; two copies of one component drifting. Outcome: the BPMN and Blueprint views show no panel and no workflow settings (the Configuration tab renders them alone, through a component of its own split from the selection editor); the editors of a step, a connection (explicit or implied), a lane and a stage are one selection editor drawn inside a shared `Popover` as a card, anchored to the element, kept in view and closed by Escape, an outside click or Close, with focus returned to the element; a step opened from the outline, a link or the address (`?step=`) opens the same popover on the canvas when a canvas is the visible tab; the phase decides and records how a popover follows an element during pan and zoom (follow, or close on the first gesture) and whether the shared `Popover` needs a virtual anchor for a canvas element; the Blueprint's "Not on the grid" card and every other control keep their place. Every control the old empty panel held is checked to be on the Configuration tab. | Stories (`LongText` included) for the popover with a step, a connection, an implied connection, a lane and a stage, and for each canvas with nothing open; Playwright: the BPMN and Blueprint views show no panel or settings and are full width, a click opens the editor on the element, Escape and an outside click close it and return focus, Enter on a focused element opens it, a drag does not, pan and zoom behave as decided, a nested picker or dialog keeps it open, the Configuration tab still changes the visible views and lists; `check_detail_card_order.py`; every popover opener passes the button-size and native-title checks. |
| 19 Blueprint toolbar and layout | Why: the zoom row sits apart from Add and Export, the dotted lines carry names whose value is in question, and a drawn text sits over another line (the connection text "Pictures unusable" over other lines on the user's workflow). Risk: removing the line names loses what the three lines mean in a download, where there is no tooltip; a layout fix made in the browser drawing only, so the server drawing (the reference for downloads and reports) differs; an overlap rule that passes the stories' short text and fails a real workflow. Outcome: zoom out, zoom in, fit and the zoom level join Add and Export on one toolbar row (`ZoomControls` moves up to the view; `BlueprintGrid` keeps the zoom state through its props); the line names are reviewed with the user before any change (options: keep, shorten, or move into the header column; the server drawing follows whatever is chosen); the overlap is reproduced at the user's address, its element named (connection text, marker text or line name), and the layout checks it generally: no text box meets another text box, a box or a line, in the browser layout and its Python twin, over every shared drawing case and a long-text and crowded case; the shared cases gain the user's arrangement. | Stories for the toolbar (one row at narrow and wide widths, every button one size); a unit test of the overlap rule on every shared case in both implementations; a regression case from the user's workflow; the shared drawing cases pass in browser and server; Playwright: zoom from the toolbar, keyboard placement still works zoomed. |
| 20 Flow check button | Why: the flow check is a card above the tabs, a different mechanism from the one the state machine editor uses for the same job (a toolbar button with a count and a popover list of issues, `ValidationButton`), and the card pushes the diagram down on every visit. Risk: importing the architecture module's button into this module (a module-to-module import the boundary forbids); keeping two near copies of the issues button; hiding the explicit Check workflow action, which the activation guard and draft sketching rely on; a count that goes stale after an edit. Outcome: the button, its popover list and its counting helpers become one shared component under `frontend/src/components/` (generic over an issue with a severity, a message and an optional subject); the state machine editor moves to it and its stories and specs stay green; the workflow page shows the button in its toolbar row beside the save and history controls, with the count of the last check (errors, else warnings, else none), the popover rows opening the step and a Check workflow row that runs the check; the card above the tabs is removed; a step's panel names its own problems and opens the list at that step, as the state machine's Selection card does; the "No longer valid" badge and the activation guard are unchanged. Whether the check also runs on load and after a save is decided in the phase with the cost of the request recorded (the rule of 3.7 is that a check never blocks a draft). | Stories for the shared button (errors, warnings, none, a subject, `LongText`) and the workflow toolbar; the state machine editor's existing stories and specs pass unchanged; Playwright: run the check from the popover, open a step from a row, the count after an edit, activation still refused on errors; the module-boundary check passes. |
| 21 Connection routing | Why: two connections between the same shapes in opposite directions (A to B and B to A), or a line that arrives on the same face it leaves from, draw over each other, so the direction and the count of the lines cannot be read. Risk: "never overlap" cannot be met by a fixed-face rule alone (a shape with more than four connections has fewer faces than lines, a gateway has four points, a back connection must pass the shapes between its ends), so the rule is stated as what is checked before any code; a routing fix made in the browser only, so the server drawing (the reference for downloads and reports) and the exported BPMN waypoints differ; a person's own saved vertices that create an overlap; a rule that passes the short shared cases and fails a real, crowded workflow. Outcome: the rule written in terms a test can check: no two connections share a stretch of line (two lines may cross, and may meet at a shape, but never run along each other), connections between one pair in opposite directions run on separate tracks, and a connection leaves a shape from a different face than any connection arriving on it where the shape has a free face; where faces run out, attachment points are spread along a face, arrivals apart from departures. The rule is built into the shared routing (`bpmnRouting.ts` and `bpmn_routing.py`, and the shared attach points and line paths of `GraphCanvas` for the Service blueprint's connections and any other consumer), not a per-view nudge; the phase decides and records how a person's saved vertices are treated (kept as drawn, with the overlap they create shown by the check, and never rewritten silently) and whether an overlap the rule cannot avoid is reported by the flow check or only by the test. The shared cases gain a mutual pair (same row, different rows, different pools), a hub with six or more connections, a back connection beside a forward one, a gateway with two arrivals and two departures, a boundary event and a message flow pair, and the user's arrangement once it is supplied. | A unit test of the overlap rule over every shared drawing case in both implementations, and the same cases routed by the server giving the same points; the exported BPMN waypoints equal the routed points; stories (`LongText` included) for a mutual pair and a hub in the BPMN and Service blueprint views; Playwright: draw A to B and B to A and assert from the rendered geometry that no segment is shared and the arrival and the departure meet different faces; the shared drawing cases pass in browser and server. |
| 22 BPMN drag fault | Why: a person cannot move a shape because a drag on it pans the view, and positions are meant to be set by moving a shape (a saved override, D54 and the BPMN view's own header). Risk: the cause is not yet known, and an existing story or spec that moves a shape passes while the real use fails, so the same defect can return; candidates to rule in or out are the pointer layer added for pan and pinch (Phase 17), the capture-phase outside-press listener of the editor popover (Phase 18), a node left non-draggable or marked as a pan target, and a synthetic-event test that never exercised a real pointer press; a fix that makes a drag move a shape but stops a two-finger or empty-canvas drag panning; a drag that also opens the editor (Phase 18 rule: a drag never opens it). Outcome: reproduce at a real workflow in the browser with a real pointer (mouse and touch), name the cause, and fix it in the shared `GraphCanvas` where the cause is shared; a press on a shape and a drag moves it (snapped as before) and keeps its position as an override that survives a re-flow and a reload, a press on empty canvas pans, two fingers pan and pinch, a click without movement opens the editor, a drag does not; every other `GraphCanvas` consumer and the Blueprint's own drags (steps, lane and stage resize) are checked for the same fault; the test that missed it is corrected to use a real pointer sequence. | A `GraphCanvas` story that drags a node with a real pointer sequence and asserts that the node moved and the viewport did not, and that an empty-canvas drag pans; the story fails with the cause restored; Playwright: drag a shape in the BPMN view, reload and see the position kept, re-flow and see the override survive, click opens the editor and a drag does not, touch drag moves a shape; the Phase 17 gesture cases and the Phase 18 popover cases still pass. |
| 23 Tree rows | Why: in the steps outline the guide line of a parent's child steps starts below the parent's name row and stops short of the chevron, the chevron is drawn as an outlined button, and a "2 child steps" badge repeats what the tree already shows (user review, 2026-12-10); the Configuration tab lists pools and their lanes as indented boxes with no tree line, so the same parent and child relation is drawn in two different ways. Risk: a second copy of the tree row (the outline's guide lines and fold control are built inside `WorkflowOutline`; the repository already has tree controls such as `TreeToggle`, `TreeView` and `DisclosureRow`), so the phase checks them first and extracts one shared row, updating the outline to it, instead of building a third; losing the fold control's accessible name and keyboard operation when the outline is removed from its button; removing the badge loses the only text that says a step has children when the row is folded (the folded chevron must still show it, and the accessible name keeps the count); long names breaking the tree row; the line placed by hand-measured offsets that drift with the font size or a wrapped name. Outcome: the guide line runs unbroken from the chevron down to the last child's elbow, drawn from the row's own layout (not fixed offsets) so it holds with wrapped names and any font size; the chevron is a plain icon control with no outline, a visible focus ring, the same hit area and an unchanged accessible name; the child-count badge is removed from the outline (the "Selected step" badge stays); pools and lanes are drawn through the same tree row, a lane under its pool with the same guide line and elbow, a pool foldable and a loose lane at the root; the row's name, fields, actor links and one actions menu keep their place; the shared row is recorded in the style guide's list and tree patterns. | Stories (`LongText` included) for the shared row (a parent with children, folded and open, a wrapped name, a child with its own children) and for the outline and the pools-and-lanes section built on it; Playwright: the guide line reaches the chevron (geometry), the chevron has no border and keeps its name, fold and unfold by mouse and keyboard, no child-count badge, pools fold and lanes sit under their pool; `check_grid_long_text.py`, `check_menu_rows.py` and the button-size check pass; screenshots read before the phase is reported. |
| 24 Configuration tab review | Why: the Configuration tab (the workflow settings, then the pools, lanes, areas and stages, from Phases 14 and 18) shows many very long fields and does not read well (user review, 2026-12-10); the look is a result of moving four editors and the settings onto one tab, not of a design for it. Risk: a layout change that drops a control (every setting and every list edit now on the tab must still be reachable); long text breaking the new layout again; copying the nearest inconsistent example instead of the style guide's patterns (settings hierarchy, `HeadedSection`, `FormGrid` for related short fields, creation on demand, `help` in a tooltip instead of text in the layout, `FilteredList` or `DirectoryTable` for a list, required markers); a redesign made without the user seeing the problem the user saw. Outcome: first a screenshot audit at narrow and wide widths and with long names and descriptions, inventoried control by control and reviewed with the user before any change (as Phase 19 does for the line names); then a layout built on the shared patterns: groups by purpose (views, lane labels and failure handling, then one section each for pools, lanes, areas and stages), a bounded reading width, related short fields sharing a row, a long field only where its text is long and growing (`TextAreaField`), pools and lanes drawn with the tree row of Phase 23, each other list a table or list row with its actions in one menu and an Add control that opens the shared form on request, help in the `(?)` and no explanatory text in the layout; the same field groups used by the create and edit forms; a before and after inventory of controls recorded in the phase notes. | Stories (`LongText` included, through `TextStress` and `expectStressStable`) for the tab with a small and a large workflow and with the settings read-only; Playwright: each setting and each list edit (add, rename, reorder, delete with its reference check) still works from the tab; `check_headed_section.py`, `check_field_help.py`, `check_required_markers.py`, `check_grid_long_text.py` and the button-size check pass; screenshots read before the phase is reported. |
| 25 Outline numbers and connections | Why: the outline is read by position, but a step shows no number, so a person cannot say "step 3" or follow a connection by position; the connections popover (Phase 16) lists connections without saying why each exists (user review, 2026-12-11). Risk: a stored number that goes stale when steps move (the number is derived from the outline and never stored, so the code stays the stable name); numbers sorted as text (10 before 2, 1.10 before 1.2); the column hidden by default through the Phase 16 chooser; a number that follows the row, not the step, when Sort by changes the order; the exported file gaining a column the import cannot read (the exported CSV is the import file); the number computed in the browser only, so the Export, a report and an MCP tool name a different number from the screen; reason wording invented per screen when Phase 30 needs the same words; an implied connection (D57) missing from the popover because only stored flows are listed. Outcome: a **Step number** column first, before the name, shown by default, hierarchical (`1`, `1.1`, `1.2`, `2`), taken from the resolved outline tree by one function that exists in TypeScript and Python and is pinned by the shared outline cases (D75), sortable by its numeric path and the default order, exported as a derived column that the import ignores; the connections popover shows **Incoming** first and **Outgoing** second, each row `<reason> – to – <number> <name> (<code>)`, the code a muted suffix through `RecordCode`, a row opening that step; the reasons come from one label map (formal terms, checked against the glossary): a sequence is "On completion", a failure "On failure", a message "On message", an association "Associated with", and a connection's own label (a gateway condition) is its reason when it has one; implied connections are listed with the sequence reason; the automatic start and end (D66) are not steps and are not listed; an empty group says "None". Decided by: Agent (for the user's review): an incoming row reads "from" where an outgoing row reads "to", because "to" on an incoming row states the opposite direction; the column is shown by default and stays in the column chooser (the flexible reading) instead of being fixed. | Shared outline cases for the number (nesting, ten or more siblings, a step moved into another parent) in both implementations; stories (`LongText` included) for the column and the popover (both groups, empty group, failure, labelled branch, implied, long names); Playwright: the column is first and shown on a fresh visit, numbers follow an added step, the popover lists incoming before outgoing with the exact wording, opens by hover, focus and Enter, a row opens its step; the export carries the column and re-imports unchanged (backend record-table round trip); sort by number is numeric. |
| 26 Outline drag to reorder | Why: reordering means opening a menu for every one-place move, and a step cannot be moved to another parent at all from the outline's menu (user review, 2026-12-11). Risk: a drag with no keyboard or touch route (WCAG 2.5.7 asks for a single-pointer alternative to a drag, and the style guide's reorder pattern is the Move up and Move down rows, so removing them is a decision to state); the repository has no drag-to-reorder component for rows (only drag in the calendar and the blueprint canvas) and no drag library, so the phase checks `@dnd-kit` (keyboard sensor and announcements built in) against an own pointer implementation before choosing, and records the choice with the dependency, licence and third-party notices consequences, and builds one shared row-reorder control instead of an outline-only one; a drag in a list that is sorted or filtered by something other than the outline order, where "before this row" has no meaning; a drop onto a folded parent or into its own descendants; a move that silently changes the step's inherited pool, lane or stage (D55, D65, D79) or its implied connections (D57); a long outline needing scroll while dragging; a version-lock conflict; the Phase 22 lesson that a synthetic-event test can pass while a real pointer fails. Outcome: each outline row has a grip that starts a drag (mouse, touch and pen), an insertion line shows where the step will land (before, after, or as the last child of the row under it), the step keeps its own children, the list scrolls while dragging, and a drop saves through the existing move path with the usual feedback; the keyboard route is lift with Space, move with the arrows (Right and Left to change the parent), drop with Space, cancel with Escape, with live announcements; the grip is unavailable, with its reason in a tooltip, while the list is sorted or filtered away from the outline order; a move that changes the effective pool, lane or stage, or the flow check's result, says so in the confirmation; the **Move up and Move down menu rows are removed** (**Decided by: User**, 2026-12-11), the keyboard route and a touch long-press being the alternatives, and the phase states the 2.5.7 reading in `docs/decisions.md`; the control is shared (`useRowReorder` or the chosen library wrapped once), and the Configuration tab's pools, lanes, areas and stages, which also offer Move up and Move down on the same tree row, adopt it unless the user chooses otherwise at the start of the phase. | Stories for the shared control (a drag with a real pointer sequence, as the Phase 22 story does; keyboard lift and drop; an invalid drop refused; long list scroll; `LongText`) and for the outline; Playwright: drag a step up, down, into a parent and out of one, reload and see the order kept, the flow check count updates, the keyboard route, touch drag, grip unavailable while sorted by Name, a conflict from a second session; `check_menu_rows.py` and the button-size check pass; screenshots read before the phase is reported. |
| 27 BPMN boundary events | Why: the error boundary event is drawn over the box, text in the box runs behind it, and its symbol (a lightning bolt) does not read as failure to the people using it (user review, 2026-12-11, at the "Pictures unusable" event on "Review the pictures"). Risk: the lightning bolt **is** the BPMN 2.0 symbol for an error event and the module promises standard BPMN styling (Source, section 1), so changing it is a departure the user must choose with the cost visible (a diagram that no longer matches the notation other BPMN tools and readers know; an exported file is unaffected because the symbol is drawing only); "outside the box" has two readings (centred on the edge, which is the standard position, or wholly outside it), and the phase must not guess; a fix in the browser drawing only, so the server drawing (the reference for downloads and reports) differs; text in the box still running under the marker at the edge or corner, for long and wrapped names; the event's own name (often long) overlapping its neighbours; Phase 22's slide-to-any-edge making every edge a case; a symbol that is not distinguishable at small size or in the high-contrast and dark themes. Outcome: first reproduce at the user's workflow and name what "outside" means there, then ask the user to choose with a screenshot of each option: the symbol for a failure (keep the standard bolt and add the word, a tooltip and the legend; use a different mark such as a cross or exclamation point, recorded as a deviation; or a person-chosen mark per workflow) and the position (centred on the edge, or wholly outside); then one drawing rule in the shared shapes and routing (`bpmnShapes.ts`, `bpmn_drawing`, `bpmn_routing.py`): the event is drawn above the box with an opaque fill, the activity reserves an inset so its text never meets a marker on any edge, a wrapped or long event name is placed on the free side and never over another shape, the symbols for each boundary type (error, timer, message, escalation) are reviewed for what they say and recorded with the notation page's legend, and the browser and server drawings agree on every shared case, including all four edges and the corner where two events meet. | Shared drawing cases gain a boundary event on each edge, two on one edge, a long step name and a long event name (browser and Python must agree); a unit test that no text box meets a marker; stories for the shapes (light, dark, small); Playwright: add a failure path, see the event on the box edge without text behind it, drag it to another edge and still see none, download the SVG and see the same; screenshots read before the phase is reported. |
| 28 Blueprint text placement | Why: a connection's text is placed beside its line without reading the space around it: "Pictures unusable" sits left of a failure line, close to the line between "Transfer the pictures" and "Review the pictures", where it reads as belonging to that line, while a wide free space lies on the right of the failure line; a long text stays on one line (user review, 2026-12-11). Phase 19 made the rule "no text meets another text, a box or a line"; that rule allows a text a pixel from another line and says nothing about which side is better or about wrapping. Risk: a placement search that is fine on the short shared cases and slow or unstable on a crowded diagram; two texts exchanging places on every small edit, so the picture jumps; a text far from its line so it reads as belonging to no line; the browser and the server drawings choosing different sides; wrapping that makes a box taller than its lane band; a text that moves when the diagram is only panned. Outcome: a placement rule that is flow aware, written so it can be tested: candidate positions along each side of the line (both sides, at several points along it), each scored by clearance to every other line, box and text (a text nearer another line than its own is rejected), by free space beside it, and by closeness to its own line and its midpoint, the best taken and ties broken deterministically (left of an upward line, right of a downward one), so the same diagram always draws the same; a text wraps at a maximum width to up to two lines (three for very long ones, then an ellipsis with the full text in the tooltip and the download's `<title>`), and the placement scores the wrapped size; the same rule in the browser layout and its Python twin, with the clearance, the width limit and the score weights as shared constants; the user's workflow becomes a shared case; the existing overlap check of Phase 19 stays and the clearance is added to it. | The shared drawing cases gain the user's arrangement, a crowded case, a very long text and two parallel lines; a unit test of the rule in both implementations (no text nearer another line than its own, the free side chosen, same output twice, wrapped size used); stories (`LongText`, light and dark); Playwright: the text of the failure line is on the roomy side and on two lines at the user's width, an edit elsewhere does not move it, the download shows the same placement. |
| 29 Configuration tab rows | Why: after Phases 23 and 24 the pools and lanes still draw the guide line past the last row instead of stopping at its elbow, the line and elbow do not sit level with the row's drop-down fields, and each row's actions menu (vertical dots) sits a padding distance away from the controls instead of beside them (user review, 2026-12-11). Risk: the Phase 23 stories passed with these faults because their rows held short text and no tall controls, so the same defect can return; the cause is in the shared `TreeRow` or `ItemRow` and the fix changes the outline and every other consumer (so every consumer is checked); lines placed by fixed offsets again; the menu pulled to the controls by a width that fails for a long name or a narrow screen; a menu column that no longer lines up down the list. Outcome: reproduce at the user's workflow and name each cause; the guide line of a level ends at the elbow of its last row (a single child, the last of several, a last child that is itself a parent, a folded parent), the elbow's horizontal stroke meets the vertical centre of the row's first field whatever the field's height (`align="field"`), and the row's actions menu sits directly after the row's last control, at the same distance in every row, wrapping with the controls and never at the far edge of a wider card; the fix is made in the shared row and the geometry rules are recorded in the style guide's tree pattern with the check that guards them. | Stories with rows of tall controls (select fields), a last child with children, a folded last parent, long names and wrapped controls, asserting line end, elbow and control centres and the menu's gap through `expectStressStable`; Playwright geometry at three widths on the Configuration tab and the outline (last line ends at its elbow, elbow level with the first field, menu within a few pixels of the last control); the outline still passes its Phase 23 cases; screenshots read before the phase is reported. |
| 30 BPMN connections on add and edit | Why: adding a task from the BPMN view gives no way to say where it belongs, so it lands at the end of the outline, after "Report sent", an end event, with no connection (an end event has no implied exit, D57) and the person cannot see how to put it into the flow (user review, 2026-12-11). Risk: the model has two ways to connect (the order of the outline implies a sequence, D57, and an explicit connection adds a branch, loop, failure or message route), so a form that offers only "connect to" confuses the two and can create a step that is in the order but not in the flow, or an explicit connection where the order would have done; a step created and its connections saved in separate requests, leaving a half-made step when the second fails; an insert that changes the implied connection of the step before and after it (D76), so the form shows what will happen before it happens; a step silently placed after an end event; an unconnected step with no sign of being unconnected; the same connection fields built a second time for the editor and the add form; the create endpoint changing, which changes its MCP tool and skill, its scaling probe and its write ceilings. Outcome: first reproduce the user's steps and record them; then one connection field group (the Phase 25 wording, `<reason> – to or from – <number> <name> (<code>)`) used by the add form and the step editor: **Comes from** (default the selected shape, else the last step that is not an end event; one or more) and **Goes to** (optional; default the step that followed "comes from", so an insert goes between them), each with a reason (on completion, on failure, a gateway condition or a message); the new step is placed in the outline directly after the step it comes from, as its next sibling, so the order carries the sequence and an explicit connection is created only where the order cannot (a gateway or a branch, a failure, a message), and the form says which it will create before saving; a step is never added after an end event unless the person chooses that place, with the reason stated; a step with no way in or out shows a Not connected marker in the BPMN view and in the outline, with the flow check listing it, and its editor opens on Connections; editing a step's connections uses the same fields, with a change, a reason and a remove; creation of the step and its connections is one request and one audit event (the create path takes the places and connections, and the MCP tool, the skill reference and the scaling probe's write ceilings change with it); dragging a connection from a shape's handle to another shape (if the canvas has no such gesture yet) is decided with the user at the start of the phase. | Backend tests: create with connections (atomic, one audit event, nothing stored on failure, insert keeps the implied sequence around it, the end-event refusal, a branch from a gateway), write ceilings and the probe, the MCP skill reference regenerated; stories (`LongText` included) for the field group in the add form and in the editor; Playwright: add a task after a chosen step in the BPMN view and see it in the right outline place and drawn connected, add a branch from a gateway, add with nothing selected, try to add after the end event, edit its connections, the Not connected marker appears and clears, the flow check agrees. |
| 31 Docs | Why: standing requirement. Outcome: docs website page, README, architecture, decisions, SOC 2 policy review (audit, data classification, access control), index rows, Module 15 renamed to Automations in its plan and the index. | `check_doc_links.py`, Mermaid validation. |
| 32 MCP verification | Why: tool tests can pass while a client rejects a tool or an AI cannot work out how to call one. Risk: shipping tools no assistant can use. Outcome: a fresh AI session with no repository context completes plain-language tasks with each tool, on seeded data with a temporary token that is then revoked; results recorded per tool. | Each tool, task and result in `docs/decisions.md`; the step create tool with connections (Phase 30) is exercised too. |
| 33 Security review | Why: standing requirement for every plan. Risk: a vulnerable dependency or an unreviewed access path ships with the module. Outcome: every open finding fixed and the review recorded in `docs/decisions.md`. | The existing suites and scanners. |
| 34 Local CI review | Why: standing requirement for every plan. Risk: a red pipeline after the pull request opens. Outcome: every runnable job passes locally; skipped jobs are listed with reasons. | Every job in `.github/workflows/`. |

## Phase 1 notes (2026-12-02)

Registration only: module key, four roles (authors carry the `manage` atoms, approvers `approve_baseline` only; no viewer role, since reading follows membership) and the sub-components `workflow` and `organization_workflows`. Account in `docs/decisions.md` ("Module 16 (Workflow Capture) Phase 1").

## Phase 2 notes (2026-12-07)

Built: the module's records, project and organisation APIs, registry contributions, bundles, demo seed, a read-only frontend (list, detail, organisation list on Org Resources) and tests. Account, decisions and security review in `docs/decisions.md` ("Module 16 (Workflow Capture) Phase 2").

**What later phases inherit:**

- **Phase 33:** the full backend suite has since completed (Phase 3 notes); run it again.
- **Phase 3:** replace the `no_lifecycle` reasons with lifecycle definitions; decide whether an import still restores a workflow's status once approval exists (it restores it today, when only `draft` is reachable); add the Save and activate review row; add `LifecycleTrack` to the detail page.
- **Phase 4:** the first create and edit forms, with everything a create form owes (`TagField`, `QuickLinkField`, field help, required markers), `RecordTags` on any new record page, component filter, and removal of `not_creatable_from_links` for `workflow` once the form can serve the Links panel (**Decided by: User**, 2026-12-02: moved from Phase 2). Until then the UI adds records by file import only.
- **Phase 5:** a `bpmn` diagram's steps become a projection of its XML, so the step API and the step import must write through the XML for that kind.
- **Phase 9:** links between a workflow step and another module's record do not travel in a bundle (a platform-wide limit); decide whether that is acceptable for publishing and moving workflows.

## Phase 3 notes (2026-12-07)

Built: lifecycle, approval setting with lock, versions, restore, discard revision, the served version during a revision, settings panels, the Versions card and tests. Account, decisions and security review in `docs/decisions.md` ("Module 16 (Workflow Capture) Phase 3").

**What later phases inherit:**

- **Phase 4:** the create form offers **Save and activate** only where `capabilities.approval_required` is false (the API accepts `activate`). Every content write goes through `transitions.reopen_for_change`.
- **Phases 5, 6, 7, 8:** new content columns join `versions.content_of`, `restore._apply` and `export_versions`, or a restore and a bundle lose them. Phase 7's activation guard applies to submitting, activating and import; discarding a revision is not a route into `active` (D31).
- **Phases 9, 11:** callers and reports read the served version while `active_version_id` is set; lists and search read the live rows.
- **All phases:** run the full backend suite before closing a phase that changes a registration. Targeted runs missed link type, activity wording and fixture guards for a whole phase.
- **Phase 10:** *Addresses* reaches Pain Points and Risks only (3.8).


## Phase 4 notes (2026-12-08)

Built: create, edit and delete of a workflow, the outline editor on its page (diagrams, lanes, steps, connections), the step side panel, creation from another record's Links panel, and tests. Account, decisions and security review in `docs/decisions.md` ("Module 16 (Workflow Capture) Phase 4").

**What later phases inherit:**

- **Phases 5, 8:** the screens add `written` diagrams only; each designer adds its kind to the interface. `WorkflowOutline` edits any kind's rows, so a `bpmn` diagram's outline writes must go through its XML (see Phase 2 notes).
- **Phase 10:** the step panel (tags, components, links, comments) exists; what remains is lane actors.
- **Phase 10a:** "Derived from" records a source only; Derive proposal copies the content.
- **Phase 12:** `workflow-capture.spec.ts` covers writing, linking a step and deleting with links.

## Phase 5 notes (2026-12-08)

Built: the BPMN editor page, the drawing read and save endpoints, and write-through from the outline, restore and bundles. The shared canvas is adequate, so the `@maxgraph/core` fallback is not taken. Account, decisions and security review in `docs/decisions.md` ("Module 16 (Workflow Capture) Phase 5").

**What later phases inherit:**

- **Phase 6:** `bpmn_xml.py` and `bpmnXml.ts` are the server and browser readers, held together by `bpmnCases.json`; extend the cases with the samples from other tools. BPMN diagrams have no lanes or message flows yet. `bpmn-moddle` drops an other-namespace element placed outside `extensionElements`, so import reports or relocates it. A connection's end points are chosen by the canvas, not read from the document's waypoints (only the points between them are). "Convert to BPMN" and the lane `diagram_element_id` are still to build.
- **Phase 7:** the editor and the connection rules offer `sequence` and `association`; `failure` is added to both.
- **Phase 9:** a call activity is drawn but calls nothing.
- **Phase 12:** `workflow-capture.spec.ts` covers drawing, saving, removing a commented step and a stale save.

## Phase 6 notes (2026-12-08)

Built: pools and lanes, routing, automatic layout, import, conversion from the written form, and BPMN, SVG and PNG download. `bpmn-auto-layout` is not used; the layout is the module's own. Account, decisions and security review in `docs/decisions.md` ("Module 16 (Workflow Capture) Phase 6").

**What later phases inherit:**

- **Phase 7:** add `failure` to the editor, the connection rules (server and browser) and `bpmnConvert.ts`, which lists failure connections as ones it cannot draw; draw it in `bpmn_svg.py` and add a case to `bpmnDrawingCases.json`.
- **Phase 9:** a call activity is drawn but calls nothing.
- **Phase 11:** reports draw a diagram with `render_drawing`.
- **Phase 12:** `workflow-capture.spec.ts` covers import, the three downloads, pools and lanes, resizing, Arrange and conversion; the demonstration seed has one pool with two lanes.
- **Phase 31:** the website pages describe import (what is not carried over), conversion (what is removed) and download.

## Phase 7 notes (2026-12-08)

Built: the flow check (one validator behind the check endpoint, the submit and activate gate and the import), the default failure mode and handler step, failure connections in the outline and as error boundary events on drawings, the diagram rule setting, and tests. Account, decisions and security review in `docs/decisions.md` ("Module 16 (Workflow Capture) Phase 7").

**What later phases inherit:**

- **Phase 8:** `validation.check` asks of a blueprint only that each step is in a lane; add the column rule with `grid_col`.
- **Phase 9:** add to `validation.check` that a call activity's target exists and is visible, that there are no call cycles, and that a missing start event is a warning in a diagram that is only ever called. Publishing a copy carries `default_failure_description` and the handler step.
- **Phase 10a:** Derive proposal copies the default failure mode and maps the handler to the new step.
- **Phase 11:** the MCP tool calls `validation.problems_of`; the "relying on the default failure mode" report lists activities with no failure flow of their own.
- **Phase 12:** `workflow-capture.spec.ts` covers the refused and then successful activation and the diagram rule.
- **Phase 31:** the website pages describe the flow check, the default failure mode and the diagram rule.

## Phase 8 notes (2026-12-08)

Built: the service blueprint (stages, lane areas, editor, outline, markers, server and browser drawing, SVG and PNG), automatic saving and browser drafts for both diagram editors, changes during review with the review guard, imports as Draft, and tests. Account, decisions and security review in `docs/decisions.md` ("Module 16 (Workflow Capture) Phase 8"). A step's place is `lane_id` and `stage_id`, not the `grid_row`/`grid_col` of 3.1.

**What later phases inherit:**

- **Phase 9:** publishing and calling copy `workflow_stages`, `stage_id` and lane `area`; a published copy lands as Draft.
- **Phase 10:** the blueprint selection panel opens the step panel for linking; markers refresh when it closes.
- **Phase 10a:** Derive proposal copies stages and lane areas.
- **Phase 11:** MCP tools that edit a workflow work in review as the API does; reports draw a blueprint with `blueprint_svg`.
- **Phase 12:** `workflow-capture.spec.ts` covers the blueprint, auto-save, browser drafts and the review guard.
- **Phase 31:** the website pages describe the blueprint, Auto-save, browser drafts, the review guard and imports as Draft.

## Phase 9 notes (2026-12-09)

Built: calls from call activities and blueprint steps (picker, used-by, locked reference, loop and removal refusals, flow check), **Publish to organisation** with preview and republish, links between all modules' records in project, organisation and template bundles, demo seed and tests. Account, decisions and security review in `docs/decisions.md` ("Module 16 (Workflow Capture) Phase 9"). The bundle limit raised in the Phase 2 notes is closed.

**What later phases inherit:**

- **Phase 10:** a publish clears a lane actor that is a project record, keeps the lane's name, and the preview lists it (3.11). `publish._translate`, `versions.content_of`, `restore.apply_content` and the bundle gain the actor columns.
- **Phase 10a:** a current workflow may not call a proposed one (`calls.check_call`). Derive proposal keeps calls and gives new `publish_key` values.
- **Phase 11:** reports and MCP tools name a call through `calls.refs`, so a hidden target stays locked; an MCP publish tool calls `publish.preview` before `publish.publish`. Bundles already carry calls and links.
- **Phase 12:** `workflow-capture.spec.ts` covers calling a diagram and publishing twice.
- **Phase 31:** the website pages describe calls, used-by, publishing and republishing; the glossary gains the terms.
- **Phase 33:** whether a token limited to projects may write organisation records (a platform behaviour, in the access control policy's known gaps).

## Phase 10 notes (2026-12-09)

- Account and security review: `docs/decisions.md`, "Module 16 (Workflow Capture) Phase 10". A local database at migration 0220 must be downgraded to 0219 and upgraded again.
- New extension points: `ModuleDefinition.link_detail_providers` and `on_record_deleted`, `ArtefactSummaryProvider.organization_records_for_user`, and bundle `reference_to` / `when_restored` (`docs/modules.md`).
- **Phase 10a:** Derive proposal copies lane actors and `lane_label`; an actor the deriving scope cannot name is cleared as a publish clears it.
- **Phase 11:** reports write lanes through `lane_labels.lane_label`, offer an override of the workflow's setting (D47) and apply the personal-data rule (`actors.drawing_labels`); MCP tools set an actor through the same endpoint.
- **Phase 31:** the website page covers lane actors, the *Lane labels* setting and the download rule; the Stakeholder Groups page has a Links panel.

## Phase 10a notes (2026-12-09)

- Account and security review: `docs/decisions.md`, "Module 16 (Workflow Capture) Phase 10a". A local database at migration 0220 must be downgraded to 0219 and upgraded again (`workflows.adopted_at`).
- Built as 3.9 describes, with these differences: the related-records panel has no separate search box (the shared Links panel gains a search over its links once it is taller than the window, **Decided by: User**), it is an overlay `SidePanel` and, being about links, exists in a project only; Compare takes one current workflow and any number of proposals. Derive is allowed from a workflow of any perspective.
- Shared code: `content_copy` (id translation and remap, used by publish and derive), `restore.apply_content(by=...)`, `publish.contents_of` / `copy_pictures`, `related.linked_records` (the reads the report matrix needs).
- **Phase 11:** the Current vs proposed report builds its pain-point matrix from `related.linked_records` and the *Addresses* links; MCP tools for derive, adopt, linked records and addresses call `derive.derive`, `adopt.preview` / `adopt.adopt`, `related.linked_records` / `related.link_addresses`. The bundle already carries `adopted_at`; the template reset clears it.
- **Phase 12:** `workflow-capture.spec.ts` covers derive, the panel, compare and both adoptions; the demonstration seed holds a second proposal made with Derive.
- **Phase 31:** the website pages describe Derive proposal, the related-records panel, Adopt (with the archive choice), the Compare page and the call rule; the glossary gains *Proposal*, *Current workflow* and *Adopt*.

## Phase 11 notes (2026-12-09)

- Account and security review: `docs/decisions.md`, "Module 16 (Workflow Capture) Phase 11".
- Built as 3.9 and Phase 11 describe: five reports (`reports.py`, `reports_compare.py`, `reports_support.py`), 37 MCP tools (`mcp_tools.py`, `mcp_guidance.md`), the AI-approval gate on approve and adopt through MCP, and a generic `record_ratings` extension point so the matrix shows a Pain Point score without importing Context & Strategy.
- **Phase 12:** the demonstration seed needs a Pain Point with a score on the current workflow so the matrix shows its Score column; a Playwright spec opens the Reports page, runs *Current vs proposed workflow* for the demonstration workflow and checks the matrix; the reports have no Storybook surface of their own (the generic Reports catalogue renders them).
- **Phase 31:** the website describes the five reports, the lane-label override, the Score column and the MCP tools (and that approving or adopting through an AI client needs the AI approvals switches).
- **Phase 32:** exercise every tool in `backend/mcp_skill_reference/module-tools.md` under the `workflow_capture` heading, including the AI-approval refusal and the report tools.

## Phase 12 notes (2026-12-09)

- Account: `docs/decisions.md`, "Module 16 (Workflow Capture) Phase 12". Each earlier phase had already added the stories, the demonstration seed and its `workflow-capture.spec.ts` cases for what it built, so this phase closed the remaining gap: the Reports page run of *Current vs proposed workflow* (a scored Pain Point, a proposal step recording that it addresses it, and a Pain Point no proposal links) and a seed test that pins the Score column and the proposal cell of the demonstration data.
- Reports have no Storybook surface of their own; the generic Reports catalogue renders them.
- **Phase 31:** the website describes what the spec shows: the matrix, its Score column and its wording.
- **Phase 32:** the demonstration seed (`seed_demo_data.seed_workflows`) is the data a fresh AI session exercises the tools against.

## Phase 14 notes (2026-12-10)

- Account, decisions D121 to D129 and the security review: `docs/decisions.md`, "Phase 14". Frontend only; no migration changed.
- **Built:** tabs Details, the visible views, Configuration; the remembered tab (`rememberedTab.ts`, `localStorage`, per user and workflow); `WorkflowVersionSwitcher` beside the title replacing the Revision and Versions cards; `EntitySwitcher` extended (button rows, `detail`, `badge`, `header`, `footer`, optional `currentId`).
- **For 15:** the Proposals card sits in the Details tab; it moves into the Links panel as a tab. The Derive proposal action stays in the header menu.
- **For 16:** the Outline tab now holds only the steps table (and its Connections section); nothing else on it.
- **For 17:** the canvases keep their own side panel (`ViewPanel`); Configuration reuses its no-selection state.
- **For 31:** screenshots and page descriptions show Details first, Configuration last and the versions chevron beside the title; the tab order and the remembered tab are user-visible behaviour to document.
- **Traps:** stories share one `localStorage`, so the page stories clear remembered tabs in `beforeEach` (`clearRememberedTabs`); a story with no `client` arg shows the live client's load error; an address with `?step=` opens the step panel, which trips axe `landmark-unique`, so the story closes it.

## Phase 25 notes (2026-12-11)

- Account, decisions D214 to D221 and the security review: `docs/decisions.md`, "Phase 25". No migration, no stored field.
- **User input:** none asked; the wording of the plan's own text (the rows read `<reason> – to – <number> <name> (<code>)`, "from" for an incoming row) was followed and the rest is recorded as Agent decisions for the user's review.
- **Built:** `Resolved.numbers` in `outline.py` and `outline.ts` (shared cases carry `numbers`, four cases added); `StepOut.number` and `Step.number`, filled from the same resolution for the live content, a kept version and an unsaved edit; the Step number column (first, shown by default, sort key `number`); the export-only `step_number` column; `FLOW_REASON_LABEL`; `connectionsOf` (the other step and the reason) and `ConnectionGroups` (Incoming first, "None", a row opens its step); a sentence in the module's `mcp_guidance.md`.
- **For 26 (drag):** the Name cell draws the row's open button, so a grip is a new first control of the Name cell or its own narrow column; the Step number column sits before the name and is the visible result of a move (a drop renumbers at once, which is the feedback to confirm). The ascending Step number sort is the outline order, so the grip is available exactly then (`inOrder`).
- **For 27 to 30:** none of them depends on the number; Phase 30's connection chooser can word a connection with `FLOW_REASON_LABEL` and name a step with `otherStepName`.
- **For 31 (docs):** see the decision entry (outline page, glossary term *Step number*, export page).
- **Traps:** a Playwright step panel for a step not yet stored is named only "Step" (the code comes with the save), so a spec matches `/^Step/` and reads the Name field; `getByText` in a story misses a row whose code is a child span, so rows are read with `textContent`; the card's rows are `tabIndex={-1}` buttons whose mouse down is cancelled so a click never moves focus and closes the card; a reused e2e database needs `seed_e2e_dataset.py` run in it before the persona specs (`grid-long-text`, `workflow-bypass-attempts`) can log in; the lane-actor spec took 32.6 s (limit 30 s) with four pytest workers running beside Playwright and 19.5 s alone, so run the backend suite and Playwright one after the other.

## Phase 24 notes (2026-12-11)

- Account, decisions D208 to D213 and the security review: `docs/decisions.md`, "Phase 24". Frontend only; no migration.
- **User input:** three choices, all the recommended ones (a compact summary with Edit workflow, one column at a bounded width, one Add per group with extras in a menu).
- **Built:** the settings grid and the views group in `WorkflowSettingsPanel`; bounded lists, one Add per group and selected new names in `WorkflowStructure`; `InlineTextInput` `selectOnMount`; the "Configuration" card heading; `buildStructureContent`; stories and one Playwright case.
- **For 31 (docs):** describe the Configuration tab (the three settings and the views in a row, the failure mode as formatted text, pools and lanes as a tree, one Add per group, the standard areas in the Areas menu, a new row's name selected for typing); screenshots of the tab follow the new look. The ux style guide is unchanged: the layout follows its headed-settings and rapid-entry rules.
- **Traps:** an inline `span` ignores `max-width` (the name wrapper is `display: block`); `tsc -p .` does not report unused imports, only `tsc -b` (the build) does; a row added to a list is focused by `selectOnMount`, which runs once on mount, so a re-render does not steal the focus again; an add no longer opens the row's details, so a spec that sets a lane's actor opens "Edit details" first.

## Phase 23 notes (2026-12-11)

- Account, decisions D200 to D207 and the security review: `docs/decisions.md`, "Phase 23". Frontend only; no migration.
- **User input:** none asked; the choices were presentational and are recorded as Agent decisions for the user's review (a leaf keeps the chevron's width, one `--tree-indent` per level, the folded chevron's name carries the count).
- **Built:** `components/TreeRow.tsx` (`TreeRow`, `TreeRowDetails`) and `components/treeGuides.ts`; the `.tree-*` rules in `theme.css`; `WorkflowOutline` and `WorkflowStructure` on them (`outline.css` removed); the style guide's "Pattern: tree" and "Pattern: nested rows" updated.
- **Cause of the old look:** the line was drawn in the child rows only (so it began below the parent's row) and the old rule ended a level at the first shallower row, so it also ran one row too far beside the last child's children.
- **For 24:** the pools and lanes are one `TreeRow` per row (`align="field"`, rows are `ItemRow`s); the Configuration tab review keeps them on it. A panel under a row is `TreeRowDetails`.
- **For 31 (docs):** describe the tree rows (a chevron with no outline, the line from the chevron to the last child, pools that fold, lanes under their pool, no child-count badge); screenshots of the outline and of Pools and lanes follow the new look.
- **Traps:** the stem and line positions rely on `td:has(.tree-row)` being the containing block, so a wrapper with `position: relative` inside the cell would shorten the lines; `gridStability` compares tree-row controls less their indentation; an `ItemRow` holding a tree row with wrapped text needs `align="start"`, as the chevron sits at the top; Storybook on port 6007 plus a small Playwright script gave the screenshots.

## Phase 22 notes (2026-12-11)

- Account, decisions D190 to D199 and the security review: `docs/decisions.md`, "Phase 22". Frontend and the server's layout; the unreleased migration 0220 gained `workflows.drawing_places`, so a local database must be reset.
- **User input:** a picture showed the shape: the error boundary event ("Pictures unusable") on "Review the pictures", and a connection left unattached after dragging an end event past its pool.
- **Cause:** a press on a shape that cannot be dragged (a boundary event, an automatic start or end event) panned because only draggable nodes carry `nopan`; ordinary steps always moved. The detached connection came from a dropped position past the pool's edge: the canvas kept the shape inside the pool while the layout kept the line at the saved position.
- **Built:** `nopan` on non-movable markers; `GraphCanvasNode.leavesParent`; pools (one width) and their last band grow to hold a placed step in `layout_bpmn.py` and `layoutBpmn.ts`; `BpmnView.move` picks the pool by band; stories (`BpmnView`, `GraphCanvas`) and a Playwright case that drags with a real pointer.
- **Extension (user asked after the report):** a boundary event slides to any edge of its activity (nearest edge on drop, stored as side and offset) and the automatic start and end events move with a place stored per process (D195 to D199; `drawing_places.py`, `PUT .../places`, carried by versions, Derive, publish and bundles). Arrange clears the level's places.
- **For 23:** the Configuration tab's pools and lanes are untouched.
- **For 31 (docs):** describe that a shape dragged past a pool's edge enlarges the pool, that a step dropped beside or inside another pool joins it, that a boundary event snaps to the nearest edge of its activity, that an automatic start or end event can be moved (and stays automatic), and that Arrange clears every moved place of the level.
- **Traps:** a viewport reload refits the canvas, so compare a place as a share of the pool; Playwright must size the window so the shapes are on screen before a drag; the e2e stack was recreated with the scratchpad `override.yml` for a fresh database (the migration was edited again) (without it the backend returns to `reqtrack_test`, which lacks the unreleased columns); `docker compose build` has no `--no-deps`.

## Phase 21 notes (2026-12-10)

- Account, decisions D181 to D189 and the security review: `docs/decisions.md`, "Phase 21". Backend and frontend; the unreleased migration 0220 gained `workflows.connection_routing`, so a local database needs the reset described there.
- **User choices:** merging is a setting (*Connection routing*: Merge by default, Separate); where sides cannot be avoided, connections end at separate points on one side and short jogs run at 45 degrees (the user's picture).
- **Built:** `connection_separation.py` / `connectionSeparation.ts` (slots on a side, tracks, 45 degree jogs, a returning connection turned onto the other axis where there is room, `line_overlaps`); the BPMN and Blueprint layouts and exported waypoints use them; `overlaps` also reports lines sharing a stretch; `backend/scripts/regen_workflow_drawing_cases.py` regenerates both shared case files from the server (the browser must equal them).
- **Not done, by design:** angled approaches only for short jogs (arrow heads stay on an axis); two connections between shapes in one column or one row share the two sides (no other axis has room) and are kept apart by points; words on near-parallel BPMN connections can still meet; an overlap that cannot be avoided is reported by tests, not the Flow check.
- **For 31 (docs):** describe the *Connection routing* setting and its two values, that connections never share a stretch of line (under Separate) and that a connection back along two shapes leaves from other sides where there is room.
- **Traps:** after any change to the routing run the regenerate script, then the shared-case stories, since the browser and the server must match exactly; keep the rules whole-number (floor division, no floats); the Blueprint's 10 unit corridors fit about three tracks; the e2e stack needs `build backend frontend` and a fresh database (DB `reqtrack_e2e_phase21`).

## Phase 20 notes (2026-12-10)

- Account, decisions D174 to D180 and the security review: `docs/decisions.md`, "Phase 20". Frontend only; no migration changed.
- **Built:** `components/IssuesButton.tsx` and `issueSummary.ts`; `ValidationButton` (architecture) and `FlowCheckButton` (workflow capture) as adapters; the button in `WorkflowDetailPage`'s content-tools toolbar, opened by a refused move; style guide "Pattern: issues button". Removed: `FlowCheckCard` and its stories, `validationIssues.ts`, `VALIDATION_SEVERITY_LABEL`, `FLOW_SEVERITY_LABEL`.
- **For 21 to 24:** the page's toolbar row now starts with the Flow check button, so the row exists for readers who cannot edit.
- **For 31 (docs):** the website's lifecycle page already describes the button; screenshots of a workflow page no longer show a Flow check card, and the list opens in a popover.
- **Traps:** the popover is portalled, so a story or spec reads the list from `document.body` / `page` (a `group` named "Problems found"), not from the canvas; a label and a count in one button need a space between them for axe's label-in-name rule; `TextStress` cannot render a portalled popover twice, so the long-text story checks the popover's width and row heights directly.

## Phase 19 notes (2026-12-10)

- Account, decisions D164 to D173 and the security review: `docs/decisions.md`, "Phase 19". Backend and frontend; the unreleased migration 0220 gained `workflows.line_names`, so a local database needs the reset described there.
- **User choice:** the names of the lines are a setting with a hide option (header column, right edge, hidden), asked with a preview of each placement.
- **The overlap:** the connection text "Pictures unusable" sat over its own line, a step edge and a rule. Now covered by the shared case "the demo workflow" in the three line-name modes.
- **Built:** `LineNames` and the *Line names* setting wherever *Lane labels* goes (form, Configuration tab, versions, restore, Derive, bundles, CSV, MCP, BPMN import default, perf generator); `blueprint_layout.py` and `blueprintLayout.ts` (corridor room, words beside the connection, name boxes, `overlaps`, `text_width`); `blueprint_svg.py`; `BlueprintGrid` (`controls` handle, `onZoomChange`); `useBlueprintZoom`; the zoom row at the end of `BlueprintView`'s toolbar; `ZoomControls` as a group; style guide pattern "text on a drawing keeps clear of everything".
- **For 20:** the toolbar row is `BlueprintView`'s (Add, Connect from this step, Export, zoom at the end).
- **For 21:** `overlaps` and `_obstacles` already list every stroke and arrowhead of every connection; the line-against-line rule extends the same function. Connections sharing a corridor's single vertical stretch still overlap each other.
- **For 24:** the Configuration tab shows *Line names* beside *Lane labels*; both are edited in the workflow's Edit dialog.
- **For 31 (docs):** describe the *Line names* setting and its three values, the zoom controls on the Service blueprint toolbar, that a connection with words runs beside the column and widens its corridor, and that a download follows the setting; screenshots of the toolbar and the header-column names.
- **Traps:** a story pressing Tab expects the zoom row first only where the harness draws it before the grid (`WithZoomRow`); the Python and TS layouts agree only while every coordinate is a whole number, so keep new rules in integers; `blueprintDrawingCases.json` is generated from the Python layout (`regen_cases`-style, indent 1) and the browser must equal it, so change both and regenerate; a name at the right edge can be crossed by a connection, which `overlaps` reports; `docker compose build` has no `--no-deps`.

## Phase 18 notes (2026-12-10)

- Account, decisions D155 to D163 and the security review: `docs/decisions.md`, "Phase 18". Frontend only; no migration changed.
- **User choice:** the editor closes at the first pan or zoom of its diagram (it does not follow the element).
- **Built:** `ViewPanel` split into `SelectionEditor` (step, connection, pool or lane, stage) and `WorkflowSettingsPanel` (the Configuration tab); `LaneStageEditors`; `CanvasEditorPopover` over a `PopoverAnchor` (new on the shared `Popover`); `viewSelection.ts`; both views full width with the editor opening on a click or Enter; `?tab=<canvas>&step=` opens a step's editor; the Blueprint's "Not on the grid" card sits below the grid; a style guide pattern, "editor of a diagram element".
- **For 19:** the Blueprint toolbar is `BlueprintView`'s row (Add, Connect from this step, Export); the zoom row is inside `BlueprintGrid` above its box (`ZoomControls`). A step, lane or stage button carries `data-element`, and its accessible name starts with the words as drawn.
- **For 20:** the flow check card still sits above the tabs in `WorkflowDetailPage`.
- **For 31:** the website describes the editor opening on a click or Enter, its closing (Escape, Close, outside press, any pan or zoom), that the diagrams have no panel and that the Configuration tab holds the pools, lanes, areas, stages and views; screenshots of the BPMN and Service blueprint tabs show the diagram at full width, and one with an editor open.
- **Traps:** a click on a shape now moves the focus into the editor, so a spec or story that presses arrow keys after a click presses Escape first; `expectStressStable` needs a grid or row, so an editor's long-text check is `expectEditorFits` (`editorFits.ts`); the popover's outside-press listener runs on `pointerdown` in the capture phase, so a canvas press closes it before the canvas handles the press; `useLatest` writes its ref in an effect, and the React Compiler rejects `useCallback` reading `ref.current`, so values read in a callback go through keys.

## Phase 17a notes (2026-12-10)

- Account, decisions D151 to D154 and the security review: `docs/decisions.md`, "Phase 17a". Frontend only; no migration changed.
- **Cause:** the shared scroll lock hid both `<html>` and `<body>`, making `<body>` a scroll container that `scrollIntoView` could move; reproduced and confirmed, then fixed in `useBodyScrollLock` (locks `<html>` only and holds the saved offset). `WorkflowOutline` no longer scrolls on open; it centres an out-of-view marked step when its panel closes. The user's screenshot found a second fault: the detail aside stuck at `top: 1rem` under the app header and banner (fixed in `theme.css`, as was the overview edit bar).
- **For 31:** nothing user-visible beyond the fix; the style guide's form header pattern states the lock rule.
- **Traps:** a Playwright `page.mouse.wheel` scroll is asynchronous, so poll `scrollY` before reading it; `<body>` is a scroller only while both `<html>` and `<body>` are non-visible, so a test of the lock reads `getComputedStyle(documentElement).overflow`.

## Phase 17 notes (2026-12-10)

- Account, decisions D144 to D150 and the security review: `docs/decisions.md`, "Phase 17". Frontend only; no migration changed.
- **User choice:** a plain wheel keeps zooming on every canvas (React Flow's pan-on-scroll declined). The sideways-swipe pan was kept as a rule that leaves the vertical wheel alone (D145, an agent reading to confirm).
- **Built:** `components/graphWheel.ts` and its listener in `GraphCanvasView`; `useFillViewportHeight`'s `minViewportShare`; `components/ZoomControls`; `BlueprintGrid` zoom, keys, pinch and the scrolling box; `blueprintZoom.ts`; the BPMN canvas height; a style guide pattern.
- **For 17a:** unchanged. `WorkflowOutline` still calls `scrollIntoView({ block: "center" })`; the Blueprint and BPMN boxes now scroll inside themselves, so they are not the cause.
- **For 31:** the website describes the canvas gestures (pinch zooms, vertical wheel zooms, a sideways swipe pans), the Blueprint's zoom row and its keys (`+`, `-`, `0`, `F`), and that both views are tall.
- **Traps:** `Playwright` scrolls an element into view before `hover`, so read the page's scroll after the hover; the zoom row comes first in the Blueprint's Tab order (four stops before the first stage); Safari's gesture events are untested.

## Phase 16 notes (2026-12-10)

- Account, decisions D136 to D143 and the security review: `docs/decisions.md`, "Phase 16". Frontend only; no migration changed.
- **Built:** the outline's default columns, the guide line (`outline.css`), `HoverCard`'s `focusWithin`, `connectionsOf` and `StepConnections` (card lists, the step panel's Connections block, the `Edit connections` dialog), the sub-record list in `scripts/check_optional_columns.py`, and a style guide pattern for nested rows.
- **For 17:** the Outline tab is the steps table alone; the canvases are untouched.
- **For 17a:** `WorkflowOutline` still calls `scrollIntoView({ block: "center" })` on the marked step when `highlightStepId` changes; the marked element is now the name's wrapper span.
- **For 31:** the website describes the outline's default columns and the column chooser (Type, Code and Calls hidden; Pool and Lane shown when they differ), the guide line, the connections card on hover and focus, and `Edit connections` in a step's actions menu.
- **Traps:** a story that needs a hidden column sets `ui_preferences.column_choice_workflow_outline` for the story; the step name is a button only when the page passes `onOpenStep`, so a story of the card passes one; a TypeScript file whose name differs from a component file only by case collides on macOS (`connectionsOf.ts` beside `StepConnections.tsx`); the Playwright config runs the SSO specs first unless `--project=default --no-deps` is given.

## Phase 15 notes (2026-12-10)

- Account, decisions D130 to D135 and the security review: `docs/decisions.md`, "Phase 15". Frontend only; no migration changed.
- **Built:** `DetailAsideTab.order` and `defaultOpen` in `DetailLayout`; `proposalsTab` and `ProposalsPanel` replace `ProposalsCard`; the page passes its aside for an organisation workflow too.
- **For 16:** the Details tab no longer holds Proposals; the Outline tab still holds the steps table and its Connections section.
- **For 31:** the website describes the Proposals tab beside Links (and that an organisation workflow's Links tab says links are managed in a project), and Derive proposal and Compare in the tab's menu.
- **Traps:** a story that renders a routed page with no `client` arg shows the live client's load error, so every page story passes one (`fakeWorkflowApi({})` at least); `useUiPreference`'s default is part of the contract (empty now means "no choice yet").

## Phase 13c notes (2026-12-10)

- Account, decisions D108 to D120, the two defects found and the security review: `docs/decisions.md`, "Phase 13c". No migration changed.
- **Checks run:** `tsc`, `eslint`, the 220 stories of the module, every `scripts/check_*.py`, `mypy`, the 212 module backend tests, and the whole `workflow-capture.spec.ts` (31 tests) against a rebuilt stack on a fresh database. The full Storybook run (811 files) was run before the last two page fixes; the module was re-run after them.
- **For 14:** the page is Details, Flow check, the save bar, the tabs, Versions, Attachments, Comments. The Outline tab also holds a "Pools, lanes, areas and stages" card and the Workflow settings group with the visible-view boxes; both are candidates to move to the Configuration tab (Phase 14).
- **For 16:** the outline's optional columns are Type, Pool, Lane, Stage (hidden by default), Calls and Description; the default order is Code, Name, then the rest.
- **For 31:** the docs website has no Workflow Capture page yet; the architecture doc's Workflow Capture section was rewritten to the one-step-set views and BPMN import; the README was not touched. Phases 33 and 24 inherit the full Storybook run and the whole backend suite.

## Phase 13b2 notes (2026-12-10)

- Account, decisions D98 to D107 and the security review: `docs/decisions.md`, "Phase 13b2". No migration changed.
- **For 13c:** `frontend/src/modules/workflow_capture/bpmnLayoutCases.json` (12 cases) and `blueprintDrawingCases.json` (5 cases, areas-based content) are the shared files the browser's layout must pass. The BPMN file is read and written only by the server; the browser opens the import through `POST .../workflows/import-bpmn/preview` and `.../import-bpmn`, and offers the downloads at `GET .../workflows/{id}/views/bpmn` and `.../views/blueprint`. The preview reports what is dropped and what the order implies, and says positions are discarded.
- Report pictures are one per visible view; `hidden_views` is honoured.

## Phase 13b1 notes (2026-12-09)

- Account, decisions D93 to D97 and the security review: `docs/decisions.md`, "Phase 13b1".
- **A local database must be reset** (migration 0220 was edited in place): downgrade to 0219 and upgrade, or recreate it.
- **Moved forward from 13b2:** reports, MCP tools and their skill reference, and the demonstration seed now use the one-step-set model, because they read the removed tables. 13b2 still owns the layered layout, server drawings, BPMN export and import, report pictures (the `drawings` parameter) and the downloads, and restores the tests of the downloaded drawing, the lane-label drawing and the BPMN save.
- **Left for 13c:** every frontend file still names diagrams; `frontend/src/modules/workflow_capture/outlineCases.json` is the shared resolution file the browser's `outline.ts` must pass.
- Pure modules kept for 13b2 and unreferenced by application code: `bpmn_svg`, `bpmn_routing`, `bpmn_shapes`, `blueprint_markers`, `bpmn_xml`, `lane_labels`.

## Phase 13a notes (2026-12-09)

- Account, tables, rules and the full list of affected code: `docs/decisions.md`, "Module 16 (Workflow Capture) Phase 13a". No code changed. The user answered the questions behind D73 to D78 in the session; D79 to D92 are agent defaults the user may object to when reviewing.
- **Review gate:** 13b1 starts only after the user has read the design. The points most worth reading are the implied-connection rule (D76, D81), the single `lane_id` (D79), the two-value content setting (D85) and the capability removed by D74.
- **13b1:** edit migration 0220 in place; a local database must be reset (downgrade to 0219 and upgrade). The user's local review workflow is lost by that reset, so the user finishes the review or exports the project first. Write ceilings in `scaling_probes.py` are re-set to what the new requests run. `test_link_nesting._REVIEWED_LINK_READERS` loses the removed files.
- **13b2:** `package.json` loses `@dagrejs/dagre` in 13c, not here; the Python layout is built to the shared cases that 13c's TypeScript layout then passes.
- **13c:** the editors are inside their tabs (D78); implied connections are drawn and can be made explicit.
- **Phases 14 to 17** build on the tree, tabs and views 13c leaves; **Phase 31** documents the final model.

## Phases 13 to 17a notes (2026-12-09, review of 2026-12-10)

- **Phases 13a to 13c (2026-12-09), raised by the user after Phase 12 (**Decided by: User**):** split into a sign-off, the backend and the frontend. The review with the user settled the model in D53 to D62: a workflow owns its steps; lane, area and stage are step attributes inherited from the step above in outline order; BPMN positions are automatic with saved overrides; order implies sequence; calls reach the project tree and organisation; Publish and republish stay; governance, current and proposed stay; a BPMN import creates a new workflow. D3 was re-tagged as an agent interpretation.
  - **Settled with the user (D63 to D69):** the hybrid drop-down for lane, pool, area and stage; all three views by default with hiding; pools and lanes; automatic start and end; child steps as a collapsed box that opens; a call to a whole workflow from any step; module gating of actors, Pain Point markers and the Score column.
  - **Agent defaults (D70 to D72):** the flow check, versions, bundle, reports and MCP on one step set; Publish and republish matching steps by `publish_key`; hidden views keeping their data; BPMN import keeping pools.
- **Phases 14 to 17a (2026-12-10), review of the finished 13c screens (**Decided by: User**):** the review items below replace the earlier Phases 14 to 16 (a UI review, outline columns and a side-panel fault), which were written against the design before Phase 13; the side-panel fault returns as 17a. Each phase is added to the plan and not started; the user starts each.
  - **Phase 14 (page structure):** *Details* becomes the first tab, before the view tabs. The *Revision* card and the *Versions* card are dropped from the page; the current version sits beside the workflow title as a chevron that opens a popover listing the versions (switch, restore, discard revision), built on `EntitySwitcher` (`components/EntitySwitcher.tsx`), the chevron-and-popover beside the project name on the project overview page, drawn through the `titleAddon` slot of `RecordHeader`. `EntitySwitcher` today lists siblings as navigation links, leaves out the current one and has no row actions, so the phase extends it (or shares its popover and filter body with a sibling control) to list every version with the current one marked, select a version and offer the version actions; it does not build a one-off. *Pools, lanes, areas and stages* and the *Workflow settings* group (visible views, default failure mode, approval) move into a *Configuration* tab. Challenge: the Revision card carries the pending-revision state (activate, discard, approval); the popover and the header actions menu must keep every one of those actions reachable and keep the locked-state padlock reason, or the phase removes a capability.
  - **Phase 15 (Links panel tabs):** Proposals leave their own card and appear as a tab beside Links on the workflow page. The Links panel (`ArtefactLinksPanel`) gains a generic extension point so a module registers extra tabs for a record type it owns (a field on `TierAModuleDefinition`, consumed generically by the panel; a core file never imports from the module). Challenge: only a record page that opts in shows the tabs, and a tab with nothing to show is absent (not an empty tab), so the panel stays quiet on other pages; the tab strip must stay accessible (`Tabs`, keyboard) and the *Derive proposal* action stays reachable from the tab and the actions menu.
  - **Phase 16 (outline):** the step list's defaults and legibility. Type, Calls and Code are hidden by default (column chooser, `optional` and `defaultHidden`; Code is optional only because a step is a sub-record); Pool and Lane are hidden by default when every step of the workflow has the same value, and shown when they differ (a saved column choice still wins). Child steps get a vertical guide line from the parent so nesting is visible. The *Connections* section is removed; hovering a step, and focusing or opening it by keyboard and touch, shows a popover of that step's connections (incoming and outgoing, explicit and implied, with the target's code and name). Rule settled by the user 2026-12-10 (**Decided by: User**): a record that exists by itself always shows its code; a *sub-record*, one that exists only inside a parent record (a step inside a workflow), may make Code optional, since its code is not the way it is found. This refines the column-chooser rule that the code is never optional, so the phase records it in `docs/decisions.md`, updates the style guide's column-chooser pattern and the matching sentence in `CLAUDE.md`, and has `scripts/check_optional_columns.py` read a declared list of sub-record lists (each with its parent) in place of a per-file exemption; the steps outline is the first entry. Challenge: a hover-only popover is unreachable by keyboard and touch, so it must also open on focus and activation; the phase also keeps the Phase 15 requirement of the workflows list (Steps column) only if the user still wants it.
  - **Phase 17 (canvases):** the BPMN and Blueprint views take more vertical space (fill the window below the tab strip, keeping a sensible minimum). The BPMN canvas (shared `GraphCanvas`) accepts a two-finger horizontal scroll to pan and a pinch to zoom, as a generic capability for every `GraphCanvas` consumer. The Blueprint grid is plain HTML with no zoom at all, so it gains zoom out and zoom in, a fit control, the same pinch and two-finger gestures, and keyboard shortcuts, so the whole grid can be seen. Challenge: browsers deliver a trackpad pinch as a `wheel` event with `ctrlKey` set, which must not also zoom the page; a gesture must never move a step by accident; zoom must not break keyboard placement or the long-text stability of the grid; the server drawings stay the reference for what a download looks like.
  - **Phase 17a (side panel scroll fault):** the earlier report is kept as its own phase (**Decided by: User**, 2026-12-10, when the agent judged it likely still present). `WorkflowOutline` still calls `scrollIntoView({ block: "center" })` on the marked step when `highlightStepId` changes, which is when the panel opens, and `useBodyScrollLock` has just set `overflow: hidden` on `<html>` and `<body>`. A browser scrolls an `overflow: hidden` element for `scrollIntoView`, and the person has no scrollbar to scroll it back, so the application frame can end up scrolled out of view. This matches the screenshot (top navigation and cards gone, rail shifted up, panel at its normal width), but is not yet reproduced. Order of work: reproduce at the address above (a direct visit and a click on a code), confirm which element scrolled, then fix. Likely fixes: do not scroll the page when the panel opens (scroll only the outline's own container, or `block: "nearest"` inside it), and make the shared lock reset a locked page's scroll offset so one stray call cannot leave the frame displaced. Other `scrollIntoView` callers (`ActionMenu`, `ReportRunner`, `ResourceMenu`) are checked for the same pattern.
- **Phases 18 to 20 (2026-12-10), second review of the finished screens (**Decided by: User**):** added to the plan and not started; the user starts each. The tail was renumbered then (docs 21, MCP verification 22, security review 23, local CI review 24; renumbered again by the reviews below) because documentation follows every layout change.
  - **Phase 18 (canvas editors):** the Service blueprint and BPMN views need no settings beside the diagram, because the Configuration tab has them; the editor of a selected element (step, connection, lane, stage) opens in a popover on the element instead of a side column (first asked for as a card beside the diagram, changed by the user the same day), so the diagram is full width. Challenge: a popover on a canvas element needs a keyboard route, a rule for pan and zoom, and room for a long editor with its own pickers; the phase settles each and records it.
  - **Phase 19 (blueprint toolbar and layout):** zoom controls on the same line as Add and Export; the names above the dotted lines are questioned (kept as a user decision, since they are the only identification of the three lines in a download); a layout review after "Pictures unusable" was seen drawn over other lines at `…/workflow_capture/7148f6d8-e7f0-4528-a486-216702061ccb?tab=blueprint`. Challenge: the fix belongs in the shared layout and its server twin with a general overlap check, not a nudge for one workflow.
  - **Phase 20 (flow check button):** the Flow check follows the state machine editor's issues mechanism (toolbar button, count, popover, step selection) instead of a card above the tabs. Challenge: that button lives in the architecture module and a module may not import another module's files, so the phase extracts a shared component and moves the state machine editor onto it.
- **Phases 21 to 24 (2026-12-10), third review of the finished screens (**Decided by: User**):** four phases added to the plan and not started; the user starts each. Phases 21 to 22 and 24 came from the first message of the review, Phase 23 from a second message with two screenshots. They are full phases in front of the tail (docs 25, MCP verification 26, security review 27, local CI review 28), not sub-phases of an unrelated phase.
  - **Phase 21 (connection routing):** connections going in opposite directions must never overlap, and a line should in general leave from a different face of an element than the one data arrives on. Challenge: "never" and "in general" are two different strengths, so the phase states the checkable rule (no shared stretch of line; crossings and meeting at a shape are allowed; a different face where one is free) and says what happens when a shape has more lines than faces; Phase 19's overlap check covers text boxes and Phase 21's covers lines, and both are meant to be one general check over the shared cases, so Phase 21 follows Phase 19; the fix belongs in the shared routing and its server twin, since the server drawing and the exported waypoints are what a download shows.
  - **Phase 22 (BPMN drag fault):** in the BPMN view there is no way to move an element, because a drag on it pans the view. Challenge: moving a shape is how a position override is set (the model relies on it) and an earlier story or spec says it works, so the first step is to find out why that test did not catch it; the user's report is the only evidence so far, and the cause is not assumed. The user may start this phase first, as it is a fault.
  - **Phase 23 (tree rows):** the outline's guide line must reach the chevron, the chevron loses its button outline, the "N child steps" badge goes, and pools and lanes on the Configuration tab are drawn as a tree as well. Challenge: the pools-and-lanes tree and the outline tree are one pattern, so the phase extracts one shared tree row (after checking the tree components already in `components/`) and moves the outline onto it, rather than a second hand-built copy; with the badge gone, a folded parent is shown by the chevron alone, so its accessible name keeps the count.
  - **Phase 24 (Configuration tab review):** the tab has many very long fields and does not look good. Challenge: the problem is described, not yet seen at the user's data, so the phase starts with screenshots and an inventory reviewed with the user, then builds on the shared settings patterns; the rebuild must not drop a control.
- **Phase 31:** the website screenshots and page descriptions follow the layout these phases leave; do Phase 31 after them (and describe the routing rule of Phase 21, that a shape can be dragged to set its position, the tree rows of Phase 23 and the Configuration tab as rebuilt).
## Review items of 2026-12-11 (Phases 25 to 30)

Seven items raised in a review of the finished screens (**Decided by: User**: add them as phases; the user starts each). They are scoped as full phases ahead of the docs phase, so the documentation describes the final screens; the tail is renumbered (Docs 31, MCP 32, Security 33, Local CI 34).

| Review item | Phase |
|-------------|-------|
| Outline: step numbers as a first column | 25 |
| Outline: connections popover, incoming first, each as reason, direction and step (number, name, code) | 25 |
| Outline: drag steps instead of Move up and Move down | 26 |
| BPMN: boundary event on the outside of the box, a symbol that makes sense, text not behind it | 27 |
| Service blueprint: text placement aware of the flow, wrapping | 28 |
| Configuration tab: tree lines end at the last row and align with the drop-downs; the actions menu (vertical dots) beside the controls | 29 |
| BPMN: choose connections when adding and editing an element; the added element lands after an end event with no connection | 30 |

```mermaid
flowchart LR
    R["Review 2026-12-11"] --> A["Outline: 25 numbers and connections, 26 drag"]
    R --> B["Drawings: 27 boundary events, 28 blueprint text"]
    R --> C["Configuration: 29 rows"]
    R --> D["BPMN: 30 connections on add and edit"]
    A --> D
```

- **Challenges recorded with the items:** the lightning bolt is the standard BPMN error symbol, so Phase 27 asks before departing from the notation; removing Move up and Move down (Phase 26) removes the single-pointer alternative to dragging, so the phase records how WCAG 2.5.7 is met; "to" on an incoming connection (Phase 25) is written "from"; the unconnected element (Phase 30) is a consequence of D57 (an end event has no implied exit), so the fix is in where an added step is placed and in offering the connection, not in the outline rule.
- **Inherited by Phase 31:** each of Phases 25 to 30 leaves its own "For 31 (docs)" note; screenshots of the outline, the BPMN and Blueprint views and the Configuration tab are taken after all six.

## 6. Phase 0 sign-off

**Decided (2026-10-22):**

| # | Decision | By |
|---|----------|----|
| D1 | Name: Workflow Capture; Module 15 becomes Automations | User |
| D2 | Editor: build our own on React Flow (through the shared `GraphCanvas`) with bpmn-moddle; no bpmn-js, no watermark | User |
| D3 | (Superseded by D53) A workflow holds multiple diagrams; diagrams are reusable via call activities | Agent (read from the original request, which says only written, drawn or both; the user did not recall deciding it, 2026-12-09) |
| D4 | Reuse spans the organisation, the same project, and the nested-project chain where the viewer can see the target | User |
| D5 | Approval is per project with an organisation-admin default; covers the whole workflow | User |
| D6 | Organisation-owned and project-owned workflows from the start | User |
| D7 | Steps are their own record type (`STP-nnn`) | Agent |
| D8 | Service blueprint has its own grid editor | Agent |
| D9 | A diagram is not an artefact type; links go to workflows and steps | Agent |
| D10 | Reuse reaches the whole project tree (siblings and other relatives under a common root), not just ancestors and descendants | User |
| D11 | Diagram version history with restore, per whole workflow | User |
| D12 | Flow validation: every activity needs a known failure path, with a per-workflow default failure mode (description plus optional handler step) | User |
| D13 | Failure-capable steps are activities only (tasks, call activities, sub-processes) | User |
| D14 | Validation never blocks drafts (on-demand Check workflow); it blocks submitting for review and activating, not saving an active workflow | User |
| D15 | Version cadence: snapshot on every lifecycle transition and explicit Save version; restore lands as draft | Agent |
| D16 | Current and proposed are separate workflow records (`perspective`, `derived_from_workflow_id`), not versions or variants; lifecycle value `proposed` renamed `in_review` to avoid the clash | Agent (user to confirm the rename) |
| D17 | No step-level lineage and no diff between current and proposed | User |
| D18 | No automatic "addressed"; a related-records panel lets the user link pain points and other records to the proposal explicitly | User |
| D19 | Several proposals per current workflow | User |
| D20 | Adopt flips a proposal to current; archiving the old current is the user's choice in the dialog (default unchecked: Agent) | User / Agent |
| D21 | Compare view and a Current vs proposed report with a pain-point matrix | User |
| D22 | A current workflow cannot call a proposed one | Agent |
| D23 | A proposal may be derived from a workflow in the same project, an ancestor or descendant project, or (for a project proposal) its organisation's workflows; viewer must be able to open the source; siblings not included | User (ancestor/descendant) / Agent (organisation source, no siblings) |
| D24 | Diagram images in the report come from a server-side SVG renderer working from the BPMN diagram data, embedded as bytes (a downloaded file never needs the server). The module only produces SVG; turning SVG into each format (PDF, DOCX, ODT, HTML) belongs to the report framework | User (renderer), Agent (boundary) |
| D25 | A project workflow is shared with the organisation by **publishing an org-owned copy** (not a move, not a live share) | User |
| D26 | Publish details (3.11): no links/comments/tags copied; project-scoped calls and actors handled by preview and choice; lands as draft with the publisher as owner; needs source view plus org create, no new permission; `derived_from_workflow_id` cleared | Agent |
| D27 | Republish revises the org copy in place as a new version (matched by `publish_key`, 3.3 sync, pre-replace snapshot, lands as draft); "separate copy" stays available | User (versioned republish) / Agent (publish_key, reopen as draft) |
| D28 | A workflow with a pending revision keeps serving its last active version to callers, reports and read-only views (`active_version_id`); discard revision; same in both approval modes (Agent) | User (serve last active) / Agent (detail) |
| D29 | Screens draw diagrams in the browser (`GraphCanvas`); SVG and PNG downloads and report pictures come from the server's drawing, kept in step by shared test cases, as System Architecture does (3.10) | User (2026-12-08) |
| D30 | A written diagram with no sequence connection is read in the order of its outline; the flow rules apply in full once it has one | User (2026-12-08) |
| D31 | Discarding a revision is not a route into Active, since the served version never changed state, and is not checked | User (2026-12-08) |
| D32 | Every imported workflow arrives as Draft | User (2026-12-08) |
| D33 | Whether a missing or empty diagram blocks activation is chosen per project | User (2026-12-08); the three values, organisation default and lock: Agent |
| D34 | A blueprint lane belongs to an area; the three lines are drawn between areas | User (2026-12-08) |
| D35 | Diagram editors save automatically by default; each person can turn it off, keeping a browser draft until Save; drafts are removed by Sign out | User (2026-12-08) |
| D36 | Blueprint steps are marked with Pain Point codes and tags, on screen and in downloads | User (2026-12-08) |
| D37 | A workflow in review can be changed and stays in review; a review guard, off by default and chosen per project with inheritance, marks the change and bars its editor from approving where separation applies | User (2026-12-08) |
| D38 | Lane actors include architecture elements. The "Appears in workflows" list and users or groups as actors are replaced by D45 and D46 | User (2026-12-08) |
| D39 | (Widened by D68) Any step of a service blueprint may call a diagram, not only a call activity | User (2026-12-09) |
| D40 | A call activity with no diagram chosen is a warning; a chosen diagram that cannot be used is an error | User (2026-12-09) |
| D41 | Publishing copies only the attachments the text shows as pictures, and lists them | User (2026-12-09) |
| D42 | A call to a project workflow that has an organisation copy offers that copy, a plain task or cancelling | User (2026-12-09) |
| D43 | With a pending revision the publisher chooses the content, the approved version first | User (2026-12-09) |
| D44 | Project, organisation and template bundles carry the links between the records of every module | User (2026-12-09) |
| D45 | A lane actor is a Persona, Stakeholder, Stakeholder Group or architecture element; never a user or group | User (2026-12-09) |
| D46 | Naming an actor keeps an ordinary link on both records, with lane names beside it; there is no separate list | User (2026-12-09) |
| D47 | What drawings write on a lane is chosen per workflow, *Lane name* by default; a report may override it | User (2026-12-09) |
| D48 | Downloads and reports write a Stakeholder actor by code unless the personal-data rule allows the name | User (2026-12-09) |
| D49 | An organisation workflow may name architecture elements, each shown only to a reader who may view it | User (2026-12-09) |
| D50 | The actor has its own endpoint, is workflow content (versioned, published, bundled) and is never in BPMN XML | Agent |
| D51 | Permanently deleting a record clears the lanes that name it; old versions read it as unavailable and a restore leaves it out | Agent |
| D52 | A reader who may not view an actor is told only that there is one; a hidden record and a missing one are refused alike | Agent |
| D53 | A workflow is one set of steps shown through several views (written, BPMN, blueprint); it is not a container of separate diagrams with their own steps. Replaces the diagram-owns-steps part of D3 and the multiple-diagram part of D3's wording; reuse (D4) is kept. The recommendation to keep separate diagrams was declined | User (2026-12-09) |
| D54 | A workflow can be any size. A sub-process is both: a step can have child steps (nested in the outline) and a step can call another workflow | User (2026-12-09) |
| D55 | A step's lane (actor), area and stage are attributes of the step. A step with none set keeps the value of the step above it in the outline (a nested child takes its parent's first); the outline shows the effective value. A view places nothing of its own | User (2026-12-09); outline order: Agent, confirmed by the user |
| D56 | In the BPMN view, positions are computed from the steps, lanes and connections; a shape the person drags keeps its position as an override on that step and the rest still re-flows | User (2026-12-09) |
| D57 | Order implies sequence: a step flows to the next in the outline; an explicit connection exists only for a branch, loop, failure route or message | User (2026-12-09) |
| D58 | Reuse reaches across the project tree and the organisation (D4, D10 kept), and Publish to the organisation and republish stay (D25 to D27, D41 to D43), carried onto the one-step-set model: `publish_key` is kept on steps and matches them on republish; there are no diagrams to match | User (2026-12-09: an earlier reading that dropped publishing was the agent's, from a question that bundled both features, and was reversed the same day) |
| D59 | Governance stays as built: optional approval per project, pending revisions that keep serving the last active version, and the review guard | User (2026-12-09) |
| D60 | Current and proposed stay as built: separate workflow records, Derive, explicit links, Adopt, compare view and report | User (2026-12-09) |
| D61 | Importing a BPMN file creates a new draft workflow; export writes the workflow as standard BPMN 2.0 | User (2026-12-09) |
| D62 | A workflow opens on its summary (purpose, status, owner, links) with one tab per view (outline, BPMN, blueprint), one visible at a time | User (2026-12-09) |
| D63 | Lane, pool, area and stage values are chosen from a drop-down on the step that also accepts a typed new value; the workflow keeps the list of values in use, and renaming a value in the list renames it on every step | User (2026-12-09) |
| D64 | A workflow has all three views by default and can hide any of them | User (2026-12-09) |
| D65 | Pools and lanes are both kept: a step has a pool and a lane (a lane sits in one pool) and a message connection runs between pools; both inherit from the step above like D55 | User (2026-12-09) |
| D66 | A start and an end are drawn automatically in the BPMN view and need not be steps; an event step can still be added | User (2026-12-09) |
| D67 | A step with child steps is a collapsed box that opens: a BPMN sub-process that expands in place, a blueprint card with a child count; the outline always shows the tree | User (2026-12-09) |
| D68 | A call points at a whole workflow (D4, D10 reach); any step may call one, which supersedes D39's limit to blueprint steps and the call-activity type | User (2026-12-09) |
| D69 | Lane actor choices, Pain Point markers on steps and the Score column of the report are unavailable when the module they depend on is disabled | User (2026-12-09) |
| D70 | The flow check (3.7) reads steps in outline order with the D57 implied sequence and the D66 automatic start and end; the failure-path rule (D12, D13) is unchanged | Agent (2026-12-09) |
| D71 | Versions, restore, derive, the project bundle, reports and MCP tools work on the workflow's one step set; a report or tool that named a diagram names a view (outline, BPMN, blueprint) instead; Publish and republish match steps by `publish_key`, with D41 to D43 unchanged in meaning | Agent (2026-12-09) |
| D72 | A hidden view keeps its stored attributes (positions, stage names) so showing it again loses nothing; a BPMN import creates a new workflow with its pools and lanes as pools and lanes (D61) | Agent (2026-12-09) |
| D73 | A blueprint area belongs to the lane; areas are configurable per workflow (free names, order, an optional line above each with its own name). Replaces the five fixed areas of D34 | User (2026-12-09) |
| D74 | A BPMN import drops what the model has no field for, listed in a preview; export writes standard BPMN 2.0 from the steps; no XML is stored | User (2026-12-09) |
| D75 | One layered layout, written in TypeScript and Python and pinned by shared cases; dagre removed | User (2026-12-09) |
| D76 | Branch targets are explicit: a step is entered from the step above only when it is not the target of an explicit connection and the step above has no explicit exit | User (2026-12-09) |
| D77 | Phase 13b is split into 13b1 (backend core) and 13b2 (backend views) | User (2026-12-09) |
| D78 | The BPMN and Blueprint views are editors inside their tabs; the panel shows the selected step, or the workflow's settings when nothing is selected | User (2026-12-09) |
| D79 | A step stores one `lane_id` that names a pool or a lane; the screen shows two drop-downs | Agent (2026-12-09) |
| D80 | Inheritance runs from the previous sibling, else the parent | Agent (2026-12-09) |
| D81 | An implied connection between steps in different pools is a message connection | Agent (2026-12-09) |
| D82 | `call_activity`, `sub_process` and `blueprint_step` leave the step types (derived from a call or children); a step has children or a call, not both | Agent (2026-12-09) |
| D83 | Automatic start before and end after each pool's process; any other step with no way out is an error | Agent (2026-12-09) |
| D84 | BPMN position overrides are whole numbers in the step's effective pool, cleared when that pool changes, not offered to MCP, reports or the outline | Agent (2026-12-09) |
| D85 | The content setting has two values, *Not required* and *Steps required* | Agent (2026-12-09) |
| D86 | A new workflow has no areas; *Use the standard areas* creates the five | Agent (2026-12-09) |
| D87 | `hidden_views` on the workflow; at least one view stays visible; the outline can be hidden | Agent (2026-12-09) |
| D88 | BPMN import discards the file's coordinates, orders steps by a depth-first walk from the start, stores only the connections the rules do not imply, and lists calls it cannot resolve as plain steps | Agent (2026-12-09) |
| D89 | Deleting a step with children asks: move the children up (default) or delete them too; steps with links keep the reject-and-choose rule | Agent (2026-12-09) |
| D90 | The API returns effective values and implied connections and the browser applies the same rules to unsaved edits, pinned by shared cases | Agent (2026-12-09) |
| D91 | Caps: 500 steps, 1,000 explicit connections, 100 pools and lanes, 100 stages, 20 areas, nesting depth 8 | Agent (2026-12-09) |
| D92 | `bpmn_xml.py` is kept as the import reader (untrusted-input rules unchanged) and a new writer produces export | Agent (2026-12-09) |
| D93 | Reports, MCP tools, the skill reference and the demonstration seed move to the one-step-set model in 13b1; 13b2 keeps layout, drawings, BPMN files, report pictures and downloads | Agent |
| D94 | Tests of the downloaded drawing and the BPMN save are removed with their routes and restored in 13b2 | Agent |
| D95 | An import says how many connections it left out | Agent |
| D96 | The Current vs proposed report has no `drawings` parameter until 13b2 | Agent |
| D97 | A step list file names the parent by code; position is among siblings | Agent |
| D98 to D107 | BPMN import and layout details (data objects, ordering walk, documentation, saved positions, automatic events, column widths, Blueprint areas, `IMPORTED`, sub-process drawing, import rights) | Agent, see `docs/decisions.md` "Phase 13b2" |
| D108 to D120 | Frontend of the one step set: one edited content with Undo and a diff Save, the outline as a table with fold controls, views stored at once, no QuickLinkField on the unsaved New step dialog, the markers endpoint, the Calls column, `context` for repeated groups, the page keyed by workflow, BPMN import in both list menus, no pool resize or Convert to BPMN, shared `CreatableSelect` | Agent |
| D121 to D129 | Page structure: Details first and the default, remembered tab per person and workflow in the browser, flow check and save bar above the tabs, versions popover where a row opens the viewer and the content choice and Discard revision are separate controls, shared `EntitySwitcher` extended, Lane labels only in Configuration | D121, D122, D124, D125 User; others Agent |
| D130 to D135 | Aside tabs: `extraTabs` with `order` and `defaultOpen`, no module registry field (User); organisation pages get the aside (User); viewer's stored tab wins; Proposals not default; one actions menu; help removed | D130, D131 User; others Agent |
| D136 to D143 | Steps outline: Code optional for a sub-record only (User); Steps column kept (User); connections edited in a dialog from the row menu (User); card is a `HoverCard` `focusWithin`; Name cell draws its own open button; data-dependent Pool and Lane defaults; guide lines placed against the cell; no card-level New connection | D136 to D138 User; others Agent |
| D144 to D150 | Canvases: a plain wheel keeps zooming everywhere (User); sideways-swipe pan kept as a rule that leaves the vertical wheel alone; Blueprint zoom by transform in a sizer, limits 25% to 200%; shared `ZoomControls` row above the box; box height independent of zoom; keys `+ - 0 F`; Safari gesture events untested | D144 User; others Agent |
| D151 to D154 | Side panel scroll fault: the shared lock is fixed (`<html>` only, offset held), the outline scrolls on close not open, the detail aside sticks below the header and banner | Agent |
| D164 to D173 | Blueprint toolbar and text: the line names are a setting with three values, default the header column, per workflow like Lane labels (User); estimated text widths; a labelled connection runs beside the column and its corridor grows; words take the first free place or the one meeting least; right-edge names can be crossed; the zoom stays in the grid behind a handle; migration 0220 edited in place | D164 User; others Agent |
| D155 to D163 | Canvas editors: an editor closes at the first pan or zoom (User); it opens on a click or Enter and never on selection or a drag; a step added on the canvas opens its editor and a drawn connection does not; a shape is pointed at by its box and a line or container by a point; a virtual `PopoverAnchor` on the shared popover; the arrow keys move a shape after the editor closes; `?tab=<canvas>&step=` opens an editor; the Configuration tab already held every setting | User and Agent |

Anything found while building is raised with the user, not decided silently.

## Risks

| Risk | Mitigation |
|------|------------|
| Own editor takes longer than estimated | Documentation-level palette only; phase 5/6 split; `@maxgraph/core` fallback decided at the end of Phase 5, not later. |
| Step sync silently destroys links | Reject-and-choose rule (3.3), tested. |
| Screen and downloaded drawings drift apart | Shared test cases read by both drawings (3.10). |
| Diagram inaccessible | Full outline editor (Phase 4), keyboard canvas and blueprint grid. |
| Imported BPMN from other tools loses data | Unknown elements preserved; round-trip fixtures. |
| Cross-project calls leak content | Per-hop visibility check, locked-box rendering, tests with scoped tokens. |
| Scope creep to execution/simulation | Validation is structural only (3.7); execution and simulation are a documented non-goal. |
| Restore resurrects a stale or invalid state | Restore always lands as draft; approval and validation apply again. |
| Validation noise puts people off documenting | Drafts exempt; warnings never block; activities only. |
| Large diagrams slow save | Element and size caps; one diff, not N queries. |
| A proposal looks like it fixes pain points it does not | Nothing is marked addressed automatically; the report says "No addressing link recorded", never "unaddressed" or "solved". |
| A proposal is mistaken for current practice | `perspective` badge on every list row, header and report; `current` cannot call `proposed`; Adopt is an explicit approved step. |
| Several proposals and old currents pile up | Archive stays available; the Adopt dialog offers the old-current archive; the current workflow's page lists its proposals. |

When the table reads 39/39: move this file to `docs/plans/completed/` and run `scripts/check_doc_links.py` (see CLAUDE.md "Plan Lifecycle").
