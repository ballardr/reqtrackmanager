---
sidebar_position: 6
---

# Links and traceability

Any two records in a project can be linked, whatever their kind: a requirement to a decision, a pain point to a strategy, an action to a persona. The one exception is a traceability exception, which names the record and rule it is about itself and takes no links. A link has a **link type** that says what the relationship means ("Derives from", "Addresses", "Is addressed by"), and it can be read from either end with the wording that fits that end.

## Link types

Organisation admins manage link types under **Admin → Workflow → Link types**. Each has a name for both directions and a [direction](requirements-management.md#traceability-links) (upstream, downstream or none) that traceability views and AI assistants use to answer "where does this come from?" and "what depends on it?". Modules that ship their own vocabulary add link types for it when they are enabled (the Decision Management module adds "Addresses" for a decision and the pain point it addresses, for example); an admin can rename, reclassify or restrict any of them, and your edits are never overwritten.

### Restrict what a link type can join

By default a link type can join any two kinds of record. Each row states its restriction in brief; open it for its settings, where **Can link from** and **Can link to** limit the kinds of record it may start from and point at, read with the forward name: "Addresses" from *Decision* to *Pain point*. Leave both on **Any artefact** for no restriction.

**Search** finds a link type by either of its names, and the filters narrow the list by **Direction** and by **Restricted** (types limited to certain kinds of record, or not). The order of the list can be changed only while no search or filter is in use.

### Restrict which link types a kind of record can use

The **By artefact type** tab does the opposite: it limits the link types one kind of record may use, for example a Requirement may only be linked with "Derives from" and "Implements". A kind of record with no rule can use any link type. Turning a rule on starts with every link type ticked, so nothing changes until you untick one, and a rule must keep at least one. **Allow any link type** removes it.

```mermaid
flowchart LR
    A["Link of type T<br/>from S to D"] --> B{"T allows<br/>S → D?"}
    B -->|"no"| X["Refused"]
    B -->|"yes"| C{"S's rule<br/>includes T?"}
    C -->|"no"| X
    C -->|"yes"| E{"D's rule<br/>includes T?"}
    E -->|"no"| X
    E -->|"yes"| OK["Link created"]
```

Either side can say no, and the notice names which rule refused and lists the records in the way, each with a link (a record you may not open is counted, not named). Restrictions and rules apply **when a link is made**: changing one never deletes or changes a link that already exists. Links that supersede (a decision superseding another) have a fixed meaning and their own action, so they are never offered as a general link and are not affected by rules.

## Link types for one project

A project admin can give their project link types of its own and turn off the organisation's ones it never uses, under **Project admin → Fields & actions → Link types**. **Available to this project** is a table of the organisation's link types and any a parent project defined, with the **Source** and **Direction** of each and an **Enabled** switch. The restrictions of each type are further columns, under **Choose columns**. The project's own types are listed separately and are edited exactly like the organisation's (names, direction, **Can link from** and **Can link to**). One search and one set of filters (**Source**, **Direction**, **Enabled**) cover both lists.

- **Own link types** are available in the project and in every project nested under it, in addition to the organisation's. A name that the organisation or a parent project already provides can't be reused; if a parent later adds a name a nested project already uses, the parent's wins and the nested project's is marked *Not offered* (its existing links keep reading as before).
- **Enabled**, turned off, takes a link type out of this project's link pickers, and out of those of the projects nested under it, unless one of them turns it on again. It never removes anything: links that already use the type keep showing.
- **By artefact type** works the same way per project. A rule set on a project replaces the organisation's rule for that kind of record entirely (so it can allow more as well as less), and a nested project uses its nearest parent's rule until it sets its own. The pill names where each rule comes from and **Use inherited rule** drops the project's own.

```mermaid
flowchart TD
    ORG["Organisation link types"] --> P["Link types a project is offered"]
    PAR["Parent projects' own link types"] --> P
    OWN["This project's own link types"] --> P
    HIDE["Turned off here or by a parent"] -.->|"removed from"| P
    LOCK{"Organisation: projects may<br/>customise link types?"}
    LOCK -->|"no"| ORG2["Organisation link types only"]
    LOCK -->|"yes"| P
```

### One shared set for the whole organisation

An organisation that wants every project on the same vocabulary can switch off **Let projects add their own link types and hide the organisation's** (Admin → Workflow → Link types). Asking first, it shows how many project-level link types it affects. Nothing is deleted: project link types, hiding and rules stop applying, project admins see the list read-only, and everything comes back if you switch it on again. Links already made keep showing either way.

## Linking across nested projects

When projects are nested, a record can be linked to one in a **parent or child project**, for example a pain point taken in at product level traced to the requirements below it. Each link type decides whether, and in which direction, that is allowed, with the **Across nested projects** setting under each link type (organisation admins under **Admin → Workflow → Link types**, project admins for their project's own types):

| Setting | Meaning |
|---------|---------|
| **Same project only** | Both records must be in one project. Turns cross-project linking off for this type. |
| **Upstream end may be in a parent project** | Follows the link type's direction: the upstream record (for example a pain point for "Addresses") may be in the same or a parent project, never below. Needs a direction on the link type. |
| **Either end may be in a parent project** | Either record may be in the parent. The default, and the only choice that fits a link type with no direction such as "Related to". |

```mermaid
flowchart TD
    subgraph TOP["Product (parent project)"]
        PP["Pain point: connector wear"]
        DEC["Decision: use connector X"]
    end
    subgraph HW["Hardware board (child project)"]
        RH["Requirement: board connector"]
    end
    subgraph SW["Software module (child project)"]
        RS["Requirement: handle disconnect"]
    end
    PP -->|"is addressed by"| DEC
    DEC -->|"implements"| RH
    DEC -->|"implements"| RS
    RH -. "link types with an upstream end refuse<br/>an upstream record below the downstream one" .-> PP
    RH -. "sibling projects can't be linked" .- RS
```

| A link across nested projects |
| --- |
| An Avionics sub-project Decision that addresses a Pain Point in its parent, Falcon-3; the badge names the parent project |
| ![A Decision in the Avionics sub-project with a Links panel showing an Addresses link to a Pain Point, marked with an "In Falcon-3 Inspection Drone" badge](../../static/img/screenshots/links-cross-project.png) |

- Only a project and its parents or children can be linked; siblings and unrelated projects can't, even through a shared parent. A record in a sibling never shows up in a project's link graph.
- You need a role on **both** projects. A record in a project you can't open is reported as not found, and its project's name is never shown.
- Each end follows its own project's rules: whether that kind of record is enabled there, your permissions there, the link types and rules that project offers, and the [change request rule for links](requirements-management.md#traceability-links).
- A link type a child project defined can't be used on a link whose other end is in the parent. The parent's types and the organisation's can.
- Narrowing a link type's setting never deletes a link already made: those links stay, marked as no longer permitted by their link type, and the admin is told how many first. If a project is moved so that the two projects are no longer parent and child, the link is hidden until they are again.
- A project export doesn't include these links (it would carry another project's content), and says how many it left out. A requirement's links to compliance clauses are included, and re-created on import when the target organisation has the same standard version.

## The Links panel

Every record's page shows a **Links** panel beside its content: requirements, actions, pain points, strategies (every type, Future state included), guiding principles, open questions, decisions, personas, stakeholders and stakeholder needs, and the compliance records inside the Compliance workspace. It lists the record's links grouped by the kind of record at the other end, with the linked record's status and, for a record in another project, the project's name. A record's code (such as DEC-001) is a small suffix after its title. Each kind of record is a heading with a count when it has several links, and can be collapsed; pages that expect a long group of little interest, such as an engagement's findings, start it collapsed. When the panel is taller than the window, a **Search links** box appears above the groups and narrows the links by the linked record's title, kind or relationship.

How each record is linked ("Is implemented by" on the requirement, "Implements" on the decision) is not repeated on every row, since the trace shows it, and hovering a row names it. The **View options** button beside the title turns **Show relationships** on, which lists each relationship once above its records (with a count when it has several, such as "Has participant · 3"), and switches **Compact view** on or off. The relationship choice is remembered for you.

```mermaid
flowchart LR
    P["Pain point"] -->|"is addressed by"| D["Decision"]
    D -->|"implements"| R["Requirement"]
    L1["Links panel on the pain point's page"] -.-> P
    L2["Links panel on the decision's page"] -.-> D
    L3["Links panel on the requirement's page"] -.-> R
```

| A requirement's Links panel |
| --- |
| FW-SAF-002's links grouped by kind of record, each read from its own end, with the linked record's status |
| ![A requirement page with the Links panel on the right listing a Decision, two requirements and a Risk, each with its status and a remove button](../../static/img/screenshots/links-panel-requirement.png) |

The same link reads correctly from all three pages, and any of them can add or remove it. On a narrow screen the panel moves below the page; on a wide one it sits to the right and can be collapsed (the choice is remembered for you).

- **Add link** links an existing record, or, where a kind of record can be made from this page, opens a menu: **Link an existing record** or **Create a new record**. The second asks for the record type and the relationship, then shows that record's own form and links the new record when you save it. Any kind of record you may create can be made this way, for example a Decision, a Risk or a Persona from a Requirement, or a Change Request from a finding. A kind you may not create is not offered. The form's **Link to** field can link the new record to further records at the same time. **Link an existing record** opens a dialog. When the project has a parent or child project, a **project** choice lets you link across them. Then find the record with one finder: a **Search** box over a scope that narrows step by step.
  - With nothing chosen, typing two or more characters searches **every kind of record** you can link to; each result is named with its kind.
  - The search is by **words**: every word you type must appear in a record's code or title, in any order and anywhere in the title, so `limit voltage` finds "Maximum supply voltage limit". A code works as it is shown elsewhere, with the project code in front (`ACME-REQ-001`) or without (`REQ-001`). The same finder serves the **Link to** field on every create form.
  - Choose a **kind of record** ("Link to") to search only that kind, or to list its records.
  - Each kind can then be narrowed by its own steps, every one optional: a compliance clause by **Standard**, then **Version**, then **Requirement**; a requirement by **Component**, then **Category**; most others by a status or type. Changing an earlier step clears the later ones, and a long list of options has its own filter box.

  Pick the **record**, then the **relationship**: only link types that can join these two kinds of record are offered, after any restrictions, rules, hiding and the nested-project setting, and "Related to" is preselected when it fits.
| The Add a link dialog |
| --- |
| Choose the project, find the record (search, or narrow by kind and step), then the relationship |
| ![The Add a link dialog open over a Decision, with the Project, Link to and Search fields](../../static/img/screenshots/links-add-dialog.png) |

- **Remove** asks for confirmation and removes only the link.
- Links whose link type no longer permits them are kept and marked. Links with their own action (a decision *superseding* another, made with **Supersede another Decision** next to **Add link**) are shown but can't be removed here; an action's membership of a requirement is shown on the action's page and managed from the requirement's Actions section.
- Links you can't see (a record you have no permission on, in a module that is off, or in a project you can't open) are not shown; the panel says how many were left out.
- An approved requirement in a project that [requires a change request for links](requirements-management.md#traceability-links) shows the same panel, but adding or removing a link asks for a reason and creates a change request. An added link can be any record the panel can link to; it is created only when a manager [approves and merges it](change-requests.md#proposing-links).
- A record that belongs to the organisation rather than a project (an organisation strategy, say) shows the panel with a note instead: links are made from within a project.
- A requirement's links to **compliance standard clauses** are ordinary links: they appear in the panel under **Compliance standard clause** (when the Compliance module is on), are found with the finder above (search the standard, version or clause text, or narrow Standard > Version > Requirement), and follow the same rules as any other link. A clause belongs to the organisation, so it can be linked from a project but not reached through a parent project. Opening one goes to the Standards page.

You need to view the record you link to, and one of these on the record you link from:

- the **Link** or **Manage** permission on that kind of record, which works in any state, approved included. **Link** is a narrow grant that allows nothing but adding and removing links (see [Role Management](role-management.md#the-link-editor-role));
- or, for a requirement or action, the **stakeholder**, **project administrator** or **project manager** role, which works only while no requirement involved is approved. For an approved requirement they [propose the link in a change request](change-requests.md#proposing-links) instead.

The panel shows its add and remove controls only to people who may use them on that record. Other kinds of record (a decision, a pain point, …) need the Link or Manage permission, which the role that manages that kind of record (such as Decision Owner or Pain Point Manager) includes. API clients and AI assistants use the same rules through one general endpoint that works from either end for any pair of records (the MCP tools `list_artefact_link_types`, `search_artefact_link_candidates`, `list_artefact_link_browse`, `create_artefact_link` and `delete_artefact_link`, in [write mode](../api-integrations/ai-assistants-mcp/overview.md)). A link between a record and an approved requirement follows the project's [change request rule for links](requirements-management.md#traceability-links) if one is set. A pair already linked the same way is refused, and so is the mirror image of a two-way link type such as "Related to".

## Asking for a link to be removed or confirmed

A person who may not change a link directly cannot remove or confirm it. This applies to a stakeholder, project administrator or project manager on an approved requirement, and to anyone without the **Link** or **Manage** permission on the kind of record. The row menu (**Actions for link**) then offers a request instead: **Request removal**, and **Request confirmation** for a [carried-over link](#carried-over-links) or a link marked for review. The menu says why the link cannot be changed directly.

```mermaid
flowchart LR
    P["Person without the Link permission"] --> R["Request removal or confirmation, with a reason"]
    R --> A["Audit event on the link"]
    R --> N["Notification to the people who hold the Link permission"]
    N --> H["A Link holder removes or confirms the link"]
```

- The reason is required (up to 500 characters). It is recorded in the history of the link and sent in the notification, which names the record, the link and the person asking.
- A request changes nothing. The link stays until a person who holds the **Link** or **Manage** permission removes or confirms it from the same panel.
- The notification goes to every person who holds the Link permission on that kind of record and may open it. When nobody holds it, the project managers are told, because they can grant it.
- A person who may change the link themselves is told to do so instead of asking. A link that belongs to its own action (a decision *superseding* another) cannot be removed here, so only a confirmation can be requested for it.
- In a project that [requires a change request for links](requirements-management.md#traceability-links), a removal from an approved requirement is proposed as a change request, whatever the kind of record at the other end; confirmation is always a request to the Link holders, because a change request cannot carry it.

## Expected links, matrices and coverage

Linking is a core feature and needs no module. The optional [Traceability & Governance module](../modules/traceability-governance-module/overview.md) reads the same links to say which are missing ([traceability rules](../modules/traceability-governance-module/traceability-rules.md)) and to report what is linked to what ([matrices and coverage](../modules/traceability-governance-module/matrices-and-coverage.md)). A rule at the Blocking level can also [refuse a link](../modules/traceability-governance-module/status-and-enforcement.md#refusing-a-link-when-it-is-made) that exceeds its maximum. With the module off, every link described on this page is available.

## Carried-over links

A link that was copied from another record, for example when a requirement's alias is [made independent](components-on-records.md#requirements-in-several-components), shows a note saying where it came from. **Confirm link** removes the note, in the Links panel or in a requirement's Actions section. Confirming needs the same permission as removing the link and is recorded in the record's activity.

```mermaid
flowchart LR
    C["Copied link<br/>with a note"] -->|"Confirm link"| K["Ordinary link"]
    C -->|"Remove, then add another"| N["Replacement link"]
```

Where [traceability rules](../modules/traceability-governance-module/status-and-enforcement.md) are in use, a rule met only by carried-over links is reported as *inherited* rather than met.

## Links to records that left force

When a record is **Withdrawn**, **Rejected** or **Abandoned**, each link that points at it is marked for review: the link stays, shows a **Review required** pill, and the record that holds it shows a note with **Review links** under its title. A **Completed** record does not mark its links. A link made to a record that has already left force is marked as it is made. Links with their own action, such as Supersedes, are never marked.

Each marked link is handled in one of these ways, in its row menu, each recorded in the record's activity:

| Action | Effect |
| --- | --- |
| **Confirm link** | Keeps the link as it is and clears the mark. |
| **Replace with the successor** | Offered when the record was Superseded: points the link at its successor in one step. |
| **Replace link…** | Points the link at another record of your choice, with the same relationship, and removes the old link. |
| **Remove** | Removes the link. |

The mark also clears when the record at the other end returns to force (Reinstate or Restart). Confirm, replace and remove need the same permission as changing any other link. A marked link to a record you cannot open is counted in a note and never named.

What a mark causes is set by the [link review policy](../modules/traceability-governance-module/link-review-policies.md). With no policy the link is marked, the owner of the record that holds it and the project managers are told, and nothing is refused.

```mermaid
flowchart LR
    L["Record leaves force"] --> M["Its links are marked"]
    M --> T["Owner and project managers told"]
    M --> C{"Person handles the link"}
    C -->|"Confirm"| K["Link kept, mark cleared"]
    C -->|"Replace"| R["New link, old link removed"]
    C -->|"Remove"| X["Link removed"]
    L -->|"Reinstate or Restart"| K
```

## Linking while you create a record

The form that creates a record has a **Link to** field, so you can relate it to others in the same trip instead of opening its Links panel afterwards. It is on the create forms for requirements, actions, pain points, stakeholder needs, personas, stakeholders, engagements, risks, decisions, open questions, strategies and guiding principles (a project's own records; an organisation's records are linked from within a project).

```mermaid
flowchart LR
    F["Fill in the create form"] --> S["Search in 'Link to'<br/>and pick records"]
    S --> C["Save"]
    C --> R["Record is created"]
    R --> L["Links are created together,<br/>all or none"]
```

- Type two or more characters to search every kind of record you may link to. Some forms list a kind first: a pain point offers personas as soon as you click the field, and an engagement offers stakeholders.
- Each chosen record shows the relationship that will be used ("Related to" when it fits). Change it from the list beside the record, or remove the record.
- The links are made once the record exists, in one step: if any of them is refused, none is made, and a message says which one and why. The record itself is kept; add the links from its Links panel.
- You see the field only if you may link that kind of record, and it links within the project. To link across a parent or child project, use **Add link** on the record afterwards.
- A change request has no such field: its **Proposed links** are the requirement's links and are made when it is approved.

## Tracing where a record comes from

The Links panel shows a record's direct links. When a record has any, **Trace** (beside **Add link**) opens a larger window that follows them further, in two views. It opens on the view you used last, for every type of record.

| Opening the trace |
| --- |
| **Trace** sits beside **Add link** at the top of a record's Links panel; it appears once the record has at least one link |
| ![A decision's Links panel with the Trace and Add link buttons at the top, above its linked decision, pain point, requirement and stakeholder](../../static/img/screenshots/links-trace-open.png) |

```mermaid
flowchart LR
    U2["Upstream, two hops"] --> U1["Upstream"] --> F["This record"] --> D1["Downstream"] --> D2["Downstream, two hops"]
    F --> R1["Related"] --> R2["Related, two hops"]
```

- **Tree** lists the record's links in three groups: **Upstream** (where it comes from), **Downstream** (what depends on it) and **Related** (linked without a direction). Open any record's arrow to read what it is linked to in turn, as deep as you like; nothing deeper is loaded until you open it. A branch keeps its direction: following upstream goes further upstream, never back down through where you came from, and a record already on the path is not repeated.
- **Map** draws the same records as a diagram on tinted lanes: upstream on the left, the record in the centre, downstream on the right, related in a band below. Arrows point downstream. The map opens with the record in view, and related records are centred under it. Click a record to open it, or hover over it to highlight its links. The **Key** button opens a small pop-over explaining the marks (a dashed border for a record in another project, a faded one for an archived record). It starts two hops out for upstream and downstream, but only one hop for related records, since there can be many; a record at the edge has a **Show more** pill that reads its own links and adds them, so the map grows as far as you take it (a record with nothing further says **No more links**). Scroll to move around. A very large map shows the nearest 60 records and says how many are left. The Tree tab is the text version of the same information.

| The Tree view |
| --- |
| A decision's links in three groups, with its related stakeholder opened to show what that record is linked to in turn |
| ![The Trace window on the Tree tab: a decision's Upstream, Downstream and Related groups, with the related stakeholder opened to show a stakeholder need, a requirement and a persona beneath it](../../static/img/screenshots/links-trace-tree.png) |

| The Map view |
| --- |
| The same decision drawn by direction on tinted lanes, with a **Key** button for the marks; a related record shows one hop until you click its Show more pill |
| ![The Trace window on the Map tab: a decision in the centre with a requirement and a pain point upstream, a superseding decision downstream, and a related stakeholder below with a Show more pill](../../static/img/screenshots/links-trace-map.png) |

**Hide inactive records** (a tick box under the tabs, shared by both views) skips records that are no longer live: those that are withdrawn (including superseded and retired), abandoned, rejected, closed or marked as a duplicate. What a skipped record linked to is joined straight to the record in front of it, so tracing a decision that supersedes an older one shows the older decision's requirements and pain points directly, marked "via" the record they came through (a dashed line on the map). The record you are tracing is never hidden, even if it is itself superseded.

Both views follow the same rules as the panel: records you can't see, or that are in a module that is off, are left out and never followed through, and following a record's link takes you to its page.

Direction comes from the link type. A link type with no direction (an organisation admin sets one under **Admin → Workflow → Link types**) always lands in **Related**, so if most of a record's links are undirected the views say so.

## Deleting a link type that is in use

Deleting a link type that links still use opens a dialog that says what depends on it: how many links in how many projects, any pending change requests that propose it, links involving approved requirements in projects that normally require a change request, and the artefact-type rules that name it. You can then:

- **Move the links to another link type.** A replacement that cannot take every link (its own restriction, or an artefact-type rule) is shown but disabled, with the reason. Choosing one whose direction differs warns that this changes what the links mean. A moved link that would duplicate an existing link is merged into it, and the Toast reports how many were moved and merged. Pending change requests proposing the old type are updated to the new one, and rules naming it name the replacement.
- **Delete the links too.** This asks you to type the link type's name, and is unavailable while pending change requests propose the type or when it would leave an artefact type's rule with no link type.

Every link moved, merged or removed is recorded in the audit log.

### Keep it for the projects that use it

When other projects use the link type (a parent's own type used in nested projects, or an organisation link type used by projects), the dialog offers **Keep this link type in the N other projects that use it**, ticked by default. Each branch of projects then keeps a copy of the link type (in its top-most project that uses it, inherited by the projects below), and its links are switched to that copy, so what those projects see doesn't change. If a project already has a link type with the same name, the copy is called "Name (copy)" and the Toast says so. Keeping never needs permission over the other projects; moving or removing links in projects you can't manage is refused (the message gives a count, not names), so keeping is the way to delete such a type. Only the links in the project you are deleting from, or all of them if you untick the box, are moved or removed.
