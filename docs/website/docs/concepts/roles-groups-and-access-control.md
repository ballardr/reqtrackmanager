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

A project group can also hold the roles a module contributes and the project's custom roles, so a team has every right a person can be given. The roles are chosen in the group's panel under Project Administration, Groups. Granting a custom role needs an organisation administrator or the right to grant roles, as it does for a person.

An organisation can require groups in projects through a [governance profile](../modules/traceability-governance-module/required-groups.md). A required group is marked **Required**: the project cannot delete it or change the roles it was given, and manages the members of a group the profile defines.

## Why the fixed roles remain the default

The core role vocabulary above is fixed rather than freely definable, and stays the default and baseline for every organisation. A small, well-understood set of roles that combine predictably is easier to audit and reason about than an arbitrary permission-authoring system — which matters more for a tool whose whole purpose is an auditable trail of who could do what, and when.

This is why custom roles ([Role Management](../core-features/role-management.md)) are additive rather than a replacement for this vocabulary: an organisation that never touches Role Management sees exactly the fixed-role behaviour described on this page, with no risk of a misconfigured custom role silently under- or over-granting access by surprise. An organisation that does need finer-grained cases the fixed roles don't cover — restricting who can approve a specific Decision Type, for example — can define a custom role for that case specifically, without the fixed roles' own predictability being affected for anyone else.

See [Organisations and projects](./organisations-and-projects.md) for the containment model these roles apply within, and [Workflows → Administering an organisation](../workflows/administering-an-organisation.md) / [Administering a project](../workflows/administering-a-project.md) for the day-to-day mechanics.
