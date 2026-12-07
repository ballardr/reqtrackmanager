---
sidebar_position: 1
---

# Organisations and projects

## Containment model

An **organisation** is the top-level container — it owns users, groups, branding, SSO configuration, and every **project** underneath it. A project belongs to exactly one organisation and can optionally have a parent project, so a larger programme can be modelled as a tree of related projects rather than one flat list.

```mermaid
flowchart TB
    Org[Organisation] --> P1[Project]
    Org --> P2[Project]
    P2 --> P2a[Child project]
    P2 --> P2b[Child project]
    Org --> Users["Users & groups"]
    Org --> Settings["Branding, SSO, report look"]
```

A single user account can belong to more than one organisation at once — an organisation switcher appears wherever an organisation context is needed, regardless of whether the account signed in natively or via one organisation's SSO.

## Finding your way

Four controls each do one job, and look the same on every page.

| Control | Job | Where |
| --- | --- | --- |
| **Project trail** | Shows where a nested project sits: its parent projects, outermost first, then its own name. Choose a parent to open it | Above every page of a project that has a parent project you can open; nothing for a project with none |
| **Back link** | Returns to the list a record was opened from, named for that list (**← Pain Points**). The list keeps its filters, sort and scroll position | The top of every record page, and the sign-in and diagram panels |
| **Return link** | Returns to the record you came from, named by its code and name (**Return to DGM-001 Main system**), when you followed a link between records | Beside the back link on a record opened that way |
| **Title switcher** | Moves to a sibling of the page you are on (another project, standard or diagram) without going back to the list | The chevron beside a page's title |

The trail is only a reading aid: the back link still means "back to the list". A parent you may not open is left out of the trail.

## Roles live at two levels

Access control is split into two independent levels: **organisation roles** (`org_admin`, `project_creator`, `member`) govern organisation-wide administration, and **project roles** (`project_manager`, `project_administrator`, `stakeholder`, `member`) govern what someone can actually do inside one specific project. The full detail of how these combine — including the deliberate gap between "organisation admin" and "can read this project's requirements" — is covered in [Roles, groups, and access control](./roles-groups-and-access-control.md).

## Why the split matters

Keeping organisation-level administration separate from project-level content access lets an organisation admin manage users, SSO, and billing-adjacent settings without that grant silently becoming a backdoor into every project's requirements. It also lets a single deployment host organisations with completely different identity providers, or none at all, without any project's access model needing to know or care which one its organisation uses.

See [Project templates](../core-features/project-templates.md) for how projects are created, archived, and templated, and [Workflows → Organisations and projects](../workflows/organisations-and-projects.md) for the day-to-day mechanics of managing organisations and projects.
