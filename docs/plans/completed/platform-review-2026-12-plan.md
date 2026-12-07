# Platform Review, December 2026: Plan

**Status:** complete 2026-12-08. Planned 2026-11-30; worked in December 2026. **Delivery:** one plan, one pull request (**Decided by: User**). **Decision tags:** every decision says `Decided by: User` or `Decided by: Agent`.

Scope: diagram editing (text input, auto placement, line anchors, peeking), navigation consistency, the wording of workflow statuses, the Delivery status tables, the MCP server's defects and missing stage, phase, ordering, action and configuration tools, member handles, member role visibility, delegated group managers and group change history.

## Status / Resume Here

39 / 39 phases complete.

| # | Phase | Notes | Status |
| --- | --- | --- | --- |
| 1 | MCP: valid input schemas | Blocker: no module tool is usable by an Anthropic API client | [x] |
| 2 | MCP: correct call behaviour | Empty responses, null, partial updates | [x] |
| 3 | MCP: transport and proxy | Redirect to plain HTTP, sign-in page URL, documented nginx block | [x] |
| 4 | People: organisation-unique handles | Name fields and a generation rule per organisation; can be turned off | [x] |
| T | Review: query ordering in tests and code | Every multi-row query has an `ORDER BY`; flaky-test cause; a check script guards it | [x] |
| 5 | People: member role visibility | Project setting; an organisation can enforce the limit | [x] |
| 5b | People: delegated group managers | Organisation and project groups | [x] |
| 5c | People: group change audit and history | Closes gaps in what is recorded today | [x] |
| 5d | People: person hover card | Name, handle and what role visibility allows, on hover or focus | [x] |
| 6 | MCP: missing lookups, Decision drafting, response size | | [x] |
| 7 | MCP: read how a project is configured | | [x] |
| 8 | MCP: toolset filtering | | [x] |
| 9 | MCP: stages, workflows and component phases | Includes the approval gate on stage moves | [x] |
| 10 | MCP: actions and ordering; stage reorder | | [x] |
| 11 | Diagrams: drawn anchors are kept | | [x] |
| 12 | Diagrams: automatic placement | | [x] |
| 13 | Diagrams: text format, parser and API | Grammar signed off by the User first | [x] |
| 14 | Diagrams: text editor and MCP tools | | [x] |
| 15 | Diagrams: Mermaid import | | [x] |
| 16 | Diagrams: peek panel | | [x] |
| 17 | Navigation: back links, project trail, switchers | | [x] |
| 18 | Wording: a workflow "phase" becomes "status" | Done before phases 7 and 9 | [x] |
| 19 | Delivery status: row controls keep their place and width | The calendar button moves and the dropdowns differ in width from row to row | [x] |
| 20 | MCP verification with an AI client | Every new or changed tool | [x] |
| R | Review: all changes together | The User reviews phases 1 to 20 as one result | [x] |
| R1 | Review: source of a group required by a governance policy | Source reads "By policy" and names the policy on hover; badge removed; the page is called Groups | [x] |
| R1a | Review: creating records through the API is slow | Measure decision writes, optimise, apply to every record type, and make future modules follow | [x] |
| R2 | Review: By component rows in two tiers | Component and Stage on the outer row; two lines of fields beside them; two-line sortable header | [x] |
| R3 | Review: Add to diagram menu | "Add existing elements" first and bold; groups open on hover | [x] |
| R4 | Review: peek panel fills the height and can be resized | The preview uses all vertical space under the title; its width is dragged | [x] |
| R5 | Review: adding a connection on a diagram is slow | Connecting two elements takes most of a second to appear | [x] |
| R6 | Review: diagram comments in the Selection card | A Comments tab beside Properties, with the count | [x] |
| R7 | Review: project Members page tidy-up and finding Groups | Convert-to-direct in an actions menu; role visibility in Settings; a way from Members to Groups | [x] |
| R8 | Review: filters, badges and rows on admin lists (org Users, Groups) | Side panel when there is room, above the table with a Filters popover when narrow; badges wrap; Users in two-tier rows (after R2) | [x] |
| R9 | Review: "server could not be reached" notices stay and stack | One notice, removed when the server answers again; background polls raise none | [x] |
| R10 | Review: calendar view on the Project status page | A third view beside Table and Timeline; design questions first | [x] |
| 21 | Website content | After the review | [x] |
| S | Security review | | [x] |
| C | Local CI test review | Before the pull request is created | [x] |

```mermaid
flowchart LR
    subgraph MCP
        P1[1 Schemas] --> P2[2 Behaviour] --> P3[3 Transport] --> P6[6 Lookups] --> P7[7 Configuration] --> P8[8 Toolsets] --> P9[9 Stages] --> P10[10 Actions]
    end
    subgraph People
        P4[4 Handles] --> PT[T Query ordering] --> P5[5 Role visibility] --> P5b[5b Group managers] --> P5c[5c Group history] --> P5d[5d Hover card]
    end
    subgraph Diagrams
        P11[11 Anchors] --> P12[12 Placement] --> P13[13 Text API] --> P14[14 Text editor] --> P15[15 Mermaid]
        P12 --> P16[16 Peek]
    end
    P5 --> P6
    P5d --> P20
    P10 --> P20[20 AI check]
    P15 --> P20
    P16 --> P20
    P17[17 Navigation] --> P20
    P18[18 Status wording] --> P7
    P18 --> P19[19 Delivery status] --> P20
    P20 --> R[R Review] --> W[21 Website] --> S[S Security] --> C[C Local CI]
```

## Findings and objections

Checked against the code on `feature/traceability` (2026-11-30). "Read" means established by reading the code, not by running it.

