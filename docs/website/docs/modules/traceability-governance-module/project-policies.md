---
sidebar_position: 51.7
---

# Project policies

Projects can define their own policy: a [lifecycle setting](./lifecycle-and-approval-policies.md), an approval, review or baseline policy, [traceability rules](./traceability-rules.md), [matrices](./matrices-and-coverage.md), stage workflows and [governance profiles](./profiles.md#profiles-a-project-owns). An organisation can decide, for each **kind** of policy, whether its projects may do so. By default every kind is allowed.

```mermaid
flowchart TD
    K{"Kind allowed for the project?<br/>nearest exemption, else the kind's own row,<br/>else All kinds"}
    K -->|yes| OWN["The project's own rows apply,<br/>else a parent project's"]
    K -->|no| OFF["Own rows are kept, not in effect"]
    OFF --> I{"Takes a parent project's?"}
    I -->|"yes: organisation allows it<br/>and the parent shares"| PAR["A parent project's rows apply"]
    I -->|no| ORG["Organisation profiles and built-in defaults only"]
```

The settings are under **Organisation administration, Governance, Project policies**. A person who manages organisation governance changes the six governance kinds (lifecycle settings, stage workflows, approval, review, baseline and governance profiles); a person who manages organisation traceability changes rules and matrices. The **All kinds** row covers both, so changing it needs both rights. Only a signed-in person saves; an access token and an AI assistant read the settings and never change them.

| Organisation admin: Project policies | Saving a change |
| --- | --- |
| The All kinds row, one kind with a row of its own, and the Exempt projects list with its Add exemption button | Saving lists each project where policy would stop applying |
| ![The Project policies page of Organisation Administration with an All kinds row, a row for the governance profiles kind, and an Exempt projects list with an Add exemption button](../../../static/img/screenshots/governance-project-policies.png) | ![The What this change does dialog listing the Falcon-3 Avionics Subsystem and Falcon-3 Inspection Drone projects, whose traceability rules would stop applying, with a Save change button](../../../static/img/screenshots/governance-project-policies-confirm.png) |

## Settings and exemptions

| Part | What it does |
| --- | --- |
| **All kinds** | The first row. It applies to every kind that has no row of its own, including a kind added to the product later. |
| **Add kind** | Gives one kind its own row, which replaces the All kinds row for that kind. **Remove kind row** in the row's menu returns the kind to the All kinds row. |
| **Projects define their own** | Off for a kind: no project may add or change its own policy of that kind. |
| **Takes a parent project's** | A project that is not allowed still uses the rows of a parent project that may define them and shares them. |
| **Exempt projects** | A named project, optionally with its nested projects, that the setting does not decide. An exemption either **allows** or **does not allow** the chosen kinds, and keeps that meaning when the setting changes. Search the list by project name, code or reason, and filter it by effect and kind. |

The nearest exemption applies: the project's own, then that of a parent which includes nested projects, then the kind's own row, then the All kinds row. The settings and exemptions are saved together, so a project about to be allowed never loses its policy in between.

| Adding an exemption |
| --- |
| ![The Add exemption dialog of the Project policies page with its project, nested projects, effect, kinds and reason fields](../../../static/img/screenshots/governance-project-policies-exemption.png) |

## Governance profiles are different

A project's [governance profile](./profiles.md#profiles-a-project-owns) reaches the projects nested in it by its own targets. For that kind, **Takes a parent project's** and **Share with child projects** do not apply: a project that is not allowed to define profiles keeps its own and they do not apply, but it is still bound by the profiles of a parent project that is allowed to.

## What the project sees

| Project admin: Traceability rules where the organisation does not allow own rules |
| --- |
| The notice names what decided, and the rules of the profiles still apply |
| ![The Traceability rules page of the Falcon-3 Inspection Drone project with a notice that the organisation does not allow the project to define its own traceability rules, above the rules that come from profiles](../../../static/img/screenshots/governance-project-policy-refused.png) |


On each policy screen of a project that is not allowed, a notice says so and names what decided. The project's own rows are **kept and not in effect**: they are marked, cannot be edited and can only be removed. The new policy buttons are not offered, and a request to add or change one is refused. Organisation profiles and the built-in defaults still apply.

- A project can still hide an organisation default it may hide today, and can still opt out of a Default profile. A rule or matrix of an Enforced profile, and a workflow a profile requires, cannot be hidden.
- A parent project that has child projects sees **Share with child projects** on each policy screen. It matters only to a child that is not allowed to define its own and may take a parent's. It is on by default.
- Module switches: while a project is not allowed a kind, the part that holds the kind stays switched on in it and cannot be switched off. An organisation that switches the part off for itself lifts the control.

## Before saving

Saving lists each project where policy would start or stop applying, any part that would be switched on, and any [project access](./required-groups.md) that follows. **A policy that stops applying takes its controls with it**, including an own approval policy that allowed only certain approvers. Nothing is deleted, and policy applies again when the kind is allowed.

A bundle export and import carry the settings, the exemptions and each project's sharing choice. An imported project keeps rows of a kind it is not allowed, and the import warns that they are not in effect.
