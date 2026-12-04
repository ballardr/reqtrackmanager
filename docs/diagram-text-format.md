# Diagram text format

The text view of a block diagram and of a state machine diagram: one line per element, connection, state, transition or note. A diagram is read as text, a changed text is previewed against the diagram, and the preview is applied in one transaction.

## Purpose

- **Why:** typing and bulk editing are faster than drawing, and text can be reviewed, pasted and produced by an AI.
- **Risk addressed:** a text edit silently deleting or duplicating records.
- **Outcome:** a lossless text (`parse(write(document)) == document`) with a preview before anything is written.

```mermaid
flowchart LR
    D["Diagram"] -->|"GET .../text"| T["Text and version"]
    T -->|"edited"| P["POST .../text/preview"]
    P -->|"problems by line and column"| T
    P -->|"changes in order, deletions flagged"| A["POST .../text/apply"]
    A -->|"one transaction, each record's own rules"| D
```

## Grammar

`#` starts a comment line. Indentation is two spaces per level. A text starts with its header.

```text
@diagram block detail=on hops=off names=off shape=straight
ELM-001 "Gateway" [Service] note="Edge" desc="..." parent=ELM-009
  ELM-002 "Router" [Software]
+store "Telemetry store" [Database]
CON-004: ELM-001 -> ELM-002 [REST API] name="Uplink" protocol="HTTPS" src-port="eth0" dst-port="in" via=right,left
+: ELM-002 -> +store [SQL]
note title="Why" text="..." tone=info align=left size=automatic to=ELM-001,CON-004
```

```text
@diagram state hops=off shape=straight
+start "Initial" [initial] label="Power on" label-at=above
STE-001 "Idle" entry="init" exit="" do=""
  STE-003 "Waiting"
+start -> STE-001
STE-001 -> STE-002 via=right,left : start [ready] / log
note title="Hint" to=STE-001
```

| Part | Meaning |
| --- | --- |
| `ELM-001`, `CON-004`, `STE-001` | A record of the diagram's project, by its code |
| `ACME-ELM-001` | A record another project or the organisation owns and shares, by its qualified code |
| `+store`, `+` | A record the text creates; `+store` can be named by other lines, `+` alone cannot. After an apply the text is written again with the codes |
| `"Name"`, `[Type]` | The name in quotes and the type by name; a state's `[initial]`, `[final]` or `[choice]` (none for an ordinary state) |
| Indentation | The model's parent element, or the state a state is nested in. A parent that is not on the diagram is written `parent=CODE` on a top-level line |
| `key="text"` | Text attributes; `\"`, `\\`, `\n`, `\r` and `\t` are the escapes |
| `via=right,left`, `bends=10:20;30:40`, `shape=curved` | A line's ends, vertices and shape. **Layout:** a line that leaves them out keeps what was drawn; `auto` and `shape=default` set them back to Automatic |
| `!locked`, `!shared` | A line that can be kept or removed but not changed: an element the person cannot read, or another owner's |
| `: event [guard] / action` | A transition's label, after a lone colon |

## What a change does

| Change in the text | Block diagram (a view of the model) | State machine (owns its content) |
| --- | --- | --- |
| New `+` line | Creates the record and places it | Creates it |
| Edited line with a code | Updates the record; the preview shows before and after | Updates it |
| Box or state line removed | Taken off the diagram; the record is **not** deleted | Deleted, listed in the preview and confirmed |
| Connection line removed | No change (a connection is drawn whenever both ends are placed); the preview says so | Transition deleted, listed and confirmed |
| Note line removed | Deleted, listed and confirmed | Deleted, listed and confirmed |

- **A line states a whole record.** An optional attribute that is left out is empty. The exception is layout: `via`, `bends`, `shape` on a line and a header setting that is left out stay as they are. A line with only a code (`ELM-009`) places an existing element, or keeps a state, without describing it.
- **Positions are not in the text.** An existing box keeps its place and size; a new box takes a free place below the drawing (Auto arrange follows).
- **A transition has no code.** It is matched to the stored one by its two states and label, then by its two states in order, so an edit keeps the transition. A rewired transition is a delete and a create.
- **A note has no code.** It is matched on its content, then in order. A leader the text cannot name (to a transition or a free point, and how a leader is drawn) is kept.
- **Names:** state names are unique in a diagram. Names that swap or are reused are applied through temporary names, so the order of the changes never trips the rule. A marker with no name takes its kind (`Initial`, `Final 2`).
- **Types** are found by name among the types the project may use; an unknown name is an error that lists the available names. The text never creates a type.
- **Left out of the text** (each with its reason in `diagram_text_fields.py`): owner, status, folder and symbol of a record, element ports (named only by `src-port` and `dst-port`), boundary boxes, view toggles, pair routes of merged lines, a diagram's title, description and scope.

## Endpoints

Both under `/api/v1/projects/{project_id}/modules/architecture`, for `/diagrams/{id}` (block) and `/state-machine-diagrams/{id}` (state).

| Endpoint | Does | Needs |
| --- | --- | --- |
| `GET .../text` | The diagram as text with its `version`; audited as an export | Reading the diagram |
| `POST .../text/preview` | Problems by line and column (`ok: false`), or every change in order with deletions flagged. Writes nothing | The diagram manage right |
| `POST .../text/apply` | Applies the text. Body: `version` (409 if stale), `text`, `confirm_removals` (409 if the text deletes and this is not true) | The diagram manage right, plus the element and connection manage rights for a text that creates or changes them |

