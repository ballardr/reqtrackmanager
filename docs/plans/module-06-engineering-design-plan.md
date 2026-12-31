# Module 6 — Engineering Design — Implementation Plan

**Status:** proposed, nothing is built. Reviewed 2026-12-29 against `main`, the current branch and `CLAUDE.md` (section 7 lists what changed), and updated the same day with the User's answers on files, outside systems and reports. **Decision tags:** every decision says `Decided by: User` or `Decided by: Agent`.

**Source:** [engineering-design-vs-decisions.md](engineering-design-vs-decisions.md) ("the design/decision doc", provided by the User 2026-09-16) is the field-level specification; § numbers below refer to it unless marked. The [overview](completed/future-modules-2026-09-overview.md) §3 has only a six-line entry.

**Dependencies.** Hard: Module 0 (built). Optional, through generic links only: Decisions, Risk Management, Compliance, Context & Strategy, [System Architecture](completed/module-18-system-architecture-plan.md), [Traceability & Governance](completed/module-07-traceability-and-governance-plan.md), all built. Phase 5 needs the custom-field work of [Module 2](module-02-stakeholders-and-personas-plan.md) Phase 3d, which is not started; this module builds it if it comes first. See also the [roadmap index](future-modules-2026-09-index.md).

## Status / Resume Here

0 / 18 phases complete. Phase 0 is next.

| # | Phase | Status |
|---|-------|--------|
| 0 | Sign-off: the open questions in section 5 | [ ] |
| 1 | Data model and registration: Design, revisions, Design Types, hierarchy, roles | [ ] |
| 2 | Alternatives and the active Design | [ ] |
| 3 | Lifecycle: revisions, approval, withdrawal, invalidation, baselines | [ ] |
| 4 | Design files and external references | [ ] |
| 5 | Engineering attributes (custom fields) | [ ] |
| 6 | Relationships and change notices | [ ] |
| 7 | Frontend | [ ] |
| 8 | MCP tools and agent skill | [ ] |
| 9 | Report: Engineering Change Impact | [ ] |
| 10 | System Architecture integration | [ ] |
| 11 | Organisation Designs and their use in projects | [ ] |
| 12 | Receiving Designs from outside systems (API) | [ ] |
| 13 | Seeds and performance | [ ] |
| 14 | Docs website | [ ] |
| 15 | MCP verification with a fresh AI session | [ ] |
| 16 | Security review | [ ] |
| 17 | Local CI test review, run before the pull request | [ ] |

## 1. What it is

A Design records an engineering solution: its drawings and documents, how it evolved, and what it satisfies. It serves two ways of working (**Decided by: User**, 2026-12-29), and one project may use both:

| | Files kept here | Files kept in an outside system |
|---|---|---|
| Typical user | A small team that wants all project data in one place | A larger organisation with a PLM or similar system |
| The drawing | Uploaded to the Design, with every revision kept | Stays in the outside system; the Design links to it |
| Who usually owns the Design | The project | The organisation, so that projects reuse it |
| How the Design is made | By a person | By a person, or by the outside system through the API |

| Record | Answers |
|---|---|
| Requirement | What must be true |
| Decision | Why this approach |
| **Design** | **What the solution is** |
| Verification action | How it is proven |

```mermaid
flowchart LR
    REQ["Requirement"] -- "satisfied by" --> DES["Design<br/>DES-nnn"]
    DEC["Decision"] -- "selects" --> DES
    MCA["Options comparison<br/>MCA-nnn"] -. "informs" .-> DEC
    DES -- "mitigates" --> RSK["Risk"]
    DES -- "verified by" --> ACT["Verification action"]
    DES -- "describes" --> ARC["Element or Connection<br/>(System Architecture)"]
    DES -- "refines, depends on" --> DES2["Design"]
```

**It is its own module** (**Decided by: User**, 2026-12-29). System Architecture says *which part* and how parts connect; a Design holds *the drawing and definition of it*, with revisions and approval. A project that needs only requirements, rationale and a block diagram does not need this module.

**It does not replace CAD, ECAD, PLM or source control** (§10): it stores their output or links to them, and edits neither.

| Neighbour | Boundary |
|---|---|
| Options comparison ([MCA plan](options-comparison-mca-plan.md)) | Scores options against criteria. Alternative Designs can be its options, as any record can. This module has no matrix (**Decided by: User**) |
| [Gap analysis](module-20-gap-analysis-plan.md) | People weigh the distance between now and the target. This module only supplies Designs that can be items |
| [Investigations](module-19-investigations-plan.md) | Finds a cause; connected by links |

## 2. Design

All rules in this section are **Decided by: Agent** unless marked; those that need confirmation name their question.

### 2.1 The record and its revisions (Q1)

