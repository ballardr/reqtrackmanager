# Consistency report

Differences between the nine modules and the core record types, read against fixed dimensions. Measured 2026-12-18 on the branch `feature/platform-review-dec-2026-02`. A difference between two record types is a finding unless this report gives its reason. The matrices in the appendix are generated and can be re-run; the findings are a judgement.

## Scope and method

- **Modules (9):** Compliance, Decision Management, Context & Strategy, Stakeholders & Personas, Risk Management, Product Feedback, System Architecture, Traceability & Governance, Workflow Capture.
- **Core record types:** requirement, change request, action; the stage, project, organisation and user behaviours that the same dimensions apply to.
- **Dimensions:** lifecycle vocabulary; rail entries; administration layout and names; sub-component naming; role naming; code prefixes; list, detail, create and edit patterns; export, import, tags, placements and search; reports; MCP naming and count; seed and demonstration data; documentation and screenshots; settings location.
- **Sources:** the live module registry (every registered provider and reason), the module directories (models, interface source, specifications, documentation) and the style guide. The static checks (`scripts/check_*.py`) already enforce the interface patterns with empty baselines, so the shared-piece counts show adoption, not defects; a gap is a finding only where the backend already supports the piece.
- **Effort:** S is up to half a day, M is one to two days, L is several days or a migration of released data.
- Registry-enforced coverage is uniform by construction: every type has a code (or a stated reason), a search provider, a record table, a scaling probe and a perf generator (`test_search.py`, `test_record_tables.py`, `test_scaling_shapes.py`, `test_perf_dataset.py`). The differences below are the ones no test pins.

```mermaid
flowchart LR
    F["Findings"] --> C["Already covered by a phase of this plan"]
    F --> X["Fix now: Phase 2b and lettered phases"]
    F --> D["Defer with a reason"]
    F --> A["Accept as intended, reason recorded"]
    X --> R["Matrices re-run: difference removed or listed with its reason"]
    D --> R
    A --> R
```

## Findings, ranked

Rank follows user-visible impact first, then how much later work the difference multiplies. **Covered** means a phase of the plan already changes it, so Phase 2b does not repeat it.

