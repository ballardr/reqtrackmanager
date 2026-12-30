# MCP server: reading (and, optionally, writing) requirements from an AI assistant

ReqTrackManager ships a [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server — `mcp-server/` — that exposes requirements, change requests, notifications, and review schedules as tools an AI assistant can call directly, instead of a person copy-pasting content into a chat window. It runs as its own container, talks to the same REST API everything else uses, and is meant to be reachable by both local developer tools (Claude Code, VS Code Copilot Chat) and remote/hosted ones (Microsoft Copilot Studio) — see [Deploying it for remote clients](#deploying-it-for-remote-clients-copilot-studio-etc) below.

Read-only by default. An opt-in **write mode** — `MCP_WRITES_ENABLED`, defaulting to `true` on both the bundled dev/test stack and the production `deployments/full/docker-compose.yml`; set it to `false` to opt a deployment back into read-only-only — additionally lets an AI assistant *author* requirement content (create new requirements and edit unlocked ones) and, separately, perform an approval-type action once an org admin and a project manager/administrator have each explicitly enabled that for their own organisation/project. See [Write mode](#write-mode) below, and [docs/decisions.md](decisions.md)'s "MCP server write mode" and "AI approval via MCP" entries for the full design rationale, including why this is this project's deliberately-preferred way to let AI act on the system at all (rather than building a bespoke AI backend/model into the product itself).

## What it can do

Twenty-two read tools, always available:

| Tool | Purpose |
| --- | --- |
| `list_organizations` | Organisations the caller's account belongs to or administers |
| `list_projects` | Projects the caller has a role on, optionally filtered by organisation or a name/summary search |
| `get_project` | A single project's detail, including its short code |
| `get_record_by_code` | The record a qualified code names (`ACME-REQ-001`, or `ACME-PER-001` for a record the organisation owns): its type, id and project (none for an organisation-owned one), if the caller may see it |
| `list_permissions` | An organisation's full Fine-Grained Access Control permission-atom vocabulary (artefact types x levels, plus the fixed administrative permissions) |
| `list_custom_roles` | An organisation's custom roles (Fine-Grained Access Control) — each role's own definition, never who holds it |
| `get_custom_role` | A single custom role's own definition (name, description, scope, permission-atom set) |
| `get_record_list_report` | Every record of one type in a project as one table (code first): the Record list report, for `requirement`, `requirement_action` and every other type with a record list. Tags and project scope filters; personal-data columns left out under the organisation's policy |
| `list_report_layouts` | The custom report layouts a project can run (its own, a parent's and the organisation's, each with its origin) or an organisation's own |
| `get_report_layout` | A layout with its tree or one saved version (needs the layout-management permission) |
| `get_report_layout_variables` | Lists a layout's run-time variables (name, type, default, whether it takes a list, the options on offer). Any member who can run the layout; no layout-management permission |
| `export_report_file` | Exports chosen layouts and packs as one base64 `.zip` report file (current published version, or all with `include_history`; a pack brings its layouts, pictures and saved sets; no author emails). Needs the layout-management right for the scope |
| `run_custom_report` | Runs a layout (with values for its run-time `variables`) and returns the report as data: one project (optionally with child projects), or an organisation layout once per project the caller can read (optionally limited with `project_ids`). Only what the caller can read; unseen records are counted in `notes`. Every run is recorded for provenance |
| `list_report_widgets` | The report components (a table, the headline figures, the notes) a layout can embed as a `[[widget.<module>.<report>.<part> name=value]]` line, with the report's parameters (needs the layout-management permission) |
| `parse_report_layout_text` / `format_report_layout_text` | Convert a layout between its text view and its tree, with positioned errors; store nothing |
| `list_report_snippets` / `apply_report_snippet` | List the report snippets a layout can insert (cover page, logo at the top right, record images, document control, approvals, landscape table section) with their parameters, and return a tree you hold with one inserted at a chosen list and index; store nothing, so save the result as a new layout version (need the layout-management right) |
| `list_saved_report_snippets` / `get_saved_report_snippet` / `check_report_snippet` | List the snippets authors have saved for a scope (hidden ones flagged), read one with its blocks, and check what saving a run of blocks of a tree you hold would store (page styles and variables carried) or why not; store nothing (need the layout-management right) |
| `list_report_packs` / `get_report_pack_form` | Report packs (several reports downloaded together as one zip) a project can run or an organisation owns, and a pack's run form: its variables and saved sets with the values the project would use |
| `preview_report_pack` | How many records each report in a pack would include for the chosen values (and which reports are not available and why); stores and produces nothing |
| `get_report_run` | One of the caller's own background runs (a custom report or a pack): status, file name, expiry, a fixed error sentence |
| `list_requirements` | One page of requirement summaries in a project (`total`, `has_more`, `limit` up to 200, `offset`; `detail` returns full records), with the same filters the UI's filter panel offers (status, component, category, keyword, tags, or a name/code search) |
| `get_requirement` | A single requirement's full current detail |
| `get_requirement_history` | A requirement's full version history — every prior state, who changed it, and why (C-A-09) |
| `get_artefact_link_graph` | What an artefact is linked to, out to three hops, with each link's direction (upstream / downstream / related) for impact analysis; reports hidden and truncated results rather than hiding them |
| `list_artefact_link_types` | The link types usable from an artefact, with direction, wording and the kinds of record each can reach — the starting point for linking. With `other_project_id` (a parent or child project) only the types whose nesting scope allows that pairing |
| `list_link_candidate_projects` | The projects a link from this project may reach: itself, parent projects and child projects the caller can open (siblings and unrelated projects never appear) |
| `search_artefact_link_candidates` | Finds the record to link to (the `other_id` for `create_artefact_link`): a short search across every record type a usable link type reaches (two characters or more), or within one type, optionally narrowed by browse choices |
| `list_artefact_link_browse` | The next browse level of a record type (a compliance clause: standard, then version, then requirement; a requirement: component, then category; most types: a status or type), to narrow the search step by step |
| `get_record_expectations` | The links and fields a project expects of a record type, or what one record still lacks ([below](#what-a-project-expects-of-a-record)) |
| `list_components` / `list_categories` / `list_stages` | The project's components, categories (optionally one component's) and stages in display order, with the ids that `create_requirement` and `list_requirements` take; an empty `list_components` means the project has no structure yet |
| `list_tags` | The project's tag vocabulary with usage counts, and whether new tags are free or limited to the list |
| `get_artefact_tags` | The tags on one record of any type, whether the caller may change them, and the tags to choose from |
| `find_artefacts_by_tag` | Records of every type that carry some tags (any or all), limited to those the caller can open |
| `get_artefact_external_references` | One record's external references (system, key, link, note, role), whether the caller may change them, and the systems to choose from |
| `find_artefacts_by_external_reference` | The records of every type that carry an outside key (exact, optionally in one system or type), limited to those the caller can open |
| `search_records` | Records of every type (and projects) found by text: code, title and tags by default, more fields on request; scoped to all projects, one project or a module's unit such as a Compliance standard. Only what the caller can open; the first 500 matches |
| `list_change_requests` | Change requests in a project, optionally filtered by status |
| `get_change_request` | A single change request's full current detail, including the links it proposes (`proposed_links`) |
| `preview_change_request_links` | Which of a change request's proposed links would merge if approved now, each re-validated, with the reason for any that would not (project manager only) |
| `list_change_request_votes` | A change request's advisory stakeholder vote tally and individual votes (C-R-03) |
| `list_change_request_tasks` | Follow-up tasks tracked against a change request (C-R-02, C-R-04) |
| `list_change_request_comments` | The discussion thread on a change request |
| `list_requirement_comments` | The discussion thread on a requirement |
| `list_notifications` | The caller's own in-app notifications, optionally unread-only |
| `list_my_reviews_due` | Requirements assigned to the caller with a review date that has passed, across every project |
| `list_project_reviews_due` | Every requirement in a project with a review date that has passed, regardless of assigned reviewer |

Plus these write tools, only when [write mode](#write-mode) is enabled:

| Tool | Purpose |
| --- | --- |
| `create_requirement` | Creates a new requirement (always starts in "draft"), with its `links` if given; `additional_places` also places it in further components, each with an alias code |
| `update_requirement` | Edits an unlocked requirement's content — a partial update; cannot touch `status`; `additional_places` replaces its further places when given |
| `remove_requirement_alias` / `promote_requirement_alias` / `make_requirement_alias_independent` | Act on one further place of a requirement: retire its code (never reused, still resolves), swap it with the own place, or turn it into a new draft requirement that takes the alias code |
| `create_component` / `update_component` / `move_component` / `delete_component` | Structures a project: adds, renames or re-prefixes, reorders (to a `position`, or one place by `direction`) and deletes a component. Delete only when it has no categories and no placed records (409 otherwise). Needs the project manager role; the prefix is unique and forms the requirement code, and is optional on create (the server suggests one from the name, as the screen does) |
| `create_category` / `update_category` / `move_category` / `move_category_to_component` / `delete_category` | The same for a category under one component. `move_category_to_component` moves a category (with its requirements) under another component; existing codes do not change and later ones take the new component's prefix. `delete_category` takes no replacement: it succeeds only when no requirement and no placed record is in the category, checked by the server in the same step (409 with the counts otherwise), so move requirements first with `update_requirement` |
| `create_artefact_link` | Links an artefact to another record of the same project, or of a parent or child project (`other_project_id`), from either end — subject to the organisation's link restrictions, each link type's nesting scope and the caller's own permissions |
| `delete_artefact_link` | Removes a link touching an artefact (irreversible; links with a fixed meaning such as supersession are excluded) |
| `confirm_artefact_link` / `replace_artefact_link` / `request_artefact_link_change` | Resolves a link marked for review because an end was withdrawn or superseded: keeps it, points it at the current record, or asks the other end's owner to remove or confirm it (`action`, `reason`). `get_artefact_link_graph` shows `review` on each marked link and `review_count` |
| `set_artefact_tags` | Makes a record carry exactly the given tags (new names follow the project's free or restricted mode) |
| `add_artefact_tag` / `remove_artefact_tag` | Adds or removes one tag on a record, keeping the others |
| `add_artefact_external_reference` / `update_artefact_external_reference` / `remove_artefact_external_reference` | Adds, changes or removes one external reference on a record (a reference is not record content, so an approved requirement takes it) |
| `create_report_layout` / `save_report_layout_version` / `update_report_layout` / `delete_report_layout` | Author custom report layouts for a project or organisation (needs the layout-management permission; a save names the version it started from and is refused if someone saved since; delete is irreversible and also deletes the introduction, chapters and appendices written for the layout) |
| `run_report_pack` | Queues a report pack to be produced in the background as one zip, as the caller (every report keeps its own access gate); the requester is notified and downloads it in the app. Subject to the per-user limit on background runs |
| `copy_reports` | Copies report layouts, packs, folders and module-report settings from one project to another of the same organisation (needs the layout-management right in both). Previews by default (`dry_run`); never replaces, a taken name is renamed `Name (copy)` or skipped |
| `duplicate_report` | Duplicates one layout or pack as an editable basis for a new one, or starts a layout from a built-in starter (needs the layout-management right where the copy lands, and the organisation's for a copy up). Previews by default (`dry_run`); latest version only, a pack without its saved sets, project pictures cannot be copied up to the organisation |
| `import_report_file` | Imports a report file (from `export_report_file`, any organisation or installation) as the project's or organisation's own layouts and packs. Previews by default (`dry_run`); never replaces, a taken name is renamed `Name (copy)` or skipped; every layout is re-validated and every picture re-checked |
| `save_report_snippet` / `update_saved_report_snippet` / `delete_saved_report_snippet` / `set_saved_report_snippet_visibility` / `copy_saved_report_snippet` | Save a run of blocks of a layout tree as a snippet for a project or the organisation (page styles and variables carried; a selection that needs something outside it, or a project picture at organisation level, is refused), rename or re-describe, delete, hide or show an inherited one in a project, and copy one to a snippet of its own (need the layout-management right where it lands, and the organisation's for the organisation tier) |
| `approve_requirement` | Approves a draft or reviewed requirement — **only when AI approval is enabled** for the project and its organisation |
| `decide_change_request` | Approves or rejects a submitted change request — **only when AI approval is enabled** for the project and its organisation. `merge_link_ids` chooses which proposed links to create (omitted: every valid one; empty: none); a chosen link that is no longer valid fails the call with a conflict |
| `complete_requirement` | Marks an approved requirement completed — **only when AI approval is enabled** for the project and its organisation |

No tool, in any configuration, can vote, comment, or record a review outcome. See [Known limitations](#known-limitations) for what's deliberately still out of scope and why.

A backend module can also contribute its own tools here, prefixed with that module's key (e.g. `compliance_list_standards`) — see [Module-contributed tools](#module-contributed-tools) below. The Compliance module registers ten so far (all read-only), listed there.

## Write mode

On by default (`MCP_WRITES_ENABLED` unset or anything other than `false`/`0`/`no`/`off` — set it to `false` explicitly to opt a deployment back into read-only-only) — the bundled dev/test stack and the production `deployments/full/docker-compose.yml` both default it to `true`. When it's off, none of the write tools below exist at all: an MCP client's tool list never mentions them, rather than seeing them fail at call time.

**`create_requirement`/`update_requirement`: requirement content only, never workflow state.** `update_requirement` has no `status` parameter at all — there is no way to make it approve, complete, or otherwise transition a requirement through either tool, regardless of what the calling account's own role could do directly via the API. Attempting to edit an already-approved (locked) requirement is rejected with a clear error telling the caller a change request is needed instead.

**`approve_requirement`/`decide_change_request`/`complete_requirement`: approval-type actions, gated by an explicit organisation-and-project opt-in.** These previously didn't exist in any configuration — ReqTrackManager's approval workflow is only meaningful if every approval represents a real person taking accountability for that decision, so this was originally kept bright-line human-only, structurally, rather than relying on the backend's RBAC (which *would* correctly let a PM-privileged caller approve something through this server if a tool merely existed) to enforce a product policy it was never meant to express. That boundary has since been deliberately, narrowly reopened — see [docs/decisions.md](decisions.md)'s "AI approval via MCP" entry for the full reasoning — under a two-level opt-in that must **both** be true:

- The organisation's **Allow AI approval via MCP** setting (Org Admin → Security → Advanced settings), an org-admin-only toggle.
- The specific project's own **Allow AI approval via MCP for this project** setting (Project Admin → Overview), a project-manager/administrator-only toggle.

Both are off by default, and enabling either one requires the enabling user to explicitly acknowledge — via a dialog that blocks confirmation until an acknowledgment checkbox is checked — that an AI-made approval isn't necessarily a deliberate, in-the-moment human decision and may weaken the accountability the approval workflow is meant to represent. If either flag is off, calling any of these three tools fails with a clear "AI approval is not enabled for this project and its organisation" error, even if the calling account's own role would normally allow the action directly through the UI — a plain UI/API call is entirely unaffected by these two flags either way, in every case.

Every approval/decision/completion performed through one of these three tools is visibly marked **"via MCP"**: it shows up as "(via MCP)" wherever that requirement's or change request's activity is displayed (its Activity tab, the project-wide history page), and `approve_requirement` specifically records the change note "Approved via MCP." (followed by its optional `comment`, if given) directly in the requirement's Version History table.

**Still exactly the same pass-through authentication and authorization as every read tool** (see [Authentication model](#authentication-model) below) — write mode doesn't add a second permission model. The caller's own account still needs a requirement-editing project role (stakeholder, administrator, or manager) for `create_requirement`/`update_requirement`, and the project-manager role for the three approval-type tools, exactly as the UI would require.

**What's still not exposed, in any configuration** — a deliberately narrow set, not an oversight: submitting a change request, voting, commenting, recording a review outcome, archiving/deleting, and uploading attachments. All read-only-adjacent for now (each already has a read tool where relevant); a natural, larger follow-up if any of them is wanted later — see [Known limitations](#known-limitations).

## Default organisation/project scope

Two optional, non-sensitive HTTP headers on the MCP connection — `X-Default-Organization-Id` / `X-Default-Project-Id` — let a client permanently scoped to one organisation or project (e.g. a deployment dedicated to a single team) omit `organization_id`/`project_id` from every tool call. When a tool call doesn't name one explicitly, the configured default is used instead; if neither is given, the tool fails with a clear error telling you to pass one explicitly or configure a default. Set them the same way you set `Authorization` — as headers in your MCP client's configuration (see the client setup sections below).

## Toolsets

Every connected AI loads every tool definition it is offered, which costs tokens on each session, can exceed a client's tool-count limit and makes tool choice harder. A connection can ask for the toolsets it needs: the `X-Reqtrack-Toolsets` header (a comma-separated list) or, for a client that cannot set headers, the `toolsets` option on the address (`/mcp?toolsets=requirements,changes`). The header wins when both are given. With neither, every tool the caller may use is listed, as before.

```mermaid
flowchart LR
    R["tools/list or tools/call<br/>(header or ?toolsets=)"] --> V{"Name known?"}
    V -- "no" --> E["Error listing the<br/>available toolsets"]
    V -- "yes" --> S["Keep: selected toolsets<br/>+ always-on lookups"]
    S --> M{"Default scope set and<br/>module off there?"}
    M -- "yes" --> H["Omit that module's tools"]
    M -- "no" --> L["Listed (list) or run (call)"]
    H --> L
```

| Toolset | Holds |
| --- | --- |
| `projects` | Organisations, projects, the caller, people lookups and project configuration. Always included once any toolset is chosen. |
| `requirements` | Requirements with their components, categories, types, tags, links, external references, comments and history; record search; reviews due; notifications; organisation resources |
| `changes` | Change requests with their comments, tasks and votes |
| `reports` | Report layouts, packs and snippets; running and exporting reports |
| `stages` | Project stages |
| `access` | Permissions and custom roles |
| `records`, `record_parts`, `module_settings`, `module_reports` | The generic tools (see [Generic record tools](#generic-record-tools) and [Generic family tools](#generic-family-tools)). Included whenever a module toolset is selected, not with core toolsets alone |
| a module's key (for example `decisions`) | Every tool of that module |

`all`, an empty value or no setting selects everything. A name that is not a toolset is an error that lists the valid names (so a misspelling does not silently hide tools); module names are checked once the server has read the module list. Names ignore case and surrounding spaces.

- **Visibility only.** Filtering shortens the list and refuses a call to a tool outside the selection; the backend's authorisation is unchanged, so it is never a protection. A person who needs a tool outside the selection adds its toolset to the connection.
- **Modules that are off.** When the connection sets `X-Default-Project-Id` (else `X-Default-Organization-Id`), the tools of a module that is off there are omitted, whether or not a selection is made. If the module state cannot be read, nothing is hidden.
- **Concurrent sessions.** The selection is read from each request and kept in no shared state, so two connections with different selections do not affect each other. The module state is cached for 60 seconds per default scope and per caller.
- **Choosing.** Start with a preset for the work (below) and add toolsets for anything else. A reverse proxy forwards the headers unchanged (they contain no underscore).

### Presets and the tool cap

A **preset** names the toolsets for one kind of work, chosen with the `X-Reqtrack-Preset` header or the `preset` option on the address (`/mcp?preset=governance`). It adds to any toolsets named beside it. Every preset lists at most **128 tools**, the cap of the strictest common client (VS Code and GitHub Copilot stop at 128); `backend/tests/test_mcp_record_types.py` fails when a preset grows past it.

| Preset | Selects | Tools | Tokens (estimate) |
| --- | --- | --- | --- |
| `requirements` | `requirements`, `changes`, `stages`, `actions` | 91 | 24,095 |
| `reporting` | `requirements`, `reports` | 102 | 29,299 |
| `governance` | `traceability`, `decisions`, `access` | 56 | 14,238 |
| `compliance` | `compliance` | 95 | 22,076 |
| `strategy` | `context_strategy`, `decisions` | 37 | 10,092 |
| `risk` | `risk_management`, `decisions` | 34 | 9,419 |
| `stakeholders` | `stakeholders` | 42 | 10,681 |
| `feedback` | `product_feedback`, `requirements` | 104 | 29,690 |
| `architecture` | `architecture` | 48 | 12,432 |
| `workflows` | `workflow_capture` | 48 | 12,254 |

A client that stops at a tool count can **declare its cap** with the `X-Reqtrack-Tool-Cap` header or the `tool_cap` option (`/mcp?tool_cap=128`). A tool list longer than the cap is refused with an error that names the cap, the count and the presets, instead of the client dropping tools without saying which. A value that is not a positive whole number is ignored.

```mermaid
flowchart LR
    R["tools/list"] --> S["Selection:<br/>toolsets + preset"]
    S --> V["Visible tools<br/>(modules on, selection,<br/>always-on, records)"]
    V --> C{"Cap declared and<br/>count above it?"}
    C -- "yes" --> E["Error naming the cap,<br/>the count and the presets"]
    C -- "no" --> L["Tool list"]
```

### Measured tool counts

`mcp-server/scripts/measure_toolsets.py` registers the tools exactly as a connection sees them (write mode on, the largest list) and prints the table below. The size is an estimate: the characters of each tool's name, description and input schema divided by four. It compares toolsets with each other and a list with a client's budget; it is not any one model's tokenizer count. Measured 2026-12-29 on this branch.

| Toolset | Tools | Tokens (estimate) | Tools a family covers | Tokens of those |
| --- | --- | --- | --- | --- |
| `access` | 3 | 603 | 0 | 0 |
| `actions` | 3 | 838 | 0 | 0 |
| `architecture` | 14 | 3,013 | 0 | 0 |
| `changes` | 7 | 1,214 | 0 | 0 |
| `compliance` | 61 | 12,657 | 0 | 0 |
| `context_strategy` | 3 | 673 | 0 | 0 |
| `module_reports` | 2 | 425 | 0 | 0 |
| `module_settings` | 8 | 2,474 | 0 | 0 |
| `product_feedback` | 8 | 2,385 | 0 | 0 |
| `projects` | 9 | 1,891 | 0 | 0 |
| `record_parts` | 5 | 1,673 | 0 | 0 |
| `records` | 10 | 2,956 | 0 | 0 |
| `reports` | 31 | 9,522 | 0 | 0 |
| `requirements` | 62 | 17,886 | 0 | 0 |
| `stages` | 10 | 2,266 | 0 | 0 |
| `stakeholders` | 8 | 1,262 | 0 | 0 |
| `traceability` | 19 | 4,216 | 0 | 0 |
| `workflow_capture` | 14 | 2,835 | 0 | 0 |
| **All toolsets** | 277 | 68,789 | 0 | 0 |

The typed tools that a generic family replaces (record, part, setting, vocabulary and report tools, including the stage and stage workflow tools) are retired: **the full list is 277 tools (about 69,000 tokens)**, down from 644 as first built. The list stays above 128 because module tools and hand-written tools stay typed, each for a stated reason, so a client with a cap still uses a preset. Every preset is within the cap, between 34 and 104 tools:

| Preset | Tools listed | Tokens (estimate) |
| --- | --- | --- |
| `requirements` | 91 | 24,095 |
| `reporting` | 102 | 29,299 |
| `governance` | 56 | 14,238 |
| `compliance` | 95 | 22,076 |
| `strategy` | 37 | 10,092 |
| `risk` | 34 | 9,419 |
| `stakeholders` | 42 | 10,681 |
| `feedback` | 104 | 29,690 |
| `architecture` | 48 | 12,432 |
| `workflows` | 48 | 12,254 |

`backend/tests/test_mcp_families.py` and `mcp-server/tests/test_toolsets.py` pin the classification: every tool is served by a family or is kept typed with a reason, and the count with every family retired is asserted.

## Generic record tools

Nine tools in the `records` toolset reach the records of every module, each taking `record_type`, so a module needs no tool of its own for the common verbs.

| Tool | Does |
| --- | --- |
| `list_record_types` | The record types the project's modules offer, what each is, its operations and its moves. A module that is off for the project is left out |
| `describe_record_type` | One type's fields for each operation and move, as JSON Schema (names, types, required, allowed values) |
| `list_records`, `get_record` | List a type's records (with the type's own filters) and read one |
| `create_record`, `update_record` | Create a record, with its links if given ([below](#what-a-project-expects-of-a-record)); edit one (a field left out keeps its value, `null` clears a field that accepts it). Write mode only |
| `transition_record` | Make one of the type's moves (`propose`, `activate`, `retire`, or `transition` with a target status). Write mode only |
| `list_record_comments`, `add_record_comment` | Read and add comments, through the type's own comment tool when it declares one, else the shared comment thread. A type whose comments are a module route declares the pair with `services.mcp_comment_tools.comment_tools` |

```mermaid
flowchart LR
    G["create_record<br/>(record_type, fields)"] --> M["Module manifest:<br/>record type to its typed tool"]
    M --> T["The typed tool's route,<br/>parameters and merge rule"]
    T --> B["Backend route:<br/>role, locks, approval gate,<br/>AI-approval opt-in, 'via MCP' mark"]
```

- **A declaration, not code.** A module declares `ModuleDefinition.mcp_record_types[type] = McpRecordType(...)`, naming the tools it already declares that list, read, create, edit and move the type's records. The backend verifies each declaration (the tools exist, use the right HTTP method and take the right identifiers) and publishes it at `GET /api/v1/system/modules/mcp-record-types`; `mcp-server` reads it with the tool manifest. A new type is reachable with no tool code. A test fails for a record type that declares neither this nor a reason in `no_mcp_record_type` (a part of another record that the typed tools address through two or three identifiers).
- **Nothing is widened.** A generic call runs the same route with the same parameters as the typed tool, so the caller's role, the record's locks, approval separation, the AI-approval gate and the "via MCP" mark apply unchanged. A move into an approved state needs the same project and organisation opt-in; a call without it is refused the same way.
- **Errors say what is accepted.** A field the operation does not take is refused with the names it does take, a move the type does not offer with the moves it offers, and a type that is not reachable with the types that are. Requirements, change requests and actions keep their own tools.
- **Retiring the typed tools.** `McpRecordType.retire_typed_tools` leaves a type's typed tools out of the published list (the generic tools still call them). It is set for every module type and the core action type, after fresh AI sessions completed create, edit, list, comment and move tasks with the generic tools alone.
- **Files** are not a generic tool: uploading is a multipart request that no MCP tool shape carries, and a module's file listing stays with the module.

## What a project expects of a record

A project's traceability rules and baseline policy ask for links and fields. The tools report them while the record is being written, when the source of the links is at hand.

```mermaid
flowchart LR
    A["get_record_expectations<br/>(record_type)"] -->|"expected links<br/>and fields"| C["create_record with links"]
    C --> O["Result: created_links<br/>and outstanding"]
    O -->|"a suitable record exists"| L["create_artefact_link"]
    L --> O
    O -->|"none exists"| R["Report the gap<br/>to the person"]
```

| Part | Behaviour |
| --- | --- |
| `get_record_expectations` | Without `record_id`: every link and field the record type may be asked for in the project. With it: only what that record still lacks. Each entry has its source (`rule` or `policy`), level (`blocking`, `warning`, `note`), what is refused while it is unmet, the record types that satisfy it and, for a link, the `link_type_id` and `direction` that `create_artefact_link` takes |
| `links` on `create_record` and `create_requirement` | Up to 25 links stored with the record in one transaction: the record and every link, or nothing. A refusal names the link and the reason. The result lists them as `created_links` |
| `outstanding` | Added to the result of `create_record`, `create_requirement`, `copy_record` and `create_artefact_link`: `next_step` (the calls that read the records to link, and the fields to fill in), then `total` and up to five unmet entries, Blocking first, with a pointer to `get_record_expectations` for the rest. Left out when nothing is outstanding. When it cannot be read, a note says that the record was stored; it never makes a create fail |

- **A reminder, never a refusal.** What a rule refuses (a status change, an approval, a baseline) is refused by the backend where it always was.
- **No invented links.** The server instructions, the tool descriptions, `outstanding` and the agent skill all tell the assistant to search for the related records first, to link only a record that relates, and to report a gap when the search finds none. A link made to satisfy a rule makes coverage read as complete when it is not.
- **Nothing is widened.** Each link passes the checks of a link made on its own (`edit` rights, link type restrictions, nesting scope, limits, tenant) and records its own audit event.

## Generic family tools

Beside the record tools, four more families reach what a module declares, so a module needs no tool of its own for these shapes. Each lives in its own toolset that comes with any module toolset.

| Family | Tools | Toolset | Shape |
| --- | --- | --- | --- |
| Parts | `list_record_parts`, `get_record_part`, `create_record_part`, `update_record_part`, `delete_record_part` | `record_parts` | `record_type`, `part`, the parent `record_id`, `part_id`, `fields`. The rows a record owns (a workflow's lanes and steps, a risk's versions); `part_id` on create links an existing record (an action to a requirement) |
| Settings | `list_settings`, `get_setting`, `update_setting` | `module_settings` | `setting`, `target` for a setting that belongs to a record, `fields` (a path value the route needs, such as a kind, is a field) |
| Vocabularies | `list_vocabularies`, `list_vocabulary_entries`, `create_vocabulary_entry`, `update_vocabulary_entry`, `delete_vocabulary_entry` | `module_settings` | `vocabulary`, `entry_id`, `change` where more than one kind of change exists, `fields`. Deleting an organisation default in a project hides it |
| Reports | `list_reports`, `run_report` | `module_reports` | `report` key and `parameters` from the report's own schema |

`find_tools` (in `projects`, always listed) searches the tools on the connection by name and description, and the parts, settings, vocabularies and reports by key, label and summary, and returns the matches (a tool with its input schema; a member with the generic `tools` and `arguments` that reach it), so a client with a long list or a retired typed tool can find the call. `list_record_types` gives each part with its summary and operations, and `describe_record_type` lists the identifiers each part operation needs.

```mermaid
flowchart LR
    D["Module declaration:<br/>parts, settings,<br/>vocabularies, reports"] --> V["Backend verifies it<br/>against the typed tools"]
    V --> F["GET /modules/mcp-families"]
    F --> G["Generic tool<br/>(family, key, arguments)"]
    G --> T["The typed tool's route"]
    T --> B["Backend route:<br/>role, locks, approval gate,<br/>AI-approval opt-in, 'via MCP' mark"]
```

- **A declaration, not code.** A module sets `ModuleDefinition.mcp_settings`, `mcp_vocabularies`, parts on its `mcp_record_types` (`McpPart`, `with_mcp_parts`) and, for reports, its `ReportDefinition`s. Core tools declare theirs in `services/mcp_core_tools.py` (`CORE_MCP_FAMILIES`). Every tool a module or core declares is served by a family or listed in `mcp_kept_typed` with a reason; a test fails otherwise.
- **Identifiers.** A part has a parent identifier (shared by its list and create tools) and exactly one more identifier of its own on read, edit and delete; a part whose create links an existing record also takes that record's id (`part_id`) on create. A setting shares at most one identifier (`target`). A vocabulary has an owner identifier on list and create and an entry identifier on the rest. A shape with two or more record identifiers (a compliance standard's requirements) stays typed.
- **Nothing is widened.** A generic call runs the typed tool's route with the caller's own token: rights, locks, the AI-approval opt-in and the "via MCP" mark are unchanged, and a refusal reaches the caller as is. A name or value a family does not take is refused with the ones it does. An empty list is answered `[]`.
- **Retiring the typed tools.** `retire_typed_tools` on a record type, part, setting or vocabulary, and `ModuleDefinition.mcp_retire_report_tools` for reports, leave the covered typed tools out of the list; the generic tools still call them. A flag is set only after a fresh AI session completes the tasks with the generic tools alone. Set today: every module record type, part, report, setting and vocabulary, and the core action record type, its parts and the action types vocabulary. The stages and stage workflows vocabularies (create, replace, delete, move) are set too: a fresh AI session created, moved, replaced and deleted them with the generic tools alone.
- **No dead references.** A description or parameter text (including a retired tool's own, which `describe_record_type` shows) that names a retired tool (``Find it with `risk_management_list_risk_types` ``) is rewritten when the manifest is published to the generic call that replaces it (`point_to_generic_tools`); the generated module reference does the same for each module's guidance and lists the replaced tools by family. A test fails for a listed tool that still names a retired one.
- **Hand-written tools.** `mcp-server/toolsets.py` classifies each tool written in `server.py` as generic or kept typed with a reason (`HAND_WRITTEN_KEPT_TYPED`); `mcp-server/tests/test_toolsets.py` fails for a tool in neither.

## Module-contributed tools

Beyond the hand-written tools above, a backend module (plans/completed/compliance-module-plan.md Phase 4) can declare its own tools that this server registers automatically, without any module-specific code living in this file. See [docs/modules.md](modules.md#6-module-contributed-mcp-tools) for the full design writeup aimed at someone building a module; this section covers only what a deployment operator or an MCP client needs to know.

**Compliance (plans/completed/compliance-module-plan.md Phase 6, extended through Phase 22, then reversed to write-enabled 2026-09-22) is the first module to use this**, contributing 85 tools total: 21 read-only tools (the reports and the lists whose identifiers other tools take) plus 64 write tools added in the 2026-09-22 reversal — see [docs/decisions.md](decisions.md)'s "Compliance MCP write tools + generalized AI approval gate" entry for the full rationale for why this module's MCP surface, previously described here as "deliberately read-only," no longer is.

The 10 read-only tools:

| Tool | Purpose |
| --- | --- |
| `compliance_list_standards` | Lists an organisation's compliance standards |
| `compliance_get_standard_version` | Fetches a single version of a compliance standard |
| `compliance_list_requirements` | Lists the requirements defined in one version of a compliance standard |
| `compliance_get_project_status` | Gets a project's overall compliance status against each of its currently assigned, active standards |
| `compliance_list_non_compliant_requirements` | Lists every applicable, Non-Compliant requirement across a project's active standard assignments |
| `compliance_list_expiring_evidence` | Lists a project's non-archived supporting evidence that is approaching or has already passed its expiry date |
| `compliance_list_pending_approvals` | Lists every requirement currently awaiting formal approval/sign-off across a project's active standard assignments |
| `compliance_list_reviews_due` | Lists every scheduled compliance review (standard-level or project-level) currently due or overdue for a project |
| `compliance_list_requirement_mappings` | Lists the cross-standard/cross-version mapping links for one compliance requirement |
| `compliance_get_standard_version_diff` | Computes the added/removed/modified/replaced/re-mapped requirement diff between two versions of a standard |

The first three, plus both Phase 11 tools, take `organization_id` as a required parameter (`compliance_get_standard_version`/`compliance_list_requirements`/`compliance_list_requirement_mappings`/`compliance_get_standard_version_diff` also take `standard_id`/`version_id`, the latter two also a second version id and a `requirement_id` respectively) — Phase 4's scoping rule (see above): no implicit "current org," no cross-org aggregation. The five Phase 7/8/9/10 tools take `project_id` only, no `organization_id` at all — mirroring hand-written tools like `get_project(project_id)` — because they proxy to a *second*, project-scoped router the Compliance module registers (`get_project_router`, mounted at `/api/v1/projects/{project_id}/modules/compliance/...`) rather than its original org-scoped one; `build_mcp_tool_manifest` validates a tool's `path_template` against either of a module's two router prefixes, not just one.

**The 64 write tools (2026-09-22), by area** — each subject to `MCP_WRITES_ENABLED` and the calling account's own RBAC role exactly like any other write tool, per [Write mode](#write-mode) above (full param lists are in `backend/app/modules/compliance/module.py`'s `mcp_tools`, not repeated here):

| Area | Tools |
| --- | --- |
| Org settings | `compliance_update_org_settings` |
| Standards | `compliance_create_standard`, `compliance_update_standard`, `compliance_archive_standard`, `compliance_unarchive_standard`, `compliance_update_standard_applicability_default`, `compliance_create_standard_exclusion`, `compliance_remove_standard_exclusion` |
| Standard versions | `compliance_create_standard_version`, `compliance_update_standard_version`, `compliance_publish_standard_version`, `compliance_retire_standard_version` |
| Requirements / required actions | `compliance_create_requirement`, `compliance_update_requirement`, `compliance_clarify_requirement`, `compliance_delete_requirement`, `compliance_move_requirement`, `compliance_create_required_action`, `compliance_update_required_action`, `compliance_delete_required_action`, `compliance_move_required_action` |
| Action types / mapping relationship types | `compliance_create_action_type`, `compliance_move_action_type`, `compliance_rename_action_type`, `compliance_delete_action_type`, `compliance_create_mapping_relationship_type`, `compliance_move_mapping_relationship_type`, `compliance_update_mapping_relationship_type`, `compliance_delete_mapping_relationship_type` |
| Requirement mappings | `compliance_create_requirement_mapping`, `compliance_archive_requirement_mapping`, `compliance_unarchive_requirement_mapping` |
| Project compliance assignment | `compliance_admin_assign_standard_to_project` (org-scoped admin path), `compliance_assign_standard_to_project` (project-scoped self-service path — the default), `compliance_archive_project_compliance`, `compliance_unarchive_project_compliance`, `compliance_migrate_project_compliance_version` |
| Requirement assessment | `compliance_update_requirement_applicability`, `compliance_update_requirement_assessment`, `compliance_submit_requirement_for_approval` |
| Approval (gated — see below) | `compliance_approve_requirement`, `compliance_reject_requirement` |
| Required action assessments | `compliance_update_required_action_assessment`, `compliance_complete_required_action_assessment`, `compliance_uncomplete_required_action_assessment` |
| Evidence | `compliance_create_evidence`, `compliance_update_evidence`, `compliance_revalidate_evidence`, `compliance_link_evidence_to_requirement`, `compliance_unlink_evidence_from_requirement`, `compliance_link_evidence_to_action_assessment`, `compliance_unlink_evidence_from_action_assessment`, `compliance_link_evidence_file`, `compliance_unlink_evidence_file` |
| Reviews | `compliance_create_standard_review`, `compliance_update_standard_review`, `compliance_delete_standard_review`, `compliance_complete_standard_review`, `compliance_create_project_review`, `compliance_update_project_review`, `compliance_delete_project_review`, `compliance_complete_project_review`, `compliance_link_review_evidence`, `compliance_unlink_review_evidence` |

**Three things stay off the tool surface even now:**

1. **`compliance_approve_requirement`/`compliance_reject_requirement` are declared but gated** by the same generalized org+project `allow_ai_approvals` opt-in [Write mode](#write-mode) describes for `approve_requirement`/`decide_change_request`/`complete_requirement` above — calling either through MCP fails with the same "AI approval is not enabled..." error unless both flags are on, even though the tool itself now exists (the route no longer carries `APPROVAL_ACTION_ROUTE_EXTRA`; the gate moved from a hard manifest exclusion to a runtime check, giving it the same opt-in path core's three approval-type tools already have). `compliance_submit_requirement_for_approval` needs no such gate — it only queues a decision, it does not decide anything, mirroring `submit_change_request`, which was never gated either.
2. **Standard member/group role assignment** (`assign_standard_member_role`/`revoke_standard_member_role`/`assign_standard_group_role`/`revoke_standard_group_role`) has no MCP tool at all, before or after this reversal — these grant/revoke a standard-scoped RBAC role, which this codebase's MCP surface never exposes for any module, core included.
3. **`import_standard`/`upload_evidence_attachment`** (multipart file upload) have no MCP tool — this server's declarative module-tool proxy only ever sends a JSON body, with no mechanism for a file upload, the same constraint that already keeps every other file-upload endpoint off the MCP surface.

**Phase 10 also adds this module's first `scheduled_jobs`** — four APScheduler jobs (evidence-expiry, review due/overdue, required-action due/overdue, and compliance-target-date reminders), registered generically by `app.services.scheduler.start_scheduler` via `app.modules.registry.ModuleScheduledJob`. This is orthogonal to `mcp-server` entirely (it runs inside the backend container, not this server) — noted here only because it's the other half of Phase 10's "Scheduled Reviews + Notifications" work.

**Decision Management** (`docs/plans/module-04-decision-management-plan.md`) is the second module to use this mechanism, contributing seven read-only tools: `decisions_list_decision_types`, `decisions_list_decisions`, `decisions_get_decision`, `decisions_list_decision_relationships`, `decisions_list_decision_comments`, `decisions_list_decision_files`, `decisions_list_decision_templates` — see `backend/app/modules/decisions/module.py`'s `mcp_tools` for the full parameter list.

**As of 2026-09-22, two more, gated tools also exist** — `decisions_approve_decision`/`decisions_reject_decision` — the user's explicit follow-up ("Yes, apply the same treatment") extending Compliance's own reversal to this module's architecturally-identical `approve_decision_endpoint`/`reject_decision_endpoint` (`project_router.py`; see `docs/decisions.md`'s "Decision Management MCP approval gate" entry, following on from "Compliance MCP write tools + generalized AI approval gate"). Both are declared but gated by the same generalized org+project `allow_ai_approvals` opt-in [Write mode](#write-mode) describes for `approve_requirement`/`decide_change_request`/`complete_requirement`/`compliance_approve_requirement`/`compliance_reject_requirement` above — calling either through MCP fails with the same "AI approval is not enabled..." error unless both flags are on, even though the tool itself now exists (the route no longer carries `APPROVAL_ACTION_ROUTE_EXTRA`; the gate moved from a hard manifest exclusion to a runtime check). The authoring tools `decisions_create_decision`, `decisions_update_decision` (omitted fields keep their value), `decisions_propose_decision` and `decisions_submit_decision_for_review` are declared in `modules/decisions/mcp_tools.py`; none of them approves anything.

**Core tools declared through the manifest.** A core tool that proxies one core REST route is declared in `backend/app/services/mcp_core_tools.py` (`CORE_MCP_TOOLS`), not written in `server.py`. The backend verifies each against the application's own routes and serves it, unprefixed, in the same manifest as the module tools. Today: `get_current_user` (the caller's identifier, display name and handle in an organisation), `find_assignees` (the users, organisation groups and project groups a record of a project accepts as an owner, assignee or decision maker, found by name, handle or email address, with no email address in the result), `list_project_members` (members with their effective roles where the project's role visibility allows, and the project's groups with their members) and `list_organization_resources`.

**Reading a project's configuration.** `get_project_configuration` (`GET /projects/{id}/configuration`, `sections` a comma-separated list) returns the effective settings of a project in one call: general settings, parent project, modules, the caller's roles, components and categories, stages and workflows (with statuses), types and custom fields, lifecycles, approval separation, code prefixes, link types, scoring, terminology, tags and external systems, plus a section for each module that is on (`<module>.<section>`, declared through `ModuleDefinition.configuration_sections`). A section the caller may not read is named in `withheld` with the reason; `available` lists every section. It never returns a secret or an integration setting and changes nothing. See `docs/modules.md` §4l24.

**Stages, workflows and component statuses.** The `stages` toolset declares (in `backend/app/services/mcp_core_stage_tools.py`) tools to create, update, delete and preview stages (`get_stage_usage`), move a stage or a component's track to another status (`set_stage_status`, `set_component_stage_status`), manage project and organisation workflows, turn component statuses on, change a component's track and read or set the status schedule. Over MCP, a move that approves or completes (it enters a locked or a closed status, or leaves a locked one) needs the organisation's and the project's AI-approval opt-in, like the approval tools; the check is in the REST route, comes after the permission check and is recorded as `detail.via = "mcp"`. A create that names an existing stage, component or category answers 409.

```mermaid
flowchart LR
    T["set_stage_status /<br/>set_component_stage_status"] --> R["REST transition route"]
    R --> P{"Caller may move?"}
    P -- "no" --> F["403 (uniform)"]
    P -- "yes" --> G{"MCP channel and<br/>locked/closed move?"}
    G -- "no" --> M["Move"]
    G -- "yes" --> O{"Organisation and project<br/>opted in?"}
    O -- "no" --> F2["403 AI approval not enabled"]
    O -- "yes" --> M2["Move, audited via MCP"]
```

**Actions and ordering.** The `actions` toolset declares (in `backend/app/services/mcp_core_action_tools.py`) tools to list, create, rename, move and delete action types (served as the vocabulary `core.action_types`), to list actions, create, edit (merging, so an omitted argument keeps its value), complete, archive and restore an action, and link, unlink or create-and-link it to a requirement. `move_requirement` (requirements toolset) reorders a requirement in its list and the `move` change of the vocabulary `core.stages` (`POST /projects/{id}/stages/{stage_id}/move`) reorders the stages, by `direction` or by an idempotent 1-based `position`. Each tool proxies one route, so its role, lock and open-stage rules apply unchanged.

**Every required identifier can be found.** A tool's required `*_id` parameter (other than the organisation and project) names, in its description, a tool that lists it. A module declares it through `ModuleDefinition.mcp_id_sources` (or follows the `list_<records>` naming), and the manifest appends "Find it with `<tool>`." `backend/tests/test_mcp_id_discovery.py` and `mcp-server/tests/test_id_discovery.py` fail otherwise.

**The other module tool sets** (Decision Management, Context & Strategy, Stakeholders & Personas, Risk Management, Traceability & Governance, Product Feedback and System Architecture, which also reads and edits elements, ports, connections and state machine diagrams) are not itemised here, because a hand-kept list and its counts drift. The authoritative, generated list is the agent skill's `module-tools.md` (see [Agent skill](#agent-skill)).

**Traceability & Governance (Phase 6)** contributes 29 tools (60 with the later additions; two read what projects may define for themselves, `traceability_get_project_definition_control` and `traceability_get_project_definition_status`, and none changes it): governance health (`traceability_get_governance_health`, `_refresh_governance_health` and the health settings), a project's profile choice and approval, review and baseline policy with a baseline-check preview, and the organisation's profiles with their lifecycle, approval, review and baseline policy and health default. Two more list and create the profiles a project owns (`traceability_list_project_owned_governance_profiles`, `traceability_create_project_governance_profile`), which the profile tools then manage, and four export a policy file or preview importing one (`traceability_export_governance_policy_file`, `traceability_preview_governance_policy_import` and the two project versions; an export can be limited to policy kinds with `kind`, and a project's to every row in effect with `scope=in_effect`; the readable summary is the report tool `traceability_get_governance_policy_report`; applying an import stays a person's act) and four more do the same for the whole module setup file (`traceability_export_governance_setup_file`, `traceability_preview_governance_setup_import` and the two project versions). Writes need `MCP_WRITES_ENABLED` and the caller's own `manage_project_governance` or `manage_org_governance` right. No tool approves, rejects or finalises a baseline, and none deletes a profile or adds or removes an exemption (each lifts a control an organisation enforces, so it stays a person's act in the application). A profile's [required groups](modules.md#4l18-groups-a-module-requires-of-projects) are read only (`traceability_list_profile_required_groups`), and any tool call that would grant or withdraw access through them is refused.

**What a call returns and changes** (every tool, hand-written or declared by a module):

- A success with no body (a delete answers 204) returns `{"success": true}`, never a parse error.
- An empty list returns `[]` and an absent value `null`, as text, so a client that reads only the text still sees a result.
- An argument left out means unchanged. A module update tool that would otherwise reset it reads the record and sends its current values for the arguments left out (`merge`); one that sets every stored value says "Replaces the stored values" in its description (`replaces`). Both are declared in `McpToolDefinition` ([docs/modules.md](modules.md#6-module-contributed-mcp-tools)).
- A field is cleared by an explicit `null`: on a module tool, a `nullable` parameter; on `update_requirement`, `review_date`, `review_lead_days`, `reviewer` and `type_id`.

**How it works, briefly:** the backend's `GET /api/v1/system/modules/mcp-tools` (normal bearer-token authentication, no exemption) returns a manifest of every currently-registered module tool, already mechanically verified on the backend side — the registered tool name is always prefixed with its declaring module's key (e.g. `compliance_list_standards`), `mutates` is derived from HTTP method rather than declared by the module, and any tool that would resolve to an approval/decision-type action is excluded from the manifest entirely, the same "approval stays human-only" principle [Write mode](#write-mode) above already applies to this server's own hand-written tools. This server fetches that manifest **lazily and authenticated** — never at an unauthenticated boot-time call — using whichever connecting session's own already-presented token first triggers a refresh within a cache window (`MODULE_TOOLS_REFRESH_SECONDS`, default 600 seconds / 10 minutes); the result is cached in-process and reused across every session until the next refresh. A property type that is not JSON Schema (`uuid`, `date`, `datetime`) is offered as a formatted string, a body parameter that accepts `null` (declared by the module or stated by the route's request model) is offered `null`, which is sent to clear a field or follow an ancestor, and a closed vocabulary or an array's element shape is offered as `enum` or `items` from the same model. Every tool's schema is closed (`additionalProperties: false`); an argument the schema does not name is refused with an error naming the accepted ones, never dropped. Each declarative tool is a plain proxy call through the same `_call_backend` helper every hand-written tool above uses — no module's own code ever runs inside this process.

**A mutating module tool is only registered when `MCP_WRITES_ENABLED=true`** — the same gate this server's own `create_requirement`/`update_requirement` already use, applied generically rather than per-tool.

**Nothing to configure for the common case.** For a deployment with no module registered at all, the manifest is simply an empty list and this section has no visible effect. Once a module with tools is registered and enabled for at least one organisation — Compliance, described above, already is — its tools appear in this server's tool list automatically, within one refresh window (or immediately after this server restarts). `MODULE_TOOLS_REFRESH_SECONDS` is the only new environment variable this mechanism adds, and only needs changing if the default 10-minute cache window is too slow or too chatty for a given deployment.

## Agent skill

AI clients use this server better with workflow guidance than with the raw tool list alone. `mcp-server/skill/reqtrack-mcp/` is a [Claude Code skill](https://docs.claude.com/en/docs/claude-code/skills) (`SKILL.md` plus `references/`) covering tool order, scope parameters, write-mode and AI-approval gating, and treating tool output as untrusted data. Each module also contributes its own "how to use these tools" section (`ModuleDefinition.mcp_guidance`, a `mcp_guidance.md` file in the module).

```mermaid
flowchart LR
    S["skill/reqtrack-mcp/SKILL.md<br/>(hand-written)"] --> Z["scripts/build_skill_zip.py"]
    C["references/core-tools.md<br/>(generated: mcp-server/scripts/generate_skill_reference.py)"] --> Z
    M["backend/mcp_skill_reference/module-tools.md<br/>(generated: backend/scripts/generate_mcp_module_tools_reference.py)"] --> Z
    G["each module's mcp_guidance.md"] --> M
    Z --> D["docs site downloads:<br/>reqtrack-mcp-skill.zip + reqtrack-mcp-instructions.md"]
```

**Drift is test-enforced.** Tools also appear implicitly (every module report becomes a tool), so a "remember to update the skill" rule alone would rot. `mcp-server/tests/test_skill.py` fails when a core tool is missing from SKILL.md or `core-tools.md` is stale; `backend/tests/test_mcp_skill_reference.py` fails when `module-tools.md` is stale or a module with tools has no `mcp_guidance`. After adding or changing any tool, run both generators (`python scripts/generate_skill_reference.py` in `mcp-server/`, `python scripts/generate_mcp_module_tools_reference.py` in `backend/`) and update SKILL.md or the module's `mcp_guidance.md` for any new workflow.

The zip is built, not committed (`docs/website/static/downloads/` is gitignored): the docs CI job runs `python mcp-server/scripts/build_skill_zip.py` before the site build. To see the download link work in the local `docs` preview container, run that command once before `docker compose up --build docs`.

## Authentication model

**This server holds no credentials of its own and performs no authorization itself.** Every tool call requires the *caller* to present their own ReqTrackManager access token — either the JWT a normal login issues, or a Personal access token (see [Getting a token](#getting-a-token)) — as an `Authorization: Bearer <token>` HTTP header on the MCP connection. The server does nothing more than relay that exact header to the backend API on every request it makes on the caller's behalf, entirely format-agnostic about which kind of token it's forwarding; the backend's own existing, already-tested RBAC (plus, for a PAT, its own organisation-scope restriction) does 100% of the access-control work.

This was a deliberate choice over the alternative (the MCP server logging in once as a fixed "integration" service account): a shared service account would mean every user of this MCP server sees whatever that one account can see — the opposite of this project's per-user, per-project access model, and a much larger blast radius if that one credential ever leaked. With pass-through auth, an AI assistant using this server can never see anything the person configuring it couldn't already see themselves through the normal UI or API. There is no second permission model to design, audit, or get wrong.

Concretely, this means:

- **No Authorization header at all** → the tool call fails immediately with a clear message telling you to configure one. It never silently returns an empty result.
- **An expired or otherwise-invalid token** → the backend's own 401 is surfaced as a clear tool error. Native-login access tokens are short-lived (12 hours by default — `ACCESS_TOKEN_EXPIRE_MINUTES`) and there is currently no longer-lived "API token" concept in ReqTrackManager, so a token used here needs periodic refreshing the same way a browser session would. See each client's setup section below for how to make that less painful — Claude Code in particular can refresh it automatically.
- **A valid token for an account with no access to a given org/project/requirement** → the backend's own 403 (or 404, for something that doesn't exist) is surfaced exactly as calling the REST API directly would produce.

### Getting a token

**The recommended way — a Personal access token.** In the app itself, go to **Preferences → Personal access tokens**, give it a name, pick which organisation(s) it should be able to reach, and create it. Unlike a normal login session (12 hours by default), a PAT lives as long as its scoped organisation(s) allow — up to 90 days by default, or whatever an org admin has configured — so an MCP client configured with one keeps working for weeks without needing reconfiguring. Paste the resulting `rtm_pat_...` token into any of the client configs below exactly where a session token would go; `mcp-server` doesn't need to know or care which kind of token it's forwarding. See [docs/decisions.md](decisions.md)'s "Personal access tokens" section for the full design (scoping, revocation, and how its expiry is computed), and your org admin if you need a token to live longer than the current cap allows.

A token is shown exactly once, at creation — copy it immediately. You (or an org/server admin, for incident response) can revoke it at any time from the same Preferences page; revocation takes effect on the token's very next use, not after some delay.

**For an unattended agent — a service user's token.** A token created under a person's account stops working when that person leaves, and everything the agent does is recorded under their name. An organisation administrator can instead create a **service user** (organisation settings → Users → Add user → New service user: no password, no sign-in, tied to that organisation; also called a service account) and issue its token from its row's actions menu (**Issue token**). Paste the `rtm_pat_...` value exactly as above; no `mcp-server` change is needed. The service user needs roles on the projects the agent works with (granted like any member's), its token is limited to its own organisation and can be narrowed to projects, and the agent's actions are recorded under the service user's name. See [decisions.md](decisions.md)'s "Phase 21: service users" section.

**The quick way — the server's own `/login` page**, if you just need something working right now. Visit `http://localhost:8100/login` (or wherever `mcp-server` is deployed) in a browser. It's a plain HTML sign-in form served by `mcp-server` itself — no separate service, nothing to install. Enter your ReqTrackManager email and password (and a TOTP code afterward, if your account has 2FA enabled); the page relays those credentials to the backend's own `POST /api/v1/auth/login` (and `/api/v1/auth/2fa/verify` for the 2FA step) on your behalf, one time, then uses the session that sign-in produced to create a **personal access token** for all of your organisations, discards the session, and shows you that token (with its expiry date) plus ready-to-paste config snippets for Claude Code and VS Code. The session token itself is never shown: it could change your password and two-factor settings, which an MCP client never needs. If your account belongs to no organisation, or your organisation does not allow tokens, the page says so and shows no token.

A few things worth knowing about this page:

- It never authenticates as its own account — it's a convenience wrapper around the same login endpoint you'd otherwise call directly, not a new credential store or a new auth mechanism. Everything in [Authentication model](#authentication-model) above still applies.
- Your password is sent once, server-side, straight through to the backend's login endpoint, and is never written to a log, a file, or anywhere else.
- The token is only ever shown in the page's response body — never in a URL — and the response is sent with `Cache-Control: no-store` so it isn't cached anywhere along the way.

**SSO accounts**: if your organisation has SSO enabled, visit `http://localhost:8100/login?org=<your-org-slug>` instead (ask your admin for the slug, same as you would for the app's own org-branded `/login/{slug}` page). This shows a "Sign in with SSO" button that redirects through your identity provider's real login page — if your browser already has an active session there, it comes straight back with a token, no form to fill in at all (the same "already logged in → it just works" experience as tools like VS Code's Azure DevOps MCP server). This reuses ReqTrackManager's existing OIDC login flow (`docs/decisions.md`'s "MCP server: expanded tool set..." section has the full design writeup, including why this doesn't require a custom OAuth authorization server) — landing on `/login/oidc/complete` instead of the main app once you're back.

**The manual way — call the login endpoint directly**, useful for scripting or automation:

```bash
curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"you@example.com","password":"your-password"}'
```

This returns `{"access_token": "...", ...}` for an account without 2FA. An account with 2FA enabled instead returns a short-lived challenge token that must be exchanged via `POST /api/v1/auth/2fa/verify` with a current TOTP code — fine for a one-off manual token, but not something a non-interactive script (like the `headersHelper` below) can complete on its own; use a 2FA-disabled account for automated setups.

Consider creating a dedicated account for AI-assistant use rather than reusing a real person's login — its access is scoped by whatever real ReqTrackManager role you give it, same as any other account (a project-`stakeholder`-only account, for instance, can only ever retrieve that project's requirements through this server).

## Running it

Part of both Compose stacks already — no extra step beyond the normal `docker compose up`:

```bash
cd tests/container && docker compose up -d --build   # dev/test; also available in the root deployments/full/docker-compose.yml
```

It listens on `:8100` (IPv4 and IPv6; published on the loopback address of the host by the production Compose files, see [Deploying it for remote clients](#deploying-it-for-remote-clients-copilot-studio-etc)), with the MCP endpoint at `http://localhost:8100/mcp` and a plain liveness check at `http://localhost:8100/health`. `REQTRACK_API_URL` (default `http://backend:8000`, the Compose-internal address) points it at the backend.

## Setting up Claude Code

**Quick, static token** (simplest; you'll need to re-run this when the token expires):

```bash
claude mcp add --transport http reqtrackmanager http://localhost:8100/mcp \
  --header "Authorization: Bearer <your-access-token>"
```

Add `--header "X-Default-Project-Id: <uuid>"` (and/or `X-Default-Organization-Id`) alongside it if this connection should always default to one project/organisation — see [Default organisation/project scope](#default-organisationproject-scope) above.

Or in `.mcp.json` directly, with environment-variable expansion so the token isn't committed to the repo:

```json
{
  "mcpServers": {
    "reqtrackmanager": {
      "type": "http",
      "url": "http://localhost:8100/mcp",
      "headers": {
        "Authorization": "Bearer ${REQTRACK_TOKEN}",
        "X-Default-Project-Id": "${REQTRACK_DEFAULT_PROJECT_ID}"
      }
    }
  }
}
```

(Omit `X-Default-Project-Id`/`X-Default-Organization-Id` entirely if you don't want a default scope — they're optional.)

**Self-refreshing token (recommended for anything longer than a quick test)**: Claude Code supports a `headersHelper` — a command it runs fresh on every connection and reconnect, and automatically re-runs (retrying the failed call once) if a tool call comes back 401/403. `mcp-server/scripts/get_auth_header.sh` is written exactly for this: it logs in and prints the header JSON `headersHelper` expects.

```json
{
  "mcpServers": {
    "reqtrackmanager": {
      "type": "http",
      "url": "http://localhost:8100/mcp",
      "headersHelper": "REQTRACK_URL=http://localhost:8000 REQTRACK_EMAIL=you@example.com REQTRACK_PASSWORD=your-password mcp-server/scripts/get_auth_header.sh"
    }
  }
}
```

(Requires a native, 2FA-disabled account — see the script's own docstring.) Check `claude mcp list` afterward; it reports `✔ Connected`, `! Needs authentication`, or `✘ Failed to connect` per server.

`headers` and `headersHelper` can coexist on the same server entry (static headers apply first; anything the helper returns for the same name overrides them) — add a `"headers"` block with `X-Default-Project-Id`/`X-Default-Organization-Id` alongside `"headersHelper"` if you want a default scope with this self-refreshing setup too.

## Setting up VS Code (GitHub Copilot Chat)

VS Code's MCP support uses `.vscode/mcp.json` with an `inputs` array so the token is prompted for once and stored securely, rather than committed to the file:

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "reqtrack-token",
      "description": "ReqTrackManager access token (from POST /api/v1/auth/login)",
      "password": true
    }
  ],
  "servers": {
    "reqtrackmanager": {
      "type": "http",
      "url": "http://localhost:8100/mcp",
      "headers": {
        "Authorization": "Bearer ${input:reqtrack-token}",
        "X-Default-Project-Id": "<uuid, optional>"
      }
    }
  }
}
```

Open the Command Palette → **MCP: Add Server** → **HTTP** as an alternative to hand-writing the file, then paste the URL and let VS Code walk you through the input prompt. Click **Start** at the top of `mcp.json` to connect. There's no `headersHelper` equivalent in VS Code today, so a token configured this way needs manually re-entering (Command Palette → **MCP: Add Server** again, or clear the stored input) once it expires. `X-Default-Project-Id`/`X-Default-Organization-Id` are optional (see [Default organisation/project scope](#default-organisationproject-scope) above) — add them as plain static entries in the same `"headers"` object; drop the line entirely if you don't want a default scope.

VS Code and GitHub Copilot stop at 128 tools, and the full list is above 600, so give the connection a preset for the work: add `"X-Reqtrack-Preset": "governance"` to `"headers"` (or end the address with `?preset=governance`; the presets are in [Presets and the tool cap](#presets-and-the-tool-cap)). Add `"X-Reqtrack-Tool-Cap": "128"` as well and a list that is still too long is refused with an error that names the cap and the presets, instead of tools disappearing without a message.

## Setting up Microsoft Copilot Studio

Copilot Studio's native MCP wizard supports header-based API-key authentication directly, which lines up with this server's pass-through design:

1. In your agent, go to **Tools → Add a tool → New tool → Model Context Protocol**.
2. **Server URL**: the publicly-reachable MCP endpoint — see [Deploying it for remote clients](#deploying-it-for-remote-clients-copilot-studio-etc) below, since `localhost` won't be reachable from Copilot Studio's own infrastructure.
3. **Authentication type**: **API key**.
4. **Type**: **Header**.
5. **Header name**: `Authorization`.
6. **Value**: `Bearer <your-access-token>` — type the literal word `Bearer` followed by the token; Copilot Studio sends whatever you enter here as the header's raw value, it doesn't add the scheme prefix for you.
7. **Create**, then **Add to agent**.

Because Copilot Studio's connection is configured once per connector rather than refreshed per-session the way Claude Code's `headersHelper` can, use a Personal access token here rather than a 12-hour session token — see [Getting a token](#getting-a-token) above.

The wizard above only configures one header (the `Authorization` API key), so it has no dedicated slot for the optional `X-Default-Organization-Id`/`X-Default-Project-Id` headers described in [Default organisation/project scope](#default-organisationproject-scope) — if your Copilot Studio setup supports adding further custom headers to an MCP connector beyond this wizard's single API-key field, add them there the same way; otherwise, have the assistant pass `project_id`/`organization_id` explicitly on each tool call instead.

## Generic / other MCP clients

Any MCP client that supports the Streamable HTTP transport (the current, non-deprecated transport — SSE is legacy) can use this server with just two things:

- **URL**: `http://<host>:8100/mcp` (or wherever it's deployed/proxied).
- **Header**: `Authorization: Bearer <a ReqTrackManager access token>`.
- **Optional headers**: `X-Default-Organization-Id`/`X-Default-Project-Id` — see [Default organisation/project scope](#default-organisationproject-scope) above, useful if this client is only ever going to talk to one project/organisation.

No OAuth flow, no client registration, no server-specific SDK — it's a standard MCP server over plain HTTP with one required header (plus the two optional ones above). See the [MCP specification](https://modelcontextprotocol.io/specification) for the wire protocol itself.

## Deploying it for remote clients (Copilot Studio, etc.)

A cloud service like Copilot Studio needs a publicly reachable HTTPS address, not `localhost`. A reverse proxy terminates TLS and forwards to the server; the same proxy pattern as the REST API ([deployment.md](deployment.md#tls-and-reverse-proxy)) applies.

```mermaid
flowchart LR
    Client["AI client"] -->|"HTTPS, bearer token"| Proxy["Reverse proxy (TLS)"]
    Proxy -->|"HTTP + X-Forwarded-For / -Proto"| MCP["mcp-server :8100"]
    MCP -->|"same bearer token"| API["backend :8000"]
```

`/mcp` and `/mcp/` are the same endpoint and are answered directly; the server never redirects a request, so a client cannot be sent to a plain `http://` address with its token.

**Option 1: a host name of its own (recommended).** The server's sign-in page (`/login`) and the endpoint are at the root of one origin, so they work together:

```nginx
server {
    listen 443 ssl;
    listen [::]:443 ssl;
    server_name mcp.example.com;
    # ssl_certificate / ssl_certificate_key as for the rest of the site

    location / {
        proxy_pass http://mcp-server:8100;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        # Streamable HTTP keeps a connection open for server-initiated messages.
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }
}
```

The MCP address is `https://mcp.example.com/mcp`.

**Option 2: the endpoint on a path of an existing host.** Only the endpoint is exposed (people sign in on option 1's host, or mint a token in the application). The `proxy_pass` has no path, so the request path reaches the server unchanged:

```nginx
location ~ ^/mcp/?$ {
    proxy_pass http://mcp-server:8100;
    # the same proxy_http_version, proxy_set_header, proxy_buffering and proxy_read_timeout lines as above
}
```

The MCP address is `https://my.website.com/mcp`.

| Setting | Default | Meaning |
| --- | --- | --- |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | The proxy addresses (comma-separated addresses or networks) whose `X-Forwarded-For` and `X-Forwarded-Proto` the server believes. List the proxy's address on the Compose network; each IPv4 entry is also matched in its IPv4-mapped form (`::ffff:<address>`) because the server listens dual-stack. Any other peer cannot set the scheme or the client address. Read by the backend as well |
| `MCP_SERVER_PUBLIC_URL` | `http://localhost:8100` | The address a browser uses for this server (`https://mcp.example.com`). The sign-in page shows `<address>/mcp` as the endpoint to configure, and the backend uses it as the single sign-on return address. Without it the page uses the address of the request, which is only correct when the proxy's headers are trusted. A value that is not an `http(s)` address stops the server at start-up |
| `MCP_BIND_ADDRESS` | `127.0.0.1` | The host address the Compose files publish port 8100 on. A proxy on the same host or the Compose network does not need more; set `0.0.0.0` (or `::`) only for a proxy on another host, and then limit the port to that proxy with a firewall |

**Always put this behind TLS in production**: the bearer token travels in a plain HTTP header, exactly like every other authenticated request this app makes, and is only as safe as the transport it rides over. Port 8100 speaks plain HTTP and must not be reachable from the internet directly.

## Known limitations

- **Read-only unless write mode is explicitly enabled, and narrow even then.** See [Write mode](#write-mode) above. Voting, commenting, submitting a change request, recording review outcomes, archiving, and file/link management are all still out of scope regardless of `MCP_WRITES_ENABLED` — a deliberately narrow set, not just left for later. Approving/deciding/completing are *possible*, unlike those, but only for a project and organisation that have each explicitly opted in and acknowledged the accountability trade-off — see Write mode's rationale and [docs/decisions.md](decisions.md)'s "AI approval via MCP" entry.
- **No zero-click "click a button and you're connected" login.** Some MCP servers (Azure DevOps' among them) drive a full OAuth 2.1 flow so a client like VS Code can pop a browser automatically on first connection with no separate step. This server deliberately doesn't do that: building a spec-compliant OAuth 2.1 authorization server (PKCE, dynamic client registration, redirect_uri validation, authorization-code/token storage) is a substantial undertaking to get right, and `fastmcp`'s own documentation for the feature that would provide it explicitly warns "this is an extremely advanced pattern that most users should avoid." The `/login` page above is the deliberately-simpler alternative: one browser visit, a real login form, no new protocol surface — you still have to paste the resulting token into your client's config once, rather than it happening invisibly, but there's no custom authorization-server code to get wrong. See `docs/decisions.md` for the full writeup of this tradeoff.
- **~~No long-lived API token mechanism~~ — resolved.** Personal access tokens (Preferences → Personal access tokens) are exactly this: independently revocable, scoped to whichever organisation(s) their creator chooses, and long-lived by default (90 days unless an org sets its own cap) — see [Getting a token](#getting-a-token) above. Session tokens (12-hour lifetime) and Claude Code's self-refreshing `headersHelper` remain available as lighter-weight alternatives when a long-lived credential isn't wanted.
- **SSO accounts can't use the automated login helper.** `get_auth_header.sh` does a single non-interactive native-credential login; SSO accounts should use `/login?org=<slug>`'s "Sign in with SSO" button instead (see [Getting a token](#getting-a-token) above).
- **Third-party data flow.** Once an AI tool (Copilot Studio, or any hosted assistant) is configured against this server, whatever content it retrieves is sent to that tool's own infrastructure as part of normal MCP tool-call responses — the same way it would be if a person pasted that content into the tool's chat window, but worth being deliberate about for any organisation with confidentiality commitments around its data. See [docs/soc2/policies/vendor-and-subprocessor-management-policy.md](soc2/policies/vendor-and-subprocessor-management-policy.md) and [data-classification-and-confidentiality-policy.md](soc2/policies/data-classification-and-confidentiality-policy.md) for how this project's own compliance documentation treats that.
- **Module-contributed tools are declarative, single-REST-call proxies only.** A module tool needing genuinely custom logic (multiple backend calls, non-trivial response shaping) would mean shipping real module code into this server's own process — a different, larger trust question this mechanism deliberately doesn't take on. See [Module-contributed tools](#module-contributed-tools) above and [docs/modules.md](modules.md#6-module-contributed-mcp-tools).
