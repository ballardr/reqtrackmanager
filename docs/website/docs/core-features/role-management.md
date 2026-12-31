---
sidebar_position: 13
---

# Role Management

## What a permission atom is

Underneath the fixed organisation and project roles (see [Roles, groups, and access control](../concepts/roles-groups-and-access-control.md)), every access check in ReqTrackManager ultimately comes down to a **permission atom**: an artefact type (Requirement, Change Request, Decision, and so on), crossed with one of five tiers — **View**, **Propose-Create**, **Manage**, **Link**, or **Approve-Baseline** — and, for artefact types that have one, an optional **sub-type** (for example a specific Decision Type). View is independent of the write tiers: a role can hold view-only access to something without any ability to create, edit, or approve it. **Link** is the lightest write: it lets someone add and remove [links](links-and-traceability.md) on records of that type, and nothing else — no editing, archiving or approving. Setting a link needs **Link** or **Manage** on the type of the record you start from, so everyone who could link before still can.

A **custom role** is simply a named set of these atoms that an organisation admin defines directly, without waiting on a new release — an additional way to grant access, alongside the fixed and module roles that already exist.

## How a custom role composes

A custom role never replaces or narrows the fixed and module roles — it only ever **adds** capability on top of them. Whatever a fixed or module role already grants continues to work exactly as before; a broader existing tier always still satisfies a narrower permission check with no separate grant needed. Every organisation that never creates a custom role sees no change in behaviour at all.

```mermaid
flowchart TD
    Check["Permission check: can this user do X?"] --> B{"Org or project role\nalready covers it?"}
    B -->|yes| Allow["Allowed"]
    B -->|no| C{"A module-contributed role\ngrants it?"}
    C -->|yes| Allow
    C -->|no| D{"A custom role grants it?"}
    D -->|yes| Allow
    D -->|no| Deny["Denied"]
```

