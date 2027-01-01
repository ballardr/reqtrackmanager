---
sidebar_position: 11
---

# Relationships and templates

A Decision is linked to the records that led to it and the records it affects, in its **Links** panel. For the Supersedes relationship, see [Data model and lifecycle → Supersession](./data-model-and-lifecycle.md#supersession).

```mermaid
flowchart LR
    PP["Pain Point"] & OQ["Open Question"] & ST["Strategy"] & GP["Guiding Principle"] & CA["Compliance assessment"] --- D["Decision"]
    D -- "Implements / Affects" --> R["Requirement"]
    D -- "Depends on / Conflicts with" --> D2["Another Decision"]
    D -- Supersedes --> D3["A superseded Decision"]
    D -- Addresses --> K["Risk"]
```

## Decision ↔ Requirement

A Decision is linked to a Requirement in the **Links** panel of the Decision, with either of two link types:

| Relationship | Meaning |
| --- | --- |
| **Implements** | This Decision is realised by (or realises) the linked Requirement. |
| **Affects** | This Decision has a bearing on the linked Requirement without directly implementing it. |

## Decision ↔ Decision

Beyond Supersedes, a Decision can be linked to another Decision in the **Links** panel with either of two link types:

| Relationship | Meaning |
| --- | --- |
| **Depends on** | This Decision only makes sense given the linked Decision. |
| **Conflicts with** | This Decision and the linked Decision pull in different directions — recorded rather than silently left unreconciled. |

## Decision and the records behind it

These link types are available when the module that owns the other record is on in the project.

| Relationship | From a Decision to |
| --- | --- |
| **Addresses** | A Pain Point or a Risk |
| **Resolves** | An Open Question |
| **Supports** | A Strategy or another Decision |
| **Guided by** | A Guiding Principle |
| **Constrained by** | A compliance assessment of a requirement of a standard |

An organisation or a project can add further types under **Link types**; see [Links and traceability](../../core-features/links-and-traceability.md). Adding a link needs the **Link** or **Manage** permission on the record, which a Project Manager and a Decision Owner hold and an organisation can give to others with the [Link editor role](../../core-features/role-management.md#the-link-editor-role). **Create a new record** in the Links panel makes the linked record in the same step, so a Decision can be created from an Open Question.

## Where this fits

See [Data model and lifecycle](./data-model-and-lifecycle.md) for supersession mechanics and content-lock-after-approval, and [Requirements management → Traceability links](../../core-features/requirements-management.md#traceability-links) for how Requirement-to-Requirement links work, which the Decision↔Requirement relationship above reuses the same underlying mechanism as.
