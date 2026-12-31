---
sidebar_position: 2
---

# Glossary

Terminology introduced across this site, gathered into one alphabetical reference. Each entry links back to the page that explains it in full.

#### Action

What happens at the moment a transition is taken, for example "sound the alarm". It is drawn after a slash, following the event and the condition: `event [condition] / action`. It is text for readers and is never run. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Activity

What goes on for as long as a state is active, for example "monitor the temperature". It is drawn as a `do /` line in the state. It is text for readers and is never run. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Advisory stakeholder vote

A visible approve/reject signal a stakeholder can cast on a change request. It never approves or rejects the change itself — only a manager's or administrator's explicit decision does. See [Change requests and baselines](../concepts/change-requests-and-baselines.md).

#### Alias code

The code a requirement has in one of its further components and categories, for example `HW-IF-017` beside its own `SW-PERF-014`. It names the same requirement: one text, approval, discussion and set of links. Removing the requirement from that component retires the code, which is never reused and still opens the requirement; **Make independent** turns it into a requirement of its own. See [Core Features → Components on every record](../core-features/components-on-records.md#requirements-in-several-components).

#### Allocation

A link of the type Allocated to from a requirement to an element of the architecture. Placing an element in a component suggests the requirements of that component for allocation; a person accepts or dismisses each suggestion. See [Allocation](../modules/system-architecture-module/allocation.md).

#### Announcement

A short plain-text message written by a server administrator (for the whole platform) or an organisation administrator (for that organisation), with a severity (shown by colour, icon and name) and a start (now by default) and an optional end time. It shows on the login pages when flagged, and as a banner after sign-in that can be made not dismissible, and can be sent once as a notification. See [Server administration](../workflows/server-administration.md#messages) and [Administering an organisation](../workflows/administering-an-organisation.md#messages).

#### Approval policy

A governance setting that names the roles and groups that may approve a record type, either beside its usual approvers (**May also approve**) or alone (**Only these may approve**). It may be limited to one type of the record, such as one requirement type. See [Lifecycle and approval policies](../modules/traceability-governance-module/lifecycle-and-approval-policies.md#approval-policy).

#### Area (service blueprint)

A band of a service blueprint that groups lanes, such as Customer actions or Backstage actions. A dashed line of visibility or interaction can be drawn above an area. See [Service blueprint](../modules/workflow-capture-module/service-blueprint.md).

#### Attach point

One of the eight points on the edge of a box (the four corners and the four midpoints) where a line meets it. A box shows its points only while the pointer is near it, while it is selected and while a line is drawn nearby. Left automatic, a line uses the point nearest its other end; the end of a selected line can be dragged to another point on the same box. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md).

#### Audit trail

The record of security- and administration-relevant events (logins, permission grants, password changes), independent of any one requirement's own change log — *who did what* across the system. See [Discussions, notifications, and audit](../concepts/discussions-notifications-and-audit.md).

#### Auto arrange

A toolbar action of both diagram editors that places the boxes or states by the lines between them, **Left to right** or **Top to bottom**, with no overlap. Attach points and vertices return to Automatic, and one **Undo** step reverses it. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md).

#### Baseline

A permanent snapshot of every requirement that was in draft or reviewed status at the moment a project stage was approved. Answers "what did we commit to" reliably, even after later changes. See [Change requests and baselines](../concepts/change-requests-and-baselines.md). A baseline can also hold a module's records (the architecture), and can be taken manually without a stage; see [Baselines](../modules/system-architecture-module/baselines.md).

#### Baseline check

A test that must pass before a baseline is taken and, if the project's baseline policy chooses, before a record is approved or moves forward along its status path. A failing check refuses the whole baseline, the approval or the status change and lists what failed. See [Baseline policies](../modules/traceability-governance-module/baseline-policies.md).

#### Boundary box

A box on a block diagram that stands for a connection crossing the boundary of the diagram's element: one end is inside the element and the other outside. Its outline shows the direction (a point on the right is an input, on the left an output). Connections of the layer below can be marked as realising it. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md).

#### Bridged line

A dashed line on a block diagram that stands in for an element hidden by a [view switch](#view-switch). It joins the two elements either side of the hidden one. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md).

#### Call (workflow step)

A task whose work is another Approved workflow, named in the step's **Calls** field. The step is drawn as a call activity and the called workflow lists it under **Used by**. A call cannot form a loop. See [Reuse and replacement](../modules/workflow-capture-module/reuse-and-replacement.md#calling-another-workflow).

#### Change log

The formal, versioned history of a requirement or change request: who changed what, and when, as part of the governed content itself — distinct from its discussion thread. See [Discussions, notifications, and audit](../concepts/discussions-notifications-and-audit.md).

#### Calendar view

A view of the Project status page, beside Table and Timeline, that draws the expected dates of stages and component tracks on month grids. See [Stages and baselining](../core-features/stages-and-baselining.md#calendar-view).

#### Carried-over link

A link copied from another record, shown with a note saying where it came from until a person confirms it. See [Links and traceability](../core-features/links-and-traceability.md#carried-over-links).

#### Change request

The only way to modify a locked (Approved or Completed) requirement: a proposal with its own reasoning, targeted fields, and an explicit approve/reject decision from a project manager or administrator. See [Change requests and baselines](../concepts/change-requests-and-baselines.md).

#### Check runner

The person a project's baseline checks run as when [Governance health](#governance-health) is kept as a snapshot. See [Governance health](../modules/traceability-governance-module/governance-health.md#baseline-checks-and-who-runs-them).

#### Child step

A step nested under another step in the outline. The parent is drawn as a sub-process with a counted marker that opens a preview of its steps. See [BPMN view](../modules/workflow-capture-module/bpmn-view.md#child-steps).

#### Choice

A diamond in a state machine diagram. The conditions (guards) on its outgoing transitions decide which path is taken. It can carry a symbol label, text drawn inside the diamond or beside it. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Close the loop

Recording that the requesters of an [enhancement request](#enhancement-request) were told its outcome once it was delivered or rejected. Nothing is sent to them. See [Product Feedback → Relationships and closing the loop](../modules/product-feedback-module/relationships-and-closing-the-loop.md#closing-the-loop).

#### Commercial licence

The second licence the product is offered under, for organisations that cannot or do not wish to meet the terms of the AGPL. Terms are agreed with the licensor. See [Licensing](licensing.md).

#### Composite state

A state that holds other states, drawn as a frame around them, for example "Running" holding "Warming up" and "At speed". See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Condition (guard)

A condition, written as text, that must be true for a transition to be taken, for example "battery low". It is shown in square brackets after the event, and the lines leaving a choice are told apart by their conditions. The stored and exported name of the field is `guard`. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Component placement

The place a record sits in the project's component and category tree. A record other than a requirement can hold several, for example *Hardware / Cooling* and *Software*, and lists, search, reports and exports can be filtered by them. A requirement has one own place and may sit in further places called aliases. See [Core Features → Components on every record](../core-features/components-on-records.md).

#### Configuration requirement

What a project must have set up: a module (or a part of one) that is on, a configuration check that passes, such as a compliance standard being assigned, or a project setting that holds a value. A profile's module or setting row can also turn a module on or set a value, once or with a lock. Each has a level (Note, Warning or Blocking); a Blocking requirement that is not met refuses a stage or manual baseline. A requirement whose module is off reports "Module not enabled" and is never skipped, and only an Enforced governance profile keeps its module on. See [Configuration requirements](../modules/traceability-governance-module/configuration-requirements.md).

#### Connection

A record of a link between two elements of the architecture, such as a REST API between a gateway and a service. It has a [connection type](#connection-type), an optional protocol, and an optional [port](#port) at each end. See [Elements, ports and connections](../modules/system-architecture-module/elements-ports-and-connections.md).

#### Connection type

The kind of interface a connection is, such as REST API, message queue or I2C bus. Types are organised in groups (Serial bus holds I2C and SPI), set how a line is drawn, and can be one-way or two-way. See [Elements, ports and connections](../modules/system-architecture-module/elements-ports-and-connections.md).

#### Cost of Delay

A Pain point scoring model that adds User/business value, Time criticality and Risk reduction / opportunity enablement with equal importance. See [Pain point scoring](../modules/context-strategy-module/pain-point-scoring.md#the-criteria).

#### Consistency ratio

A measure of how far the answers of a [pairwise comparison](#pairwise-comparison) contradict each other. 0 is no contradiction, and it is usual to review the answers above 0.10. See [Pain point scoring](../modules/context-strategy-module/pain-point-scoring.md#importance-by-pairwise-comparison).

#### Contributor licence agreement (CLA)

The agreement a contributor signs before a contribution is accepted. It lets the licensor offer the contribution under both the AGPL and the commercial licence. See [Licensing](licensing.md) and [Contributing](contributing.md).

#### Cross-project counting

The organisation's choice of which links into parent and child projects a status screen counts: those into projects the person can open, or all of them. Baseline and approval checks always count all. See [Cross-project traceability](../modules/traceability-governance-module/cross-project-traceability.md#who-sees-what).

#### Custom field

A project-defined attribute (short text, long text, checkbox, or option list) attached to requirements or change requests, versioned alongside every built-in field. See [Custom fields, terminology, and templates](../concepts/custom-fields-terminology-and-templates.md).

#### Default failure mode

A workflow's statement of what happens when an activity fails and has no failure path of its own. It satisfies the [flow check](#flow-check) for every activity without a failure path. See [Flow check](../modules/workflow-capture-module/flow-check.md).

#### Diagram text

The text form of a block diagram or state machine diagram: a header line, then one line per element, connection, state, transition or note, edited in the **Text** tab. See [Text view and Mermaid import](../modules/system-architecture-module/text-view.md).

#### Diagram text preview

The list of changes an edited diagram text would make, or the problems in it by line and column, shown before anything is written. **Apply** is available only for a clean preview of the current diagram version. See [Text view and Mermaid import](../modules/system-architecture-module/text-view.md#previewing-and-applying).

#### Direct grant

A project role assigned to one specific user — the default and simplest way to grant access, as opposed to a [project group](#project-group). See [Roles, groups, and access control](../concepts/roles-groups-and-access-control.md).

#### Discussion thread

Informal comments (which can carry file attachments) for the conversation around a requirement or change request, kept deliberately separate from its formal [change log](#change-log). See [Discussions, notifications, and audit](../concepts/discussions-notifications-and-audit.md).

#### Display note

A short line of text, up to 500 characters, drawn inside an element's box on every diagram that places it. It differs from a note, which belongs to one diagram. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md).

#### Domain

A name that element types and connection types of the System Architecture module can be in, such as Software, Hardware or Mechanical. An organisation and each project can add its own; a type in several domains is listed under each, and a type in none fits every domain. See [Elements, ports and connections](../modules/system-architecture-module/elements-ports-and-connections.md#domains).

#### Element

A part of the product: a service, a board, a datastore. It has a code (`ELM-001`), a type, an optional parent and any number of [ports](#port). Elements are drawn as boxes on block diagrams, each at least as large as its symbol, code and name need. See [Elements, ports and connections](../modules/system-architecture-module/elements-ports-and-connections.md).

#### End reason

Why a record ended. A withdrawn record has **Superseded** (a successor replaces it), **Retired** (nothing replaces it) or **Revoked** (an approval is taken back, with a required note); an abandoned record has **Not needed**, **Replaced** or **Inactive**; **Other** serves both. An organisation and a project can name their own reasons over these kinds. See [Lifecycles](../core-features/lifecycles.md#end-states-how-a-record-leaves-its-path).

#### End state

One of the standard kinds a record's state can have when it is in force or has left it: Approved, Completed, Withdrawn, Abandoned or Rejected. Every record type declares which of its own states are which kind, so a list, a badge and a report say the same thing for every type. See [Lifecycles](../core-features/lifecycles.md#end-states-how-a-record-leaves-its-path).

#### Enablement

The org-tier switch turning a [module](#module) on for one specific organisation, among whichever modules it's entitled to. See [Modules → Overview](../modules/overview.md).

#### Enforcement level

How firmly a [traceability rule](#traceability-rule) is expected to hold: Note, Warning or Blocking. Only a Blocking rule can refuse, and only through a baseline policy. See [Status and enforcement](../modules/traceability-governance-module/status-and-enforcement.md#enforcement-levels).

#### Enhancement request

A proposed solution someone asked the product for, kept in the Product Feedback [module](#module) with a triage lifecycle, [weighted demand](#weighted-demand) and a score. It is a solution; the Pain Point it addresses is the problem. See [Product Feedback → Overview](../modules/product-feedback-module/overview.md).

#### Entitlement

The server-tier licensing lever controlling whether an organisation is allowed to use a given [module](#module) at all, independent of whether the organisation has actually turned it on. See [Modules → Overview](../modules/overview.md).

#### Entry action

What happens each time a state is entered, for example "start the motor". It is drawn as an `entry /` line in the state. It is text for readers and is never run. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Event

What triggers a transition in a state machine diagram, such as `overpressure`. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Exit action

What happens each time a state is left, for example "stop the motor". It is drawn as an `exit /` line in the state. It is text for readers and is never run. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### External reference

A pointer from a record to an item in another tool, made of a system, a key and an optional link, role and note, for example the Jira ticket `PROJ-123` a requirement came from. Every record type can carry them. See [External references](../core-features/external-references.md).

#### External system

An outside tool (Jira, ServiceNow, GitHub or your own) that an external reference names, kept as a list by the organisation that each project can add to or hide from. A system can have a **link template**, an address with `{key}` in it that turns a bare key into a link. See [External references](../core-features/external-references.md#the-list-of-systems).

#### Final state

The ringed dot where a state machine diagram ends. A final state has no outgoing transitions and can carry a symbol label, text drawn inside the ring or beside it. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Flow check

The check of a workflow's structure that lists errors (a step with no way out, an unreachable step, an activity with no failure path and no default failure mode) and warnings. Submitting and approving a workflow are refused while errors remain. See [Flow check](../modules/workflow-capture-module/flow-check.md).

#### General (Pain Point scores)

The part of a Pain Point's scores that applies to the whole Pain Point: every criterion's level, and the default for the criteria scored per persona. A persona that differs adds its own levels, which override General for that persona. See [Pain point scoring](../modules/context-strategy-module/pain-point-scoring.md#scoring-a-pain-point).

#### Governance health

What a project has achieved against its governance: progress per record type, reviews due and baseline check results, computed on demand or kept as a snapshot, on the Governance health tab of [Project status](#project-status). See [Governance health](../modules/traceability-governance-module/governance-health.md).

#### Governance profile

A named set of lifecycle, approval, review and baseline policy that an organisation applies to projects. Its mode is Enforced, Default or Opt-in. An Enforced profile keeps Traceability & Governance switched on in the projects it applies to. See [Profiles](../modules/traceability-governance-module/profiles.md).

#### Group manager

A user, or a group standing for its members, who adds and removes the members of an organisation group or a project group without any other administrative right. **May appoint managers** also lets them add, change and remove managers. Managers find their groups under **Groups I manage**. See [Roles, groups, and access control](../concepts/roles-groups-and-access-control.md#group-managers).

#### Guard

Another name for a [condition](#condition-guard) on a transition.

#### Handle

A short name, such as `@vanbergj`, unique within an organisation, that identifies a member where a person is chosen and in member lists. It is generated from the person's name by the organisation's rule, can be changed by the person or an administrator, and is never given to anyone else once it has been used. See [Administering an organisation: Handles](../workflows/administering-an-organisation.md#handles).

#### Hover card

The small card a person's name opens on hover, keyboard focus or tap. It shows the handle and email address, and in a project the person's project roles, to the extent the viewer is allowed to see them. Escape closes it. See [Roles, groups, and access control](../concepts/roles-groups-and-access-control.md#person-hover-card).

#### Member role visibility

The setting that decides whether everyone who can view a project, or only its project managers, can see members' effective roles. A project follows its parent project, then the organisation, until it sets its own value, and an organisation can limit every project to project managers. See [Administering a project: Who can see members' roles](../workflows/administering-a-project.md#who-can-see-members-roles).

#### Imported person

A named record standing in for someone an import bundle names who is not a member of the importing organisation. It cannot sign in or hold access, shows an **Imported** badge, and keeps only a display name. See [Zip export/import](../core-features/zip-export-import.md#imported-people).

#### Identity (requirement identity)

The part of a requirement that never changes once created: its project, component, category, generated ID, creator, and end state. Distinct from its versioned content. See [Requirements, versions, and the lifecycle](../concepts/requirements-versions-and-lifecycle.md).

#### Import mode

The choice made when importing a [setup file](#setup-file). **Merge** adds and updates what the file names and leaves everything else as it is. **Replace** also removes, from each selected section, what the file lacks, except where the preview shows that it is kept, and asks for confirmation before it imports. See [Setup files](../modules/traceability-governance-module/setup-files.md).

#### Initial state

The filled dot where a state machine diagram starts. An Active diagram needs exactly one initial state at the top level. It can carry a symbol label, text drawn inside the dot or beside it. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Leader

A line from a note on a block diagram or a state machine diagram to what the note describes: a box or a drawn connection line (block diagram), a state or a transition (state machine diagram), or a free spot on the drawing. A note can have several. A leader can start at any attach point of the note, pass through vertices, be straight or smooth, and have an arrowhead or a dot at either end. Drag from an attach point of a note to draw one; select it to change where it ends, where it starts and how its ends look. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md).

#### Licences

A built-in, read-only group on the Policies page, readable without signing in: the **Product licence** (the licence the application is offered under, with links to its text, its source code and the commercial licence), the **Third-party components** (every library and program the published images contain, with its licence, where it is used and its licence text) and the **Fonts**. It is generated from the build, not written or published by an administrator, so it has no versions, audience or acceptance, and it is separate from the [policies](#policy) the page also lists.

#### Lifecycle (requirement lifecycle)

The fixed sequence a requirement moves through: Draft → Under review → Approved, with Withdrawn available as an exit from Approved and Abandoned as an exit from Draft or Under review. See [Requirements, versions, and the lifecycle](../concepts/requirements-versions-and-lifecycle.md).

#### Line hop

A small arc drawn where one line crosses another on a block diagram or a state machine diagram, so the crossing is not read as a junction. It is the **Line hops** setting of the diagram, off by default. Of two crossing lines, the one that sorts later by its identifier is drawn over the other; connections, transitions and leaders are all lines. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md) and [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Line shape

How a line runs between its two ends on a block diagram or a state machine diagram. **Straight** draws segments through the line's vertices. **Curved** leaves each box straight out of the side or corner it meets and bends only as much as the positions of the boxes need, so it needs no vertices (with vertices it passes through them and still leaves each box outward). **Spline** draws a curve through the vertices, and is straight when the line has none. The diagram has a **Default line shape**, and a connection, transition or note leader can give its own shape or follow the default. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md) and [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Link

A typed relationship between two records of the same project (or a parent and child project), shown in the **Links** panel on both records. Its [link type](#link-type) names it from each end. See [Links and traceability](../core-features/links-and-traceability.md).

#### Link request

A request from a person who may not change a link to the people who hold the **Link** permission, to remove the link or to confirm it, with a required reason. It changes nothing itself: it is recorded in the history of the link and sent as a notification. See [Links and traceability → Asking for a link to be removed or confirmed](../core-features/links-and-traceability.md#asking-for-a-link-to-be-removed-or-confirmed).

#### Link review

The mark a link carries when the record at its other end is no longer in force (Withdrawn, Rejected or Abandoned). The mark stays until a person confirms the link, replaces it with a link to another record or removes it, and a record that returns to force clears it. A [link review policy](../modules/traceability-governance-module/link-review-policies.md) says whether a marked link refuses an approval, is counted by traceability rules and tells the owner and project managers. See [Links and traceability → Links to records that left force](../core-features/links-and-traceability.md#links-to-records-that-left-force).

#### Link type

The named, directional relationship a [link](#link) carries ("Derives from" / "Is source of"). An organisation defines them, a project may add its own, and each can limit which kinds of record it joins. See [Links and traceability → Link types](../core-features/links-and-traceability.md#link-types).

#### Locking

What happens once a requirement reaches Approved or Completed: its edit form disables, and further change must go through a [change request](#change-request) rather than a silent edit. See [Requirements, versions, and the lifecycle](../concepts/requirements-versions-and-lifecycle.md).

#### Logo band colour

The colour of the band behind an organisation's or the platform's logo and name, so a logo that is white on a transparent background stays visible and the name reads as part of the logo. Its **Logo band text colour** sets the name's colour (empty is black or white by contrast). It is drawn across the top of the sign-in card, in the header of outgoing email and (once a colour is chosen) behind the logo on reports. Unset, it is the colour of the application's top bar. See [Server administration](../workflows/server-administration.md#server-management) and [Administering an organisation](../workflows/administering-an-organisation.md).

#### Markdown

The text format of every long text field: plain text with a few marks for headings, lists, tables, links, equations and diagrams. It is edited in a Visual, Write or Preview view. See [Writing with Markdown, equations and diagrams](../core-features/writing-with-markdown.md).

#### Mermaid diagram

A diagram written as text in a fenced `mermaid` block of a Markdown field and drawn as a picture on the page and in reports. See [Diagrams](../core-features/writing-with-markdown.md#diagrams).

#### Module

A self-contained, optional capability area (backend endpoints, database tables, RBAC roles, frontend pages, optionally AI-assistant tools) gated by [entitlement](#entitlement) and [enablement](#enablement) rather than permanently built into the core application. Compliance, Decision Management, Context & Strategy, Stakeholders & Personas, Risk Management, Product Feedback and Traceability & Governance are the modules shipped so far. See [Modules → Overview](../modules/overview.md).

#### Navigation name

A name a project or organisation gives an entry of the project navigation (for example "ADRs" for Decisions), shown in the navigation, as the page title and as the back link of that entry's records. A project's own name takes precedence over its parent's, which takes precedence over the organisation's. See [Administering a project](../workflows/administering-a-project.md#navigation-names).

#### Note (annotation)

Text placed on one diagram only, with a tone, an optional **Title** (drawn in bold above the text), an **Alignment** (Left, Centre or Right), a **Size** (Automatic: as large as its text needs; Manual: the size set by dragging) and any number of leaders. The line breaks typed in its text are kept. It is not a display note, which belongs to an element. A state machine diagram has notes too. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md), [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md#notes) and [Leader](#leader).

#### Orphan

A record with no [link](#link) to any record that exists and is not ended, whatever the link type. Record lists and exports can be narrowed to orphans. See [Traceability matrices](../modules/traceability-governance-module/matrices-and-coverage.md).

#### Organisation

The top-level container, owning users, groups, branding, SSO configuration, and every project underneath it. See [Organisations and projects](../concepts/organisations-and-projects.md).

#### Organisation audit log

The part of the [audit trail](#audit-trail) an organisation reads in the product: its configuration and control changes, with the values before and after, and not project record activity. See [Administering an organisation → Audit log](../workflows/administering-an-organisation.md#audit-log).

#### Organisation code

A short upper-case code (letters and digits, no hyphen) that goes in front of the codes of records the organisation itself owns, such as `ACME-PER-001`. It never equals a project code in the organisation. See [Administering an organisation → Organisation code](../workflows/administering-an-organisation.md#organisation-code).

#### Organisation resources

The page where an organisation keeps what it owns and shares with its projects: the record lists of its modules, report layouts and tags. It sits beside Organisation settings, which holds configuration only. See [Administering an organisation](../workflows/administering-an-organisation.md#settings-resources-and-the-overview).

#### Organisation role

A role governing organisation-wide administration (`org_admin`, `project_creator`, `member`) — distinct from a [project role](#project-role). See [Roles, groups, and access control](../concepts/roles-groups-and-access-control.md).

#### Pairwise comparison

A method of finding how much each item of a set matters by comparing two at a time, also known as the Analytic Hierarchy Process (AHP). It gives the importance of the criteria in a weighted-sum scoring model. See [Pain point scoring](../modules/context-strategy-module/pain-point-scoring.md#importance-by-pairwise-comparison).

#### Personal access token (PAT)

A long-lived, org/project-scoped bearer credential for non-interactive use, such as scripting against the REST API or connecting an AI assistant. See [Core Features → Personal access tokens](../core-features/personal-access-tokens.md).

#### Platform subscription manager

A server role, granted by a server administrator, that provisions and bounds organisations: create, import, suspend and enable an organisation, set its module entitlements, and see the organisation list. It cannot delete an organisation, join one as its administrator or read any organisation's records. See [Server administration](../workflows/server-administration.md#server-roles).

#### Policy

A written document published by a server administrator (a privacy policy or a data policy, readable at `/policies` without signing in) or by an organisation's administrators (an access policy or a confidentiality agreement, readable only by that organisation's members, optionally limited to chosen people or groups). Written in a visual editor. Saving changes a working copy; **Publish** records a new version. Distinct from the **Personal data in exports** setting, which decides whether personal data columns may leave the application in a record export. See [Server administration](../workflows/server-administration.md#policies) and [Administering an organisation](../workflows/administering-an-organisation.md#policies).

#### Policy acceptance

The recorded agreement of one person to the current version of a [policy](#policy) that requires it: the person, the version, a fingerprint of the text and the time. Until a person has accepted, they can read but cannot create or change records. A new version asks again. It records acceptance by an account, not a signature. See [Requiring acceptance](../workflows/administering-an-organisation.md#requiring-acceptance).

#### Policy file

One JSON file holding an organisation's governance profiles, or a project's own profiles and policy, with the projects they reach named by project code. It is imported with a preview that shows what would be created, changed, refused and skipped, and it never deletes or narrows anything. See [Exporting and importing policy](../modules/traceability-governance-module/profiles.md#exporting-and-importing-policy).

#### Policy summary

A readable Word, PDF or CSV document of a set of governance profiles, or of the policy in effect for a project, made from the same data as the [policy file](#policy-file): each profile's mode and reach, every policy row with the profile it comes from, and the exemptions. See [The policy summary](../modules/traceability-governance-module/profiles.md#the-policy-summary).

#### Pool and lane

A lane is who or what does the work in a workflow, optionally named for a Persona, Stakeholder or element of the architecture; a pool groups lanes, usually one organisation or system. See [Steps and the outline](../modules/workflow-capture-module/steps-and-the-outline.md).

#### Restart

Returns a Rejected or Abandoned record to its first state, or starts a new draft copy of a Withdrawn record that carries its links. The move is recorded in the history. See [Lifecycles](../core-features/lifecycles.md#end-states-how-a-record-leaves-its-path).

#### Revision (workflow)

A draft copy of an Approved workflow, started with **Start revision**. The approved version stays in use for callers and reports until the revision is approved. See [Approval, revisions and versions](../modules/workflow-capture-module/approval-and-versions.md).

#### Service blueprint

A view of a workflow's steps as a grid of stages across and lanes, grouped into areas, down, showing what a customer sees and what happens out of sight. See [Service blueprint](../modules/workflow-capture-module/service-blueprint.md).

#### Setup file

One JSON file holding the whole configuration of a module for an organisation or a project, in named sections (switches, policy, settings, requirement types, lifecycle settings, stage workflows), with no records. It is imported with a preview, as a **Merge** that adds and updates or a **Replace** that also removes what the file lacks. See [Setup files](../modules/traceability-governance-module/setup-files.md).

#### Port

A named point where a connection meets an element, one for each interface, for example "CAN bus" or "Power in". A port is optional; it lets a connection say which interface it uses. Each port has a direction (In, Out or Both) and, optionally, the connection type it expects. See [Elements, ports and connections](../modules/system-architecture-module/elements-ports-and-connections.md).

#### Preset

A named set of [toolsets](#toolset) for one kind of work (`governance`, `compliance`, `strategy`), chosen with the `X-Reqtrack-Preset` header or the `preset` address option. Every preset lists at most 128 tools, the cap of VS Code and GitHub Copilot. See [AI assistants (MCP) → Overview](../api-integrations/ai-assistants-mcp/overview.md#presets-and-the-tool-cap).

#### Preview inside

A read-only drawing of a box's inner diagram or state machine diagram, opened in a side panel from the box's preview badge, so the page's place and unsaved changes are kept. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md#previewing-what-is-inside-a-box).

#### Project

Belongs to exactly one organisation, and can optionally have a parent project, modelling a larger programme as a tree of related projects. See [Organisations and projects](../concepts/organisations-and-projects.md).

#### Project code

A short upper-case code (letters and digits, no hyphen) that identifies a project and goes in front of its record codes where records from several projects appear together. See [Administering an organisation → Project codes](../workflows/administering-an-organisation.md#project-codes).

#### Project group

A named group within a project that a role can be granted to as a whole, so onboarding/offboarding is a matter of group membership rather than individual grants. See [Roles, groups, and access control](../concepts/roles-groups-and-access-control.md).

#### Project policy control

The organisation's setting (one rule for all kinds, and a rule for a single kind where one is added), with named exemptions, of whether projects define their own policy of each kind (lifecycle settings, stage workflows, approval, review and baseline policy, traceability rules and matrices). A project that is not allowed keeps its own rows, not in effect. See [Project policies](../modules/traceability-governance-module/project-policies.md).

#### Project-owned profile

A governance profile that a project owns rather than the organisation. It has the modes and policy of an organisation profile and reaches only the project and the projects nested in it; the project managers of the projects it reaches are notified of its changes. See [Profiles](../modules/traceability-governance-module/profiles.md#profiles-a-project-owns).

#### Project role

A role governing what someone can do inside one specific project (`project_manager`, `project_administrator`, `stakeholder`, `member`) — distinct from an [organisation role](#organisation-role). See [Roles, groups, and access control](../concepts/roles-groups-and-access-control.md).

#### Project stage

One step in a project's sequence (e.g. Scoping → Development → Hardening). It follows a [stage workflow](#stage-workflow); entering a Locked status creates a [baseline](#baseline) and locks the requirements it captured. See [Core Features → Stages and baselining](../core-features/stages-and-baselining.md).

#### Project status

The page in a project's navigation that shows its progress: the stages and component tracks, and the tabs a module adds, such as [Governance health](#governance-health). It is not the status an organisation gives a project (Proposed, Active and so on), which is set in the project's settings. See [Project status](../core-features/stages-and-baselining.md#project-status).

#### Project template

A project marked usable as a template; creating a new project from it copies its components, categories, custom field definitions, groups, and requirements (reset to draft). See [Custom fields, terminology, and templates](../concepts/custom-fields-terminology-and-templates.md).

#### Proposed link

A link a change request carries and an approver merges, or declines, when approving it. See [Change requests → Proposing links](../core-features/change-requests.md#proposing-links).

#### Protocol

The protocol or version a [connection](#connection) carries, such as HTTPS/1.1 or SPI mode 0, held as free text on the connection. A [connection type](#connection-type) can give a default protocol that a new connection of that type starts with. A diagram with connection detail on writes it beside the line, and beside a merged line when all its connections share it. See [Elements, ports and connections](../modules/system-architecture-module/elements-ports-and-connections.md).

#### Qualified code

A record code with its owner's code in front, such as `ACME-REQ-001` (project code) or `ACME-PER-001` (the organisation's code, for a record the organisation owns). The same `REQ-001` exists in every project, so a qualified code is the unambiguous way to name a record. See [Administering an organisation → Project codes](../workflows/administering-an-organisation.md#project-codes).

#### Realises

A relation between two connections on different layers of the model: the connection below lies inside the interface that the connection above declares. A connection of the layer above with none realising it is Not covered in the boundary coverage report. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md).

#### Record code

The short name of a record, such as `REQ-001` (requirement), `PP-001` (pain point), `OQ-001` (open question), `NEED-001` (stakeholder need), `EVD-001` (compliance evidence), `CR-001` (change request), or `PER-001` (Persona), `STK-001` (Stakeholder), `SGP-001` (Stakeholder group), `STR-001` (Strategy), `FUT-001` (a Strategy of type Future state) and `GP-001` (Guiding Principle). Numbered per project, or per organisation for a record the organisation owns, and never reused. See [Qualified code](#qualified-code) for the form that is unambiguous across projects.

#### Record code prefix

The letters new records of a type are numbered with, such as `ADR` in `ADR-006`. An organisation or a project can choose it for each record type; records already issued keep their codes. See [Record code prefixes](../workflows/administering-an-organisation.md#record-code-prefixes).

#### Reinstate

Returns a Withdrawn record to Approved, with a comment, inside the [reinstate window](#reinstate-window). See [Lifecycles](../core-features/lifecycles.md#end-states-how-a-record-leaves-its-path).

#### Required group

A group, with its roles, that a [governance profile](#governance-profile) requires of every project it applies to: an existing organisation group, or a project group the profile defines. See [Required groups](../modules/traceability-governance-module/required-groups.md).

#### Reinstate window

The number of days after a withdrawal in which **Reinstate** is offered. After it closes a record can only be restarted as a Draft. An organisation, a project or a governance profile sets it as a number of days, **Never** or **No limit**; the shortest window applies, and with none set the default is 7 days. See [Lifecycles](../core-features/lifecycles.md#end-states-how-a-record-leaves-its-path).

#### Requirement hierarchy

The levels of requirement types that traceability rules describe, derived from the rules and never configured separately. See [Requirement hierarchy](../modules/traceability-governance-module/requirement-hierarchy.md).

#### Requirement type

The kind a requirement is, chosen from a list an organisation defines and a project can adjust: Business, Stakeholder and Project Requirement by default. The type is part of a requirement's content, so changing it once the requirement is approved goes through a change request. Each type has a rank (its priority, 1 the highest) that orders lists and reports; the order of the list is for display. See [Requirements management → Requirement types](../core-features/requirements-management.md#requirement-types).

#### Requirement version

One historical or current state of a requirement's content (name, reasoning, description, status, custom field values). Editing a requirement never overwrites a version — it closes the current one and opens a new one. See [Requirements, versions, and the lifecycle](../concepts/requirements-versions-and-lifecycle.md).

#### Risk treatment verdict

A Risk owner's judgement of whether one linked Requirement or Action actually reduces the Risk: Proposed, Effective, Ineffective or Needs reassessment. Only Effective counts. See [Risk Management → Treatment and relationships](../modules/risk-management-module/treatment-and-relationships.md).

#### Roll-up (rolled-up line)

A line drawn at one level of a block diagram for connections between elements inside the boxes shown, for example a connection between two parts of a subsystem drawn as one line between the subsystems. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md).

#### Self-approved

A badge on a record whose latest approval was given by a person who submitted it. It appears where the project or organisation lets the submitter approve (the default; for a traceability exception, only an organisation administrator); a **separate approver** setting refuses them instead. See [Core Features → Lifecycles](../core-features/lifecycles.md#who-may-approve-the-creator-or-another-person).

#### Separate approver

A setting, for each record type with an approval step, that requires a person other than the record's creator to approve it. A project administrator sets it for the project and an organisation administrator can require it for every project. See [Core Features → Lifecycles](../core-features/lifecycles.md#who-may-approve-the-creator-or-another-person).

#### Service user

Also called a service account. An account of one organisation that has no password and cannot sign in, used by an integration (an AI assistant, a build job) instead of a named person. An organisation administrator creates it, names who is responsible for it, and issues and revokes its [personal access tokens](../core-features/personal-access-tokens.md#service-users). Everything it does is recorded under its own name.

#### Setup section

One part of a [setup file](#setup-file), such as the module and part switches, the governance policy or a project's profile choices. Each section is chosen separately on export and on import, and a section the person has no right to use is shown as unavailable with its reason, never written or applied. See [Setup files](../modules/traceability-governance-module/setup-files.md).

#### Shared resource

A file owned by the organisation rather than by one project, such as a standards document. Any requirement in the organisation can link it and a report can append it. It is listed on the organisation Files page, where only a person holding the `manage_org_resources` permission (organisation administrators, or anyone given it through a custom role) can upload or delete it. See [File attachments and shared resources](../core-features/file-attachments-and-shared-resources.md#organisation-wide-shared-resources).

#### Stage (service blueprint)

A segment of the service, drawn as a column of the service blueprint. A step belongs to one stage or continues the stage of the step before it. See [Service blueprint](../modules/workflow-capture-module/service-blueprint.md).

#### Inactivity threshold

The number of whole days without activity after which a draft or a record under review is reminded about (**Remind after**) and, optionally, abandoned automatically (**Abandon after**). An organisation, a project or a governance profile sets it for one record type or for every type; the shortest applies, and with none set nothing happens. See [Lifecycles](../core-features/lifecycles.md#inactive-records-reminders-and-automatic-abandon).

#### Still needed

A row of a record's actions menu that records a draft or a record under review as still wanted. It counts as activity, so the inactivity reminder and automatic abandon start again. See [Lifecycles](../core-features/lifecycles.md#inactive-records-reminders-and-automatic-abandon).

#### System user

The reserved account, one for each organisation, that acts for changes the product makes by policy, such as the reminder comment and the automatic abandon of an inactive record. It has no password, token or sign-in, is not a member of the organisation and is hidden from member lists and pickers; the history shows it as **System**.

#### Stage workflow

A named, ordered list of statuses a project stage moves through. Each status has a free-text name and a type (Open, Review, Locked, On hold or Closed) that decides what entering it does. Defined by the organisation (available to every project, which can hide it) or by one project. See [Core Features → Stages and baselining](../core-features/stages-and-baselining.md#workflows-and-statuses).

#### Status (workflow)

One position in a [stage workflow](#stage-workflow), such as Scoping, Review or Approved. A stage, or a component's track of a stage, is in one status at a time. Its name is free text; its type (Open, Review, Locked, On hold or Closed) decides what entering it does.

#### Component statuses

A per-project setting under which each component follows its own [stage workflow](#stage-workflow) for each stage. A component's Locked status approves only its own requirements for that stage. See [Core Features → Stages and baselining](../core-features/stages-and-baselining.md#component-statuses).

#### Status schedule

The expected range (an expected start and end, both calendar dates) of a status of a stage or of a component's track, with its actual start and completion and the upcoming, overdue and completed reminders sent about it. See [Core Features → Stages and baselining](../core-features/stages-and-baselining.md#status-schedule-and-reminders).

#### State

A mode an element can be in, drawn as a rounded rectangle in a state machine diagram. A state has its own code (`STE-001`) and can be linked to requirements, risks and decisions. It is not the status of a record, which is its lifecycle position such as Draft or Active. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### State machine diagram

A record of the states an element can be in and the transitions between them, drawn in UML state machine notation. Written in running text as a "state machine" once defined. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Step (workflow)

A task, event or gateway of a workflow, a record of its own with a code (`STP-001`) that can be linked to requirements, Pain Points and Risks. See [Steps and the outline](../modules/workflow-capture-module/steps-and-the-outline.md).

#### Step number

A step's place in the outline (`2.1`). It is derived, read-only and renumbered when steps move; the code stays the step's stable name. See [Steps and the outline](../modules/workflow-capture-module/steps-and-the-outline.md).

#### Storage limit

The most storage an organisation may use for its files and stored report and export outputs, set by a server administrator or Platform subscription manager (or, for an organisation with none, the deployment's default limit). Reaching it stops new files only, including background reports and large exports; existing files stay readable and deletable. See [Limits for each organisation](../workflows/server-administration.md#limits-for-each-organisation).

#### Strategy type

The kind of a Strategy, chosen from a list the organisation sets and a project can hide from or add to. The default types are Strategy and Future state; each type can carry a code prefix, so a Future state is numbered `FUT-001`. Changing a record's type is a new version and keeps its code.

#### Subscription removal authority

A server role, granted by a server administrator, that permanently deletes an organisation and all of its data after its name is typed to confirm. It holds no other power: it cannot create, suspend or read records. Independent of the Platform subscription manager. See [Server administration](../workflows/server-administration.md#server-roles).

#### Supersedes

The link by which a workflow states that it replaces another of the same project. Approving the replacing workflow withdraws the replaced one (reason Superseded), unless another workflow calls it. See [Reuse and replacement](../modules/workflow-capture-module/reuse-and-replacement.md#replacing-a-workflow).

#### Symbol

A drawing from the System Architecture symbol library (a sanitised SVG, or one of the built-in drawings) that an element or an element type shows in its box. Chosen from a List or a Gallery in the form, where a person who may change the library can also upload a new one. See [Elements, ports and connections](../modules/system-architecture-module/elements-ports-and-connections.md).

#### Task (change request task)

A short follow-up item tied to a change request, with an optional assignee and due date. See [Change requests and baselines](../concepts/change-requests-and-baselines.md).

#### Terminology override

A project-level renaming of a fixed set of nouns (project, stage, component, category, requirement, change request) so a team sees its own vocabulary throughout the UI. See [Custom fields, terminology, and templates](../concepts/custom-fields-terminology-and-templates.md).

#### Text handle

A name beginning `+` (`+store`) that a line in a diagram text gives a record it creates, so other lines can refer to it before it has a code. After an apply the text is written again with the codes. See [Text view and Mermaid import](../modules/system-architecture-module/text-view.md).

#### Tier A / Tier B / Tier C module

The three ways a module can supply its frontend UI: Tier A is compiled directly into the core frontend image, Tier B renders in a sandboxed iframe, and Tier C is loaded dynamically at runtime with no rebuild and no sandbox. See [Modules → Overview](../modules/overview.md) and [Third-party and federated modules](../modules/third-party-and-federated-modules.md).

#### Toolset

A named group of MCP tools (`requirements`, `changes`, `stages` and a module's key, for example). A connection asks for the toolsets it needs with the `X-Reqtrack-Toolsets` header or the `toolsets` address option, so an assistant loads fewer tool definitions. It limits what is listed, never what the caller may do. See [AI assistants (MCP) → Overview](../api-integrations/ai-assistants-mcp/overview.md#toolsets).

#### Trace

The window opened from a record's Links panel that follows its links to any depth, as a tree or a map, split into upstream, downstream and related. See [Links and traceability → Tracing where a record comes from](../core-features/links-and-traceability.md#tracing-where-a-record-comes-from).

#### Symbol label

Text drawn with an initial state, final state or choice of a state machine diagram, up to 256 characters, so a branch can say what it decides (for example "Battery low?"). It breaks between words, never inside one. Its **Label position** is inside the symbol (which then grows to hold it), left, right, above or below it (which keeps the symbol's plain size). See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Traceability coverage

The figures that say how complete a project's links are: orphans per record type, how many records meet the traceability rules (excepted counted apart), and how many first-column records of each matrix reach each further column. See [Traceability matrices](../modules/traceability-governance-module/matrices-and-coverage.md).

#### Traceability exception

An approved departure of one record from one traceability rule, coded `TEX-001`. The record reads Excepted, never as meeting the rule. See [Traceability exceptions](../modules/traceability-governance-module/exceptions.md).

#### Traceability matrix

A view generated from the links: a first column of records and further columns, each reached from the one before. Shown as a chain table, or as a grid of rows against columns when there are two. See [Traceability matrices](../modules/traceability-governance-module/matrices-and-coverage.md).

#### Traceability rule

A statement of the links a record of one type is expected to have, which may also name the owner (organisation or project) the approval of the record at the other end and, for an Engagement, the persona, group, facilitator or date it must have. Rules judge links and never create one; a Blocking rule can refuse a link or a change of status. See [Traceability rules](../modules/traceability-governance-module/traceability-rules.md).

#### Traceability status

How a record stands against the rules that apply to it: Complete, Excepted, Inherited, Incomplete or Not applicable. See [Status and enforcement](../modules/traceability-governance-module/status-and-enforcement.md#record-status).

#### Traceability template

A built-in, complete rule or matrix to start a new one from. It opens in the editor for changing before it is saved, and keeps no tie to what was created. See [Starting from a template](../modules/traceability-governance-module/traceability-rules.md#starting-from-a-template).

#### Transition

An arrow between two states of a state machine diagram, labelled `event [guard] / action`. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md).

#### Two-factor authentication (2FA)

An optional TOTP-based second authentication factor a user can enrol in for their own account. See [Core Features → Two-factor authentication](../core-features/two-factor-authentication.md).

#### Validation

The checks of a state machine diagram, listed from the **Validation** button in the editor's toolbar beside **Comment** and **Note**. The button shows a count (the errors, or else the warnings, or none) and opens a list of each **error** and **warning**; choosing one selects the state it concerns. An error stops the diagram becoming Active; a warning never does. See [State machine diagrams](../modules/system-architecture-module/state-machine-diagrams.md#validation).

#### Vertex

A point a line passes through between its two ends (a vertex of the line), so it can go round another box. Drag the dot on the middle of a segment of the selected line to add one, drag a vertex to move it, and double-click it or press Delete on it to remove it; the Selection card lists the vertices with their X and Y positions for use without a pointer. The line's shape (see [Line shape](#line-shape)) decides whether it is drawn as segments or as a curve through them. Available on block diagram connections and on state machine transitions. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md).

#### View switch

A named on/off control on a block diagram that shows or hides a group of elements and connections, for example "Security devices". Flipping it changes only what is shown; hidden elements between two shown ones are bridged by a dashed line. See [Block diagram editor](../modules/system-architecture-module/block-diagram-editor.md).

#### Watching

Following a record to be told of its new comments. A person subscribes from the record's *Watching* tab (and a first comment subscribes its author); a project manager adds other users and groups. See [Notifications and email](../core-features/notifications-and-email.md#watching-a-record).

#### Weighted demand

The sum of the weights of the distinct people and Personas who requested an [enhancement request](#enhancement-request) (a Stakeholder's Influence level, a Persona's weight), counting each only once. See [Product Feedback → Demand and merging](../modules/product-feedback-module/demand-and-merging.md).

#### Workflow

A record of how work is done, with a code (`WFL-001`): one set of steps with lanes and flows, shown as an outline, a BPMN diagram and a service blueprint. See [Workflow Capture module](../modules/workflow-capture-module/overview.md).

#### Workflow type

A category a workflow may be given (Data flow, User interaction, People and systems, or a project's own). A project may require one, and approval rights and Traceability rules can select by it. See [Workflow types and settings](../modules/workflow-capture-module/workflow-types-and-settings.md).

#### WSJF (Weighted Shortest Job First)

A Pain point scoring model that divides [Cost of Delay](#cost-of-delay) by Job size, so a small piece of work ranks above a large one of the same value. See [Pain point scoring](../modules/context-strategy-module/pain-point-scoring.md#the-criteria).