Each of these three paths — org/project role, module-contributed role, custom-role grant — resolves independently; a caller only needs to satisfy one of them. The server administrator role is not one of them: it [gives no access inside an organisation](../workflows/server-administration.md#what-a-server-administrator-can-do-inside-an-organisation). A custom role can be granted directly to a user, or to an organisation group so that everyone in the group holds it.

**The governing invariant: a custom role can never grant more than an organisation admin already has, and it is never usable outside the organisation that defined it.** Custom roles cannot be used to escalate beyond what already exists in the organisation, and one organisation's custom roles have no effect anywhere else.

## Creating and granting a role

From an organisation's admin page, under **Role management**, an org admin defines custom roles in the **Custom roles** section — a name, a description, whether it applies organisation-wide or to a specific project, and the set of permission atoms it grants, picked from a grouped checklist covering every artefact type.

| Defining a custom role |
| --- |
| Name, description, scope, and the permission picker |
| ![New custom role dialog showing a Start from a preset list, name, scope and description, and a grouped permission checklist with one permission selected](../../static/img/screenshots/role-management.png) |

Only an organisation admin can create, edit, or delete a custom role definition — this is never delegable through any permission atom.

At the top of the checklist, **All record types** has one box per tier. Ticking **Link** there covers every kind of record, including ones a module adds later, without editing the role again. Ticking Manage or Approve-Baseline there grants that tier on everything, so use it deliberately.

## A role that comes with another role

Some module roles also give a matching role in another part of the product. For example, a **Decision Owner** is also a **Comparison Lead**, and a **Decision Approver** also a **Comparison Approver**. The member list shows such a role as ticked and unavailable, with its source: "Comparison Lead (through Decision roles)". It ends when the role that carries it is removed. It works in one direction only: a Comparison Lead gains nothing on Decisions.

## The Link editor role

Every new organisation starts with a project-level custom role called **Link editor** (View and Link on all record types). Grant it, for one project, to someone who should be able to trace the project's records without being a project manager. They still need a project role such as Member, which is what opens the project. Because it is an ordinary custom role you can rename, change or delete it. Existing organisations don't get it automatically: choose **Link editor** under **Start from a preset** in the New custom role dialog to create it.

Granting an existing role — fixed, module, or custom — to a user or an organisation group is a separate, more widely delegable action, covered by the **Grant roles** section on the same page. This page is named "Role Management," not "Custom Roles," precisely because it covers both.

## The Export personal data permission

`export_personal_data` is a permission atom in the same list as `grant_roles`. It lets its holder include or import the columns that hold personal data in a record export or import, but only where the organisation's [personal data setting](../workflows/administering-an-organisation.md#personal-data-in-exports-and-imports) also allows them, so it grants no read access by itself. Organisation admins hold it, project administrators and managers hold it in their project, and a custom role can grant it to a user or a group.

## The report layout permissions

`manage_org_report_layouts` and `manage_project_report_layouts` are permission atoms in the same list. They let their holder create, edit, version and delete custom report layouts for the organisation, or for one project (and, in a project, hide a layout it inherits and restore it). They are separate so that trusting someone with a project's layouts does not let them change the ones every project inherits. Organisation admins hold both; project administrators and managers hold the project one in their own project. Running a layout needs neither.

## The lifecycle permissions

`manage_org_lifecycles` and `manage_project_lifecycles` are permission atoms in the same list. They let their holder require lifecycle states and exempt projects (organisation), or choose which optional states a project uses (project); see [Lifecycles](lifecycles.md). They are separate so a project can be trusted with its own process without being able to change what every project in the organisation must keep. Organisation admins hold both, and project administrators hold the project one in their project.

An installed module can add permission atoms of its own to the same list (Traceability & Governance adds `manage_org_governance`, `manage_project_governance`, `manage_org_traceability`, `manage_project_traceability` and `approve_traceability_exceptions`). They follow the same pattern: an organisation atom and a project atom for each area so a project can be trusted with its own policy, The four management atoms are held by organisation admins, and the two project ones also by project administrators and managers in their own project, or through the module's own roles or a custom role. `approve_traceability_exceptions` is held by organisation admins and project managers, or granted through a custom role.

`publish_organization_templates` is another permission atom in the list. It lets its holder make a project both a template and visible to the whole organisation; a project manager can set either alone but not both. Organisation admins hold it, and it can be given to others through a custom role.

## The audit log permission

`view_org_audit_log` (**View Organisation Audit Log**) lets its holder read and export the [organisation audit log](../workflows/administering-an-organisation.md#audit-log). Organisation admins hold it; give it to an auditor, as a person or an organisation group, through a custom role.

## The shared resource permission

`manage_org_resources` is a permission atom in the same list. It lets its holder upload and delete the organisation's shared resources on the organisation **Files** page. Every member can list and download them without it. Organisation admins hold it; give it to a person or to an organisation group (nested groups count) through a custom role to let a team look after the resources without the administrator role.

## What `grant_roles` lets a delegate do

`grant_roles` is itself a permission atom, so an org admin can grant it to someone else without making them a full org admin. A holder of `grant_roles` can assign **any** existing role — fixed, module, or custom — to any user or group, with two deliberate exceptions that stay admin-only regardless: **Organisation Admin** and **Module Administrator** can never be granted this way, only by an existing holder of that same role (or a server admin).

Stated candidly, the same way this is documented internally: because assignment through `grant_roles` is otherwise unrestricted, a holder of it could assign an existing broad role to themselves or to someone else. This is a real, deliberate scope of the permission, not an oversight — the blast radius is always bounded by whatever the organisation's roles already grant, since `grant_roles` can only assign a role that already exists, never mint a new permission combination. See the policy link below for the full residual-risk write-up.

## Per-Decision-Type approval scoping

By default, the Decision Management module's **Decision Approver** role works exactly as it always has: a flat, project-wide grant that lets its holder approve, reject, or supersede any Decision in that project, whatever its Decision Type. Nothing changes for a project that doesn't touch Role Management.

An organisation that wants to restrict approval to specific Decision types — "only an Architecture Approver may approve an Architecture decision" — can now do so without any Decision-Management-specific admin surface: define (or edit) a role scoped to the Decision — Approve-Baseline permission atom for that one Decision Type, and grant it through this same Role Management page. A role holding the unscoped Decision — Approve-Baseline atom (which is what the flat Decision Approver role grants) continues to satisfy every specific Decision Type's check, since a broader, unscoped grant always satisfies a narrower, sub-type-specific one — only the reverse doesn't hold.

## Where this fits

See [Roles, groups, and access control](../concepts/roles-groups-and-access-control.md) for the fixed org/project roles this capability builds on, [Modules → Decision Management → Overview](../modules/decision-management-module/overview.md) for the Decision Approver role in context, and [`docs/soc2/policies/access-control-policy.md`](https://github.com/ballardr/reqtrackmanager/tree/main/docs/soc2/policies/access-control-policy.md) for the full authorization-policy account, including the `grant_roles` residual risk documented as its own explicit item.
