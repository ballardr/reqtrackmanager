---
sidebar_position: 53.7
---

# Configuration requirements

A **configuration requirement** says what a project must have set up: a module (or a part of one) that is on, or a **configuration check** that passes, such as a compliance standard being assigned. Each requirement has a level, and a requirement at the **Required** level refuses a stage or manual baseline while it is not met.

## Rows

| Kind | What it asks | Example |
| --- | --- | --- |
| **Module** | A module, or one part of it, is on in the project. | Compliance |
| **Check** | A check provided by a module passes for the project. | A compliance standard is assigned; every workflow has a diagram |

| Level | What it causes |
| --- | --- |
| **Informational** | Counted in the project's [governance health](./governance-health.md). |
| **Warning** | Counted and highlighted as a warning. |
| **Required** | Also refuses a stage baseline or a manual baseline while the requirement is not met. Approvals and record moves are not refused. |

Where several sources name the same requirement, the strictest level applies and each source is named.

## The checks

| Check | Passes when |
| --- | --- |
| A compliance standard is assigned | At least one active compliance standard is assigned to the project. |
| Every workflow has a diagram | Each workflow has at least one step and shows a BPMN diagram or a service blueprint. Archived and withdrawn workflows are not judged, and the failure names each workflow that has none. |

A module adds a check by registering it; no change to Traceability & Governance is needed.

## A module that is off

A requirement is never skipped because its module is off. It reports **Module not enabled** and, at the Required level, refuses a baseline.

Only a module row of an **Enforced** profile keeps the module on in the projects the profile binds, with its switch unavailable on **Project Admin → Modules**. A requirement from any other source (a Default or Opt-in profile, a project's own rows, the module of a required check) does not switch the module on: the module's switch shows **Required by** with the source, and the organisation is warned before it switches the module off.

## How each requirement stands

| State | Meaning |
| --- | --- |
| **Met** | The module is on, or the check found nothing wrong. |
| **Not met** | The check found failures; each is listed with the record's code where it is about a record. |
| **Module not enabled** | The module, or the module of the check, is off in the project. |
| **Check not available** | No registered module provides the check; it neither counts nor refuses. |

The status and the failures are shown only to a person who may manage the project's governance; everyone with access to the project sees the requirements in force.

## Where a requirement comes from

```mermaid
flowchart TD
    P["Governance profiles that apply"] --> E["Requirements in force"]
    O["The project's own requirements"] --> E
    A["The nearest parent project's requirements"] -->|"when the project has none"| E
    E --> S["Status now, health and baselines"]
```

- A **profile** holds requirements on its **Configuration** tab and applies them to the projects it reaches.
- A **project** with requirements of its own uses them with those of its profiles; a project with none follows the nearest parent project. **Use inherited value** returns a project to its parent's requirements.
- An organisation decides in **Control of what projects define** whether projects may keep requirements of their own.
- Only modules the organisation has on are offered.

A policy file and a setup file carry the requirements with the rest of the governance policy. They also travel in the project and organisation export, and a project made from a template keeps them.

## Permissions

Reading the requirements in force needs membership of the project. Changing a project's requirements needs the right to manage the project's governance, and a profile's requirements need the organisation's governance right. Every change is recorded in the activity of the project or profile.
