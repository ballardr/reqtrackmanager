---
sidebar_position: 6
---

# Flow check

A workflow that shows only the happy path hides the failures that generate pain points and requirements. The **flow check** states what is missing, so an Approved workflow says what happens at every step, including when an activity fails. It validates the structure of a workflow and never runs it.

## What it checks

An **error** stops the workflow being submitted for review or approved. A **warning** is worth correcting and stops nothing. Drafts are never stopped from being saved.

| Finding | Severity |
| --- | --- |
| An activity (a task, a transaction, a step that calls a workflow or a step with child steps) has no failure path and the workflow has no default failure mode | Error |
| A step other than an end event has no outgoing connection | Error |
| A step cannot be reached from the start | Error |
| A step calls a workflow that cannot be followed: it no longer exists, cannot be used from here, is withdrawn, has not been approved, or leads back to this workflow; or a step with child steps calls a workflow | Error |
| The workflow has no type, where the [type rule](./workflow-types-and-settings.md#the-type-rule) requires one to submit or approve | Error |
| The workflow has no steps | Error where the **Approval** card says *Steps required*, otherwise a warning |
| A gateway has several outgoing connections and one has no label | Warning |
| An event waits for a timer or a condition but ends the flow, so the wait probably needs a step after it | Warning |

Each process (the steps of one parent in one pool) is entered from an automatic start before its first step and leaves its last step to an automatic end. An event drawn as a start is a further entry to its process, so a process may have more than one. A branch that finishes the process needs an event drawn as an end. Events and gateways need no failure path, and annotations and data objects take no part in the flow.

![The flow check list for a draft workflow with failure paths missing](../../../static/img/screenshots/workflow-flow-check.png)

## Failure paths and the default failure mode

A **failure path** is a connection of kind **Failure** from an activity to another step; in BPMN it is an error boundary event on the activity with an outgoing route. The workflow's **default failure mode**, written on the Details or Configuration tab, covers every activity without one: what happens to any failure not otherwise handled, such as who is told and what is stopped. **Failure handled by** names the step that deals with it, which then counts as reachable.

```mermaid
flowchart TD
    A["Activity"] --> Q{"Has its own<br/>failure path?"}
    Q -- yes --> OK["Passes"]
    Q -- no --> D{"Workflow has a<br/>default failure mode?"}
    D -- yes --> OK
    D -- no --> E["Error: no failure path"]
```

## Where it shows

- The **Flow check** button in the page toolbar opens the list. Before a check has run it reads *Not checked*; **Check workflow** in the list runs one on demand, and the button then shows a count of the errors, else the warnings. Choosing a problem opens its step.
- A refused submission or approval opens the list.
- The button is offered only while the content can change (Draft, Under review, Withdrawn, or a revision). An Approved workflow and a kept version show none, because they cannot be changed.
- It checks the stored content, so the outline, the BPMN view and the blueprint share one result. A message names records by name and code only and never repeats a step's description.

The caller is not re-checked when a workflow it calls changes: the called workflow's own state governs, and its **Used by** list tells its owner who relies on it. An Approved workflow that a later change makes invalid stays Approved and is marked **No longer valid**.
