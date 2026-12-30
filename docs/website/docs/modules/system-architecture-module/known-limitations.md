---
sidebar_position: 11
---

# Known limitations

- **No simulation.** A state machine diagram is validated (unreachable states, missing transitions, conflicting events), but it is not executed, timed or tested with inputs.
- **Two diagram types.** Block diagrams and state machine diagrams are drawn. Sequence, activity, parametric and the other SysML or UML diagram types are not. A process is drawn in the [Workflow Capture module](../workflow-capture-module/overview.md).
- **An Active record is edited in place.** An Active element, connection or diagram is not locked and has no revision to approve. A [baseline](./baselines.md) keeps how the architecture stood at a moment.
- **Ownership by role in the model, not by record.** A person with the Architect role can change every architecture record of the project; a single diagram cannot be restricted to one editor.
- **Structurizr DSL is export only.** Drawing positions are not carried, and a connection between an element and one inside it is left out, because Structurizr does not allow it.
- **Interchange does not carry everything.** The JSON file leaves out comments, owners, links to requirements, sharing and uploaded symbol files. See [what is left out and why](./reports-and-interchange.md#json-interchange). To move a whole project with its links, use the [project bundle](../../core-features/zip-export-import.md).
- **Diagrams and states have no list import.** A drawing is not one row of a table: use the JSON file, the [text view](./text-view.md) or a copy. Elements and connections import from CSV.
- **A baseline is not restored.** It is read and compared; the live model is not reset from it.
- **Sharing is within one organisation.** A collection is granted to projects and groups of the same organisation, never to another organisation.
- **A component's stage baseline holds no architecture**, because elements and diagrams belong to the project as a whole.

See [Overview](./overview.md) for what the module supports.
