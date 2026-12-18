---
sidebar_position: 8
---

# Workflow types and settings

**Workflow settings** holds what an organisation and each project choose for workflows: the list of workflow types, whether a type is required, the step types the chooser lists first, and the review and approval rules. A project administrator opens it at **Project admin → Workflow settings**; an organisation administrator opens the same page in the organisation's administration, where a value is the default of every project and can be locked.

![The Workflow settings page of a project: five cards, the first open](../../../static/img/screenshots/workflow-settings-project.png)

## The five cards

Each group is a card whose heading closes. The page opens with the first card open and the others closed, and each card remembers whether the person left it open, separately for each page.

| Card | Decides |
| --- | --- |
| Workflow types | The kinds of workflow that can be chosen |
| Workflow type | Whether a workflow must have a type, and when |
| Common step types | The step types the type chooser lists first |
| Review | What happens when a workflow is changed while it is Under review |
| Approval | What a workflow needs before it can be submitted or approved |

## Where a value comes from

A project's value follows its parent project, then the organisation, until the project sets its own. Each open card names the source: **Set on this project**, **Inherited from parent project**, **Inherited from organisation** or **Module default**, and **Use inherited value** returns a project's own choice to the inherited one. Where the organisation has stopped projects choosing, the value is shown as text with the reason. The organisation's page offers the default and a checkbox such as *Projects cannot change the review guard* that locks it; a project's own choice is kept and applies again when the lock is removed.

## Workflow types

A **workflow type** classifies a workflow (*Data flow*, *User interaction*, *People and systems*, or one an organisation or project defines). It is chosen on the workflow's form and shown in its header, and the workflow list can be filtered and sorted by it.

A type carries no behaviour of its own. Other settings select by it:

- A [Traceability rule](../traceability-governance-module/traceability-rules.md) or matrix row can be limited to one type, and a step rule can test its workflow's type.
- An approval right, and a [Governance approval policy](../traceability-governance-module/lifecycle-and-approval-policies.md), can be limited to one type, so only an approver for *Data flow* approves a Data flow workflow.
- A [required-fields policy](../traceability-governance-module/baseline-policies.md) can limit a required field to one type, and the type rule below can require a type before a move.

A type is locked while a workflow is Approved, because it decides which rules and approval rights apply; **Start revision** is the way to change it, and the change is audited with the old and new names.

| Column | Meaning |
| --- | --- |
| Name, Definition | The type and what it means; the definition is shown in the Type field's help for every type, one per line |
| Source | On a project page: **Org default**, **Org default (overridden)** (the project changed it) or **Project only** |
| Enabled (project) or Active (organisation) | Whether the type can be chosen. A type in use cannot be deleted, only disabled or hidden |
| Reorder, delete | The actions column. **Add project-only Workflow type**, in the card heading, adds one; deleting an organisation default in a project hides it, and **Add organisation defaults** brings hidden ones back |

A project with no list of its own shows the nearest ancestor project's list, else the organisation's; its first change copies the inherited list into the project. Hidden defaults and project types travel in the project bundle.

## The type rule

**Type of a workflow** has three values:

| Value | Effect |
| --- | --- |
| Optional | A workflow may have no type |
| Required to submit or approve | A workflow with no type cannot be submitted or approved; the [flow check](./flow-check.md) reports it. Drafts, imports and copies are not blocked |
| Required when created | A new workflow needs a type, and the flow check also reports a workflow without one |

## Common step types

One table lists every [step type](./steps-and-the-outline.md#step-types) grouped by category (*Activities*, *Events*, *Gateways*, *Data and notes*), with its **Symbol**, **Type**, **Meaning** and a **Common** checkbox. The checked types are listed first in every type chooser of that project or organisation, and the rest are under **More types**. At least one type stays checked. An organisation's choice is the default of its projects and can be locked.

![The Common step types table](../../../static/img/screenshots/workflow-settings-step-types.png)

## Review

**Changes during review** is **Guarded** or **Not guarded**. With the guard, a workflow changed while Under review is marked **Changed since submission**, and where a separate approver is required, nobody who changed it during the review may approve it. It is off until chosen. See [Approval, revisions and versions](./approval-and-versions.md#changes-during-review).

## Approval

**Content needed to approve** is **Not required** (a workflow with no steps is a warning) or **Steps required** (it is an error). Approval itself is always required and is not a setting here; see [Approval, revisions and versions](./approval-and-versions.md).

## Audit and export

Every change to a setting is recorded in the audit trail with the value before and after. The settings, the type lists and the types a project has hidden travel in the project and organisation bundles.