- **One Design** has a stable code (`DES-001`), type, parent, owner (user or group), tags, places, links, comments and review date. Its **revisions** hold the content: title, description, purpose, scope, assumptions, constraints, attributes and **design files**. A revision is addressed `DES-001 r2`.
- It uses the revision model Workflows already have (`approved_change="revision_draft"`): an approved Design is locked, *Start revision* opens a draft, and the last approved revision stays in force until the next is approved.

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> under_review: submitted (optional state)
    under_review --> draft: returned
    under_review --> approved: approver accepts
    approved --> draft: Start revision (approved revision stays in force)
    approved --> withdrawn: withdrawn, with a reason
    withdrawn --> approved: reinstated within the window
    draft --> abandoned
    under_review --> abandoned
    abandoned --> draft: restarted
```

- **All moves use the shared engine:** `LifecycleDefinition` and `check_move`, `approval_policy.require_approver`, `approval_separation.enforce_approval`, and the end-state service for Withdraw, Abandon, Reinstate and Restart. No private states such as "retired" or "rejected". Restarting a Withdrawn Design makes a new draft copy, as for every type.
- **Replaced by a different Design:** withdraw it with the reason Superseded and name the successor, which records the `Supersedes` link. A new revision of the same Design is not a supersession.
- **Approving with child Designs** is offered through `lifecycle_parts`, never automatic (**Decided by: User**).
- **No Save and activate,** because the type has an approval step.

### 2.2 Invalidation (Q8, Q9)

A Design can become wrong after approval, before anyone has worked out a replacement (**raised by: User**, 2026-09-16). Two shared mechanisms now cover part of this, so invalidation is only the remainder:

| Situation | Mechanism |
|---|---|
| A linked record was withdrawn, rejected or abandoned | The link is marked for review and the owner told (built, every type) |
| The Design should no longer be used | Withdraw, reason Revoked (built, every type) |
| **The Design is in force but known to be wrong** | **Invalidated: a marker on the approved revision** |

- The marker holds who, when (UTC), a required reason and, where a record caused it, an `Invalidated by` link. It does not change the status, can be cleared with a reason, and does not carry to the next approved revision; the history keeps it.
- Setting it needs the Manage right, not approval: raising a problem must be easy, and resolving it is what needs approval.
- The module registers a `BaselineCheckProvider`, "Design is not invalidated", which a project may choose to require.

### 2.3 Design files

The drawing is the main content of many Designs, so files belong to the revision and are not loose attachments.

```mermaid
flowchart LR
    A["DES-001 r1, approved<br/>Main schematic: rev B"] -- "Start revision:<br/>files carried forward" --> B["DES-001 r2, draft<br/>Main schematic: rev B"]
    B -- "Replace file" --> C["DES-001 r2, draft<br/>Main schematic: rev C"]
    C -- "approved: locked" --> D["DES-001 r2, approved<br/>r1 still opens rev B"]
```

- **A design file** has a name that stays the same across revisions ("Main schematic"), the uploaded file, an optional document revision ("rev C") and a note. A Design may have any number of them, of any file type the server accepts.
- **A draft** may add, replace or remove files. **An approved revision's files are locked** with the rest of its content, and a file cannot be deleted while a revision uses it. Files carried forward unchanged are stored once.
- **Viewing.** PDF and common picture formats open in the browser, with the first shown on the record page. Other formats (native CAD, STEP, Gerber, SVG) are downloaded; the help recommends adding a PDF beside them. A CAD viewer is not planned.
- **Comparing revisions** lists the files added, replaced and removed, and opens two versions side by side. It does not compare drawings by content.
- **Limits.** The server's file size limit (`max_upload_bytes`), the organisation's storage quota and the uploads switch apply. Uploads are read into memory, so the limit is raised only with that in mind; a larger file is linked instead.
- **Content hash:** a generic core column on `FileAsset`, computed on upload and shown on the file, so an approved file can be verified. Files uploaded earlier show "Not recorded".

### 2.4 Links to outside systems

- A Design is linked to a PLM item, drawing number or repository through the core **external references** every record type already has: an organisation's list of systems, the identifier, and a link built from the system's template. *Open in (system)* on the record page goes to the design there. This module adds no table and no list of systems.
- One generic addition for every type: an optional **version** on a reference ("rev C", a commit, a release). The bundle, API and MCP tools carry it; the list-export cell keeps its format, and an import leaves the version of a kept reference untouched.
- References stay open on an approved record, as for other types, so approval stores a copy of them (system, identifier, version, link) in the revision.

### 2.5 Receiving Designs from outside systems

**Data flows one way** (**Decided by: User**, 2026-12-29): an outside system, or a plug-in for it, may create and update Designs here; ReqTrackManager only links back and never writes to it or fetches from it. No product is assumed, so the interface is a documented API and not a connector.

```mermaid
sequenceDiagram
    participant X as Outside system or its plug-in
    participant R as ReqTrackManager
    participant P as Approver
    X->>R: Send item PN-1042, rev C, title, link, optional file
    alt identifier not known
        R->>R: Create DES-nnn as a draft
    else known, new version
        R->>R: Start or update the draft revision
    else known, same version and content
        R->>X: No change
    end
    alt released there, and approval from outside systems accepted
        R->>R: Approved revision, "Approved in (system)"
    else
        R->>P: Approval requested, where the sender submits it
        P->>R: Approve
    end
