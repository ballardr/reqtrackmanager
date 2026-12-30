---
sidebar_position: 1
---

# Overview

ReqTrackManager ships a [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server — `mcp-server/` — that exposes requirements, change requests, notifications, and review schedules as tools an AI assistant can call directly, instead of a person copy-pasting content into a chat window. It runs as its own container, talks to the same REST API everything else uses, and is reachable by both local developer tools (Claude Code, VS Code Copilot Chat) and remote/hosted ones (Microsoft Copilot Studio) — see [Deploying for remote clients](./deploying-for-remote-clients.md).

Read-only by default. An opt-in **write mode** (on by default) additionally lets an AI assistant *author* requirement content and, separately, perform an approval-type action once an org admin and a project manager/administrator have each explicitly enabled that for their own organisation/project. See [Write mode](#write-mode) below.

Every tool call authenticates with the caller's own ReqTrackManager token — see [Authenticating](../authenticating.md), which covers this in full; this page and the rest of this section link back to it rather than repeating it.

## What it can do

Read tools, always available:

| Tool | Purpose |
| --- | --- |
| `list_organizations` | Organisations the caller's account belongs to or administers |
| `list_projects` | Projects the caller has a role on, optionally filtered by organisation or a name/summary search |
| `get_project` | A single project's detail |
| `get_current_user` | The caller's identifier, display name and handle in an organisation |
| `find_assignees` | The users, organisation groups and project groups a record of a project accepts as an owner, assignee or decision maker, found by name, handle or email address. No email address is returned |
| `list_project_members` | A project's members with their effective roles where the project's [role visibility](../../workflows/administering-a-project.md#who-can-see-members-roles) allows, and its groups with their members |
| `get_project_configuration` | A project's effective settings in one call; see [Reading a project's configuration](#reading-a-projects-configuration) |
| `list_permissions` | An organisation's full Fine-Grained Access Control permission vocabulary |
| `list_custom_roles` | An organisation's custom roles (each role's own definition, never who holds it) |
| `get_custom_role` | A single custom role's definition |
| `list_requirements` | One page of requirement summaries in a project (`total`, `has_more`, `limit` up to 200, `offset`; `detail` returns full records), with the same filters the UI's filter panel offers (status, component, category, keyword, tags, or a name/code search) |
| `get_requirement` | A single requirement's full current detail |
| `get_requirement_history` | A requirement's full version history — every prior state, who changed it, and why |
| `get_artefact_link_graph` | What an artefact is linked to, out to three hops, with each link's direction (upstream, downstream or related) for impact analysis; says when the result is partial |
| `list_artefact_link_types` | The link types usable from an artefact, with direction, wording and the kinds of record each can reach — the starting point for linking. Give it a parent or child project to see only the types that may join across them |
| `list_link_candidate_projects` | The projects a link from this project may reach: itself, its parent projects and its child projects you can open |
| `search_artefact_link_candidates` | Finds the record to link to (the `other_id` for `create_artefact_link`): a short search across every record type a usable link type reaches (two characters or more), or within one type, optionally narrowed by browse choices |
| `list_artefact_link_browse` | The next browse level of a record type (a compliance clause: standard, then version, then requirement; a requirement: component, then category; most types: a status or type), to narrow the search step by step |
| `get_record_expectations` | The links and fields a project expects of a record type, or what one record still lacks |
| `list_components` / `list_categories` / `list_stages` | The project's components, categories (optionally one component's) and stages in display order, with the ids that `create_requirement` and `list_requirements` take; an empty `list_components` means the project has no structure yet |
| `list_requirement_types` | The requirement types a project offers, with each type's `id` (what `create_requirement` and `update_requirement` take as `type_id`), name, order and whether it can be chosen |
| `list_tags` | The project's tag vocabulary with usage counts, and whether new tags are free or limited to the list |
| `get_artefact_tags` | The tags on one record of any type, whether the caller may change them, and the tags to choose from |
| `find_artefacts_by_tag` | Records of every type that carry some tags (any or all), limited to those the caller can open |
| `list_external_systems` / `list_organization_external_systems` | The outside tools (Jira, ServiceNow and so on) a record's external references can name, with each system's `id` and optional link template |
| `get_artefact_external_references` / `find_artefacts_by_external_reference` | A record's external references and the systems it may name; the records carrying a key (exact, ignoring case), optionally in one system or record type |
| `search_records` | Records of every type (and projects) found by text: code, title and tags by default, more fields on request; scoped to all projects, one project or a module's unit such as a Compliance standard. Only what the caller can open; the first 500 matches |
| `list_change_requests` | Change requests in a project, optionally filtered by status |
| `get_change_request` | A single change request's full current detail, including the links it proposes (`proposed_links`) |
| `preview_change_request_links` | Which of a change request's proposed links would merge if it were approved now, each re-checked, with the reason for any that would not (project managers only) |
| `list_change_request_votes` | A change request's advisory stakeholder vote tally and individual votes |
| `list_change_request_tasks` | Follow-up tasks tracked against a change request |
| `list_change_request_comments` | The discussion thread on a change request |
| `list_requirement_comments` | The discussion thread on a requirement |
| `list_notifications` | The caller's own in-app notifications, optionally unread-only |
| `list_my_reviews_due` | Requirements assigned to the caller with a review date that has passed, across every project |
| `list_project_reviews_due` | Every requirement in a project with a review date that has passed, regardless of assigned reviewer |

Plus these write tools, only when write mode is enabled. A requirement's `owner` and `reviewer` are `{"type": "user" | "org_group" | "project_group", "id": …}` in both directions, so a team can be accountable:

| Tool | Purpose |
| --- | --- |
| `create_requirement` | Creates a new requirement (always starts in "draft"), with its links if given |
| `update_requirement` | Edits an unlocked requirement's content — a partial update; cannot touch `status` |
| `create_component` / `update_component` / `move_component` / `delete_component` | Structures a project: adds, renames or re-prefixes, reorders (to a `position`, or one place by `direction`) and deletes a component. Delete only when it has no categories and no placed records. Needs the project manager role; the prefix is unique and forms the requirement code, and may be left out on create (it is then suggested from the name) |
| `create_category` / `update_category` / `move_category` / `move_category_to_component` / `delete_category` | The same for a category under one component; `move_category_to_component` moves a category with its requirements under another component, leaving their existing codes unchanged. `delete_category` succeeds only when no requirement and no placed record is in the category (otherwise it is refused with the counts), so move requirements first with `update_requirement` |
| `create_artefact_link` | Links an artefact to another record of the same project, from either end — subject to the organisation's link restrictions and the caller's own permissions |
| `delete_artefact_link` | Removes a link touching an artefact (irreversible; links with a fixed meaning such as supersession are excluded) |
| `confirm_artefact_link` / `replace_artefact_link` / `request_artefact_link_change` | Resolves a link marked for review because an end was withdrawn or superseded: keeps it, points it at the current record, or asks the owner of the other end to remove or confirm it |
| `set_artefact_tags` | Makes a record carry exactly the given tags (new names follow the project's free or restricted mode) |
| `add_artefact_tag` / `remove_artefact_tag` | Adds or removes one tag on a record, keeping the others |
| `add_artefact_external_reference` / `update_artefact_external_reference` / `remove_artefact_external_reference` | Adds, edits (only the fields passed change) or removes an external reference on a record of any type; allowed on an approved requirement, since a reference is not record content |
| `approve_requirement` | Approves a draft or reviewed requirement — only when AI approval is enabled for the project and its organisation |
| `decide_change_request` | Approves or rejects a submitted change request — only when AI approval is enabled for the project and its organisation. `merge_link_ids` chooses which proposed links to create (omitted: every valid one; empty: none); a chosen link that is no longer valid fails the call with a conflict |
| `complete_requirement` | Marks an approved requirement completed — only when AI approval is enabled for the project and its organisation |

No tool, in any configuration, can vote, comment, or record a review outcome. See [Known limitations](./known-limitations.md) for what's deliberately still out of scope and why.

## Toolsets

Every connected AI loads every tool definition it is offered, which costs tokens on each session, can exceed a client's tool-count limit and makes tool choice harder. A connection can ask for the toolsets it needs with the `X-Reqtrack-Toolsets` header (a comma-separated list) or, for a client that cannot set headers, the `toolsets` option on the address (`/mcp?toolsets=requirements,changes`). The header wins when both are given. With neither, every tool the caller may use is listed.

| Toolset | Holds |
| --- | --- |
| `projects` | Organisations, projects, the caller, people lookups and project configuration. Always included once any toolset is chosen |
| `requirements` | Requirements with their components, categories, types, tags, links, external references, comments and history; record search; reviews due; notifications; organisation resources |
| `changes` | Change requests with their comments, tasks and votes |
| `reports` | Report layouts, packs and snippets; running and exporting reports |
| `stages` | Project stages, workflows and component statuses |
| `actions` | Requirement actions and their types |
| `access` | Permissions and custom roles |
| `records`, `record_parts`, `module_settings`, `module_reports` | The [generic record tools](#generic-record-tools) and the [parts, settings, vocabularies and reports tools](#parts-settings-vocabularies-and-reports). Included whenever a module toolset is selected |
| A module's key (for example `decisions`) | Every tool of that module |

`all`, an empty value or no setting selects everything. A name that is not a toolset is an error that lists the valid names, so a misspelling does not silently hide tools. Names ignore case and surrounding spaces.

- **Visibility only.** Filtering shortens the list and refuses a call to a tool outside the selection. The backend's authorisation is unchanged, so a toolset is never a protection.
- **Modules that are off.** When the connection sets `X-Default-Project-Id` (or else `X-Default-Organization-Id`), the tools of a module that is off there are omitted. If the module state cannot be read, nothing is hidden.
- **Choosing.** Start with a preset for the work (below) and add the keys of the modules or core toolsets the team also uses.

### Presets and the tool cap

A **preset** names the toolsets for one kind of work. Choose one with the `X-Reqtrack-Preset` header or the `preset` option on the address (`/mcp?preset=governance`); it adds to any toolsets named beside it. Every preset lists at most **128 tools**, the cap of VS Code and GitHub Copilot.

| Preset | Selects | Tools |
| --- | --- | --- |
| `requirements` | Requirements, change requests, stages and actions | 91 |
| `reporting` | Requirements and reports | 102 |
| `governance` | Traceability, decisions and access | 56 |
| `compliance` | Compliance | 95 |
| `strategy` | Strategy and decisions | 37 |
| `risk` | Risk management and decisions | 34 |
| `stakeholders` | Stakeholders | 42 |
| `feedback` | Product feedback and requirements | 104 |
| `architecture` | Architecture | 48 |
| `workflows` | Workflow capture | 48 |

A client that stops at a tool count can declare its cap with the `X-Reqtrack-Tool-Cap` header or the `tool_cap` option (`/mcp?tool_cap=128`). A list longer than the cap is refused with an error that names the cap, the count and the presets, so tools never disappear without a message. The complete list is about 280 tools (about 69,000 tokens of definitions), which is why a preset is the right start for any client with a cap.

## Generic record tools

Nine tools in the `records` toolset reach the records of every module, each taking `record_type`, so an assistant learns one set of verbs instead of one per module.

| Tool | Does |
| --- | --- |
| `list_record_types` | The record types the project's modules offer, what each is, its operations and moves; a module that is off for the project is left out |
| `describe_record_type` | One type's fields for each operation and move, as JSON Schema (names, types, required, allowed values) |
| `list_records`, `get_record` | List a type's records and read one |
| `create_record`, `update_record` | Create a record, with its links if given; edit one (a field left out keeps its value). Write mode only |
| `transition_record` | Make one of the type's moves, for example `propose`, `activate` or `retire`. Write mode only |
| `list_record_comments`, `add_record_comment` | Read and add comments |

Each call runs the same operation the module's own tool runs, so the caller's role, the record's locks, approval separation, the AI-approval gate and the "via MCP" mark in the history are unchanged; a move into an approved state needs the same project and organisation opt-in. A field the type does not take, or a move it does not offer, is refused with the names it does. Requirements, change requests and actions keep their own tools.

## Links and fields a project expects

Where a project uses [Traceability & Governance](../../modules/traceability-governance-module/overview.md), its rules and baseline policy ask for links and fields on a record. An assistant is told what they are while it creates the record, so that the record and its links are made in one session.

```mermaid
flowchart LR
    A["get_record_expectations<br/>(record_type)"] -->|"expected links<br/>and fields"| C["create_record with links"]
    C --> O["Result: created_links<br/>and outstanding"]
    O -->|"a suitable record exists"| L["create_artefact_link"]
    L --> O
    O -->|"none exists"| R["Report the gap<br/>to the person"]
```

- **Before:** `get_record_expectations` lists what the record type is asked for, each with its level (Blocking, Warning or Note), what is refused while it is unmet, and the link types that satisfy it.
- **During:** `create_record` and `create_requirement` accept `links`. The record and every link are stored together, or nothing is stored and the refusal names the link and the reason.
- **After:** the result carries `outstanding`, the most important expectations the new record does not meet yet, and the next step to take. It is a reminder: the record has been created.
- **The assistant is instructed to search first.** When it finds no suitable record, it reports the gap and does not link an unrelated one. Review the links an assistant makes as you would review its text.

## Parts, settings, vocabularies and reports

Four more families work like the record tools: each call runs the operation the module's own tool runs, with the caller's own rights, locks and AI-approval rules, and a name or value a family does not take is refused with the ones it does.

| Family | Tools | Does |
| --- | --- | --- |
| Parts | `list_record_parts`, `get_record_part`, `create_record_part`, `update_record_part`, `delete_record_part` | Work with the rows a record owns (a workflow's lanes and steps, a risk's versions). `list_record_types` names each type's parts |
| Settings | `list_settings`, `get_setting`, `update_setting` | Read and change a module's configuration for a project or organisation |
| Vocabularies | `list_vocabularies`, `list_vocabulary_entries`, `create_vocabulary_entry`, `update_vocabulary_entry`, `delete_vocabulary_entry` | Work with a module's lists of choices (types, categories, action types). Deleting an organisation default in a project hides it there |
| Reports | `list_reports`, `run_report` | List every module's reports with their parameters and run one |

`find_tools` searches the tools on the connection by name and description, and the parts, settings, lists of choices and reports by name and summary, and returns the matches with what is needed to call them. It is always listed, so an assistant with a long list can find the call it needs.

A module's reports, settings and lists of choices have no tool of their own: a description that points to one names the generic call (for example `get_setting` for the setting `risk_management.scoring_scheme`). The module's usage notes list what each generic call replaces.

## What a call returns and changes

These rules apply to every tool, hand-written or declared by a module:

- A success with no body (such as a delete) returns `{"success": true}`.
- An empty list returns `[]` and an absent value `null`, as text, so a client that reads only the text still sees a result.
- An argument left out means unchanged. An update tool that would otherwise reset a value reads the record and sends its current values for the arguments left out; one that sets every stored value says "Replaces the stored values" in its description.
- A field is cleared by an explicit `null`: on a module tool, a parameter described as nullable; on `update_requirement`, `review_date`, `review_lead_days`, `reviewer` and `type_id`.
- A required identifier other than the organisation and project names, in its description, the tool that lists it ("Find it with `list_components`").

## Reading a project's configuration

`get_project_configuration` returns the effective settings of a project in one call, so an assistant need not read many screens' worth of endpoints. `sections` is a comma-separated list; omit it for the list of what is `available`.

| Covers | Sections |
| --- | --- |
| Project | General settings, parent project, modules, the caller's roles |
| Structure | Components and categories, stages and workflows (with statuses) |
| Records | Types and custom fields, lifecycles, approval separation, code prefixes, link types, scoring, terminology, tags and external systems |
| Modules | One or more sections for each module that is on, named `<module>.<section>` |

A section the caller may not read is named in `withheld` with the reason. The tool never returns a secret or an integration setting and changes nothing.

## Stages, workflows and component statuses

The `stages` toolset has tools to preview the effect of deleting a stage (`get_stage_usage`), to move a stage or a component's track to another status (`set_stage_status`, `set_component_stage_status`), to turn component statuses on, to change a component's track, and to read or set the [status schedule](../../core-features/stages-and-baselining.md#status-schedule-and-reminders). Stages and the project and organisation stage workflows are vocabularies (`core.stages`, `core.stage_workflows`, `core.organization_stage_workflows`) managed through the generic vocabulary tools; the `move` change reorders the stages, by `direction` or by an idempotent 1-based `position`. A request that names an existing stage, component or category is refused as a duplicate.

Over MCP, a move that approves or completes (it enters a locked or a closed status, or leaves a locked one) needs the same organisation and project opt-in as `approve_requirement`, because the move stands for a person's approval. The caller's own permission is checked first, and the move is recorded as made through MCP.

```mermaid
flowchart LR
    T["set_stage_status /<br/>set_component_stage_status"] --> P{"Caller may move?"}
    P -- "no" --> F["Refused"]
    P -- "yes" --> G{"Enters or leaves a<br/>locked or closed status?"}
    G -- "no" --> M["Move"]
    G -- "yes" --> O{"Organisation and project<br/>opted in to AI approval?"}
    O -- "no" --> F2["Refused: AI approval not enabled"]
    O -- "yes" --> M2["Move, recorded as via MCP"]
```

## Actions and ordering

The `actions` toolset has tools to list action types and actions, create, edit, complete, withdraw and reinstate an action, and link, unlink or create-and-link it to a requirement. Action types are added, renamed, reordered and deleted through the [vocabulary tools](#parts-settings-vocabularies-and-reports), with the right to manage the project. `move_requirement` (in `requirements`) reorders a requirement in its list, to a `position` or one place by `direction`. Each tool proxies one screen operation, so its role, lock and open-stage rules apply unchanged.


## Write mode

On by default (`MCP_WRITES_ENABLED` unset, or anything other than `false`/`0`/`no`/`off`) — set it to `false` explicitly to opt a deployment back into read-only-only. Both the bundled dev/test stack and the production stack default it on. When it's off, none of the write tools above exist at all: an MCP client's tool list never mentions them.

**`create_requirement`/`update_requirement`: requirement content only, never workflow state.** `update_requirement` has no `status` parameter at all — there is no way to make it approve, complete, or otherwise transition a requirement through either tool, regardless of what the calling account's own role could do directly via the API. Editing an already-approved (locked) requirement is rejected with a clear error pointing at a change request instead.

**`approve_requirement`/`decide_change_request`/`complete_requirement`: approval-type actions, gated by an explicit organisation-and-project opt-in.** ReqTrackManager's approval workflow is only meaningful if every approval represents a real person taking accountability for that decision, so this was originally kept entirely off-limits through this server. It's since been deliberately, narrowly reopened, under a two-level opt-in that must **both** be true:

- The organisation's **Allow AI approval via MCP** setting (Org Admin → Security → Advanced settings), an org-admin-only toggle.
- The specific project's own **Allow AI approval via MCP for this project** setting (Project Admin → Overview), a project-manager/administrator-only toggle.

Both are off by default, and enabling either one requires the enabling admin/manager to explicitly acknowledge — via a dialog that blocks confirmation until an acknowledgment checkbox is checked — that an AI-made approval isn't necessarily a deliberate, in-the-moment human decision and may weaken the accountability the approval workflow is meant to represent. If either flag is off, calling one of these three tools fails with a clear error, even if the calling account's own role would normally allow the action directly through the UI — a plain UI/API call is entirely unaffected by these two flags either way.

Every approval/decision/completion performed this way is visibly marked "(via MCP)" wherever that requirement's or change request's activity is displayed, and approving a requirement this way records the change note "Approved via MCP." directly in its Version History.

**Still exactly the same pass-through authentication and authorization as every read tool** — write mode doesn't add a second permission model. The caller's own account still needs a requirement-editing project role for `create_requirement`/`update_requirement`, and the project-manager role for the three approval-type tools, exactly as the UI would require.

**What's still not exposed, in any configuration** — a deliberately narrow set, not an oversight: submitting a change request, voting, commenting, recording a review outcome, withdrawing or abandoning, deleting, and uploading attachments.

## Default organisation/project scope

Two optional HTTP headers on the MCP connection — `X-Default-Organization-Id` / `X-Default-Project-Id` — let a client permanently scoped to one organisation or project omit `organization_id`/`project_id` from every tool call; the configured default is used instead when a call doesn't name one explicitly. Set them the same way you set the `Authorization` header — see [Generic/other MCP clients](./generic-mcp-clients.md).

## Module-contributed tools

Module tools are numerous (over 300 across Compliance, Decision Management, Context & Strategy, Stakeholders & Personas, Risk Management, Product Feedback, Traceability & Governance and System Architecture), so this page does not itemise them. The [Agent skill](./agent-skill.mdx) includes a generated, always-current list with usage guidance for each module.

Beyond the tools above, a backend module can declare its own tools that this server registers automatically, without any module-specific code living in the MCP server itself — see [Modules → Building your own module](../../modules/building-your-own-module.md#module-contributed-mcp-tools) for the mechanism.

**Compliance, Decision Management, Context & Strategy, Stakeholders & Personas, Risk Management, Product Feedback and Traceability & Governance use this so far.** Compliance's MCP surface was write-enabled 2026-09-22 (see [decisions.md](https://github.com/ballardr/reqtrackmanager/blob/main/docs/decisions.md)'s "Compliance MCP write tools + generalized AI approval gate" entry); Decision Management's approve/reject actions got the identical gated treatment the same day, as an explicit follow-up (see that same doc's "Decision Management MCP approval gate" entry) — its other mutating actions remain undeclared.

Compliance contributes 76 tools: 10 read-only —

| Tool | Purpose |
| --- | --- |
| `compliance_list_standards` | Lists an organisation's compliance standards |
| `compliance_get_standard_version` | Fetches a single version of a compliance standard |
| `compliance_list_requirements` | Lists the requirements defined in one version of a compliance standard |
| `compliance_get_project_status` | Gets a project's overall compliance status against each of its currently assigned, active standards |
| `compliance_list_non_compliant_requirements` | Lists every applicable, Non-Compliant requirement across a project's active standard assignments |
| `compliance_list_expiring_evidence` | Lists a project's non-archived supporting evidence approaching or past its expiry date |
| `compliance_list_pending_approvals` | Lists every requirement currently awaiting formal approval/sign-off across a project's active standard assignments |
| `compliance_list_reviews_due` | Lists every scheduled compliance review currently due or overdue for a project |
| `compliance_list_requirement_mappings` | Lists the cross-standard/cross-version mapping links for one compliance requirement |
| `compliance_get_standard_version_diff` | Computes the added/removed/modified/replaced/re-mapped requirement diff between two versions of a standard |

— plus 64 write tools covering essentially every mutating compliance endpoint (standards/versions/requirements/required-actions/action-types/mapping-relationship-types CRUD, project assignment/migration, assessment, evidence, reviews; full list in [Compliance module → AI assistant integration](../../modules/compliance-module/mcp-integration.md)), each gated the same as any other MCP write tool by write mode and the caller's own RBAC role. `compliance_approve_requirement`/`compliance_reject_requirement` are the one exception: they exist as tools but additionally require the target project's and its organisation's `allow_ai_approvals` opt-in (the same one `approve_requirement`/`decide_change_request`/`complete_requirement` above use, generalized for module reuse) — no longer a hard, no-opt-in-possible exclusion. Standard member/group role assignment and the two file-upload endpoints (`import_standard`, evidence file upload) still have no MCP tool — an RBAC role grant and a file upload respectively, neither of which this mechanism supports for any module.

Decision Management contributes nine tools: seven read-only —

| Tool | Purpose |
| --- | --- |
| `decisions_list_decision_types` | Lists the Decision types configured for a project |
| `decisions_list_decisions` | Lists the Decision records in a project |
| `decisions_get_decision` | Fetches a single Decision record, including its current status and content |
| `decisions_list_decision_relationships` | Lists a Decision's relationship links (supersession, Decision↔Requirement, Decision↔Decision) |
| `decisions_list_decision_comments` | Lists the comments on a Decision |
| `decisions_list_decision_files` | Lists the files directly attached to a Decision |
| `decisions_list_decision_templates` | Lists an organisation's Decision templates |

— plus two write tools, `decisions_approve_decision`/`decisions_reject_decision` (2026-09-22, the explicit follow-up to Compliance's equivalent change above — "Yes, apply the same treatment"): both exist as tools but additionally require the target project's and its organisation's `allow_ai_approvals` opt-in, the same one `compliance_approve_requirement`/`compliance_reject_requirement` and the three core approval-type tools already use — no longer a hard, no-opt-in-possible exclusion. No tool exists for creating a Decision, proposing/submitting it for review, superseding, commenting, or attaching a file — `propose`/`submit-for-review` need no opt-in (they only queue a decision, they don't decide anything) and the rest simply weren't in this change's scope.

**How it works, briefly:** the backend's `GET /api/v1/system/modules/mcp-tools` returns a manifest of every currently-registered module tool, built with the registered tool name always prefixed by its declaring module's key (e.g. `compliance_list_standards`), `mutates` derived from the HTTP method rather than declared by the module, and any tool that would resolve to a route still marked `openapi_extra=APPROVAL_ACTION_ROUTE_EXTRA` excluded from the manifest entirely regardless of what the module declares (neither Compliance's nor Decision Management's `approve`/`reject` routes carry this marker any longer — both resolve normally, then hit the same runtime `allow_ai_approvals` opt-in described above). This server fetches that manifest lazily and authenticated (never at an unauthenticated boot-time call), caching it in-process for up to 10 minutes by default (`MODULE_TOOLS_REFRESH_SECONDS`). Each declarative tool is a plain proxy call to the module's own REST endpoint — no module code ever runs inside this server's own process. A mutating module tool is only ever registered when write mode is enabled, the same gate this server's own write tools use.

For a deployment with no module registered, this section has no visible effect — the manifest is simply empty.

## Running it

Part of both Compose stacks already — no extra step beyond the normal `docker compose up`:

```bash
cd tests/container && docker compose up -d --build   # dev/test; also available in the root deployments/full/docker-compose.yml
```

It listens on `:8100`, with the MCP endpoint at `http://localhost:8100/mcp` and a plain liveness check at `http://localhost:8100/health`. `REQTRACK_API_URL` (default `http://backend:8000`, the Compose-internal address) points it at the backend.

## Where this fits

- [Authenticating](../authenticating.md) — getting the token every tool call needs.
- [Setting up Claude Code](./setting-up-claude-code.md), [VS Code](./setting-up-vs-code.md), [Microsoft Copilot Studio](./setting-up-microsoft-copilot-studio.md), [generic/other MCP clients](./generic-mcp-clients.md) — connecting a specific client.
- [Deploying for remote clients](./deploying-for-remote-clients.md) — making this reachable from a hosted client like Copilot Studio.
- [Known limitations](./known-limitations.md) — what's deliberately out of scope, and why.