| # | Finding | Evidence | Effort | Covered by |
| --- | --- | --- | --- | --- |
| F1 | **Two comment systems (moved onto one in Phase 2c).** Thirteen module record types kept their own comment table (each with its own comment-attachment table); Architecture and Workflow Capture (six types) use the shared `record_comments` table. Pinned threads, comment search, bundle handling and any later improvement exist twice. The shared table is plain text with no attachments, while the per-type comments are Markdown with attached files, so the shared table must gain both before any type moves. | Matrix "Own tables for shared concerns": 13 own comment tables in six modules; `docs/modules.md` §4l (record comments) | L (released data) | none |
| F2 | **Approvals and comments notify nobody on module records (fixed in Phase 2d by one generic sender, `docs/modules.md` §4l28).** Requirement, change request, compliance assessment and traceability exception notify approvers; a Decision, Strategy, Future State, Guiding Principle or Workflow moved into an approval state sends no notification, and a comment on any module record sends none (`comment_added` fires for requirements and change requests only). | `notify(` calls: none in `decisions`, `context_strategy`, `workflow_capture`, `stakeholders`, `product_feedback`; notification types are registered by Risk (3) and Traceability (5) only | M | none |
| F3 | **State words differ for one idea.** `in_review` (change request, Workflow) against `under_review` (Decision, Strategy, Future State, Enhancement Request), labelled "In review" and "Under review"; `declined` (Enhancement Request) against `rejected` (ten types); `submitted` means "awaiting approval" on a change request and "first state" on a Pain Point; `withdrawn` has three meanings (change request, Open Question, traceability exception); labels "Ready for Decision" and "Requires re-assessment" break sentence case and the spelling used elsewhere (`reassessment`). | Matrix "Lifecycle vocabulary"; state-key census of the lifecycle registry | S labels; M stored keys | Part: D13 renames the change request and Open Question `withdrawn`; 3b and 3c cover end states. Not covered: `in_review`, `declined`, `submitted`, label case |
| F4 | **End, entry and reversal differ by type.** Out of force is `archived`, `retired`, `superseded`, `revoked` or a flag (24 models carry `is_archived`); an approved record is `approved` alone (Decision, Workflow, Requirement), `approved` then `active` (Strategy family) or `active` with no approval (Persona, Stakeholder, Need, Architecture); `retired` returns to `active` for Persona, Stakeholder, Need and Architecture but is final for the Strategy family; a rejected record reopens for Architecture, Enhancement Request and exceptions but is final for Decisions and Pain Points. | Matrix "Lifecycle vocabulary" (transitions read from the registry) | L | Covered: 3b and 3c (end states, C6, C10, D16). Not covered: reopening a rejected record, add it to the 3b table |
| F5 | **How an approved record is changed differs.** Decision: content locks, change by superseding. Strategy, Future State, Guiding Principle, Persona, Stakeholder, Need, Risk, Enhancement Request: a new version in place. Workflow: a revision draft that replaces the approved version. Pain Point and Open Question: edited in place, no history. | Matrix "Own tables for shared concerns" (own version tables: 0 for Decision, Traceability, Architecture); module data models | M to decide, L to change | 3b tabulates every type; add this as a column |
| F6 | **Decision Types are project-only.** Every other type vocabulary (Risk, Persona, Stakeholder, Pain Point, Compliance action, Workflow, Request channel) is owned by the organisation and reaches projects as defaults a project can hide and restore; Decision Types have no organisation tier, so an organisation cannot set them once. | Matrix "Vocabularies"; `DecisionTypeDefinition` has `project_id` only | M | none |
| F7 | **Review dates exist for four record types.** Only Requirement, Risk, Compliance review, Traceability exception and the two stage reviews register a `ReviewAdapter`; a Decision, Strategy, Persona, Workflow or Architecture record cannot be given a review date or a review schedule. | Matrix "Governance mechanisms" | L per type; the engine is generic | none |
| F8 | **Compliance and Traceability sit outside the report designer (fixed in Phase 2g: two Compliance and three Traceability `ReportDefinition`s, `docs/modules.md` §4l32).** Neither registered a `ReportDefinition`, so no saved run, layout, pack or MCP report tool existed for them; Compliance has its own PDF and CSV generator and Traceability its own matrix output. The other seven modules have 4 to 9 reports each. | Matrix "Modules" (Reports column); `modules/compliance/reports.py` | L | none |
| F9 | **Role naming has four patterns.** Organisation roles are `org_<x>` (four modules), `<x>_org_<verb>` (Architecture, Traceability), unprefixed (`compliance_manager`, `*_type_admin`, `feedback_list_admin`) or both; the verb varies (owner, manager, admin, triager, author, officer, architect, acceptor, resolver); the role prefix is not the module key for Product Feedback (`feedback_`), Architecture (`architect`), Traceability (`governance_`, `traceability_`) and Compliance (`standards_`); one display name abbreviates ("Architecture Org Admin"); Context & Strategy registers `org_reports_viewer`, a generic name for a role that grants only its own organisation reports. | Matrix "Roles" | S display name; M to rename keys (assigned roles are released data) | none |
| F10 | **Navigation labels mix number and case.** Rail entries are plural for Decisions, Risks, Workflows and Engagements, singular for Strategy, Future State, Pain Point, Guiding Principle, Open Question and Compliance, and sentence case for "Enhancement requests"; the rail label differs from the module name (People, Strategy). Sub-components inside one module mix forms ("Strategy", "Future State" beside "Pain Points", "Guiding Principles"; "Research extras"). Project addresses put the list at the module root for Decisions, Workflows, Architecture and Compliance and under a noun elsewhere (`/risks`, `/requests`, `/strategies`), and Traceability uses `/overview`. | Matrices "Modules", "Navigation and settings", "Administration sections" | S labels | Part: Phase 7 changes the Context & Strategy and Decisions entries |
| F11 | **Settings location and names are not one pattern.** Six modules put their sections in a named group (Pain Points, Personas and Stakeholders, Risk Management, Product Feedback, System Architecture, Governance) and Decisions, Workflows and Compliance have none; Compliance settings are a separate page (`/standards/settings`), not in administration; a group is named after the module (Risk Management, Product Feedback, System Architecture), the people it concerns (Personas and Stakeholders), one type (Pain Points) or a purpose (Governance); section labels are Title Case ("Decision Types", "Pain Point Types", "Request Channels") or sentence case ("Project policies", "Required groups", "Submission policy", "Approval policy"). The style guide has no rule for label case. | Matrix "Administration sections"; `docs/ux-style-guide.md` has no case rule | S to M | Phase 12 sweeps forms, not section labels |
| F12 | **Compliance Evidence list has no tag filter.** The endpoint takes `TagFilter` and the style guide requires `TagFilterField` and `useTagFilter` on a record list; `EvidencePanel` renders neither. The assessment's own approval flow also draws no lifecycle track (the shared piece is used by the other eight modules). | `compliance/project_router/evidence.py:168`; matrix "Shared interface pieces" | S | none |
| F13 | **MCP tools differ in shape.** A state change is one tool per move (Decision, Strategy family, Stakeholders: `approve_decision`, `retire_persona`) or one `transition_*` (Risk, Product Feedback, Workflow) or a mix (Compliance); archive and unarchive are separate tools in Compliance and Architecture and absent elsewhere; 474 module tools in total. | Matrix "MCP tools" | covered | Covered: Phase 11 (generic record tools, presets) |
| F14 | **Documentation depth differs.** System Architecture has no Known limitations page and no MCP page; Compliance has 8 pages and 3 screenshots, Traceability 17 pages and 28. | Matrix "Tests and documentation" | S to M | Phase 16 (documentation) |
| F15 | **Browser specification depth differs.** Traceability has 7 specifications for 70 interface files, Workflow Capture 5 for 62, Risk 4 for 11, against Architecture 49 for 103; only four modules seed the browser-test dataset (`seed_e2e` hooks). A count does not prove a gap, and no check lists a screen without a specification. | Matrix "Tests and documentation" | M | none |
| F16 | **Backend module layout differs.** Route code is a `router.py` and a `project_router.py` (Risk, Product Feedback, Context & Strategy), packages for both (Compliance), a file and a package (Decisions) or a dozen `*_router.py` files at the top level (Stakeholders, Traceability); `mcp_tools.py` exists for six modules and the others declare tools elsewhere. Not visible to a user. | Directory listing of `backend/app/modules` | M | none |
| F17 | **Editor behaviour is not the same across the drawing editors.** Workflow Capture saves its drawings automatically through the shared `useEditorAutoSave` hook and shows `AutoSaveStatus`; the System Architecture diagram and state machine editors have an explicit Save button only, so a change is lost unless saved. Undo and redo exist in both (Architecture 15 and 22 source files, Workflow 18 and 3) but are built separately; the unsaved-change guard is in 15 Architecture and 9 Workflow files and in no other editor. This dimension (behaviour a person expects of any editor, not a shared component) was not part of the first pass; only the cases above were checked. | Source search of `frontend/src/modules` for `useEditorAutoSave`, `AutoSaveStatus`, unsaved-change guards, undo and redo; `DiagramEditorPage.tsx` and `StateMachineEditorPage.tsx` use `editor.save` | M to compare, M to L to change | none |

