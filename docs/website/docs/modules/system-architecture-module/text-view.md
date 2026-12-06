---
sidebar_position: 3
---

# Text view and Mermaid import

The **Text** tab of both editors shows a diagram as lines of text, one line for each element, connection, state, transition or note. Typing and bulk editing are faster than drawing, and a text can be reviewed, pasted into a document or written by an AI assistant. A change is always previewed before anything is written.

```mermaid
flowchart LR
    D["Diagram"] -- "Text tab opens" --> T["Text and version"]
    T -- "edit, then Preview changes" --> P["Preview"]
    P -- "problems by line and column" --> T
    P -- "changes in order, removals flagged" --> A["Apply"]
    A -- "one transaction, each record's own rules" --> D
```

| The Text tab of a block diagram, with its elements, connections and notes as lines |
| --- |
| ![The Text tab of the Airframe data flow diagram, showing a header line and one line for each element, connection and note, with Preview changes, Apply and Revert changes above](../../../static/img/screenshots/architecture-diagram-text.png) |

## Terms used here

| Term | Meaning |
| --- | --- |
| [Diagram text](../../reference/glossary.md#diagram-text) | The text form of a diagram, with a header line and one line per item |
| [Preview](../../reference/glossary.md#diagram-text-preview) | The list of changes a text would make, checked against the diagram and not yet written |
| [Text handle](../../reference/glossary.md#text-handle) | A name beginning `+` that lets one new line refer to another new line |

## Reading and editing the text

Open the **Text** tab. The box holds the stored text and the diagram version it was read at. A text starts with its header (`@diagram block` or `@diagram state`, with the diagram's settings); `#` begins a comment line; two spaces of indentation put an element inside its parent, or a state inside a composite state.

```text
@diagram block
ELM-001 "Gateway" [Service]
  ELM-002 "Router" [Software]
+store "Telemetry store" [Database]
CON-004: ELM-001 -> ELM-002 [REST API] protocol="HTTPS"
+: ELM-002 <-> +store [SQL] via right left
```

| Part | Meaning |
| --- | --- |
| `ELM-001`, `CON-004`, `STE-001` | A record of the diagram's project, by its code |
| `+store`, `+` | A record the text creates. `+store` can be named by other lines; `+` alone cannot. After an apply, the text is written again with the new codes |
| `"Name"` and `[Type]` | The name in quotes and the type by name; a state marker is `[initial]`, `[final]` or `[choice]` |
| `key="text"` | An attribute such as `protocol`, `note` or `desc` |
| `via=right,left`, `bends=10:20;30:40`, `shape=curved` | The attach points, vertices and shape of a line. A line that leaves them out keeps what was drawn; `auto` and `shape=default` return them to Automatic |
| `: event [guard] / action` | A transition's label |

The full grammar is in the [diagram text format reference](https://github.com/ballardr/reqtrackmanager/blob/main/docs/diagram-text-format.md) of the product repository. Positions are not in the text: a box that exists keeps its place and size, and a new box takes a free place below the drawing (use **Auto arrange** afterwards).

## Previewing and applying

The tab's buttons are **Preview changes**, **Apply** and **Revert changes**, which returns the text to the stored version; **Import from Mermaid…** is in the actions menu beside them.

Choose **Preview changes**. If the text has problems, each is listed with its line and column, and choosing one moves the cursor to that line. If it is valid, the preview lists every change in order, with the before and after of each update.

**Apply** is available only for a clean preview of the current version. If the diagram changed since the text was read, the apply is refused and the text is read again. If the preview lists removals, you confirm them first. The apply runs as one transaction through each record's own create, update and delete rules, so roles, version checks and audit events are the same as on the drawing; a refusal rolls the whole text back and names the line. The audit log records one event with counts, never the text.

What a change does depends on the diagram kind:

| Change in the text | Block diagram (a view of the model) | State machine diagram (owns its content) |
| --- | --- | --- |
| A new `+` line | Creates the record and places it | Creates it |
| An edited line with a code | Updates the record | Updates it |
| A box or state line removed | Taken off the diagram; the element is **not** deleted | Deleted, listed in the preview and confirmed |
| A connection line removed | No change, because a connection is drawn whenever both ends are placed; the preview says so | The transition is deleted, listed and confirmed |
| A note line removed | Deleted, listed and confirmed | Deleted, listed and confirmed |

Other rules to know:

- **A line states a whole record.** An attribute that is left out is emptied. The exception is layout (`via`, `bends`, `shape` and a header setting), which stays as it is.
- **Types are found by name** among those the project may use. An unknown name is an error that lists the available names; the text never creates a type.
- **A record you cannot read** appears as a locked line (`!locked`) that can be kept or removed but not changed, and its code is never revealed. A record another project owns and shares is read only (`!shared`).
- **A transition has no code.** It is matched by its two states and label, so editing the label updates it and keeps its comments.
- **Limits:** 500,000 characters, 5,000 lines and 60,000 characters in a line.

If the drawing has unsaved changes, you choose to save or discard them before the Text tab opens. The text you were editing is kept when you change tab and discarded when you leave the diagram.

## Import from Mermaid

**Import from Mermaid…** in the Text tab's actions menu converts pasted Mermaid into lines of the same format, which you then preview and apply like any other text. It is one way: the diagram is never turned back into Mermaid except by the Mermaid export.

| Mermaid | Becomes |
| --- | --- |
| `flowchart` or `graph` | A block diagram: a new element for each node (a `subgraph` is an element holding the nodes inside it) and a new connection for each arrow |
| `stateDiagram-v2` | A state machine diagram: states, start and end markers, transitions and notes |
| Another diagram kind, or a kind that does not match the diagram being edited | Refused, with the reason |

For a flowchart you choose the **element type** and the **connection type** to use, because Mermaid carries none. An arrow label that ends in a connection type's name, as the Mermaid export writes (`Bus · CAN`), gives that type and its protocol; any other label becomes the connection's name. The converted lines are added at the end of the text, after a `# Imported from Mermaid` comment, and never replace it.

Nothing is dropped silently. A list stays open after the import: **Not imported** names each statement that was not read, with its line and the reason (styles, classes, links, accessibility text, front matter, directives and similar), and **Adjusted** names each kind of change made to what was written (a node outline, a line style, markup removed, a record code dropped because the system numbers new records). The Mermaid is read as data by the server; no script runs.

## AI assistants

The same three steps are MCP tools for each diagram kind (read the text, preview, apply); see [AI assistants](ai-assistants.md).