```

- **Into the organisation or a project.** The organisation is the usual target, because an outside system normally serves the whole organisation and its components are reused (**Decided by: User**, 2026-12-29). A project remains possible. Projects then use the organisation's Design (section 2.8), so one item is received once.
- **One request, safe to repeat.** The sender names the system, the identifier and the version; the Design is found by them, so it never has to store our ids. Sending the same thing twice changes nothing. An identifier found on two Designs of the same owner is refused with both named.
- **Identity.** The sender uses a **service user** (built) with a token limited to the organisation's Designs or to named projects, and to its rights. Every change is audited under that name.
- **Who owns what.** The reference is marked `origin` (built). The fields and files the sender supplied show "From (system)" and are read-only here, so the next message never overwrites a person's work; fields it does not send, links, tags, comments, the Active marker and invalidation stay with people. A person with the Manage right can disconnect the Design, which makes everything editable and refuses later messages until it is reconnected.
- **A release there counts as approval here** (**Decided by: User**, 2026-12-29). The setting "Accept approval from outside systems" is on by default, set by the organisation with a project override. With it on, a version sent as released becomes the approved revision at once; with it off, it arrives as a draft for a person here to approve. How it works (**Decided by: Agent**):
  - The sending service user needs its own right, "Approve received Designs", given separately from the right to send, so an ordinary integration token cannot approve.
  - It applies only to a Design received from that system and still connected to it, never to a Design made here.
  - The revision shows "Approved in (system)" with the version and time, never a person's name as approver. Baselines, reports and the audit record say the same.
  - The release is the approval, so the check that separates creator and approver does not apply to it. Where a governance profile *enforces* an approval policy for the Design Type, that policy wins and the version waits for an approver, with the reason shown.
  - A message never withdraws a Design or clears an invalidation. If the outside system marks the item obsolete, that is shown and the owner is told.
- **Newer version waiting.** While a received draft is not approved, the page states "Approved against rev C. Rev D received."
- **Generic where it can be.** Finding by identifier, creating or updating, and the read-only marking are built in core on the existing record-table create and update paths, so other types can be offered later; this module supplies only the revision step and the files.

### 2.6 Alternatives and the active Design

Alternatives are ordinary Designs, and an **Active** marker shows which one is used (**Decided by: User**, 2026-12-29). There is no separate list of options. Each alternative therefore has its own files, review, approval and links, and can be named directly in an options comparison.

```mermaid
flowchart LR
    A["DES-004 Ethernet<br/>Approved, Active"] <-- "Alternative to" --> B["DES-005 CAN<br/>Approved, not active"]
    A <-- "Alternative to" --> C["DES-006 Wi-Fi<br/>Draft, not active"]
```

The rules are **Decided by: Agent**:

- **Active is separate from the status.** An approved Design may be inactive (sound, but not chosen), and a draft may be active (chosen, still being drawn).
- **A new Design is active,** so a project without alternatives never has to think about it. *Create alternative* copies the Design, links the two with `Alternative to` and makes the copy inactive.
- **Making a Design active** offers to make its active alternatives inactive in the same step. It does not force this, since two variants may both be used. It asks for an optional reason and offers to link the Decision.
- **It needs the Manage right,** is audited, and is allowed on an approved Design because it changes nothing in the approved content.
- **For an organisation Design the marker belongs to each project's use of it** (section 2.8): one project may use the CAN interface while another keeps it as an alternative.
- **What it affects.** Lists show active Designs by default, with a filter for the others. The change impact report and the architecture coverage reports count active Designs only. A traceability rule may require the linked Design to be active, through the existing conditions on the linked record. A baseline holds the approved revision of active Designs and names the inactive ones it left out.
- **Active is not "in force".** A Withdrawn or Abandoned Design cannot be active; ending a Design clears the marker, and reinstating it does not set it again.

### 2.7 Interfaces (Q3)

"Interface Design" is a seeded Design Type, not a separate table. Where System Architecture is enabled it `Describes` a Connection and shows its endpoints and protocol without restating them (**Decided by: User**, Module 18 Q2). Without it, endpoints go in the description and `Interfaces with` links join the two Designs.

### 2.8 Ownership and reuse

A Design belongs to **a project or the organisation** (**Decided by: User**, 2026-12-29: components are reused widely). The rules are **Decided by: Agent** unless marked.

```mermaid
flowchart LR
    PLM["Outside system<br/>PN-1042"] -- "sends" --> ORG["Organisation Design<br/>Power supply, r3 approved"]
    ORG -- "used, active<br/>follows latest: r3" --> PA["Project A"]
    ORG -- "used, active<br/>held at r2" --> PB["Project B"]
    ORG -- "used, not active<br/>alternative" --> PC["Project C"]
