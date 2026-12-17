---
sidebar_position: 12
---

# Known limitations

- **No simulation or execution.** A workflow is a record of how work is done. Flow check finds structural problems, but nothing runs the workflow, times it or calculates cost.
- **BPMN is a subset.** The module draws tasks, events and gateways, nested steps and the connection kinds it records. Another tool's file is imported through a preview that lists what is dropped or implied, and drawing positions are not kept.
- **No drag-to-connect on the Service blueprint.** Connections are edited in the step panel (or in the BPMN view).
- **An organisation workflow calls only organisation workflows**, and a call to another project's workflow does not travel in a bundle.
- **An Approved workflow is changed only through a revision.** This keeps the served version stable; there is no in-place edit of an Approved workflow.
- **A revision of an Approved workflow must be approved again** before callers and reports see it.
- **Linking is by record, not by diagram.** Requirements and Pain Points link to a step through the Links card; there is no drawing of a link on a diagram.
- **An imported workflow always arrives as a draft**, whatever its state in the file.

See [Overview](./overview.md) for what the module supports.