### Core record types

| Type | Difference from the modules | Reason or finding |
| --- | --- | --- |
| Requirement | Code is built from the component and category prefixes (`C-G-07`), not `PREFIX-nnn`; `archived` is both a status label and a flag; completion is an overlay on the requirement. | The code scheme is the established identifier of requirements (reason recorded in `code_prefixes.core_types_without_prefix`). The archived duplication is F4. |
| Change request | `in_review`, `withdrawn`; no attachments (files go on the discussion); no import. | Reasons are in the registry (`get_no_record_attachment_reasons`, `get_not_importable_types`). State words are F3 and F4. |
| Action | Outcome (`pending`, `completed`, `failed`) instead of a lifecycle. | Reason recorded in `CORE_NO_LIFECYCLE`; end states are covered by 3b (C11, D14, D15). |
| Project and component stage | `open`, `review`, `locked`, `closed`, `on_hold`. | A stage is a workflow of phases, with free names over closed kinds by design; not a record lifecycle. Accepted. |

### Differences accepted as intended

| Difference | Reason |
| --- | --- |
| First state is `draft`, `submitted`, `open`, `identified`, `new`, `requested` or `not_assessed` | Each names where that domain's work begins; a Risk is identified, not drafted. |
| Compliance requirements and their children have no `PREFIX-nnn` code | A requirement of a standard is identified by its clause reference (`get_types_without_code_prefix`). |
| Types with no lifecycle (nine) | Each states its reason in the registry; matrix "Types with no lifecycle". |
| Types with no import, attachments, placement or link creation | Each states its reason in the registry (`not_importable`, `no_record_attachments`, `not_placeable`, `not_creatable_from_links`). |
| Architecture has no version tables | Its history is the baseline snapshot, not a version per record. |
| Only four modules seed the browser-test dataset | The other specifications create their own records. |
| `submitted` is the first state of a Pain Point and the awaiting-approval state of a change request | Each names the act in its own domain; a change request is submitted for approval, a pain point is submitted by a requester. |
| Standard settings are a separate page, not in Administration | A Standard is perpendicular to projects, so its settings are the counterpart of project settings. |
| Backend route code is organised differently in each module | Not visible to a user; moving released files would churn imports and history for no behaviour. |

## Triage

Decided on 2026-12-18 (**Decided by: User**, except where marked Agent); the record is `docs/decisions.md`, "Platform review, December 2026 (second review): Phase 2, consistency review". Phases are in `docs/plans/platform-review-2026-12-b-plan.md`.

| # | Verdict | Where it is done |
| --- | --- | --- |
| F1 Comments | Fix, before Phase 8 | Done in Phase 2c (the shared table gained attachments and Markdown; thirteen types moved onto it; Delete added for every moved type) |
| F2 Notifications | Fix, generically (approvals and comments) | Done in Phase 2d (`services/record_notices.py`; two core notification types and the existing `comment_added`); subscribers on every record follow in Phase 2d.2, since only requirements and change requests have them |
| F3 State words | Labels now, stored keys in the status migration | Labels done in Phase 2b; `in_review` and `declined` keys in Phase 3c; `submitted` stays (Agent: it names the act in each domain) |
| F4 End, entry and reversal | Covered; reopening a rejected record added to the 3b table | Phases 3b and 3c |
| F5 Changing an approved record | Covered; added as a column of the 3b table | Phase 3b |
| F6 Decision Types | Fix (organisation tier) | Phase 2e (done 2026-12-19) |
| F7 Review dates | Fix for the approved-record types (Decision, Strategy, Future State, Guiding Principle, Workflow) | Phase 2f |
| F8 Reports | Fix for both Compliance and Traceability | Phase 2g |
| F9 Role naming | Display names and a naming rule for new roles; stored keys stay | Done in Phase 2b |
| F10 Navigation labels | Plural for a list, sentence case; addresses stay (Agent: released addresses) | Done in Phase 2b; the grouped pages of Phase 7 take these names |
| F11 Settings location | Accepted: a Standard is perpendicular to projects, so Standard settings are the counterpart of project settings; group names stay. The sentence-case rule still applies to every section label | none |
| F12 Evidence tag filter | Fix | Done in Phase 2b |
| F13 MCP shapes | Covered | Phase 11 |
| F14 Documentation depth | Covered; System Architecture gains Known limitations and MCP pages | Phase 16 |
| F15 Browser specifications | Check, then fill the gaps | Phase 2h (done: `scripts/check_route_specs.py`, `docs/modules.md` section 4l33) |
| F16 Backend layout | Accepted (Agent: not visible to a user, and a move of released module files would churn imports and history for no behaviour) | none |
| F17 Editor behaviour | Survey every editor and record action, triage, then fix; autosave for the Architecture editors first | Phase 2i (done: P1 to P3); Copy in Phase 2j; the remaining editors in Phase 2k |

## Editor and record action parity (Phase 2i survey)

Read from the source on 2026-12-19, after the Phase 2i fixes. Editors: the System Architecture block diagram and state machine diagram editors, the Workflow Capture BPMN and Blueprint views (one editor, `useWorkflowEditor`), and the report layout designer. A cell says what the code does.