```

- **Using one.** *Use organisation Design* adds it to a project. The project lists it beside its own Designs, marked "Organisation", and links its requirements, risks and tests to it. It is read-only there: only the organisation's design roles change or approve it.
- **What a use records:** the project, the Design, whether it is active there, and the revision. A use **follows the latest approved revision**, or can be **held** at a chosen one ("Held at r2, r3 available"). The owners of the projects that use it are told of a new approved revision, an invalidation or a withdrawal. A project's baseline always records the revision in use at that moment.
- **Where used.** The organisation Design lists the projects that use it and the revision each has. Projects the reader may not open are counted, not named.
- **Who sees it** (Q10). *All projects* with the module on, or *Selected projects and groups*, set on a Design and inherited by its child Designs. One the reader may not see behaves as missing on every read path, its files included.
- **From project to organisation.** *Share with the organisation* creates an organisation Design from the approved revision, files included; the project then uses that one, and its original is withdrawn as superseded by it. Links are carried over.
- **Hierarchy.** A parent and its child Designs have the same owner, and cycles are refused. A project Design that contains an organisation component links to it with `Depends on`. This hierarchy is separate from project nesting (§12). A child project does not inherit its parent's uses.
- **What does not apply to an organisation Design:** places in a project's component tree, and a project's lifecycle choices. The project's use can be placed and tagged instead.
- **Codes** are numbered by the organisation and shown with its code, as for other organisation records.
- **Design Types** are an organisation list a project can add to, rename, hide from and restore, with nearest-ancestor fallback and root-only seeding.

## 3. Cross-cutting obligations

Everything is declared through `ModuleDefinition` and `TierAModuleDefinition`; no core file names this module. A generic addition to core (reference version, file hash, custom-field kinds, receiving by identifier) serves every type.

| Concern | What this module declares |
|---|---|
| Identity | Artefact type `design`, code `DES`, summary provider, label, `artefactPaths`, accent colour on its own definition |
| Finding | `search_providers` with comments; no personal or Restricted column |
| Both owners | `organization_subcomponent`, `orgArtefactPaths`, an organisation section under Resources, `OrganizationRecordTable`, `organization_entry_guard`, organisation routes for the shared record parts |
| Lists | `record_tables` with `count`, export and import (an import creates drafts and content, never a status or approval), column filters, project scope |
| Governance | `lifecycles` with state kinds, `approved_change`, `record_subtypes` (approval policy per Design Type), `review_dates`, `health_providers`, `baseline_snapshots`, `baseline_check_providers`, `lifecycle_parts` |
| Shared record parts | Tags, places, links, comments (one shared system, with files and Markdown), subscribers, external references, `record_attachments` (the design files of the revision in force), `activity_action_kinds` |
| Copy | `record_copiers`: content and attributes as a new draft, active unless made with *Create alternative*; never revisions, approval, invalidation, links or references. Design files are copied, unless the User prefers otherwise (Q17) |
| Long text | `markdown_fields` with pictures, or `plain_text_fields` with a reason |
| Bundles | Project hooks for project Designs and the project's uses, with template keys classified; **organisation hooks for organisation Designs and Design Types**. A use whose Design is missing at the target is reported, never dropped silently. An imported approved revision never bypasses the approval gate |
| Performance | `scaling_probes` with `WriteCeilings`, `perf_generators`, lookups marked `RequestCached`; long reports call `heavy_work.begin` |
| Interface coverage | Every operation has a screen or a reason (`no_screen`), and every screen a Playwright specification |
| MCP | `mcp_tools`, `mcp_record_types` with parts for revisions and design files, `mcp_vocabularies` for Design Types, `mcp_guidance` |
| Users and groups | Owner, reviewer and approver may be either; effective membership; another organisation's group refused |
| Optional modules | Anything touching another module disappears without error when that module is off; tests run both ways |
| Time | Approved, invalidated: past instants in UTC. Review date: the person's calendar date |

**Roles:** Design Owner (manage), Design Approver (approve by default; an approval policy can name others per Design Type), project members (view and propose). For organisation Designs: Organisation Design Manager and Organisation Design Approver, held by users or groups; a project role gives no right to change them.

**Every phase:** migrations numbered at build time from the highest number across core and modules, and one migration in final shape while unreleased; tests, Storybook and Playwright with the change; documentation of functions; `check_mypy.py` at zero; decisions in `docs/decisions.md`; the access control, change management and logging policies in `docs/soc2/policies/` consulted.

## 4. Phase specs

### Phase 0 — Sign-off
- **Why:** the module's existence and several rules are recommendations. **Risk:** rework once tables exist. **Outcome:** the open questions in section 5 answered; the acceptance criteria in section 6 confirmed. **Tests:** none.

### Phase 1 — Data model and registration
- **Why:** without a Design record, engineering definition is forced into Decisions (§4) or lives only in other tools. **Risk:** core edits per module; a type that other mechanisms cannot see. **Outcome:** tables for the Design (owned by a project or the organisation from the start, so nothing is migrated later) and its revisions, Design Types (seeded from §20.2, Interface Design included), hierarchy, roles, create, edit and list API, and every declaration in section 3 that a registry test requires, bundles and probe included.
- The type name `design` is already used by the Risk, Stakeholders and Architecture link types, which come into effect when it registers. The Stakeholders tests that assert `design` is not available (`test_relationship_api.py`) change in this phase.
- **Tests:** registry and boundary tests; hierarchy cycles; type fallback, hide and restore; permission matrix with user and group owners; round trips at both bundle levels; flat scaling probe.

### Phase 2 — Alternatives and the active Design
- **Why:** a project may work on several solutions and must show which one it uses (**Decided by: User**); a later "we are revisiting this choice" then finds the others intact (§13). **Risk:** a Design that is not used counted as satisfying a requirement; Active confused with Approved. **Outcome:** section 2.6: the marker, `Alternative to`, *Create alternative*, the offer to change the others, the rule condition and the list filter.
- **Tests:** a new Design is active and a created alternative is not; the offer accepted and declined; two active alternatives; the marker on each status and cleared at an end state; two people making different alternatives active at the same moment; a rule requiring an active Design met, then unmet after the change; round trip in the project bundle; everything works with Decisions and Traceability off.

### Phase 3 — Lifecycle, approval, invalidation, baselines
- **Why:** a design changes while the decision behind it stays (§14). **Risk:** a private copy of the lifecycle engine; an approved revision altered; approval bypassed. **Outcome:** sections 2.1 and 2.2: revisions, end states, invalidation, baseline snapshot of the approved revision (Q2), baseline check, review dates, and review prompts at submission (Q7).
- The baseline storage is built; this phase only writes the provider. An approval and an invalidation over MCP need the organisation and project AI approval settings.
- **Tests:** transition table with Under review on and off; the approved revision unchanged after any later edit; separation of creator and approver; approver by policy per Design Type; invalidate, clear, then approve a new revision; baseline holds the revision in force while a draft is open; an unapproved Design is left out of the baseline and named; withdrawal with a successor.

### Phase 4 — Design files and external references
- **Why:** keeping the project's drawings with its requirements is the main use for a small team, and a link to the outside system the main use for a larger one (**Decided by: User**). **Risk:** the drawing that was approved replaced or lost; storage filled by copies. **Outcome:** sections 2.3 and 2.4: design files on the revision, carried forward and locked by approval; the generic file hash and reference version; the copy of references at approval.
- **Tests:** add, replace and remove on a draft; refused on an approved revision; the earlier revision still opens its own file; an unchanged file stored once; deletion refused while used; size limit, quota and uploads switch; read access follows the Design; round trip in the project bundle with several revisions; a reference with a version and a link template.

### Phase 5 — Engineering attributes
- **Why:** voltage, mass or ingress rating need typed values (§11.4). **Risk:** `CustomFieldEntityKind` is a closed core enum, and adding a value for this module breaks the module boundary. **Outcome:** custom fields accept any registered kind, with an organisation list, as Module 2 Phase 3d designs it (built here if it comes first); values stored on the revision, and shown, sorted, filtered, exported and bundled.
- **Tests:** requirement and change request fields unchanged; attribute changes appear between revisions; ancestor fallback; a required attribute at submission.

### Phase 6 — Relationships and change notices
- **Why:** impact can only be followed through links (§19). **Risk:** duplicate link vocabulary; owners told twice. **Outcome:** seeded link types on the Design:

| To | Links |
|---|---|
| Requirement | `Implements`, `Satisfies`, `Derived from` |
| Decision | `Selected by`, `Constrained by` (this completes the Design half of [Module 4](module-04-decision-management-plan.md) Phase 7) |
| Risk | `Mitigates` |
| Compliance requirement | `Satisfies` |
| Design | `Alternative to` (from Phase 2), `Refines`, `Depends on`, `Interfaces with` (section 2.7), `Supersedes` (created by withdrawal only) |
| Verification action | `Verified by`, `Validated by` |
| Requirement, Decision, Risk, Design | `Invalidated by` (created with the marker) |

- `Describes` belongs to System Architecture and is not declared here. Names that another module already seeds merge.
- **Change notices.** The owner is told when a linked record changes while it stays in force (a new requirement version, a changed risk rating, an edited element). Records leaving force are already covered by link review and must not cause a second notice. Today only requirement versions and the end-state service announce changes, so this phase adds the generic announcement to the other sources. The notice never invalidates anything.
- Risk's `Impacts` and Stakeholders' `Uses` cannot reach an architecture element today; Phase 21aq of the [platform review plan](completed/platform-review-2026-12-b-plan.md) corrects that. This phase only checks that both accept a `design`.
- **Tests:** each link in both directions in the Links panel and trace; one notice per change; group owner reaches its members; an Interface Design complete with System Architecture off; traceability rules, matrices and coverage accept `design`.

### Phase 7 — Frontend
- **Why:** a capability without a screen is not delivered. **Risk:** drift from shared patterns. **Outcome:** list with hierarchy view, record page with the first viewable file shown, upload by button and by dropping a file, revisions with comparison, alternatives with the Active marker, invalidation, create and edit forms, Design Type administration, settings. Follows the `frontend-ui` skill and [the style guide](../ux-style-guide.md).
- Reuses `ListPageLayout`, `RecordHeader` with `copy` and `endState`, `DetailLayout`, `TreeView`, `QuickLinkField` and `TagField`. Active and status are shown as two separate things. Combined page reads are declared where every record page needs them.
- **Tests:** Storybook for each component, long text included; Playwright for create with a file, replace it in a new revision and open the earlier one, submit, approval by a second person, revise with the approved revision still readable, invalidate and clear, withdraw with a successor, create an alternative and make it active, each optional module off.

### Phase 8 — MCP tools and agent skill
- **Why:** agents need the same operations. **Risk:** a tool per action that clients cannot choose between; an approval gate bypassed. **Outcome:** typed tools declared to the generic record, part and vocabulary tools; write tools gated by `MCP_WRITES_ENABLED` and the account's own rights (**Decided by: User**, 2026-09-22); `mcp_guidance.md`; both reference generators run.
- **Tests:** `test_mcp_skill_reference.py` passes unchanged; approve and invalidate refused without the AI approval settings.

### Phase 9 — Report: Engineering Change Impact
Moved here from Module 10 (**Decided by: User**, 2026-11-04). Specification: overview §47.6.
- **Why:** "if this changes, what is affected?" can be answered honestly only once Designs and their links exist. **Risk:** a guess read as fact; a record disclosed to a reader without access. **Outcome:** a `ReportDefinition`, usable as a widget, in packs and as an MCP tool. From a Change Request or a changed or invalidated Design, it lists the direct, transitive and inferred impacts, kept apart, and the baselines that hold an affected record. "Inferred" is a stated rule, never a score.
- **Tests:** each impact kind with its source; unreadable records omitted and counted; depth, cycles and large graphs; each optional module off; `test_report_record_codes.py`.

### Phase 10 — System Architecture integration
- **Why:** an element says which part, a Design says how it is built; unlinked, each is retyped and drifts. **Risk:** disclosing an organisation element the reader may not open; one module needing the other. **Outcome:**
  - A Design that `Describes` an element or connection shows it read-only through its summary provider, and an Interface Design can be created from a Connection's Links panel.
  - Changes to a described element reach the Design's owner, and an invalidated Design is visible from the element, through generic hooks. Module 18's plan is closed, so any generic gap is fixed here.
  - Two reports: elements and connections with no Design; Interface Designs with no Connection.
  - Neither module depends on the other. Turning System Architecture off hides the links and keeps them; turning it on later changes no Design.
- **Tests:** the whole Design suite with System Architecture off at each of the three levels; off and on again with links present; a shared organisation element read with and without access; a baseline holding both; Playwright for create from a Connection.

### Phase 11 — Organisation Designs and their use in projects
- **Why:** organisations reuse components, and a copy per project drifts apart (**Decided by: User**). **Risk:** a restricted Design or its files disclosed through a project; a project changed by a revision it did not expect; the same component recorded many times. **Outcome:** section 2.8: organisation list, page and roles, visibility, uses with following and holding, where used, sharing a project Design with the organisation, notices, organisation bundle and export. Coverage, traceability rules, matrices and the impact report count a used Design as the project's own.
- One visibility function serves every read path, on the principle of System Architecture's resolver. If the two can share code, it moves to core; neither module imports the other.
- **Tests:** a list of every route and read path (list, search, links, graph, reports, exports, bundle, files, MCP) checked with a visible and a restricted Design, and across two organisations; follow and hold across a new revision; baseline of each; active in one project and not in another; where used with unreadable projects counted; share with the organisation keeps links; withdrawal while used names the projects; a nested project; the module off in one project.

### Phase 12 — Receiving Designs from outside systems
- **Why:** where a PLM or similar system holds the design, retyping it here goes out of date (**Decided by: User**). **Risk:** duplicates; a person's work overwritten; an outside system approving more than it should; a flood of messages. **Outcome:** section 2.5: the generic receive route with this module's revision step, sending one item or many, file upload, the read-only marking, disconnect and reconnect, the outside state shown, the approval setting and its right, and a documentation page with a worked example that a plug-in author can follow without our source code.
- **Tests:** create in the organisation and in a project, new version reaching the projects that follow it, repeat, and the same new item sent twice at the same moment; an item with an approved, a draft and a withdrawn Design; an identifier on two Designs; a token without the right, for another project or organisation, limited to projects and sent to the organisation, or revoked; a release approves with the setting on, and arrives as a draft with it off, without the right, or under an enforced approval policy; a release never approves a Design made here or disconnected; project override of the setting; disconnected Design refused; one failed item in a batch reported without losing the others; statement count flat with batch size.

### Phase 13 — Seeds and performance
- **Why:** the module must be demonstrable and measured. **Risk:** a slow list or report found by a user. **Outcome:** demo and e2e seeds (hierarchy, three alternatives with one active, several revisions with a replaced schematic, an organisation Design received from an outside system and used by two projects, one held at an earlier revision, an invalidated Design with its cause, an Interface Design with a Connection, versioned references); perf generator ratio and budgets; affected scenarios run at T2 and T3, findings fixed and guarded.
- **Tests:** seed scripts run with System Architecture on and off; `test_perf_dataset.py`, `test_scaling_shapes.py`, `test_write_ceilings.py`.

### Phase 14 — Docs website
Its own phase, with screenshots (**Decided by: User**, 2026-09-21 and 2026-09-22).
- **Why:** the surface is broad and easily under-documented. **Risk:** readers unsure whether to use a Decision, an element or a Design. **Outcome:** a module section (when to use a Design, keeping drawings here or linking to them, receiving Designs from outside systems, organisation Designs and reuse, hierarchy, revisions, invalidation against withdrawal, alternatives and the Active marker, interfaces, attributes, links, the change impact report, limitations) with validated Mermaid diagrams and screenshots without the demonstration banner; module index, roadmap and glossary; the "reserved" rows on the Decisions and Stakeholders pages removed; performance pages reviewed; README, `docs/modules.md` and `docs/solution-architecture.md`.
- **Tests:** docs build, link check, Mermaid check; every image read before hand-over.

### Phase 15 — MCP verification with a fresh AI session
- **Why:** tool tests can pass while a client cannot work out how to call a tool. **Risk:** unusable tools released. **Outcome:** a fresh AI session with no repository context, on locally seeded data with a temporary token (revoked afterwards), exercises every new or changed tool, design files and the reports of Phases 9 and 10 included, from plain-language tasks. Failures are fixed and run again; result per tool in `docs/decisions.md`.

### Phase 16 — Security review
- **Why:** a new approval, uploaded files, a route that outside systems write to, and links to them. **Risk:** an approval bypassed, a record disclosed, or a leaked token used widely. **Outcome:** identify, verify and remediate review covering approval and separation, policies per Design Type, the module-off 404 on every route, AI approval settings, imports never carrying approval, visibility of organisation Designs and shared elements on every read path, groups of another organisation, reference links (http and https only, never fetched), receiving with a service user (rights, project scope, request limits, and approval limited to connected Designs with the separate right); the access control policy describes approval from outside systems as a stated exception to approval separation, uploaded file types and what opens in the browser, file classification, audit content. Dependabot, CodeQL, `pip-audit`, `npm audit`, Bandit, Semgrep, Gitleaks and image scan findings fixed. Outcome in `docs/decisions.md`; `docs/soc2/` updated where a control changes.

### Phase 17 — Local CI test review
- **Why:** the pipeline is expected to pass on its first run. **Risk:** a red pipeline left for the next session. **Outcome:** every runnable job in `.github/workflows/` passes locally before the pull request, each failure fixed at its cause, each skipped job listed with its reason. Then the plan is closed.

## 5. Questions for Phase 0

| # | Open question | Recommendation |
|---|---|---|
| Q1 | Revisions | One Design with revisions, on the model Workflows use |
| Q2 | Baselines | The shared baseline through a snapshot provider |
| Q4 | Attributes | Shared custom fields, opened to any registered kind |
| Q5 | Approval | Design Approver role by default; an approval policy can name others per Design Type |
| Q7 | Review checklist | Prompts from §15 shown at submission, answered in free text. A structured checklist would be a generic governance feature |
| Q8 | Invalidation | A marker, only for "in force but known to be wrong" |
| Q9 | Who may invalidate | Anyone with the Manage right |
| Q10 | Who sees a new organisation Design by default? | All projects, since reuse is the purpose. Anyone in any project could then open it, outside contributors included, so an organisation may set the default to selected projects |
| Q18 | Does a project follow the latest approved revision of an organisation Design? | Yes by default, and it may hold one |
| Q17 | Does copying a Design copy its files? | Yes, as the starting point of the new draft |

| # | Answered | Decision | Decided by |
|---|---|---|---|
| Q0 | Its own module | Yes | User, 2026-12-29 |
| Q3 | Interfaces | A Design Type that describes a Connection | User (describing), Agent (a type) |
| Q6 | Comments | The one shared comment system | Built |
| Q11, Q15 | Executive Gap Analysis report | Removed. Traceability coverage and exceptions, the compliance and risk reports and report packs show what is missing; Module 20 compares now with the target. "A requirement has an approved Design" is a traceability rule | User, 2026-12-29 |
| Q10 (part) | Organisation-owned Designs | Yes, and outside systems normally send to them | User, 2026-12-29 (rules in 2.8: Agent) |
| Q12 | Alternatives | Ordinary Designs with an Active marker; no list of options | User, 2026-12-29 (rules in 2.6: Agent) |
| Q13 | Files and outside systems | Files can be kept here with every revision; outside systems are linked and may send Designs one way; no particular product and no connector | User, 2026-12-29 (details: Agent) |
| Q14 | Approving child Designs with the parent | Offered, never automatic | User, 2026-12-29 |
| Q16 | Release in the outside system | Counts as approval here, through a setting that is on by default | User, 2026-12-29 (limits in 2.5: Agent) |

## 6. Acceptance criteria

The overview has none for this module; these are the Agent's, to be confirmed in Phase 0.

- A Design has a configurable type, a parent, an owner (user or group), a `DES-nnn` code and the fields in section 2.1.
- Drawings and documents are uploaded to a Design, replaced in a new revision and viewed in the browser where the format allows.
- An approved revision is never edited; every revision stays readable, with the files and references it was approved with.
- A Design links to its item in an outside system, and that system can create and update Designs through a documented API. A release there counts as approval here unless the setting is off.
- The last approved revision stays in force while the next is drafted, and a baseline captures it.
- A Design can be marked invalidated with a reason and its cause, without a replacement existing.
- Designs are approved independently of Decisions and Requirements, by approvers a policy can name per type.
- The organisation can own a Design that many projects use, each with its own active marker and a followed or held revision.
- Alternatives are ordinary Designs, with a marker showing which is active; scoring is done in an options comparison.
- An Interface Design can describe a Connection without restating it, and works without System Architecture.
- Designs link to Requirements, Decisions, Risks, Compliance requirements, verification actions and other Designs, and take part in traceability rules and matrices.
- A Design is searchable, placeable, copyable, exportable, importable and carried in the project bundle.
- The change impact report traces every impact to a record the reader may open.

## 7. What the 2026-12-29 review changed

| Earlier plan | Now | Reason |
|---|---|---|
| No MCP verification or local CI phase; seeds after the security review | Phases 15 to 17 close the plan in the required order | `CLAUDE.md` plan rules |
| Own table and systems list for external references | Core `external_references` plus a version | Built for every type |
| Comments through a per-module kit | Shared comment system | Built; private comment tables are refused by a test |
| Own transition map; superseded, retired and rejected states | Shared lifecycle, approval policy and end states | Governed records rule |
| Invalidation covers every upstream change | Only "in force but known to be wrong" | Link review and Withdraw exist |
| No organisation bundle | Organisation bundle for Designs and Design Types | Both can belong to the organisation |
| Designs owned by projects only | Owned by a project or the organisation | **Decided by: User** (reuse, and one PLM per organisation) |
| Module 7 "once built"; Future State as a type | Module 7 in use; Future state is a Strategy type | Both shipped |
| Architecture gaps fixed in Module 18's plan | Fixed here | That plan is closed |
| Executive Gap Analysis report | Removed | **Decided by: User**; shown by reports already built, and by Module 20 |
| Files as supporting evidence, frozen at approval | Design files as revision content | **Decided by: User** (drawings kept here) |
| Outside systems linked only | They can also send Designs, one way, and a release there counts as approval | **Decided by: User** |
| Design Options as rows of a Design | Alternatives are Designs with an Active marker | **Decided by: User** |
| Report specification cited as requirements §47.6 | Overview §47.6 | `docs/requirements.md` has no such section |

## 8. Risks

| Risk | Mitigation |
|---|---|
| Design, Decision and architecture element confused | Boundary table, help text and docs page state when to use each |
| Invalidated, withdrawn and link marks read as the same thing | One table (2.2) used in the help and docs |
| Custom-field work collides with Module 2 | Built once, by whichever comes first |
| An approved drawing altered later | Files locked with the revision; content hash |
| A new revision of a shared Design changes many projects at once | Notice to each, hold at a revision, baselines keep theirs |
| A restricted organisation Design disclosed through a project | One visibility function, tested on every read path |
| Active read as Approved | Shown separately; the difference stated in help and docs |
| A leaked integration token approves Designs | Separate right, connected Designs only, shown as approved in that system, can be switched off |
| Large native CAD files | Size limit and quota stated at upload; link instead |
| A person's work overwritten by an outside system | Received fields read-only and marked; everything else untouched |
| Large hierarchies or impact graphs are slow | Bulk reads, probe, budget, traversal limits stated in the report |

When the table reads 18/18: move this file to `docs/plans/completed/` and run `scripts/check_doc_links.py` (see `CLAUDE.md` "Plan Lifecycle").
