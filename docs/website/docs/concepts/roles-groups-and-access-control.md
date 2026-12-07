---
sidebar_position: 4
---

# Roles, groups, and access control

## Two levels of role

Access control is enforced by the server at two levels, and they answer different questions:

- **Organisation roles** — `org_admin`, `project_creator`, `member` — govern administration of the organisation itself: users, groups, SSO, branding, the report look.
- **Project roles** — `project_manager`, `project_administrator`, `stakeholder`, `member` — govern what someone can do inside one specific project: author and review requirements, approve change requests, manage project settings, or just view.

A project manager implies administrator and stakeholder capabilities on that project, and any assigned role implies baseline (view) access — roles are additive, not a single fixed rank. On top of these fixed roles, an organisation can also define its own **custom roles** for finer-grained cases the fixed set doesn't cover, and delegate who may assign roles at all — see [Role Management](../core-features/role-management.md).

## The org admin ≠ automatic content access rule

This is a deliberate, easily-misunderstood design decision worth stating plainly: **being an organisation admin does not, by itself, grant access to a project's requirements or change requests.** An org admin can manage a project's *settings* (stages, components, groups) without an explicit project role, but reading or authoring its *content* requires the same project role assignment anyone else would need.

```mermaid
flowchart TB
    OrgAdmin["Organisation admin role"] -->|grants| Manage["Manage project settings\n(stages, components, groups)"]
    OrgAdmin -.->|does NOT grant| Content["Read/author requirements\n& change requests"]
    ProjectRole["An explicit project role"] -->|grants| Content
```

The reasoning: organisation administration and project content are different trust boundaries. An org admin needs to be able to fix a misconfigured stage or reassign a project's groups without that same access silently becoming a way to read every requirement in the organisation.

## Direct grants and project groups

Assigning someone a project role directly — one user, one role — is the default, simplest path, and is how a project's creator gets their own initial Project Manager grant. For onboarding more than a person at a time, a project can also define its own named **project groups** (any name, created as needed — not a fixed set seeded on every project) and grant a role to the group as a whole; organisation members, whole organisation-level groups one level deep, or even another project's own member roster can be added to a group, making onboarding and offboarding a matter of group membership rather than hunting down every individual grant.

A project group can also hold the roles a module contributes and the project's custom roles, so a team has every right a person can be given. The roles are chosen on the group's page under Project Administration, Groups. Granting a custom role needs an organisation administrator or the right to grant roles, as it does for a person.

An organisation can require groups in projects through a [governance profile](../modules/traceability-governance-module/required-groups.md). A required group's **Source** reads **By policy**, naming the profile when hovered over: the project cannot delete it or change the roles it was given, and manages the members of a group the profile defines.

## Group managers

An organisation group or a project group can have **managers**: users or groups who add and remove the group's members without any other administrative right. A group named as a manager stands for its members. Administrators can always change a group's members and managers.

| Group | Who can be a manager | Who can always set managers |
| --- | --- | --- |
| Organisation group | A user or an organisation group, including the group itself | Organisation administrator |
| Project group | A user, an organisation group or a group of the same project | Whoever manages the project's groups |

```mermaid
flowchart LR
    A[Administrator] -->|names| M[Manager]
    M -->|adds and removes| U[Members of the group]
    M -->|with May appoint managers| N[Other managers]
    G[Group] -->|grants its roles to| U
```

- **May appoint managers** lets a manager add, change and remove managers, and pass that right on. A manager without it changes members only and can remove only themselves as a manager.
- A manager may add anyone in the organisation, themselves included, so the group's roles reach whoever they add. The group's page lists the access it grants, every change is recorded, and a screen that grants a role to a group with managers says so.
- Managing a group does not extend to the groups nested in it.
- A group whose users come from the directory (single sign-on group sync) cannot have its users changed by anyone; its managers still maintain its nested groups and managers.
- Managers who are not administrators find their groups under **Groups I manage** in the navigation. Selecting a group opens its page, where they change its members and managers.

## Group history

Every change to a group is recorded and listed in its **History** section: its members, managers, roles, name and directory synchronisation, with who made it, when and how. The **Source** of a change is Manual, Single sign-on, Directory provisioning, Import, Template, Organisation membership change or System. The section filters by period, kind (Membership, Managers, Roles, Settings) and person, and exports the list as CSV.

| Where | Shows | Who can read it |
| --- | --- | --- |
| A group's own page, organisation or project | That group's changes | Organisation administrators and the group's managers (for a project group, whoever manages the project) |
| **Group history** on the organisation's **Groups** tab | The changes of every organisation group and project group, deleted groups included | Organisation administrators |

| A group's page with its History section |
| --- |
| ![An organisation group's page showing its members, managers and a History table with the time, change and person of each entry](../../static/img/screenshots/org-group-history.png) |

Entries are part of the audit trail and are kept for its retention period of one year. Changes made before group history was recorded by single sign-on sync, directory provisioning, import, template creation and organisation membership changes were not recorded and cannot be recovered. A person's name is not shown for an erased account, and the CSV leaves out names unless the organisation allows personal data in exports and you hold the export right.

## Person hover card

A person's name opens a small card on hover, keyboard focus or tap: in owner and assignee fields, in the member tables and in the people pickers. It shows the display name and handle, the email address, and inside a project the person's project and module roles. What appears follows the rules that already apply:

- The email address is the one the organisation directory shows to its members. An archived person and a service user without a deliverable address have none.
- The handle appears only while the organisation shows handles.
- Roles appear only to someone who may read members' roles in that project ([member role visibility](../workflows/administering-a-project.md#who-can-see-members-roles)); otherwise the card omits them.
- A person who is not a member of the organisation has no card.

Press Escape to close the card. A group keeps its tooltip with its kind and number of members.

## Why the fixed roles remain the default

The core role vocabulary above is fixed rather than freely definable, and stays the default and baseline for every organisation. A small, well-understood set of roles that combine predictably is easier to audit and reason about than an arbitrary permission-authoring system — which matters more for a tool whose whole purpose is an auditable trail of who could do what, and when.

This is why custom roles ([Role Management](../core-features/role-management.md)) are additive rather than a replacement for this vocabulary: an organisation that never touches Role Management sees exactly the fixed-role behaviour described on this page, with no risk of a misconfigured custom role silently under- or over-granting access by surprise. An organisation that does need finer-grained cases the fixed roles don't cover — restricting who can approve a specific Decision Type, for example — can define a custom role for that case specifically, without the fixed roles' own predictability being affected for anyone else.

See [Organisations and projects](./organisations-and-projects.md) for the containment model these roles apply within, and [Workflows → Administering an organisation](../workflows/administering-an-organisation.md) / [Administering a project](../workflows/administering-a-project.md) for the day-to-day mechanics.