| Behaviour | Architecture diagram | State machine diagram | Workflow (BPMN, Blueprint) | Report layout designer |
| --- | --- | --- | --- | --- |
| Save | Save and Auto-save (`useDrawingSaving`) | the same | Save and Auto-save (`useContentSaving`) | Auto-save of a server draft; Publish stores a version |
| Auto-save choice | `editor-autosave`, one choice for every editor that uses `useEditorAutoSave` | the same | the same | `report_designer_autosave`, its own choice (a server draft, not the content) |
| Browser draft of unsaved edits (`utils/editorDrafts`) | yes | yes | yes | no (the draft is on the server) |
| Leaving with unsaved edits | edits are saved on leaving, or kept as a draft; `beforeunload` only when the draft could not be kept | the same | the same | `beforeunload` while a draft write is pending |
| Status line | `AutoSaveStatus` | `AutoSaveStatus` | `AutoSaveStatus` | `LayoutDraftStatus` |
| Conflict (newer version stored) | `EditorConflictNotice`; a draft made against an older version is restored with the notice | the same | `EditorConflictNotice` | rebase offer |
| Undo and redo, keys | `EditHistoryButtons`, `useHistoryShortcuts`, `utils/editHistory` | the same | the same | Ctrl+Z in the Blocks view only |
| Save key (Ctrl or Cmd+S) | `useSaveShortcut` | `useSaveShortcut` | `useSaveShortcut` | `useSaveShortcut` (writes the draft) |
| Zoom and fit | `GraphCanvasView` | `GraphCanvasView` | `GraphCanvasView` (BPMN), `ZoomControls` (Blueprint) | not a canvas |
| Comments on the canvas | `useCanvasComments` | `useCanvasComments` | `GraphCanvasPin`, pin clusters (BPMN) | none |
| Export | PNG, SVG, Mermaid | PNG, SVG, Mermaid | BPMN, SVG, PNG | layout file and report outputs |
| Import | Mermaid | Mermaid | BPMN | policy and layout files |
| Copy a record | Copy row (generic route, `useCopyAction`) | the same | Copy workflow dialog, and the generic Copy through the API | Duplicate (`ReportDuplicateDialog`) |
| Version history and compare | baselines (project snapshots), no per-diagram history | the same | versions, Compare | versions and Compare |

```mermaid
flowchart LR
    E["Edit"] --> H["History (utils/editHistory)"]
    H --> A["useEditorAutoSave: browser draft, pause, save"]
    A --> S["Stored; draft removed"]
    A --> C["Newer version stored"]
    C --> N["EditorConflictNotice: Reload"]
```

### The editors that hold unsaved state on a page

| Behaviour | Overview editor | Report pack editor | Record grid |
| --- | --- | --- | --- |
| Save | Auto-save (the one `editor-autosave` choice) with **Done**, or **Save** and **Cancel** with it off | **Save new version** with a note | **Save N changes**, one request per record |
| Why no Auto-save, or why it is on | on by the person's choice (**Decided by: User**); every stored change is visible to all viewers, so the switch sits beside the controls | a version per save would fill the history | one audited update per record, partly refused rows |
| Browser draft | yes (`useEditorAutoSave`) | yes (`useEditorDraft`) | yes (`useEditorDraft`, each change with the value it was made from) |
| Conflict | a draft made against a different stored layout is held back with `EditorConflictNotice` (the layout has no version, so a fingerprint of it stands in) | `EditorConflictNotice`; Save is held while a newer version is stored | a change whose record changed since is not restored and the person is told; the version lock refuses the rest |
| Save key | `useSaveShortcut` | `useSaveShortcut` (opens the note window) | `useSaveShortcut` |
| Leaving | stores what is waiting (Auto-save), else keeps the draft | keeps the draft, asks only if it could not be kept | keeps the draft |
| Tab close | `useUnsavedWarning` (only if the draft could not be kept) | the same | the same |

### Other parts of the app

The same dimensions read for the editors that are not drawings (rule trees, stage workflows, policies, scoring bands, project navigation, the overview dashboard, the record grid) and for record actions on every detail page:

- Every one of those editors saves through a dialog (guarded by `useDialogGuard`: Escape, the close button and a closed tab ask first) or per row, except the overview editor, the report pack editor and the record grid, which hold unsaved state on a page (read in the next table).
- No record type except a Workflow and a report layout or pack can be copied.
- A record is archived, not deleted, on every detail page except where a type already allows deleting its own comments; no difference to report.
- Undo and redo exist only in the drawing editors and the report designer's Blocks view; no other editor holds a history.

### Differences found

