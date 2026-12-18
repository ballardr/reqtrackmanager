---
sidebar_position: 0
---

# Workflow Capture module

The **Workflow Capture** module records how work is done: who does each step, in what order, what happens when a step fails, and which requirements, pain points and risks relate to each step. The record is a **workflow** (`WFL-001`) made of **steps** (`STP-001`). One set of steps is shown as a written outline, as a BPMN 2.0 diagram and as a service blueprint, so the three never disagree. It is a module an organisation switches on; see [Modules](../overview.md).

| Outline | BPMN | Service blueprint |
| --- | --- | --- |
| ![The Outline tab of a workflow, listing numbered steps with their flow, lane and the connections between them](../../../static/img/screenshots/workflow-outline.png) | ![The BPMN tab of the same workflow, with a pool of two lanes, events, tasks and a sub-process](../../../static/img/screenshots/workflow-bpmn.png) | ![The Service blueprint tab of the same workflow: stages across the top, lanes grouped by area down the side and a step in each cell](../../../static/img/screenshots/workflow-blueprint.png) |

## What is recorded

```mermaid
flowchart LR
    Owner["Project or organisation"] --> WF["Workflow<br/>WFL-001"]
    WF --> Step["Step<br/>STP-001"]
    WF --> Lane["Pools, lanes,<br/>areas, stages"]
    WF --> Ver["Versions"]
    Step --> Step
    Step -. "calls" .-> WF2["Another workflow"]
    Step -. "links" .-> Other["Requirements, pain points,<br/>risks, decisions"]
    Lane -. "actor" .-> Actor["Persona, stakeholder,<br/>stakeholder group,<br/>architecture element"]
```

- **A workflow** belongs to a project or to the organisation. A project reads its organisation's workflows and never changes them. It has a purpose, a description, an optional [type](./workflow-types-and-settings.md#workflow-types), an owner (a person or a group) and a [status](./approval-and-versions.md): Draft, Under review, Approved or Archived.
- **A step** is a record of its own, so it can be linked, tagged, placed in components, commented on and found by search. Steps nest: a step with child steps is a sub-process. See [Steps and the outline](./steps-and-the-outline.md).
- **Pools and lanes** say who or what does the work. A lane can name a Persona, Stakeholder, Stakeholder Group or architecture element as its actor, which links the workflow to that record. **Areas** and **stages** shape the service blueprint. See [Configuration](./configuration.md).
- **Connections** join steps. The order of the steps implies most of them; a branch, a loop, a failure path or a message is stated explicitly.
- **A flow check** states what is missing before a workflow can be approved, chiefly that every activity has a failure path or the workflow has a [default failure mode](./flow-check.md).

## Where things are

| You want to | Go to |
| --- | --- |
| List, create, export and import a project's workflows | **Workflows** in the project navigation |
| Read or edit one workflow | Open it from the list; the tabs are Details, Outline, BPMN, Service blueprint and Configuration |
| Manage the organisation's own workflows | **Organisation resources → Workflows** |
| Set workflow types, the type rule, the common step types and the review and approval rules | **Project admin → Workflow settings**, or the same page in the organisation's administration; see [Workflow types and settings](./workflow-types-and-settings.md) |
| Compare workflows side by side | **Compare** in a workflow's actions menu; see [Reusing and replacing workflows](./reuse-and-replacement.md) |

## Who can do what

| Role | May |
| --- | --- |
| Workflow Author | Create and edit the project's workflows and steps |
| Workflow Approver | Approve a workflow submitted for review |
| Organisation Workflow Author | Create and edit the organisation's own workflows and steps |
| Organisation Workflow Approver | Approve the organisation's own workflows |

No role holds both authoring and approving. The module has two sub-components, **Workflows** and **Organisation-level workflows**; a project switches the first on or off and only the organisation switches the second.

Every workflow and step has a project code, is tagged, linked, commented on, searched, exported and imported like the records of the other modules, and a workflow's attachments and activity sit on its page. Read on in [Steps and the outline](./steps-and-the-outline.md), or see [Known limitations](./known-limitations.md).
