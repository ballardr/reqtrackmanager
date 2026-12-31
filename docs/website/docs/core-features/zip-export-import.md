---
sidebar_position: 12
---

# Zip export/import

A project — or an entire organisation — can be exported as a self-contained, versioned zip bundle and re-imported to stand up a brand-new project or organisation. It's meant for backup, offboarding, or migrating between organisations or deployments, not for round-tripping the same project back into itself.

## What's included

The bundle carries the full structure and history: components, categories, custom field definitions, requirements with their complete version history, change requests, [requirement actions](requirement-actions.md) (the project's action types, each action with its outcome, assignee, due date, comments, attachments, tags and components, and its links to requirements), baselines, review outcomes, and file attachments. **Restricted**-classified secrets — SMTP/OIDC credentials, password hashes — are deliberately never included, so they're re-entered manually after a restore rather than travelling inside the export file.

```mermaid
flowchart LR
    Export["Export project or organisation bundle\n(Project Admin / Organisation admin)"] --> Zip[("Versioned .zip\n(structure + history, no secrets)")]
    Zip --> Import["Import into a new project or organisation"]
    Import --> New["Brand-new project/org\nsame structure & history"]
    New -.->|"secrets, e.g. SMTP/OIDC"| Manual["Re-entered manually"]
```

Owners, reviewers and task assignees are written as a user's email or a group's name and matched in the importing organisation; one that cannot be matched becomes an [imported person](#imported-people), with a warning.

A project's own scoring configuration (default model, offered models, rating bands, thresholds and cell ratings) travels with the project; the organisation's scoring levels do not, and a level the target organisation lacks is skipped with a warning.

A name that cannot be stored does not stop an import. A blank name or title becomes **Untitled**, one that is too long is shortened, and a number is added where two records may not share a name (**Untitled (2)**). The import warnings list each change.

Every module's records travel with the project, and its organisation-level records and vocabularies travel with the organisation. A module must do this, or say why it has nothing to carry:

| Module | In a project bundle | In an organisation bundle |
| --- | --- | --- |
| Context & Strategy | Strategies (with their types, including Future state), Guiding Principles, Pain Points (with attachments and per-persona scores), Open Questions, Pain point types (overrides, project-only types, hidden defaults, definitions) and the links between them and to requirements | Pain point types, and organisation-level Strategies, Future States and Guiding Principles |
| Decisions | Decision types (overrides, project-only types, hidden defaults), Decisions (with attachments and tags) and their links | Decision types, Decision templates |
| Compliance | Assignments, assessments, evidence, reviews, requirement links and the standards the project is excepted from | Standards, vocabularies, mappings and the default compliance managers group |
| Risk Management | [Risks, reviews and treatment links](../modules/risk-management-module/export-and-import.md) and risk types | Risk types |
| Stakeholders & Personas | Personas, stakeholders, needs, groups, relationships and engagements with their findings | Organisation-level personas, stakeholders, groups and type vocabularies |
| Product Feedback | [Enhancement requests](../modules/product-feedback-module/enhancement-request.md) with their evidence, external references, requesters, Pain Point and Requirement links, who was told, active merges, the submission policy and section order, plus the project's scoring criteria, external systems and request channels (with defaults it hid) | The organisation's inbox requests and merges, scoring criteria, external systems and request channels |
| Workflow Capture | Workflows with their diagrams, lanes, stages, steps and connections, calls between diagrams, versions, the project's Workflow settings choices, attachments, comments and tags | The organisation's own workflows, with the same content, and its Workflow settings defaults |

Requirement actions keep their codes (`ACT-003`) and every comment and attachment. A bundle exported before actions were carried imports with the default action types and no actions.

### Links

A link travels whichever modules its two records belong to, for example from a Pain Point to a workflow step or from an action to a decision. In a project bundle, a link to a record the organisation owns is also kept where the target organisation has that record. An organisation bundle carries the links among the organisation's own records and between them and each project's records.

```mermaid
flowchart LR
    L[Link] --> B{Both records arrive?}
    B -- Yes --> C[Link restored]
    B -- No --> D[Left out, with a count in the import warnings]
```

Read left to right: a link is restored when both of its records are present after the import. Not carried: a link between records of two different projects, and the links inside a compliance standard file.

A call from a workflow step to a diagram travels where the called diagram is in the same bundle, or belongs to the organisation and the target organisation has it. A call to another project's diagram is left out, with a warning.

A module's record travels as it is now: its current content and status, not its version history or comments (System Architecture and Workflow Capture records keep their comments, and workflows their versions). A workflow is the exception on status: it always arrives as Draft. Records are numbered afresh in the new project (Risks keep their codes), and references are matched by name, title or code, with a warning where one cannot be matched (for example a score against a persona the new project does not have, or a user who is not in the target organisation). Files attached to organisation-level records travel in an organisation bundle, and every member of the new organisation can read them.

[Tags](tags.md) travel too: the project's tag list, colours and setting, and the tags on its requirements, change requests, requirement actions, compliance evidence, personas, stakeholders, needs, engagements, research findings, risks, pain points, strategies, guiding principles, open questions, decisions, enhancement requests, workflows and workflow steps. They are restored even if the new project only allows listed tags. An organisation bundle does not carry the tag list itself.

## What's excluded, and why

Project-level **group membership** is deliberately excluded — only group structure (the groups themselves) is recreated on import, not who's in them — to avoid a cross-tenant privilege-escalation path where an exported bundle could silently grant access on import to accounts that exist in the target deployment but shouldn't inherit membership from the source. Members are re-added manually after an import, the same as secrets.

## Exporting and importing

**Export**: a project's **Export project bundle** button lives in **Project Admin → Project settings**; an organisation's **Export organisation bundle** is under **Organisation admin → Organisation actions**.

| Export project bundle |
| --- |
| The export action lives alongside a project's other settings |
| ![Project settings panel with the Export project bundle button](../../static/img/screenshots/project-admin-settings.png) |

A small export downloads at once. A large one, which would take more than about ten seconds, is prepared in the background: you can leave the page, and a notification tells you when the file is ready.

```mermaid
flowchart LR
    A[Export project or organisation bundle] --> B{Large?}
    B -- No --> C[Downloads at once]
    B -- Yes --> D[Prepared in the background]
    D --> E[Notification]
    E --> F[Download, until the date shown]
```

- **Recent exports**, below the button, lists your own large exports with their state, size and the date until which each can be downloaded. Only the person who requested an export can download it, and only while they may still export that project or organisation.

  | Recent exports in Project Admin |
  | --- |
  | ![The Recent exports list of a project with one finished export, its state, its size, the date until which it is available and an Open button](../../static/img/screenshots/export-recent.png) |

- The file is kept as long as the organisation keeps background reports (seven days unless changed), then deleted. It counts towards the organisation's storage. When the organisation is at its [storage limit](../workflows/server-administration.md#limits-for-each-organisation), a large export is refused; a finished file that does not fit is not kept, and you are notified. Delete files or earlier exports to free space, or ask the server administrator to raise the limit. A small export is not stored, so the limit does not affect it.
- An export that is waiting for its turn can be cancelled. One that expired or failed can be generated again, with the data of that moment.
- Asking again while the same export is being prepared shows that one instead of starting another.

**Import**: from **Organisation admin → Import into this organisation**, choose a previously exported zip file to stand up a new project (or, for an organisation-level bundle, a new organisation) from it.

### Who and what an import may bring

People named in a bundle (authors, approvers, owners, voters) are matched by email address, and only people who already belong to the **target** organisation are matched. Anyone else becomes an [imported person](#imported-people). The project's recorded history is kept but shown as imported, with the original person's name and the time in the entry; an action by a member of the target organisation is recorded against you, never against that member, because a bundle cannot be trusted to say who did something. An organisation administrator can switch **Keep approval state on imported projects** off under **Organisation admin → Advanced settings → Security**: every imported record then returns to a draft and must be approved again in the new organisation. Bundles are checked before anything is read: an upload with too many entries, an oversized file or an implausibly high compression ratio is refused, and a damaged file is reported as invalid.

### Imported people

An imported person is a named record standing in for someone the bundle names who is not a member of the organisation. It cannot sign in, receive mail, hold a role or group membership, approve or vote, and it never appears in member lists, pickers or counts. It holds a display name only: the bundle's email address is not stored on it. Where it is shown as an owner, reviewer or similar, it carries an **Imported** badge. The same person in a later import into the same organisation reuses the same record.

```mermaid
flowchart TD
    A[Person named in the bundle] --> B{Member of the target organisation?}
    B -- Yes --> C[Matched member]
    B -- No --> D[Imported person]
    E[Your choice in the People step] -.-> C
    E -.-> D
```

Read top to bottom: each person is matched or becomes an imported person unless you choose otherwise in the **People** step.

After choosing the file, the import dialog lists every person in the bundle and how each will be recorded. For each person you can choose **Automatic**, **Imported person** (even where a member matches), **Me**, or any member of the organisation, for example after a change of employer or a name change. **Keep original email addresses in the history** records the original person's address in the replayed history entries; it is off by default, so no address of a non-member is stored.

An organisation administrator manages imported people under **Organisation admin → Users → Imported people**: **Anonymise** renames one to "Former person" and keeps the records, and **Remove** deletes one that nothing refers to. The retention setting lists unused imported people as due for removal after a number of days; it is empty by default and nothing is removed automatically. Deleting the organisation removes its imported people; any that the retained audit history still refers to is renamed "Former person". Names already written into the text of history entries stay there.

### Importing when uploads are disabled

A bundle's files are imported whenever they can be stored. When the server administrator has [disabled file uploads](../workflows/server-administration.md#server-management) and the bundle carries files, the import stops before anything is written and says how many files (and how much data) cannot be stored. The dialog then offers exactly two actions:

- **Cancel import** — nothing is created.
- **Import without files** — every record, link, tag and field is created, but no file attachment is. Merging into an organisation and creating a project from a template that carries files follow the same rule. A bundle with no files imports as usual.

```mermaid
flowchart TD
    A[Import] --> B{Bundle has files?}
    B -- No --> D[Records created]
    B -- Yes --> C{Uploads allowed?}
    C -- Yes --> E[Records and files created]
    C -- No --> F{Person chooses}
    F -- Cancel import --> G[Nothing created]
    F -- Import without files --> H[Records created, files left out]
```

The same two choices appear when the bundle's files are larger than the space left under the organisation's [storage limit](../workflows/server-administration.md#limits-for-each-organisation), or when uploads are disabled for that organisation; the message gives the size of the files and the space left.

A report file imported with its pictures lists, in its preview, each picture that cannot be stored.

## Where this fits

See [Enterprise & Security → Encryption and secrets handling](../enterprise-security/encryption-and-secrets-handling.md) for the classification reasoning behind why secrets are never included in an export bundle, and [Project templates](./project-templates.md) for the other, template-based way to seed a new project's structure without history.