| # | Difference | Effort | Verdict |
| --- | --- | --- | --- |
| P1 | The Architecture diagram and state machine editors have no auto-save and no browser draft; a layout is lost on in-app navigation (F17). | M | Fixed in Phase 2i: both use `useDrawingSaving` over `useEditorAutoSave`, with `AutoSaveStatus` and a restored draft |
| P2 | The conflict notice with Reload was written three times (two Architecture pages and `ContentSaveNotices`). | S | Fixed in Phase 2i: `EditorConflictNotice` |
| P3 | No editor has a Save key. | S | Fixed in Phase 2i: `useSaveShortcut` in the Architecture editors, the Workflow views and the report designer |
| P4 | Architecture diagrams have no Copy; a Workflow has one. | M | Fixed in Phase 2j: both diagram editors offer Copy through `ModuleDefinition.record_copiers` |
| P5 | Architecture diagrams have no version history; Workflow and the report designer have. Baselines cover the project-level need. | L | Accepted (**Decided by: Agent**): baselines are the version mechanism of the module |
| P6 | The report designer has its own Auto-save choice. | none | Accepted: it saves a server draft ahead of a Publish step, which is a different thing from saving the content |
| P7 | Undo and redo are one shared history (`utils/editHistory`) and one pair of controls; no difference. | none | Accepted |
| P8 | No record type other than a Workflow and a report layout or pack can be copied. | L | Fixed in Phase 2j: one route and one MCP tool serve every type (`record_copiers`, else the record table's `create`); `not_copyable` gives the reason for the rest |
| P9 | The overview editor, the report pack editor and the record grid each held their own unsaved state and a hand-written tab-close warning, with no draft, Save key or shared conflict notice. | M | Fixed in Phase 2k: all three keep a browser draft (`useEditorDraft`), have the Save key and warn through `useUnsavedWarning`; the overview also has Auto-save (**Decided by: User**); the pack uses `EditorConflictNotice`; the pack and the grid have no Auto-save, for the reasons in the table below |
| P10 | Seven places wrote their own `beforeunload` listener and three wrote the same status sentences. | S | Fixed in Phase 2k: `useUnsavedWarning` and `saveStatusLine`; `scripts/check_unsaved_warning.py` fails a new listener |

## Appendix: generated matrices

<!-- BEGIN GENERATED: python scripts/generate_consistency_report.py (from backend/) -->

### Modules

Registered modules and how each presents and configures itself.

| Key | Name | Default | Rail entry (entries) | Sub-components | Roles project / other | Configuration sections | MCP tools | Reports | Notification types | Record types |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| compliance | Compliance | on | Compliance (1) | 0 | 3 / 1 | 1 | 87 | 2 | 0 | 4 |
| decisions | Decision Management | off | Decisions (1) | 0 | 2 / 0 | 1 | 17 | 4 | 0 | 1 |
| context_strategy | Context & Strategy | off | Strategies (3) | 5 | 9 / 8 | 2 | 75 | 9 | 0 | 5 |
| stakeholders | Stakeholders & Personas | off | People (2) | 4 | 4 / 4 | 2 | 80 | 5 | 0 | 6 |
| risk_management | Risk Management | off | Risks (1) | 1 | 2 / 1 | 1 | 19 | 4 | 3 | 1 |
| product_feedback | Product Feedback | off | Enhancement requests (1) | 3 | 1 / 2 | 2 | 32 | 5 | 0 | 1 |
| architecture | System Architecture | off | System Architecture (1) | 5 | 2 / 1 | 3 | 58 | 7 | 0 | 5 |
| traceability | Traceability & Governance | off | Traceability (1) | 10 | 2 / 2 | 4 | 73 | 3 | 5 | 1 |
| workflow_capture | Workflow Capture | off | Workflows (1) | 2 | 2 / 2 | 5 | 50 | 5 | 0 | 2 |

### Navigation and settings

Rail entries, configuration sections and sub-components as the backend declares them.

| Module | Rail entries | Configuration sections | Sub-components |
| --- | --- | --- | --- |
| compliance | Compliance | Assigned standards | - |
| decisions | Decisions (Decisions group) | Decision types | - |
| context_strategy | Strategies (Strategy group); Future states (Strategy group); Pain points; Guiding principles (Strategy group); Open questions (Decisions group) | Pain point types; Pain point submission | Strategies; Future states; Pain points; Guiding principles; Open questions |
| stakeholders | People; Engagements | Persona types; Stakeholder types | Personas; Stakeholders; Stakeholder needs; Research extras |
| risk_management | Risks | Risk types | Risks |
| product_feedback | Enhancement requests | Product feedback settings; Request channels | Enhancement requests; Organisation-level request inbox; External references |
| architecture | System Architecture | Element types; Connection types; Domains | Types and symbols; Elements; Connections; Diagrams; State machine diagrams |
| traceability | Traceability | Governance profiles; Approval policies; Review policies; Baseline policy | Lifecycle policies; Approval policies; Review policies; Baseline policies; Governance health; Required groups; Traceability rules; Traceability exceptions; Traceability matrices; Cross-project traceability |
| workflow_capture | Workflows | Workflow flow check; Workflow type rule; Workflow common step types; Workflow types; Workflow review guard | Workflows; Organisation-level workflows |

### Administration sections

Sections each module registers on the frontend, with the settings group they share.

| Module | Settings group | Project administration | Organisation administration | Organisation resources | Project routes |
| --- | --- | --- | --- | --- | --- |
| compliance | none | - | - | - | 2 |
| decisions | none | Decision types | Decision types | Decision templates | 2 |
| context_strategy | Pain points | Pain point types; Pain point submission; Pain point scoring | Pain point types; Pain point submission; Pain point scoring | Strategies; Future states; Guiding principles | 10 |
| stakeholders | Personas and stakeholders | Persona types; Stakeholder types; Stakeholder scoring | Persona types; Stakeholder types; Stakeholder scoring | Personas; Stakeholders; Stakeholder groups | 10 |
| risk_management | Risk Management | Risk types; Risk scoring | Risk types; Risk scoring | - | 2 |
| product_feedback | Product Feedback | Submission policy; Request scoring; Request channels | Request scoring; Request channels | Request inbox | 2 |
| architecture | System Architecture | Element types; Connection types; Domains; Symbols | Element types; Connection types; Domains | Architecture elements and collections; Architecture symbols | 12 |
| traceability | Governance | Profiles; Own profiles; Approval policy; Review policy; Link review policy; Baseline policy; Configuration requirements; Traceability rules; Health | Profiles; Project policies; Required groups; Cross-project traceability; Health | - | 2 |
| workflow_capture | none | Workflow settings | Workflow settings | Workflows | 4 |

### Record types

Identity and shared-service coverage of every registered record type (a dash means neither a provider nor a reason is declared).

| Module | Type | Code prefix | Searchable | Export | Import | Placeable | Report attachments | Shared comments |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| core | change_request | CR | yes | yes | no | yes | no | - |
| core | requirement | none | yes | yes | yes | yes | yes | - |
| core | requirement_action | ACT | yes | yes | yes | yes | yes | - |
| architecture | architecture_connection | CON | yes | yes | yes | yes | no | yes |
| architecture | architecture_diagram | DGM | yes | yes | no | yes | no | yes |
| architecture | architecture_element | ELM | yes | yes | yes | yes | no | yes |
| architecture | architecture_state | STE | yes | yes | no | no | no | - |
| architecture | architecture_state_machine_diagram | SMD | yes | yes | no | yes | no | yes |
| compliance | compliance_evidence | EVD | yes | yes | yes | yes | yes | - |
| compliance | compliance_required_action_assessment | none | yes | yes | no | no | no | - |
| compliance | compliance_requirement | none | yes | yes | no | no | no | - |
| compliance | project_compliance_requirement | none | yes | yes | no | no | no | - |
| context_strategy | future_state | FUT | yes | yes | yes | yes | yes | - |
| context_strategy | guiding_principle | GP | yes | yes | yes | yes | yes | - |
| context_strategy | open_question | OQ | yes | yes | yes | yes | yes | - |
| context_strategy | pain_point | PP | yes | yes | yes | yes | yes | - |
| context_strategy | strategy | STR | yes | yes | yes | yes | yes | - |
| decisions | decision | DEC | yes | yes | yes | yes | yes | - |
| product_feedback | enhancement_request | ENH | yes | yes | yes | yes | yes | - |
| risk_management | risk | RSK | yes | yes | yes | yes | yes | - |
| stakeholders | engagement | ENG | yes | yes | yes | yes | no | - |
| stakeholders | persona | PER | yes | yes | yes | yes | yes | - |
| stakeholders | research_finding | FND | yes | yes | yes | yes | no | - |
| stakeholders | stakeholder | STK | yes | yes | yes | yes | no | - |
| stakeholders | stakeholder_group | SGP | yes | yes | yes | yes | no | - |
| stakeholders | stakeholder_need | NEED | yes | yes | yes | yes | yes | - |
| traceability | traceability_exception | TEX | yes | yes | yes | yes | yes | - |
| workflow_capture | workflow | WFL | yes | yes | yes | yes | yes | yes |
| workflow_capture | workflow_step | STP | yes | yes | yes | yes | no | yes |

### Lifecycle vocabulary

The states of every governed record type. States outside the forward path are branch or end states.

| Module | Type | Forward path | Approval gate | Optional states | Other states | States with no way out |
| --- | --- | --- | --- | --- | --- | --- |
| core | change_request | draft > submitted > approved | approved | - | under_review, rejected, cancelled, withdrawn | - |
| core | component_stage | open > review > locked > closed | - | review | on_hold | - |
| core | project_stage | open > review > locked > closed | - | review | on_hold | - |
| core | requirement | draft > reviewed > approved | approved | reviewed | withdrawn | - |
| architecture | architecture_connection | draft > proposed > active > withdrawn | - | proposed | rejected | - |
| architecture | architecture_diagram | draft > proposed > active > withdrawn | - | proposed | rejected | - |
| architecture | architecture_element | draft > proposed > active > withdrawn | - | proposed | rejected | - |
| architecture | architecture_state_machine_diagram | draft > proposed > active > withdrawn | - | proposed | rejected | - |
| compliance | project_compliance_requirement | not_assessed > assessed > pending_approval > approved | approved | pending_approval | rejected, requires_reassessment, withdrawn | requires_reassessment |
| context_strategy | future_state | draft > proposed > under_review > approved > active | approved | proposed, under_review | withdrawn | - |
| context_strategy | guiding_principle | draft > proposed > approved > active | approved | proposed | under_review, withdrawn | - |
| context_strategy | open_question | open > investigating > ready_for_decision > completed | - | investigating | cancelled | - |
| context_strategy | pain_point | submitted > triaged > accepted > addressed > completed | accepted | triaged | rejected, withdrawn | - |
| context_strategy | strategy | draft > proposed > under_review > approved > active | approved | proposed, under_review | withdrawn | - |
| decisions | decision | draft > proposed > under_review > approved | approved | proposed, under_review | rejected, withdrawn | - |
| product_feedback | enhancement_request | new > under_review > accepted > completed | - | under_review | rejected, withdrawn | - |
| risk_management | risk | identified > assessed > treatment_planned > treatment_in_progress > mitigated > completed | accepted | treatment_planned, treatment_in_progress | accepted, transferred, avoided, realised, rejected, withdrawn | - |
| stakeholders | persona | draft > active | - | - | withdrawn | - |
| stakeholders | stakeholder | draft > active | - | - | withdrawn | - |
| stakeholders | stakeholder_need | draft > active | - | - | withdrawn | - |
| traceability | traceability_exception | requested > approved | approved | - | rejected, withdrawn, cancelled | - |
| workflow_capture | workflow | draft > under_review > approved | approved | under_review | withdrawn | - |

### Types with no lifecycle

The reason each type gives for having no status path.

| Module | Type | Reason |
| --- | --- | --- |
| architecture | architecture_state | A state is a drawn part of a state machine diagram and follows the status of its diagram. |
| compliance | compliance_evidence | Evidence has a validity state derived from its expiry date and archive flag, not a path of steps a person moves it along. |
| compliance | compliance_required_action_assessment | A required action's assessment is complete or not, with a due date; it has no path of steps. |
| compliance | compliance_requirement | A requirement of a standard version has no status of its own: its version is Draft, Published or Retired, an immutability switch of the organisation's standard. |
| core | requirement_action | An action is active or archived and has no outcome of its own: its Passed or Failed result is recorded per requirement it serves (`RequirementActionResult`), so there is no path of steps that can be turned off, required or skipped. |
| stakeholders | engagement | An engagement is a dated record of contact; it has no status path. |
| stakeholders | research_finding | A finding is a recorded observation with no status path. |
| stakeholders | stakeholder_group | A group is a named set of stakeholders with no status. |
| workflow_capture | workflow_step | A step has no status of its own; it follows its workflow. |

### Governance mechanisms

Which mechanisms of the governance engine each module uses.

| Module | Lifecycles | Review adapters | Approval gates | Health providers | Baseline checks | Baseline snapshots | Profile contributors | Sub-type sources |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| compliance | project_compliance_requirement | - | project_compliance_requirement | 0 | 0 | - | 0 | 0 |
| decisions | decision | decision | - | 1 | 0 | - | 0 | 1 |
| context_strategy | future_state, guiding_principle, open_question, pain_point, strategy | strategy, future_state, guiding_principle | - | 4 | 0 | - | 0 | 0 |
| stakeholders | persona, stakeholder, stakeholder_need | - | - | 0 | 0 | - | 0 | 0 |
| risk_management | risk | risk | - | 1 | 0 | - | 0 | 0 |
| product_feedback | enhancement_request | - | - | 0 | 0 | - | 0 | 0 |
| architecture | architecture_connection, architecture_diagram, architecture_element, architecture_state_machine_diagram | - | - | 0 | 0 | architecture_element, architecture_connection, architecture_diagram, architecture_state_machine_diagram | 0 | 0 |
| traceability | traceability_exception | traceability_exception | - | 3 | 4 | - | 10 | 0 |
| workflow_capture | workflow | workflow | - | 1 | 0 | - | 0 | 1 |

### Vocabularies

Definition tables each module owns and who owns a row (an organisation-owned vocabulary reaches projects as hideable defaults).

| Module | Definition table | Owner columns |
| --- | --- | --- |
| compliance | ComplianceActionTypeDefinition | organization |
| compliance | ComplianceMappingRelationshipTypeDefinition | organization |
| decisions | DecisionTypeDefinition | organization |
| decisions | DecisionTemplateDefinition | organization |
| context_strategy | PainPointTypeDefinition | organization |
| stakeholders | PersonaTypeDefinition | organization |
| stakeholders | StakeholderTypeDefinition | organization |
| risk_management | RiskTypeDefinition | organization |
| product_feedback | RequestChannelDefinition | organization |
| workflow_capture | WorkflowTypeDefinition | organization |

### Own tables for shared concerns

Tables a module keeps for comments, attachments, versions and archiving, counted from its models.

| Module | Own comment tables | Types on shared comments | Own file-link tables | Own version tables | Archive flags |
| --- | --- | --- | --- | --- | --- |
| compliance | 0 | 0 | 1 | 1 | 4 |
| decisions | 0 | 0 | 1 | 0 | 1 |
| context_strategy | 0 | 0 | 5 | 3 | 5 |
| stakeholders | 0 | 0 | 4 | 3 | 3 |
| risk_management | 0 | 0 | 1 | 1 | 1 |
| product_feedback | 0 | 0 | 1 | 1 | 1 |
| architecture | 0 | 4 | 0 | 0 | 4 |
| traceability | 0 | 0 | 1 | 0 | 1 |
| workflow_capture | 0 | 2 | 1 | 1 | 1 |

### Roles

Every module role.

| Module | Role key | Scope | Name |
| --- | --- | --- | --- |
| compliance | compliance_manager | org | Compliance Manager |
| compliance | compliance_officer | project | Compliance Officer |
| compliance | standards_manager | standard | Standards Manager |
| compliance | standards_contributor | standard | Standards Contributor |
| decisions | decision_owner | project | Decision Owner |
| decisions | decision_approver | project | Decision Approver |
| context_strategy | strategy_owner | project | Strategy Owner |
| context_strategy | strategy_approver | project | Strategy Approver |
| context_strategy | org_strategy_owner | org | Organisation Strategy Owner |
| context_strategy | org_strategy_approver | org | Organisation Strategy Approver |
| context_strategy | future_state_owner | project | Future State Owner |
| context_strategy | future_state_approver | project | Future State Approver |
| context_strategy | org_future_state_owner | org | Organisation Future State Owner |
| context_strategy | org_future_state_approver | org | Organisation Future State Approver |
| context_strategy | pain_point_manager | project | Pain Point Manager |
| context_strategy | pain_point_type_admin | org | Pain Point Type Admin |
| context_strategy | org_reports_viewer | org | Organisation Context & Strategy Reports Viewer |
| context_strategy | guiding_principle_owner | project | Guiding Principle Owner |
| context_strategy | guiding_principle_approver | project | Guiding Principle Approver |
| context_strategy | org_guiding_principle_owner | org | Organisation Guiding Principle Owner |
| context_strategy | org_guiding_principle_approver | org | Organisation Guiding Principle Approver |
| context_strategy | open_question_owner | project | Open Question Owner |
| context_strategy | open_question_resolver | project | Open Question Resolver |
| stakeholders | persona_owner | project | Persona Owner |
| stakeholders | org_persona_owner | org | Organisation Persona Owner |
| stakeholders | persona_type_admin | org | Persona Type Admin |
| stakeholders | stakeholder_owner | project | Stakeholder Owner |
| stakeholders | org_stakeholder_owner | org | Organisation Stakeholder Owner |
| stakeholders | stakeholder_type_admin | org | Stakeholder Type Admin |
| stakeholders | stakeholder_need_owner | project | Stakeholder Need Owner |
| stakeholders | engagement_owner | project | Engagement Owner |
| risk_management | risk_manager | project | Risk Manager |
| risk_management | risk_acceptor | project | Risk Acceptor |
| risk_management | risk_type_admin | org | Risk Type Admin |
| product_feedback | feedback_triager | project | Feedback Triager |
| product_feedback | feedback_list_admin | org | Feedback List Admin |
| product_feedback | org_feedback_triager | org | Organisation Feedback Triager |
| architecture | architect | project | Architect |
| architecture | architecture_admin | project | Architecture Admin |
| architecture | architecture_org_admin | org | Architecture Organisation Admin |
| traceability | governance_manager | project | Governance Manager |
| traceability | governance_org_manager | org | Organisation Governance Manager |
| traceability | traceability_manager | project | Traceability Manager |
| traceability | traceability_org_manager | org | Organisation Traceability Manager |
| workflow_capture | workflow_author | project | Workflow Author |
| workflow_capture | workflow_approver | project | Workflow Approver |
| workflow_capture | org_workflow_author | org | Organisation Workflow Author |
| workflow_capture | org_workflow_approver | org | Organisation Workflow Approver |

### MCP tools

Tools of each module by verb.

| Module | Tools | Write tools | list | get | create | update | delete / archive | Other verbs | Guidance |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| compliance | 87 | 64 | 18 | 5 | 11 | 13 | 10 | 28 | yes |
| decisions | 17 | 6 | 6 | 5 | 1 | 1 | 0 | 3 | yes |
| context_strategy | 75 | 48 | 12 | 15 | 13 | 5 | 0 | 26 | yes |
| stakeholders | 80 | 48 | 23 | 9 | 6 | 7 | 1 | 8 | yes |
| risk_management | 19 | 6 | 6 | 7 | 1 | 1 | 0 | 2 | yes |
| product_feedback | 32 | 13 | 8 | 11 | 2 | 2 | 0 | 4 | yes |
| architecture | 58 | 33 | 8 | 17 | 5 | 6 | 9 | 10 | yes |
| traceability | 73 | 33 | 9 | 26 | 6 | 1 | 0 | 10 | yes |
| workflow_capture | 50 | 33 | 5 | 10 | 1 | 6 | 7 | 11 | yes |

### Bundles, seeds and profiling

Registrations a module makes to travel in a bundle, seed demonstration data and be profiled.

| Module | Project bundle | Organisation bundle | Seed targets | Scaling probes | Perf generators | Markdown fields | Plain-text fields |
| --- | --- | --- | --- | --- | --- | --- | --- |
| compliance | hooks | hooks | demo, e2e, repo_demo | 1 | 4 | 16 | 1 |
| decisions | hooks | hooks | demo, repo_demo | 1 | 1 | 16 | 1 |
| context_strategy | hooks | hooks | demo, e2e, repo_demo | 5 | 5 | 22 | 5 |
| stakeholders | hooks | hooks | demo, e2e | 6 | 6 | 26 | 3 |
| risk_management | hooks | hooks | demo, repo_demo | 1 | 1 | 8 | 1 |
| product_feedback | hooks | hooks | demo | 1 | 1 | 4 | 1 |
| architecture | hooks | hooks | demo, e2e | 5 | 5 | 7 | 4 |
| traceability | hooks | hooks | demo | 1 | 1 | 2 | 0 |
| workflow_capture | hooks | hooks | demo | 2 | 2 | 4 | 3 |

### Shared interface pieces

Non-story source files of each module that use a shared piece of the interface.

| Shared piece (files using it) | compliance | decisions | context_strategy | stakeholders | risk_management | product_feedback | architecture | traceability | workflow_capture |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| RecordHeader | 3 | 1 | 5 | 4 | 1 | 1 | 6 | 2 | 2 |
| LifecycleTrack | 0 | 1 | 5 | 3 | 1 | 1 | 4 | 1 | 1 |
| DetailLayout | 1 | 1 | 5 | 4 | 1 | 1 | 5 | 1 | 1 |
| ListPageLayout | 5 | 1 | 5 | 2 | 1 | 1 | 8 | 1 | 1 |
| Column chooser | 3 | 1 | 8 | 1 | 1 | 0 | 6 | 9 | 4 |
| Sort by | 2 | 1 | 9 | 1 | 1 | 1 | 6 | 1 | 4 |
| TagField | 1 | 1 | 5 | 6 | 1 | 1 | 3 | 1 | 1 |
| Quick links | 1 | 1 | 5 | 6 | 1 | 2 | 3 | 0 | 1 |
| Record tags | 1 | 1 | 5 | 4 | 1 | 1 | 7 | 1 | 2 |
| Tag filter | 1 | 1 | 5 | 8 | 1 | 1 | 4 | 2 | 1 |
| Save and activate | 0 | 0 | 0 | 4 | 0 | 0 | 3 | 0 | 0 |
| Comments | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Created toast | 1 | 1 | 5 | 2 | 1 | 0 | 3 | 1 | 1 |
| Project scope | 0 | 1 | 5 | 1 | 1 | 1 | 4 | 3 | 1 |
| Help text | 14 | 2 | 5 | 16 | 5 | 4 | 16 | 15 | 9 |

### Tests and documentation

Tests, stories, browser specifications and documentation pages of each module.

| Module | Backend tests | Stories | Browser specs | Docs pages | Docs screenshots | Docs diagrams | Known limitations page | MCP page | Reports page |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| compliance | 30 | 35 | 15 | 8 | 3 | 4 | yes | yes | yes |
| decisions | 17 | 7 | 13 | 6 | 4 | 5 | yes | yes | yes |
| context_strategy | 27 | 25 | 23 | 12 | 26 | 14 | yes | yes | yes |
| stakeholders | 27 | 42 | 17 | 12 | 9 | 12 | yes | yes | yes |
| risk_management | 13 | 10 | 5 | 9 | 7 | 6 | yes | yes | yes |
| product_feedback | 18 | 18 | 11 | 9 | 5 | 7 | yes | yes | yes |
| architecture | 80 | 71 | 52 | 10 | 5 | 13 | no | no | yes |
| traceability | 40 | 70 | 13 | 19 | 28 | 33 | yes | yes | no |
| workflow_capture | 37 | 54 | 7 | 12 | 13 | 8 | yes | yes | yes |

<!-- END GENERATED -->