| Item | Finding | How checked |
| --- | --- | --- |
| Invalid schema types | Worse than reported: all 390 module tools on this branch declare `uuid` (846 parameters), not 343 | Ran the manifest builder |
| Redirect | `POST /mcp/` with `X-Forwarded-Proto: https` answers `Location: http://…/mcp` | Run against the local container |
| Documented nginx block | Wrong: `proxy_pass` without a path forwards `/mcp/mcp` unchanged, which the server answers 404. A block like it with `/mcp/` produces the reported redirect | 404 run; proxy behaviour read |
| **New:** sign-in page | It builds the MCP URL from the request scheme, so behind a TLS proxy it tells the person to configure an `http://` URL | Read |
| **New:** delete tools | 29 module tools answer 204; the proxy parses the empty body as JSON and reports a failure after a successful delete | Read |
| **New:** explicit null | The proxy drops `null` arguments, so "null clears it" can never be sent. Declaring nullable types alone would not fix it | Read |
| **New:** partial updates | `PUT` tools replace the record: an omitted optional field (such as a Pain Point's owner) is cleared. 9 tools also do not expose every field of the request | Read; field comparison run |
| **New:** owners cannot be set | No tool lists project members, users or groups, and none says who the caller is, so an `owner` or `assignee` cannot be filled, not even with oneself | Tool list checked |
| Members and assignees differ | A record accepts any member of the organisation, an organisation group or a group of the project; project membership is not required. The pickers offer the whole organisation directory. The list of project members with roles needs the right to manage the project | Read |
| **New:** duplicate stage name | `create_stage` does not check the name (rename does); the unique constraint would surface as a server error | Read |
| **New:** repeated component creation | A retried `create_component` suggests a new prefix and creates a second component of the same name | Read |
| **New:** published MCP port | The full deployment publishes port 8100 on all interfaces over plain HTTP, while the backend defaults to loopback | Read |
| **New:** organisation group names | Nothing stops two organisation groups having the same name (project groups are unique) | Read |
| Configuration | An AI cannot read most of a project's setup: custom fields, lifecycles, approval settings, action types, code prefixes, stage workflows, scoring schemes, enabled modules or its own roles | Tool and route lists compared |
| Role visibility today | A viewer sees its groups' roles and members; individually granted roles only with the right to manage the project | Read |
| Stage usage | The report maps `GET /stage-usage` to "what uses a stage". It only says whether the project uses stages at all; a per-stage preview does not exist | Read |
| Drawn anchors | The canvas passes only the source anchor on, and both editors discard it for connections and transitions | Read |
| Report run page | The report says it uses browser history with no visible control. It has a Close button; only its destination uses history. No change | Read |
| **User report:** Delivery status | The calendar button follows the expected dates inside their cell, so its position changes with the text ("No dates set", a range, a range with Overdue) and it wraps below them in a narrow column | User's screenshot; code read |
| **New:** Delivery status tables | Owner is the third column for stages and the last for components. Neither table has a long-text story, and the button is written twice, with a native `title` | Screenshot; code read |
| **User report:** dropdown widths | Each phase picker takes the width of the longest option in its own row's workflow (`autoWidth`), so widths differ down a column. The approval separation and people import tables use the same setting with options that can differ by row | Screenshot; code read |
| **User report:** wording | A project that names stages "Phase" shows "Phase" and "Current phase" meaning different things. The workflow sense of "phase" is released and appears in screens, notifications, documentation and API descriptions | Screenshot; code searched |
| Read-only status | A person who cannot move a stage or track is shown a disabled dropdown, against the style guide's "no permission, no item" | Code read |
| **User request:** group managers | Only an organisation administrator can change an organisation group's members. No group has a manager of its own | Code read |
| **New:** directory-synced groups | A member added manually to a synced group is accepted, then removed at that person's next sign-in | Code read |
| **New:** unrecorded membership changes | Single sign-on group sync changes membership with no audit entry. Leaving, removal from or deactivation in an organisation removes group memberships under an organisation-role entry only | Code read |
| **New:** incomplete entries | Directory provisioning (SCIM) records that a group was created, replaced or patched, not who was added or removed, or the old name | Code read |
| **New:** no organisation group history | Project group changes appear in the project's History page. Organisation group changes are recorded but no screen or API reads them | Code read; routes searched |

Objections to the requests, and where they ended:

- **React Flow attribution: not removed** (**Decided by: User**, on the Agent's recommendation). Hiding it is permitted by the MIT licence, but the maintainers ask organisations that earn money to subscribe when they hide it ([React Flow attribution](https://reactflow.dev/attribution)).
- **Kept anchors have a cost.** A fixed end does not re-route when a box moves. The existing "Automatic" choice and automatic placement are the ways back.
- **Not every back control should become a `RecordHeader` back link.** The diagram selection panel moves inside a side panel, not between pages. One shared `BackLink` gives the same look without faking page navigation.
- **No idempotency keys.** A clear conflict on a duplicate name makes retries safe with far less machinery.
- **Moving a requirement between projects is not in this plan** (**Decided by: User**): codes, links, history and permissions need their own design.
- **One pull request delays an urgent fix.** Module tools stay unusable until the whole plan merges. Phases 1 to 3 are kept self-contained so they can be split off if that changes.
- **Managing members is granting access** (**Decided by: User**: allow it and make it visible). A manager can add anyone, including themselves, to a group that holds roles, including roles granted after the manager was appointed.

## Decisions

| # | Decision | Decided by |
| --- | --- | --- |
| D1 | A drawn line keeps both anchors as fixed; each can be set back to Automatic | User |
| D2 | Diagram text uses a ReqTrackManager line format, plus a one-way Mermaid import | User |
| D3 | Peeking is a read-only preview panel, not expansion in place | User |
| D4 | React Flow attribution stays | User |
| D5 | Breadcrumbs show the nested-project trail only; the back link keeps meaning "back to the list" | User |
| D6 | MCP connections can filter tools by toolset; the default stays all permitted tools | User |
| D7 | Stage reordering is built; cross-project requirement moves are not | User |
| D8 | One plan, one pull request | User |
| D9 | New MCP tools are verified with an AI client in every plan (rule added to `CLAUDE.md`) | User |
| D10 | "Diagrams" in D1 and D2 means architecture block diagrams and state machine diagrams; automatic placement applies to both | Agent |
| D11 | New core tools are declared through the same manifest as module tools, not hand-written in `mcp-server/server.py` (already 3,900 lines) | Agent |
| D12 | Automatic placement runs in the browser with `@dagrejs/dagre` (MIT). `elkjs` is not used: its EPL-2.0 licence is a poor fit with AGPL-3.0 | Agent |
| D13 | Update tools merge omitted fields over the current record, as `update_requirement` does; "replace" tools keep replacing and say so | Agent |
| D14 | The full deployment publishes the MCP port on loopback unless `MCP_BIND_ADDRESS` is set, matching the backend | Agent |
| D15 | Review is followed by website, security and local CI phases, because `CLAUDE.md` requires the last two at the end | Agent |
| D16 | The assignee lookup returns names and handles, not email addresses (it can be searched by email), because results go to an AI provider | Agent |
| D17 | An MCP client can read how a project is configured | User |
| D18 | Who may read members' roles is a project setting; an organisation can enforce that it stays limited to project managers | User |
| D19 | Each person has a handle unique within the organisation; an organisation can turn handles off | User |
| D20 | The role visibility default is managers only, so an upgrade widens nothing. A child project with no setting follows its nearest ancestor, then the organisation default | Agent |
| D21 | The setting governs the member list with individual roles. Group roles and members stay visible to viewers, as today | Agent |
| D22 | Handles can be changed by the person and by organisation administrators, are on by default, and are never reassigned to someone else. The default rule does not use the email address; an organisation can choose a rule that does | Agent |
| D23 | Groups get no handle: organisation group names become unique, as project group names are | Agent |
| D24 | Configuration is read through one tool with selectable sections, not a tool per setting | Agent |
| D25 | Users gain optional given and family name fields | User |
| D26 | Handles are generated from a rule set per organisation, with a number added on a clash | User |
| D27 | A rule change keeps existing handles; an administrator can regenerate chosen people after a preview | User |
| D28 | The expected range button has its own column, rather than a fixed place inside the Expected cell, so hiding the Expected column does not remove it | Agent |
| D29 | A select repeated down a column takes its width from the column, not from its options; a name too long for it is cut off, with the full text in a tooltip and in the open list | Agent |
| D30 | A workflow position is called a **status** wherever a person reads it. API fields, addresses and stored keys keep `phase` | User |
| D31 | The component table's State column becomes **Notes**, and a stage's status is written **{Stage} status** where a record's own Status is also shown | User |
| D32 | A person who cannot change a stage's or track's status sees the value as text, with no dropdown | User |
| D33 | An organisation or project group can have optional managers, each a user or a group | User |
| D34 | A manager changes members. A manager appoints managers only where whoever appointed them allowed it | User |
| D35 | A manager may add anyone, themselves included; the access this grants is shown and every change audited | User |
| D36 | Managers apply to organisation groups and project groups | User |
| D37 | Managing a group does not extend to the groups nested inside it | User |
| D38 | The right to appoint managers covers adding, changing and removing them, and can be passed on. A manager without it can only remove themselves. Administrators can always do all of it | Agent |
| D39 | Creating, deleting, directory sync and the role granted by single sign-on stay with the people who have them today | Agent |
| D40 | Group changes are audited, and a group's change history can be seen | User |
| D41 | History is for organisation groups and project groups. It is readable by administrators and the group's managers; the project History page keeps its present audience | Agent |

## Phase specs

Every phase: tests as listed, plus the standing checklist.

### 1. MCP: valid input schemas

- **Why:** a client rejects any tool whose schema is not valid JSON Schema.
- **Risk addressed:** all module functionality is unavailable to AI clients; nothing in the tests detects it.
- **Outcome:** every tool is accepted, and an invalid declaration fails a test.
- **Scope:**
  - Map `uuid` and `date` to `string` with a `format`. The registry accepts a closed set of parameter types; an unknown one fails a backend test (not a silently missing tool).
  - Declare `additionalProperties: false`, and reject unknown arguments in the proxy.
  - Declare `enum` for closed vocabularies, derived from the route's request model rather than typed twice; allow `null` where the model does; give arrays `items`.
- **Tests:** every registered tool's `inputSchema` (hand-written and declarative) against the 2020-12 meta-schema; unknown argument refused.

### 2. MCP: correct call behaviour

- **Why:** a tool must report what happened and change only what was asked.
- **Risk addressed:** a successful delete reported as failed (and retried), silent loss of field values, and fields that cannot be cleared.
- **Outcome:** accurate results; omitted means unchanged; null means cleared.
- **Scope:** a 204 returns a success result; an empty list returns `[]`; distinguish an absent argument from an explicit `null`; merge omitted fields for update tools (D13), keeping the caller's `version` where a record is version-locked.
- **Tests:** per behaviour; a parametrised test that, for every update tool, an omitted field is unchanged.

### 3. MCP: transport and proxy

- **Why:** the access token must never travel unencrypted because of a server answer.
- **Risk addressed:** token disclosure through a redirect or a wrong URL on the sign-in page.
- **Outcome:** `/mcp` and `/mcp/` both serve without redirect; every URL shown carries the public scheme.
- **Scope:** no slash redirect; honour forwarded headers from the trusted proxy (`FORWARDED_ALLOW_IPS`, both IPv4 and IPv4-mapped forms); the existing `MCP_SERVER_PUBLIC_URL` for the sign-in page; `MCP_BIND_ADDRESS` (D14); correct the nginx block in `docs/mcp-server.md` and verify it against a real nginx, as the API block was.
- **Policy:** read the encryption and access control policies first.
- **Tests:** no redirect; forwarded scheme honoured only from a trusted address; IPv6 listener unchanged.

### 4. People: organisation-unique handles

- **Why:** two people with the same name must be told apart without disclosing email addresses or roles (D19).
- **Risk addressed:** a record assigned to the wrong person.
- **Outcome:** every member has a short handle (`@jsmith`), shown wherever a person is chosen, unless the organisation turns handles off.
- **Scope:**
  - Stored per organisation and person, so someone in two organisations has one in each. Lower-case letters, digits, `.`, `_`, `-`; 2 to 32 characters; compared without case; reserved words refused.
  - **Name parts (D25):** new optional given and family name on the user. Filled from SCIM (`name.givenName`, `name.familyName`, and returned there), single sign-on (`given_name`, `family_name`) and sign-up; editable under the same rules as the display name, which stays what is shown. Where blank, the display name is split (first word, last word) and the handle is flagged as guessed.
  - **Rule per organisation (D26):** a template of parts and separators, set by an organisation administrator with a live preview:

    | Part | Meaning | Example for Jane van Berg |
    | --- | --- | --- |
    | `{family}` | Family name, spaces removed | `vanberg` |
    | `{given}` | Given name | `jane` |
    | `{family:1}`, `{given:1}` | First letters, any length | `v`, `j` |
    | `{email_name}` | Email address before the `@` | |

    The default is `{family}{given:1}` (`vanbergj`). Offered presets include `{given}.{family}` and `{given:1}{family}`.
  - **Clashes:** the first person gets the plain result, the next a number (`smithj`, `smithj2`, `smithj3`); a long result is shortened to leave room for it. Two people joining at once cannot receive the same one.
  - Accents are folded (`é` to `e`). A name with no usable characters (including one in a non-Latin script) gets a numbered default that the person can change.
  - Generated when a person joins, and for existing members by the migration, using the default rule. Service users have one too.
  - **Existing handles stay (D27)** when the rule or a name changes. An administrator can regenerate chosen people with a before and after preview; manually set handles are left unless selected.
  - Changed by the person or an organisation administrator, and audited. Records store identifiers, so a change breaks nothing; a released handle is not given to anyone else (D22).
  - Erasure and anonymisation of a person remove the name parts and the handle, keeping only a keyed hash so the handle is still not reissued.
  - Shown and searchable in the people pickers, member tables and MCP results, and accepted wherever a person is typed, including record import (exports keep email, so files stay stable).
  - Organisation setting to turn them off: hidden and not searchable, but kept. Without them, same-named people are told apart by searching with an email address.
  - Organisation bundle export and import carry the rule, name parts and handles; a clash gets a number.
  - Organisation group names become unique on create, rename, import and directory sync (D23). Existing duplicates are listed for an administrator, not renamed.
- **Policy:** names and handles are personal data: read the data classification and retention policies; identify, verify, remediate for the identity provider mappings.
- **Tests:** each part and the fallbacks, clashes and concurrent joins, no reuse, regeneration, SCIM and sign-on mapping, erasure, the off state in the API and pickers, bundle round trip, duplicate group names; Storybook and Playwright.

### T. Review: query ordering in tests and code

- **Why:** `CLAUDE.md` (Testing Requirements) requires an explicit `ORDER BY` on every query that returns more than one row. Postgres returns rows in no defined order otherwise; an audit-event list asserted in order failed on `main` in CI while passing locally, and unordered queries are the suspected cause of other intermittent failures (**Decided by: Agent**).
- **Risk addressed:** a test or screen that depends on the order Postgres happens to return, passing locally and failing on another run, machine or table size.
- **Outcome:** no multi-row query in the backend tests, and none whose order reaches a person or an API response in the application, lacks an `ORDER BY`; a check script keeps it so; intermittent failures traced to ordering are closed.
- **Scope:**
  - **Inventory first.** Write `scripts/check_query_order.py` (AST scan of `backend/`): flags a `select(...)`, `db.scalars(...)`, `.all()`, `.first()`, `.scalars()` or `.execute()` list result with no `.order_by(...)`, and raw SQL with no `ORDER BY`; skips single-row, aggregate, existence and `scalar_one`/`get` shapes and a result the test passes through `set(...)` or `sorted(...)`. A deliberate exception carries `query-order-ok: <reason>`. Report the counts per directory before changing anything.
  - **Tests (priority).** Fix every flagged query in `backend/tests/` and `backend/app/modules/*/tests/`, starting with those that assert on a list, index (`[0]`, `[-1]`) or compare to a literal sequence. Order by the meaningful column (`created_at`, code, name) with `id` as the final tie-breaker where the column can repeat. Check Playwright specs and `mcp-server/tests` for assertions on API list order the same way.
  - **Application code.** Fix each flagged query behind a list endpoint, export, report, MCP tool or notification so the response order is stated, not incidental; a list that already sorts in Python is left as it is. A paged list sorts on the server with a unique tie-breaker so pages do not repeat or skip rows.
  - **Flaky history.** Read the failed backend and Playwright runs on `main` and recent pull requests (`gh run list`), and for each intermittent failure record whether ordering was the cause; the rest follow the existing flake rules (root cause, never a timeout bump).
  - **Guard.** Run the script in `.githooks/pre-commit` (staged files), the CI `docs` job and a backend test, with an empty baseline; if the first scan is too large to clear in this phase, say so to the User before adding any baseline.
- **Tests:** unit tests for the script (flagged, exempt shapes, the marker); changed tests repeated back to back; the full backend suite once at the end, run alone.
- **Records:** the counts found and fixed per directory, and the flakes attributed to ordering, in `docs/decisions.md`.

### 5. People: member role visibility

- **Why:** knowing who approves or owns what needs the roles, and some projects must not disclose them (D18).
- **Risk addressed:** an AI or a colleague unable to find the right person, or membership disclosed against an organisation's wishes.
- **Outcome:** each project chooses whether everyone who can view it sees members' effective project and module roles, or only project managers.
- **Scope:**
  - Project setting with an organisation default, resolved as D20; the organisation can enforce managers only, which a project cannot override.
  - Names, handles and effective roles only: no email address and no grant history, which stay with the managers' screen.
  - The same rule for the screen, the API and MCP. The MCP server gets no rights of its own.
  - A read-only members list for viewers where allowed, so the setting is visible in the product: it is the project settings page for a person who cannot manage the project, drawn by the same members table in read-only mode (**Decided by: User**).
  - The setting travels in both bundles and template projects.
- **Policy:** access control; identify, verify, remediate review; update the policy.
- **Tests:** each level and the enforced case, inheritance through nested projects, tokens limited to projects, no email in the response; Storybook and Playwright.

### 5b. People: delegated group managers

- **Why:** the people who know who belongs to a team are often not administrators (D33).
- **Risk addressed:** out-of-date membership, or the administrator role handed out only so that someone can maintain a list.
- **Outcome:** a named user or group maintains a group's members without any other administrative right.
- **Scope:**
  - One shared mechanism for both kinds of group: manager entries (group, principal, **may appoint managers**). None by default.

    | Group | Who can be a manager | Who can always set managers |
    | --- | --- | --- |
    | Organisation group | User or organisation group of the organisation, including the group itself | Organisation administrator |
    | Project group | User, organisation group, or group of the same project | Whoever manages the project's groups today |

  - A group as manager means its effective members. A person matched by several entries has the right to appoint if any entry gives it.
  - A manager adds and removes members (users and nested groups). Appointing follows D34 and D38; nothing else changes (D39).
  - The existing guards apply to a manager unchanged: same organisation, active account, no cycle, a project keeps a project manager, required groups and module removal hooks.
  - A directory-synced group: its user members cannot be changed manually by anyone (the screen says why); managers still maintain nested groups and managers.
  - Visibility (D35): the group lists its managers and the access it grants (including through parent groups); a screen that grants a role to a managed group says it has managers.
  - A place for a manager who is not an administrator: **Groups I manage**, using the same member editor as the administration screens.
  - Entries are removed with the user, group or organisation membership they name; they never block a deletion.
  - Manager and member changes are audited as phase 5c describes. Personal access tokens stay refused.
  - Managers travel in the organisation and project bundles and in template projects. Seed data includes an example.
- **Policy:** access control; identify, verify, remediate review; update the policy.
- **Tests:** each right and its absence, passing the right on, group managers and nested membership, no inheritance to nested groups, another organisation refused, every existing guard as a manager, synced groups, bundle round trip; Storybook and Playwright.

### 5c. People: group change audit and history

- **Why:** a group carries access, so who changed it and when must be answerable (D40), more so once managers who are not administrators change it.
- **Risk addressed:** access gained or lost with no record, and a record that only a database query can read.
- **Outcome:** every change to a group is recorded, and its history is readable in the product.
- **Scope:**
  - Recorded: create, rename, delete; users and nested groups added or removed; managers and their rights; roles of every kind granted to or removed from the group; directory sync settings and the role granted by single sign-on.
  - Each entry names the group, what changed (before and after), who did it, and the source: manual, single sign-on, directory provisioning, import, template or an organisation membership change. One entry per member per group.
  - Close every unrecorded path, including those under Findings, import and template creation, and module routes. One shared service writes membership changes, and a test fails a write outside it.
  - **History** on each group, for organisation and project groups, with filters (time, kind, person) and export; an organisation-wide group history, which includes deleted groups. Reuse the History page's list and export (D41).
  - A person's own entry in the project History page and in a group's history read the same.
  - Entries hold identifiers, with names resolved when read, so an erased person is not named by a new entry.
  - Entries written before this phase are shown as they are; unrecorded past changes cannot be recovered, and the documentation says so.
  - History lasts as long as the audit retention period (one year in the retention policy), stated on the screen's help.
- **Policy:** access control, logging and retention; identify, verify, remediate review; update the policies.
- **Tests:** each change from each source records one entry, no entry for a change with no effect, who may read, another organisation refused, deleted groups; Storybook and Playwright.

### 5d. People: person hover card

- **Why:** a name in a picker, a member list or a record's owner badge does not tell two people apart or say who they are; the User asked for a hover detail of a person, including the handle (**Decided by: User**, deferred out of phase 4).
- **Risk addressed:** disclosing more about a person than the viewer may see (email, roles, groups), and a hover that cannot be reached by keyboard or touch.
- **Outcome:** one shared card, shown on hover, focus or tap for a person wherever a person is named, showing the display name and handle, and the email, groups and roles only to those phase 5 and the personal-data rules allow.
- **Scope:** one `PersonHoverCard` over `PrincipalBadge`, the pickers' options and the member tables; data from one lookup that applies phase 5's role visibility and omits what the caller may not see (the badge carries no organisation, so the lookup takes the record's organisation); the organisation's handles switch hides the handle; a group shows its kind and member count.
- **Policy:** access control and data classification; identify, verify, remediate review.
- **Tests:** what each caller sees, handles off, another organisation refused, keyboard and touch; Storybook (`LongText`) and Playwright.

### 6. MCP: missing lookups, Decision drafting, response size

- **Why:** a tool that requires an identifier is unusable if nothing lists it.
- **Risk addressed:** unusable create tools, invented identifiers, and responses over the client's limit.
- **Outcome:** every required identifier is discoverable, and large lists fit.
- **Scope:**
  - People (three tools, below).
  - Lookups: Pain Point types; the Compliance gaps (action types, relationship types, standard versions, project assignments, evidence, reviews) and any other found by the guard below.
  - People:

    | Tool | Returns | Who may call it |
    | --- | --- | --- |
    | `get_current_user` | The caller's identifier, display name and handle | Any token |
    | `find_assignees` | Users, organisation groups and project groups that a record in the project accepts: type, identifier, display name, handle; search (name, handle or email) and a limit | Whoever can view the project |
    | `list_project_members` | Members with their effective roles, and the project's groups with their members | The member list as phase 5 allows |

    `find_assignees` matches exactly what the API accepts (`services.principals.validate_principal`) and is a project route, so a token limited to projects still applies. It returns no email address, and says whether a person has access, and with which roles, only to a caller phase 5 allows. If two results still look alike, the tool description tells the AI to ask the person. Read the access control and data classification policies first.
  - Decisions: create, edit and submit drafts. Approval stays as it is.
  - `list_requirements`: summary fields by default, `limit` and `offset`, a `detail` option. `list_artefact_link_types`: each type list once.
- **Guard test:** every required `*_id` parameter names, in its description, a registered tool that lists it.

### 7. MCP: read how a project is configured

- **Why:** an AI that does not know a project's types, fields, states and gates guesses, and is refused.
- **Risk addressed:** invalid records, missing required custom fields and wasted calls.
- **Outcome:** one `get_project_configuration` tool with a `sections` option (D24), over a matching REST route.
- **Scope:**
  - Core sections: general settings (change requests, AI approvals, role visibility, handles), parent project and inheritance, enabled modules, the caller's own roles, components and categories, stages and workflows, types and custom fields, lifecycles with the states in use, approval policies and separation, code prefixes, link types, scoring schemes, terminology and navigation names, tags and external systems.
  - Values are the effective ones, after inheritance and hidden organisation defaults.
  - Modules add their own settings through a new generic `ModuleDefinition` hook; a test fails for a module with neither the hook nor a reason.
  - Each section applies the permission of the existing read; a section the caller may not read is named as withheld, not silently missing.
  - Fields are listed explicitly, never a dump of a settings table: no secret, credential or integration configuration.
  - Read only. Changing settings through MCP is not in this plan.
- **Tests:** permissions per section, inherited values, no secret fields, the module guard.

### 8. MCP: toolset filtering

- **Why:** every connected AI loads every tool definition.
- **Risk addressed:** cost on each session, client tool-count limits, and poorer tool choice.
- **Outcome:** a connection can ask for the toolsets it needs.
- **Scope:** `X-Reqtrack-Toolsets` header and `?toolsets=` option; core tools grouped (projects, requirements, changes, reports, stages, actions) and one toolset per module; tools of modules disabled for the connection's default organisation or project are omitted. Filtering is visibility only: the backend's authorisation is unchanged. Document how to choose.
- **Tests:** lists per option; a hidden tool cannot be called; two concurrent sessions do not affect each other (the manifest cache is shared).
- **Built:** `mcp-server/toolsets.py` (registry, rules) and `toolset_filter.py` (middleware); `toolset` on each manifest entry. The lookups (`projects`) are always included (**Decided by: User**); `access` (permissions and roles) is added to the planned groups. A new core tool declares its `toolset`; phase 9 adds to `stages` and phase 10 adds the `actions` toolset with its first tool. See `docs/decisions.md`, "Phase 8: MCP toolset filtering".

### 9. MCP: stages, workflows and component phases

- **Why:** a planning tool must create stages and read and move progress.
- **Risk addressed:** a stage move acting as an approval without the AI-approval opt-in; duplicate stages and components from retries.
- **Outcome:** the report's priority 1 to 3 stage and workflow capabilities are available.
- **Scope:**
  - Tools: create, update, delete and list stages; workflows (project and organisation); transition; component stages, tracking and transition; phase plans.
  - **Gate in the REST route, not the tool:** over the MCP channel, entering a locked or closed phase, or leaving a locked one, requires the organisation and project AI-approval opt-in, and is audited "via MCP". The same for component transitions. Other moves are ungated.
  - New per-stage usage preview (requirements, change request proposals, component tracks, phase plans, baselines); delete requires `reassign_to` and keeps refusing baselined stages.
  - Duplicate stage, component and category names answer 409 on create. Existing duplicates are left alone.
- **Policy:** access control and change management; identify, verify, remediate review of the gate.
- **Tests:** the gate for each phase kind and both levels; uniform 403 kept; duplicate creates; usage counts.
- **Built:** `services/mcp_core_stage_tools.py` (20 tools in the `stages` toolset; transitions are `set_stage_status` and `set_component_stage_status`, since `move_*` means reordering); the gate in the two transition routes (`move_needs_ai_approval`, `detail.via`); `GET /stages/{id}/usage`; 409 on duplicate stage, component and category names; `name` optional on a stage update. See `docs/decisions.md`, "Platform review December 2026, Phase 9".

### 10. MCP: actions and ordering; stage reorder

- **Why:** component progress has to be related to actions and ordered stages.
- **Risk addressed:** work items kept outside the system, and a stage order that cannot be corrected.
- **Outcome:** actions and ordering are manageable through MCP; stages can be reordered everywhere.
- **Scope:** create, list, read, update, archive and unarchive actions; link, unlink, create-and-link; move a requirement; **new** stage move (REST, the stage settings screen, MCP).
- **Toolset:** the action tools declare `toolset="actions"`, a new core toolset in `mcp-server/toolsets.py` (phase 8).
- **Tests:** backend per route; Storybook and Playwright for stage reordering.
- **Built:** `services/mcp_core_action_tools.py` (12 tools in the `actions` toolset; `move_requirement` in `requirements`), `POST /projects/{id}/stages/{stage_id}/move` (`direction` or an idempotent `position`; `services/stage_order.py`) with `move_stage` in `stages` and an actions menu on the stage settings row; repeated `sort_order` values are renumbered by a move; an archived requirement answers 409 on a move; `MoveDirection` is validated. See `docs/decisions.md`, "Platform review December 2026, Phase 10".

### 11. Diagrams: drawn anchors are kept

- **Why:** where a person draws a line is a deliberate choice.
- **Risk addressed:** the drawing changes itself and the person must redo each end.
- **Outcome:** both ends stay where drawn (D1).
- **Scope:** carry both anchors through the connect callback and every creation path (direct, the dialog when no connection type exists, boundary boxes, transitions); store the block diagram anchor with the creation so the page is not left unsaved; a release on a box body leaves that end automatic; self-loops keep their slot rule; a line merged with an existing one keeps the existing anchor.
- **Tests:** story and Playwright for both editors, including the dialog path.
- **Built:** `onConnect` reports both points; `setDrawnAnchor` and `editAndSave` (block diagram, stored with the layout at once), the same for state machine transitions; the canvas reports a release on a box body, which creates the line with that end automatic; boundary lines and loops store nothing. See `docs/decisions.md`, "Platform review December 2026, Phase 11".

### 12. Diagrams: automatic placement

- **Why:** arranging many boxes manually is slow, and text-created diagrams have no layout.
- **Risk addressed:** unreadable diagrams.
- **Outcome:** an **Auto arrange** button on both editors.
- **Scope:** lay out each containment level from the innermost outwards, sizing parents to fit; direction left-to-right or top-down; line anchors and vertices return to Automatic (a confirmation only if any were set); notes move with what they point at; boundary boxes stay on their edge; one undo step; stored only on Save.
- **Tests:** pure layout tests (no overlap, containment, stable result for the same input); Storybook with long text (`expectStressStable` where it applies); Playwright.
- **Built:** `diagramArrange.ts` (engine, dagre per connected group, containers innermost first), `diagramArrangeNotes.ts`, `arrangeBlockDiagram.ts` and `arrangeStateMachine.ts` (the two mappings), `AutoArrangeMenu.tsx` (toolbar menu and confirmation, `ConfirmDialog` gains `confirmTone`). A block diagram arranges flat (its boxes are never nested on the canvas); boundary boxes go to the leading or trailing edge by shape. See `docs/decisions.md`, "Platform review December 2026, Phase 12".

### 13. Diagrams: text format, parser and API

- **Why:** typing and bulk editing are faster than drawing, and text can be reviewed, pasted and produced by an AI.
- **Risk addressed:** a text edit silently deleting or duplicating records.
- **Outcome:** a lossless text view with preview before apply.
- **Sign-off first:** the grammar and the removal rules went to the User before any code (signed off 2026-12-04: route attributes optional and kept when left out, nesting by indentation plus `parent=`, an unknown type is an error, header settings, notes and descriptions in the text). The reference is `docs/diagram-text-format.md`. Sketch:

```text
@diagram block
ELM-001 "Gateway" [Service]
  ELM-002 "Router" [Software]
+store "Telemetry store" [Database]
CON-004: ELM-001 -> ELM-002 [REST API] protocol="HTTPS"
+: ELM-002 <-> +store [SQL] via right left
```

```text
@diagram state
+start [initial]
STE-001 "Idle"
STE-002 "Running"
+start -> STE-001
STE-001 -> STE-002 : start [ready] / log
```

- **Rules:**

| Change in the text | Block diagram (a view of the model) | State machine (owns its content) |
| --- | --- | --- |
| New `+` line | Creates the record, after preview | Creates it |
| Edited line with a code | Updates the record, with before and after in the preview | Updates it |
| Box or state line removed | Removed from the diagram; the record is **not** deleted | Deleted, listed and confirmed |
| Connection line removed | No effect, and the preview says why (a connection shows whenever both ends are placed) | Transition deleted, listed and confirmed |

- Positions are not in the text: kept for existing boxes, a free place for new ones.
- A record the person cannot read appears as a locked line that cannot be edited or lost.
- Transitions have no code: match on ends, event, guard and action, then on ends where only one fits, so an edit does not delete and recreate (which would lose its comments).
- Server endpoints: format, preview, apply. Apply quotes the diagram `version`, goes through each record's own create and update paths (roles, audit) and is one transaction.
- **Tests:** `parse(format(x)) == x`; every drawable field is in the grammar or listed as excluded; permissions; stale version; limits on size and line count.
- **Built:** `diagram_text_syntax.py` (line model, writer), `diagram_text_parser.py`, `diagram_text_block.py` and `diagram_text_state.py` (read and plan), `diagram_text_common.py`, `diagram_text_fields.py` (every column carried or left out with a reason), `diagram_text_routes.py` (`GET .../text`, `POST .../text/preview` and `.../apply` for `/diagrams/{id}` and `/state-machine-diagrams/{id}`); `diagrams.set_connection_route`, `diagrams.save_notes` and `state_machines.save_notes` are new entry points. See `docs/decisions.md`, "Platform review December 2026, Phase 13".

### 14. Diagrams: text editor and MCP tools

- **Why:** the format is only useful where people and agents can reach it.
- **Risk addressed:** an API with no caller.
- **Outcome:** a **Text** tab on both editors and `format`, `preview` and `apply` MCP tools.
- **Scope:** shared editor component; errors by line and column; preview listing creates, updates, removals; unsaved drawing changes are saved or discarded before switching. Revise the architecture MCP guidance, which states block diagrams are read only.
- **Tests:** Storybook, Playwright, MCP.
- **Built:** a **Text** tab on both editors (`DiagramTextPanel`, `useDiagramTextTab`, `DrawingChangesDialog`; the shared `TextProblemList` also serves the report layout editors), and six MCP tools (`architecture_get_`, `preview_` and `apply_` for `diagram_text` and `state_machine_text`) with the guidance revised. See `docs/decisions.md`, "Platform review December 2026, Phase 14".

### 15. Diagrams: Mermaid import

- **Why:** diagrams already exist as Mermaid in documents.
- **Risk addressed:** re-keying, or an import that quietly drops content.
- **Outcome:** paste `flowchart` or `stateDiagram-v2` and get text in our format for the normal preview.
- **Scope:** one way; the person chooses default element and connection types; every unsupported statement is listed, never ignored silently; parse server-side with no script execution and no Mermaid runtime.
- **Tests:** supported subset, rejected syntax, our own Mermaid export read back.
- **Built:** `mermaid_import*.py` (a pure, bounded reader of `flowchart` and `stateDiagram-v2`; notices `unsupported` and `adjusted`) and `POST .../text/mermaid/parse`, which returns the draft with the converted lines added; **Import from Mermaid…** in the Text tab's actions menu (`MermaidImportDialog`). No MCP tool. See `docs/decisions.md`, "Platform review December 2026, Phase 15" and `docs/diagram-text-format.md`.

### 16. Diagrams: peek panel

- **Why:** checking what is inside a block should not cost your place or your unsaved edits.
- **Risk addressed:** navigating away and back repeatedly.
- **Outcome:** a read-only preview of a block's inner diagram or state machine (D3).
- **Scope:** shared side panel; opened from a badge on boxes that have something inside, the Selection card and the Outline, by keyboard too; a list when there is more than one; drill further with a back link; **Open** goes to the page; existing view permissions; double-click unchanged.
- **Tests:** Storybook, Playwright, an unreadable inner element.
- **Built:** `ModelElement.inner_diagrams` (the model lists each readable element's open diagrams of its inside, one query); `diagramPeek.ts` (choices, trail), `peekBadge.tsx`, `DiagramPeekViews.tsx` (read-only block and state machine drawings) and `DiagramPeekPanel.tsx` in a `wide` `SidePanel`; the badge, a **Preview inside** Selection card action and an Outline column open it, Open goes through the page's leave confirmation. The state machine badge is kept. See `docs/decisions.md`, "Platform review December 2026, Phase 16".

### 17. Navigation: back links, project trail, switchers

```mermaid
flowchart TB
    Trail["ProjectTrail: where am I (nested projects only)"]
    Back["BackLink: back to the list"]
    Return["ReturnLink: back to where I came from"]
    Switch["Title switcher: move to a sibling"]
    Trail --> Back --> Return --> Switch
```

- **Why:** one control per job.
- **Risk addressed:** nine variants that look and behave differently, and no sense of place in nested projects.
- **Outcome:** four shared controls, documented and checked.
- **Scope:**
  - `BackLink` shared by `RecordHeader`, the Compliance version view, the diagram selection panel, the organisation admin error states and the sign-in pages.
  - `ProjectTrail` mounted once for every project page, replacing the hand-written line on the overview. Confirm the ancestors endpoint applies the token's project scope.
  - One title component with a switcher slot replacing the three mountings.
  - Remove card headings that repeat the back label (Governance "Profiles").
  - Style guide pattern for all four; extend `scripts/check_record_header_back.py` to fail a hand-written back control.
- **Tests:** stories, `list` back keeps position, Playwright for the trail.
- **Built:** `BackLink`, `PageTitle` (the title with a `switcher` slot, also drawn by `ResourceMenu`) and `ProjectTrail` (mounted once in `Layout`); the diagram peek panel's own back control moved to `BackLink` too; the Governance Profiles and Own profiles sections are cards without a heading; `check_record_header_back.py` fails a hand-written back control. The ancestors and children endpoints did not apply a token's project scope on the organisation-administrator path; fixed. See `docs/decisions.md`, "Platform review December 2026, Phase 17".

### 18. Wording: a workflow "phase" becomes "status"

- **Why:** one word for two things on one screen cannot be read (D30).
- **Risk addressed:** a stage mistaken for its position in the workflow, wherever a project names stages "Phase".
- **Outcome:** a person reads "status" for a workflow position everywhere.
- **Scope:**
  - Screens, field help, errors, notifications, reports, exports, API and MCP descriptions, the agent skill, glossary and documentation.
  - "Starting status", "Status type" (was phase kind), "Status schedule", "{Component} statuses", "Workflows and statuses", "{Stage} status overdue".
  - State column becomes Notes; "{Stage} status" wherever a record's own Status is also shown (D31).
  - Unchanged: API fields such as `phase_id`, the `/stage-phases` address, notification and report column keys, database names.
  - An import file with a released "Phase" column heading is still accepted.
  - Tools and text added by phases 7 and 9 use "status" from the start.
- **Tests:** a check that fails the workflow sense of "phase" in user-facing strings; import of a file with the old heading; updated stories and Playwright specs.
- **Built:** the strings, descriptions and documentation say "status"; the component tracks table's State column is Notes, the requirement filter "{Stage} status"; the review-policy type `stage_phase` is labelled "Stage status"; `scripts/check_status_wording.py` (pre-commit, CI `docs` job, `backend/tests/test_status_wording.py`) guards it. No import carries a "Phase" heading, so no alias exists. See `docs/decisions.md`, "Platform review December 2026, Phase 18".

### 19. Delivery status: row controls keep their place and width

- **Why:** a control repeated on every row is found by its position.
- **Risk addressed:** the button is searched for on each row, rows change height when it wraps, and a column of unequal dropdowns is hard to scan.
- **Outcome:** the button is in the same place, and the dropdowns are the same width, on every row, at any window width, date text and phase name.
- **Scope:**
  - Move it to a fixed-width actions column, last, never optional, in both the stage and component tables (D28); absent for a person who cannot set dates, and on a "not applicable" track.
  - Keep each date range on one line; the Overdue badge may wrap, the button cannot.
  - One shared expected range cell and button for `StagePlanTable` and `ComponentTracksList`, with a shared `Tooltip` instead of `title` (also on the Table and Timeline view buttons).
  - Same column order in both tables, Owner before Progress.
  - Check the timeline view's button for the same defect.
  - Status pickers share one width in each table (D29), whatever the workflow, current status or unavailable-option reason.
  - Without the right to move it, show the status as text, aligned with the pickers (D32). The picker stays while a move is running, and where it explains why an option is unavailable.
  - Apply the same to every other `InlineSelect` repeated down rows (approval separation at both levels, people import, ports), and record the rule in the style guide's select pattern.
- **Tests:** `LongText` stories with `expectStressStable` for both tables, with mixed date states; a story asserting the buttons share one horizontal position and the pickers one width, with workflows of different status names; no picker for a person who cannot move; Playwright at a narrow width.

- **Built:** `DeliveryCells.tsx` (`StatusCell`, `ExpectedCell`, `ScheduleAction`) and `deliveryColumns.tsx` (`deliveryActionsColumn`, `DELIVERY_STATUS_WIDTH`); `DirectoryColumn.fixedWidth`; `fixedWidth` on `InlineSelect` and `LabeledSelect` with a tooltip only while the text is cut off (`useIsSelectClipped`), applied to the approval separation, people import and port selects; the timeline's button in its own slot; the view buttons are `ToggleButton`s. The Notes column stays before Actions. See `docs/decisions.md`, "Platform review December 2026, Phase 19" and the style guide's "Pattern: controls repeated down a table".

### 20. MCP verification with an AI client

- **Why:** required by `CLAUDE.md` (D9).
- **Risk addressed:** tools that pass tests but that an AI cannot find or call.
- **Outcome:** each new or changed tool exercised on the local stack by a fresh AI session with no repository context, from plain-language tasks.
- **Scope:** seeded local data and a temporary token; include one end-to-end planning task (create components and stages, link actions, report progress) with the AI-approval opt-in both off and on; fix and re-run; record tool, task and result in `docs/decisions.md`; revoke the token.
- **Built:** eleven sessions of fresh `claude -p` sessions over every new or changed tool, with the AI-approval opt-in off and on (the User approved switching it on for the local test records); six failures fixed (no way to create a block diagram, so `architecture_create_diagram` was added; the diagram text description; the module-disabled 404 hint; `move_requirement` and compliance assignment descriptions; `test_server.py` reading the Phase 6 `list_requirements` shape). See `docs/decisions.md`, "Platform review December 2026, Phase 20".

### R. Review: all changes together

- **Why:** the User asked to judge the result as a whole.
- **Risk addressed:** inconsistencies between phases that no single phase shows.
- **Outcome:** every item raised is fixed in place or becomes a numbered phase; website work starts only after sign-off.
- **Inputs:** a running local stack with seeded examples and a short list of what to try per phase.
- **Fixed in place during the review (2026-12-05):**
  - The Add member dropdown (`UserAutocomplete`) was clipped by the dialog's scrolling body; its list is now fixed-position, placed from the input, flips above when there is more room, and has a story that fails on the old code.
  - A new block or state machine diagram defaults to curved lines (migration 0219, create payloads, `docs/decisions.md`); existing diagrams keep their shape.
  - The peek panel's Open button is on the diagram title's line.
- **Raised and made phases:** R1 to R8 below (the status table lists each).
- **Raised after closing:** R9 (2026-12-06).
- **Closed:** the User closed the review on 2026-12-05 (**Decided by: User**). R1 to R9 are built before phase 21, so the website describes the product with them in place (**Decided by: Agent**); R8 follows R2.

### R1. Review: source of a group required by a governance policy

- **Why:** found in the User's review (2026-12-05, Manage users dialog): a group that is on the project because a governance policy requires it shows Source "Direct" and a separate "Required" badge, so the Source column misstates where its access comes from.
- **Risk addressed:** a reader believes the group was added by a project administrator and removes or edits it, or cannot tell why it is present.
- **Outcome:** the "Required" badge (`RequiredByBadge`, `strings.admin.requiredGroupBadge`) is removed from the members table and the project administration group lists; the Source column names the policy that requires the group (from `required_by`), through the same source wording as other provenance; a group that is both added directly and required shows both sources. Tests: story and Playwright for the row; the members table's long-text story stays stable.
- **Decided by:** User (direction); wording is the implementing session's.
- **Settled in the phase** (**Decided by: User**): the Source cell reads "By policy", for groups and for people, and hovering it names the policy (and, for a person, the group) instead of the cell naming it; the Groups table gains a Source column; the page is renamed from "{Project} groups" to "Groups".
- **Built:** `utils/accessSource` and `AccessSource` (a `HoverCard`) for the Members table, the Groups table (now `ProjectGroupsTable`, with a column chooser and a server `sort=source`) and the group panel; `required_by` and `added_directly` on the three API reads (`managed_grants.groups_added_directly`, `access_requirements`); `RequiredByBadge` removed. See `docs/decisions.md`, "Platform review December 2026, Phase R1".

### R1a. Review: creating records through the API is slow

- **Why:** found in the User's review (2026-12-05): loading the demonstration data takes about 20 minutes, mostly the 1,000 decisions of the project built from this repository's documents. Creating a decision is among its quickest steps; moving it through its states and tagging it cost the most. Performance work brought requirement creation down sharply, so the User asked whether the same is open here.
- **Risk addressed:** a write path that is slow for every person and AI client, not only for seeding (imports, MCP drafting, bulk edits), and demonstration, screenshot and verification runs that take far longer than needed.
- **Outcome:** the time of each decision step is accounted for (client, server, database, anything waited on), the optimisations worth having are implemented for decisions and for every other record type's creation, each pinned by a test, a new module gets them without rediscovering them, and the result is recorded in `docs/performance.md` with before and after numbers.

Starting measurements (2026-12-05, Docker on a Mac; not the baseline hardware):

| Measure | Value |
| --- | --- |
| 1,000 seeded decisions on the local stack | 13 minutes; 0.6 to 0.9 s a decision, no growth with the count |
| Calls per decision | 3 to 5, one at a time: create, tag, propose, submit, often approve |
| A whole seed run (6,096 requests) | About 13 minutes of requests; the decision calls are about 9 of them |
| Decision steps, median (total over the run) | Create 62 ms (67 s), tags 103 ms (102 s), propose 132 ms (141 s), submit 130 ms (139 s), approve 269 ms (90 s) |
| Requirement steps in the same run, median | Create 109 ms, update 294 ms, tags 109 ms, complete 46 ms |
| A new HTTP client for every call, as the seed makes | 25 ms for a health request, against 9 ms with one client |
| Earlier baseline (finding F7, Linux server) | Requirement create 34 to 39 ms p95, one user; a create runs 46 statements (O11) |

Possible causes, none yet verified:

| Candidate | How to test it |
| --- | --- |
| Statements per write: permission, lifecycle, approval policy, audit, terminology and link reads repeated in one request | Count and time statements per decision step; compare with requirement create |
| Notification email sent inside the request (`services.notifications.notify` calls `send_email`) | Time each step with mail working, unreachable and slow; the seed stacks have no mail host |
| Work repeated across the steps of one decision that a single call could do | Compare the step sequence with an import of the same records |
| The seed's own client: a new connection and client per call, no concurrency | Seed with one reused client; measure the difference |

- **Scope:**
  - Measure first, per step (create, tag, propose, submit, approve) and for requirement create and update, with statement counts and server timings (`perf/README.md`'s tooling, traces); repeat the key figures at T2 and T3.
  - Fix what the measurement shows in the product, then in the seed. A change to behaviour (for example sending notification email after the response, which changes what a failed delivery looks like) is put to the User first.
  - Guard the decision write steps against regression (with the check chosen below); findings go in the register with their guard.
  - **Every other record type**, core and module: measure each registered type's create (the scaling probes create one of each through the real endpoint) and its other write steps where it has them (submit, approve, transition), and the record import that uses the same paths. Apply the same optimisations, preferring a change to the shared path over a copy per type. Record a before and after table of statements and time per type; a type left unchanged has its reason.
  - **Future modules:** write the rule into `CLAUDE.md` ("Every Item Type and Module Is Profilable") as a standing instruction naming what a create and a write step do and do not do, and the shared helpers to use, with the how-to in `docs/modules.md`. How the rule is checked is chosen from what the measurements show (**Decided by: User**) and put to the User before it is built. A database statement count is repeatable in a test but cannot see a slow join; a time limit sees it but is only reliable in the performance runs on the baseline hardware. Any check is a generic `ModuleDefinition` mechanism, with no per-module edit to a core file.
  - Seed and screenshot runs: decide with the User whether screenshot runs load fewer decisions (no screenshot entry names that project) or restore a saved database.
- **Policy:** a change to how audit or approval writes are made needs the logging and change management policies and the identify, verify, remediate review.
- **Tests:** guards for what is optimised and for future types, of the kind chosen after measuring, each shown to fail on the slow shape it guards against; the audit events and notifications of each step unchanged.
- **Decided by:** User (investigate as review phase 1a; review every other record type's creation, aim to apply the same optimisations, instruct future modules to use them, and choose the check after measuring); the measurements and candidates are the implementing session's.
- **Settled in the phase** (**Decided by: User**): every lookup table is reused within a write request, with invalidation and a limit on its size; notification email is sent after the commit; the existing calls only (no combined create-and-walk call); the demonstration seed gains an option that loads only what tests and screenshots use; the guard is a statement ceiling per write request.
- **Built:** `app/lookup_cache.py`, `services/after_commit.py`, `seed_demo_data.py --for-testing`, `WriteCeilings` on every scaling probe with `test_write_ceilings.py`, and the `write_steps` performance scenario. Before and after figures for every type are in `docs/performance.md`, "Write paths". See `docs/decisions.md`, "Platform review December 2026, Phase R1a".

### R2. Review: By component rows in two tiers

- **Why:** found in the User's review (2026-12-05, Project status page, By component): one line per track is wide and hard to scan; Component and Stage should stay at the outer level with the remaining width split into two lines.
- **Risk addressed:** a wide single-line row pushes controls off screen at narrow widths; a two-tier row must not break sorting, the column chooser, or the long-text rules.
- **Outcome:** each row shows Component and Stage as outer cells; beside them an upper line of Progress, Current status and Owner and a lower line of Expected, the calendar control and Notes. The header mirrors it in two lines, every label a sort control (`useUrlSort`, server or client as today); the shared Sort by and Order field stays. Optional fields stay hideable in the column chooser, and a hidden field leaves its slot, not a gap. The two-tier layout is a shared `DirectoryTable` variant (not a one-off in `ComponentTracksList`), the stage plan table is checked for the same shape, and the story has a `LongText` variant with `expectStressStable`. Per phase 19, the status dropdown keeps its fixed width and the calendar button its place.
- **Interpretation to confirm:** "Phase" in the request is read as the Stage column (a workflow phase is now a status, phase 18).
- **Reuse:** the org Users table (R8) is the second user of this variant, so it is built generally, driven by a column definition that names each field's line, not by the By component list.
- **Decided by:** User (layout and header sorting); the shared variant is the implementing session's.
- **Settled in the phase** (**Decided by: User**): Component and Stage are the outer cells; both Project status tables take the layout, the administration list stays one line; a hidden field's partner moves up; the tables sort by header, and Sort by and Order appear above them only where the header is not shown (neither table had the fields the scope above assumes). On review of the built rows: "Not applicable" is the status of a track that does not apply, and the other notes sit under the component's name; headings have help and a divider between a column's two; Component and Stage are centred; the current status's dates and the whole stage's dates are both shown, each with a button that opens the dates of every status; the notes have no heading or sort, and a row with no dates shows a dash; a calendar view became phase R10.
- **Built:** `DirectoryColumn.tier` and `under` with `components/directoryLines`, `stackedSort` with `StackedSort`, `deliveryLines`; two-line tables stack as cards under 49rem of their own room; the status column is 12rem; `CurrentDatesCell`, `PhaseDatesEditor` and `PUT .../stages/{id}/phase-plans`. See `docs/decisions.md`, "Platform review December 2026, Phase R2".

### R3. Review: Add to diagram menu

- **Why:** found in the User's review (2026-12-05): "Add existing elements" is the common first move, yet it sits below the element-type groups, and a group needs a click to open.
- **Risk addressed:** the first action is hard to find; opening by hover is a change to the shared `ActionMenu` (every menu in the product), where it is unreliable on touch screens and for keyboard use, and a pointer crossing a group opens it by accident.
- **Outcome:** "Add existing elements" is the first row of the menu in bold. Groups open when the pointer rests on them for a short moment and still open on click and by key, so touch and keyboard are unaffected; the behaviour is a generic `ActionMenu` option the diagram menu turns on, not a diagram-only copy, and the style guide's "Pattern: action menu" is updated. Stories assert the order, bold row and hover open.
- **Decided by:** User (order, bold, hover); the delay and the shared option are the implementing session's.
- **Settled in the phase** (**Decided by: User**): only the group rows open on hover, not the toolbar button; opening a group closes the other; "Add note" is the second row and the "Other" heading is gone.
- **Built:** `openGroupsOnHover` and `ActionMenuItem.emphasised` on the shared menu, used by both diagram editors' Add menus; `Popover steady`; the resize loop messages of the diagram editors fixed (`Popover`, `LifecycleTrack`, `useMeasuredSizes`). Backend faults the browser runs exposed were fixed in the phase (**Decided by: User**): uvicorn 0.55.0 with `BACKEND_WORKER_HEALTH_TIMEOUT`, a deadlock answered 409, and failures inside a deleted project or organisation answered 404. See `docs/decisions.md`, "Platform review December 2026, Phase R3" and its backend faults entry.

### R4. Review: peek panel fills the height and can be resized

- **Why:** found in the User's review (2026-12-05): the preview canvas has a fixed 440 px height, so the panel leaves empty space under it, and its width is fixed at 760 px.
- **Risk addressed:** wasted space on tall windows and a cramped drawing; the canvas must still have a usable minimum on a short window.
- **Outcome:** the preview canvas takes all the vertical space under the title row, with a minimum height; the panel body scrolls only when the window is shorter than the minimum. The Open button is on the title's line (done in review). The panel's left edge is a drag handle that makes it wider or narrower, also by keyboard (arrow keys on the focused handle, with `role="separator"` and its value announced), within a minimum and the window's width, and the chosen width is kept for the session. It is a generic `SidePanel` option (`resizable`), not a peek-only copy, and the style guide's side panel pattern is updated. Stories at a tall and a short window, a story for the drag and the keys, and a Playwright check that the canvas bottom meets the panel bottom and that dragging changes the width.
- **Decided by:** User.
- **Built:** `SidePanel resizable="<key>"` with `SidePanelResizeHandle` (a focusable vertical `separator`: drag, arrow keys, Home and End) and `usePanelWidth` (minimum 320 px, at most the window's width, kept in `sessionStorage` under the key); `PeekFrame` in `DiagramPeekViews` gives the drawing the height under the title row (minimum `PEEK_MIN_HEIGHT`, 320 px). See `docs/decisions.md`, "Platform review December 2026, Phase R4".

### R5. Review: adding a connection on a diagram is slow

- **Why:** found in the User's review (2026-12-05): after joining two elements the connection takes the better part of a second to show.
- **Risk addressed:** a drawing action that feels laggy; the cause is not yet measured. The code in `DiagramEditorPage.addConnection` runs in sequence: save the diagram first if it has unsaved changes (`ensureSaved`), create the connection, then reload what the diagram shows (`connectionCreated`), so up to three round trips and a rebuild of the view happen before the line appears.
- **Outcome:** measure first (time of each request and of the render, on the local stack with a small and a large diagram, and the statements behind the create and the reload), then remove the largest part: draw the line at once from the create response and reconcile in the background, send no reload when the response carries what the view needs, and do no save when nothing is unsaved. A budget (the line is visible within 150 ms of the create response) is asserted in a story or Playwright check; the create and diagram-view endpoints are added to the scaling probe's checks if a statement count grows with the diagram.
- **Decided by:** User (the problem); the approach follows the measurement.
- **Built:** measured 313 ms (two boxes) and 914 ms (sixty) from the create response to the line; the line is now drawn from the response through `modelWithConnection` and `useDiagramEditor.addConnection`, with the drawn ends kept in the layout at once and one background model read instead of three, now 79 ms and 106 to 131 ms. The budget is 150 ms small and 250 ms large (`diagram-connection-speed.spec.ts`); the create and the diagram reads were already flat in statements (`test_architecture_connection_scaling.py`). See `docs/decisions.md`, "Platform review December 2026, Phase R5".

### R6. Review: diagram comments in the Selection card

- **Why:** found in the User's review (2026-12-05): a diagram's comments are reached only by a separate panel, though the Selection card already holds a record's comments when an element or connection is selected.
- **Risk addressed:** two places for comments on a diagram, one of them easy to miss; the Selection card must not gain a second copy of the thread.
- **Outcome:** with nothing selected, the Selection card shows tabs, Properties and Comments, where Comments is the diagram's thread (the same `DiagramCommentsPanel` thread, through the shared `Tabs`), with its count on the tab. The same applies to a state machine diagram's Selection card. A person who may not comment sees the thread read-only; the old entry point is removed in the same change, per "unreleased work is not legacy" only if it is unreleased (check `main`). Stories and a Playwright check that a comment added from the tab appears on the diagram's page.
- **Decided by:** User.
- **Settled in the phase** (**Decided by: User**): the tab strip is always on the card, beside Properties, rather than only when nothing is selected; the page-level Comments tab is removed (it was on `main`, so `?tab=comments` now opens Drawing).
- **Built:** `SelectionCard` (Properties and Comments tabs through the shared `Tabs`, count on the tab, back to Properties when another item is selected) used by `DiagramSelectionPanel` and `StateMachineSelectionPanel`; `ArtefactCommentsSection bare`; the thread is the page's existing `DiagramCommentsPanel`. No read-only mode: commenting needs only view access. See `docs/decisions.md`, "Platform review December 2026, Phase R6".

### R7. Review: project Members page tidy-up and finding Groups

- **Why:** found in the User's review (2026-12-05): two controls on the project Members page do not belong on it, and the User could not find where project groups are created.
- **Risk addressed:** a whole-list bulk action and a project-wide setting sit among the member controls, against the style guide's one primary action and actions menu pattern; project groups are created on a separate admin page (Project administration → Groups → New group) that nothing on the Members page points to, although the Members list shows groups and the Add member dialog offers them.
- **Outcome:** "Convert all inherited access to direct roles" becomes a row of the Members page's one actions menu (`ListActionsMenu`, with its existing confirmation); "Members' roles are visible to" moves to the project's Settings page (`admin/overview`), as a `HeadedSection` with its help, keeping the organisation-enforced state shown there. The Members page's actions menu gains a "Manage groups" row that opens Project administration → Groups, and the Add member dialog, when a search finds no group, says where groups are created and links to it. Stories and Playwright cover the menu row, the moved setting and the link.
- **Decided by:** User (both moves); the discoverability links are the implementing session's answer to the question.
- **Built:** the setting is a `HeadedSection` of the Settings tab; the Members tab has Add member and one actions menu (`ListMenuItems`) with **Manage groups** and the conversion, which now asks first (it had no confirmation); `UserAutocomplete.noMatchHint` and `AddMembersModal.groupsHref` carry the link in the Add member dialog. See `docs/decisions.md`, "Platform review December 2026, Phase R7".

### R8. Review: filters, badges and rows on admin lists (org Users, Groups)

- **Why:** found in the User's review (2026-12-05, screenshots of Organisation admin → Users and Project administration → Project groups): the Users filters are a card of six loose controls above the table (a search, a select and five checkboxes that wrap), and the Groups search is a sidebar card holding one field, which squeezes the table into a horizontal scroll. Both look added without a layout.
- **Risk addressed:** the same two screenshots show defects the rule on long text and grids exists to prevent: in the Users table the Roles column is cut off at the right edge, a handle breaks across lines (`@agen` / `ti`) and a service user's name breaks one letter per line.
- **Outcome:** one responsive filter treatment for lists inside an admin panel, shared by org Users, org Groups, project Groups and the other `FilterPanel` lists of the admin shells. With room (a wide window) the filters stay in the side panel, a real card with a title, the result count, the search and each field labelled. Narrow, they move above the table as one toolbar row: search and result count on the left, a **Filters** button (with the number of active filters) opening a `Popover` that holds the role select and checkboxes, the column chooser and Add on the right, and the active filters shown as removable chips. The switch follows the width of the list's own container, not the window, so a panel narrowed by the admin menu switches too. It replaces the per-list `layout="top"` and `layout="side"` choice, and the style guide's "Pattern: filter panel placement" is rewritten around it.
- **Also fixed here:** the Users table's columns (name, handle, roles) keep their width and show long values with `CellText` and a tooltip; the table never scrolls sideways because of the filters. Stories include a `LongText` variant at a narrow and a wide width, `expectStressStable`, and a Playwright check of both modes.
- **Badges wrap:** in the Users table a name cell holding several badges (`Service`, `No responsible party`, and any later ones) lets them wrap onto further lines under the name instead of squeezing the name (the service user shown as `R` / `e`). One shared wrapping badge row (`BadgeList`: `flex-wrap`, a fixed gap, each badge `flex: none`, the name given its own line and `CellText`) replaces the hand-laid badge spans next to names in the Users, Groups and Members tables; its story has a `LongText` variant with five badges.
- **Two-tier rows for Users:** the Users table has more columns than the window holds (Email, Name, Handle, Roles, and more behind the column chooser), which is why Roles is cut off. This phase applies the two-tier row built in R2 (outer cells for the identity, then two lines of fields) to the Users table so every column is visible at once without a sideways scroll, with its two-line sortable header. R2 builds the shared variant, so R8 follows R2; if R2 is declined for the By component table, this item is decided again. A column that stays hideable remains so through the chooser, and the choice between the two-tier row and the plain row is made by the width of the list, not by the list.
- **Decided by:** User (side panel when there is room, above the table with a popover when narrow; badges wrap; the two-tier idea for Users); the container-width switch is the implementing session's.

- **Settled in the phase** (**Decided by: Agent**): a list with only a search always uses the toolbar; the switch is at 1040px of the list's own box; the plain-row choice is the stacking the two-line table already has, with `compactLines` (36rem) for the Users table.
- **Built:** `FilteredList` (side card or toolbar with a Filters popover and chips, `useContainerWidth`), `FilterPanel` without `layout`, `BadgeList`, `useUnfilteredTotal`, `useRecordFilterChips`, `periodFilterChips`; the 13 `layout="top"` lists moved onto it; Users in two-line rows; organisation groups, project groups and Groups I manage open as pages whose members come from `GET .../groups/{id}/members` with the server-side add search. See `docs/decisions.md`, "Platform review December 2026, Phase R8".

### R9. Review: "server could not be reached" notices stay and stack

- **Why:** found in the User's review (2026-12-06, screenshot of the sign-in page): "The server could not be reached. Check the connection and try again." notices never time out and fill the screen, running off its top.
- **Risk addressed:** a short outage leaves a column of identical notices that must each be dismissed, covering the page, including after the person has been taken to the sign-in page.
- **Cause (read, not run):**
  - `hooks/useUnhandledRequestFailures` gives every notice `details`, and `ToastProvider` never removes a toast that has them.
  - Its repeat guard is a 15 second window, not "while the notice is shown".
  - `NotificationBell` polls every 30 seconds and does not catch a failure, so each failed poll adds another notice.
  - The notices belong to the application, not the page, so they remain on the sign-in page. The released code on `main` has this hook.
- **Outcome:**
  - A failure to reach the server (a network failure or a read that times out) shows **one** notice, however many requests fail. While it is shown the application checks the server at increasing intervals and removes it once the server answers; it can still be dismissed, and keeps its Reload action (**Decided by: User**).
  - Any other unhandled failure keeps today's behaviour (stays until dismissed), with no second notice for a text already on screen.
  - A background poll raises no notice: `NotificationBell` keeps its last list on failure, and `useLoadOnChange` with `intervalMs` handles a failed repeat for every caller.
  - Ending the session or signing out removes the previous session's notices.
  - The toast stack never runs off the window.
  - The style guide's request failure rule is updated.
- **Scope note:** removing the notice does not reload the page, so a part that failed to load stays missing until the person reloads. The notice is replaced by a short "The server is reachable again." toast with Reload that times out (**Decided by: Agent**).
- **Tests:** stories for one notice across repeated failures after the repeat window, removal on recovery, no notice from a failed poll and removal at session end; a Playwright check that blocks the API, sees one notice, restores it and sees the notice go.
- **Decided by:** User (the problem; one notice cleared on reconnect); the remaining behaviour is the implementing session's.
- **Built:** `ToastProvider` `showToast` takes `key` (one toast per key on screen) and `onDismiss`, and its stack scrolls inside the window; `useUnhandledRequestFailures` shows one `server-unreachable` notice for every status 0 failure, probes `GET /health` through `utils/serverRecovery.watchForServer` (2, 4, 8, 16, then 30 seconds, and on `online`), replaces the notice with a four second "The server is reachable again." toast, stops when it is dismissed and removes its notices when the session changes (`sessionKey`); `useLoadOnChange` drops a failed timed reload and `NotificationBell` keeps its list on a failed read. See `docs/decisions.md`, "Platform review December 2026, Phase R9".

### R10. Review: calendar view on the Project status page

- **Why:** found in the User's review of phase R2 (2026-12-06): expected dates are hard to relate to one another in a table; the User asked for a calendar view, perhaps as another view style of the page.
- **Risk addressed:** overlapping or missing dates go unnoticed. The Timeline view draws only each row's whole range.
- **Outcome:** a Calendar view beside Table and Timeline, showing the expected dates of stages and component tracks status by status, with the same filters and the same editing as the other views.
- **Settle first, with the User:** the span (month, quarter, or a choice); what one entry is (a status's range, a start and an end marker); how stages and components are told apart and filtered; whether dates are edited through the dates dialog only or also by dragging; how overdue and today read; the layout on a narrow screen and the keyboard and screen-reader equivalent.
- **Decided by:** User (the view, as its own phase).
- **Settled with the User** (**Decided by: User**): a month grid with a Month, Quarter and Year choice; a component's whole range as an outer bar holding the bars of its stages (the User's drawing); hover on a bar for status and dates; **Show** (components and stages, components only, stages only); a click opens the dates dialog; dragging off by default, the held edge enlarged and highlighted, a few pixels inside each end as the grab zone.
- **Built:** `utils/deliveryCalendar.ts`, `DeliveryCalendar.tsx` (drawing, dragging), `DeliveryCalendarView.tsx` (controls, wiring), `.dc-*` styles, `usePhaseDatesEditor.apply`; a drag edits the statuses that define the derived whole range (`retimeStatuses`). See `docs/decisions.md`, "Platform review December 2026, Phase R10".

### 21. Website content

- **Why:** the published documentation must describe the product as reviewed.
- **Risk addressed:** wrong setup instructions (including the proxy block) and undocumented features.
- **Outcome:** pages updated for diagram text, placement, anchors, peeking, navigation, group managers and history, MCP tools, toolsets and deployment; glossary terms; screenshots where a page needs them (project administration images show the earlier "Project groups" menu entry; the Project status image shows one-line rows); the performance pages reviewed.
- **Built:** a Text view and Mermaid import page, the preview section on the block diagram page, the MCP overview's toolsets, configuration, stage and action sections, group history, navigation controls, the unreachable-server notice, write-path figures on the sizing page, seven glossary terms and thirteen retaken plus four new screenshots (`tests/playwright/docs-screenshots/manifest.ts` gained eight entries). Reading the retaken image found the diagram preview drawing 2 px high; fixed in `GraphCanvas`. See `docs/decisions.md`, "Platform review December 2026, Phase 21".

### S. Security review

- **Why / risk:** vulnerable dependencies and new surface (text and Mermaid parsers, people lookup, handles, role visibility, group managers, group history, configuration read, stage-move gate, proxy headers, port binding).
- **Outcome:** Dependabot, code-scanning and scan findings fixed; dependencies and pinned Actions upgraded; identify, verify, remediate for those areas; outcome in `docs/decisions.md`; policies' known gaps updated.
- **Built:** DOMPurify 3.5.1 in the frontend and the documentation site (three Dependabot alerts), the OpenSSL packages named in the mcp-server and converter images, three Action pins moved within their major, Mermaid import walking nested groups without recursion (found by hostile-input runs), every scan clean. GitTools v5 stays held (User chose v4.7.2). See `docs/decisions.md`, "Platform review December 2026, Phase S".

### C. Local CI test review

- **Why / risk:** a red pipeline found after the pull request.
- **Outcome:** every job in `.github/workflows/` run locally; failures fixed; skipped jobs listed with reasons.
- **Status:** started 2026-12-07. The User stopped the long local runs (backend suite, Storybook, images, Playwright) and let the pull request's pipeline run them; the static checks, build, scans and the first pipeline failures are fixed (`docs/decisions.md`, "Platform review December 2026, Phase C"). The User closed the phase and the plan on 2026-12-08 (**Decided by: User**); pipeline failures that remain on the pull request are fixed as they are found.

## Standing checklist per phase

- Tests as listed; backend `pytest` one invocation at a time; `scripts/check_mypy.py` at zero.
- UI: Storybook, Playwright, style guide patterns, formal wording, field help.
- MCP: skill and generated tool references updated; formal tool descriptions.
- `docs/decisions.md` (with who decided), `docs/solution-architecture.md` and `README.md` where affected.
- Seed scripts (`seed_demo_data.py`, `seed_e2e_dataset.py`) and `perf/` kept working; new list or export paths profiled.
- No commit by the agent.

## Risks

| Risk | Mitigation |
| --- | --- |
| The text format is the largest item and the least settled | Grammar sign-off before code; phase 15 can be dropped without affecting 13 and 14 |
| Merging omitted fields differs between REST and MCP | Stated in each tool description; tested per tool |
| `list_requirements` returning summaries changes a released tool | `detail` restores the full record; stated in release notes |
| Loopback MCP binding breaks a remote proxy on upgrade | Release note and deployment page name `MCP_BIND_ADDRESS` |
| Figures above come from the unmerged traceability branch | Re-run the manifest count when phase 1 starts |

When the table reads complete: move this file to `docs/plans/completed/` and run `scripts/check_doc_links.py`.