- **One planner:** a preview and an apply run the same planner, so what was previewed is what is applied; an apply re-reads the diagram under a lock.
- **Each record's own rules:** every change calls the record's own create, update or delete function (version lock, audit event, validation, nesting rules). A refusal rolls the whole text back and answers the rule's status with the text line.
- **Audit:** one `text_applied` event on the diagram holds the counts of changes, never the text.
- **Limits:** 500,000 characters, 5,000 lines, 60,000 characters in a line. The text is never logged.
- **Another owner's records** are read-only lines. An element the person cannot read is never revealed by its code: a code that names one reads as one that does not exist unless it is already on the diagram.

## Mermaid import

Pasted Mermaid becomes lines of this format, to be previewed and applied like any other text. It is one way: the diagram text never turns back into Mermaid except through the existing Mermaid export.

```mermaid
flowchart LR
    P["Pasted Mermaid"] -->|"POST .../text/mermaid/parse"| C["Converted lines added to the draft"]
    C --> F["Findings: what was not imported"]
    C -->|"Preview changes"| V["Preview"]
    V -->|"Apply"| D["Diagram and its records"]
```

| Mermaid | Becomes |
| --- | --- |
| `flowchart` or `graph` | A block diagram: a new element per node (a `subgraph` is an element that holds the nodes written inside it) and a new connection per arrow |
| `stateDiagram-v2` | A state machine diagram: new states, a start or end marker per block, transitions, notes |
| Another diagram kind, or a kind that does not match the diagram being edited | Refused with a reason (422) |

- **Types.** Mermaid outlines carry no type, so the person chooses the element type for every node and the connection type for every arrow. An arrow label that ends in a connection type's name (`Bus · CAN`, as the Mermaid export writes) gives that type and its protocol; any other label is the connection's name.
- **Labels.** `<br/>` splits lines (the first is the name, the rest the element's note), entity codes (`#quot;`, `#35;`) are decoded, markup is removed and a record code that heads a label (written by the Mermaid export) is dropped, because the system numbers new records.
- **State statements.** `id : entry / x`, `exit / x` and `do / x` set the state's actions and any other `id : text` its description; a label is read as `event [guard] / action`, the action after a slash set apart by space.
- **The lines are added at the end of the text being edited**, after a `# Imported from Mermaid` comment, never replacing it (a line missing from a text is a removal). Handles avoid the ones the text already uses.
- **Nothing is dropped silently.** Every statement that is not read is listed with its line and a reason (`unsupported`): styles, classes and class definitions, links and clicks, accessibility text, front matter and directives, invisible links, extended node properties, edge ids, concurrency separators, a statement that cannot be read, a statement over 10,000 characters. A change to what was written is listed once per kind with its first line (`adjusted`): node outlines, line styles and end marks, markup removed, codes dropped. A comment (`%%`) and the layout direction are not content and are not listed.
- **Safe to read.** The source is read as data by bounded scans in the backend: no script runs and no Mermaid runtime is used. It is limited to 200,000 characters and 5,000 lines, is never logged or audited, and the result is subject to the text limits above.
- **Endpoint:** `POST .../text/mermaid/parse` on `/diagrams/{id}` and `/state-machine-diagrams/{id}`, with the diagram manage right. Body: `mermaid`, `text` (the draft), and for a flowchart `element_type` and `connection_type` (names the project may use). Answer: `text` (the draft with the lines added), `first_line`, `counts` and `findings`. It writes nothing.

## Where it is used

| Caller | Does |
| --- | --- |
| **Text** tab of the block and the state machine editor | A monospace text box with the stored text. **Preview changes** lists problems (each row jumps to its line) or every change in order; **Apply** is available only for a clean, current preview, asks for confirmation when it lists deletions, and reads the diagram again. The text being edited is kept when the person changes tab, and an unsaved drawing is saved or discarded before the tab opens |
| **Import from Mermaid…** in the Text tab's actions menu | A dialog to paste Mermaid and choose the types; the converted lines are added to the draft, and a list of what was not imported stays open until the person is done |
| MCP tools `architecture_get_diagram_text`, `preview_diagram_text`, `apply_diagram_text` and the `state_machine` set | Read the text with its `version`, check an edited text, apply it with `version` and `confirm_removals`. A preview is a `POST`, so a deployment that disables MCP writes does not offer it |

```mermaid
flowchart LR
    T["Text tab"] --> E["GET / preview / apply"]
    M["MCP tools"] --> E
    E --> D["Diagram and its records"]
```

Files: `backend/app/modules/architecture/diagram_text_syntax.py` (line model and writer), `diagram_text_parser.py`, `diagram_text_block.py`, `diagram_text_state.py`, `diagram_text_common.py`, `diagram_text_fields.py`, `diagram_text_routes.py`, `mcp_tools.py`, `mermaid_import.py`, `mermaid_import_common.py`, `mermaid_import_flow.py`, `mermaid_import_state.py`, `mermaid_import_routes.py`; `frontend/src/modules/architecture/DiagramTextPanel.tsx`, `useDiagramTextTab.tsx`, `diagramTextModel.ts`, `DrawingChangesDialog.tsx`, `MermaidImportDialog.tsx`, `mermaidImportModel.ts`.
