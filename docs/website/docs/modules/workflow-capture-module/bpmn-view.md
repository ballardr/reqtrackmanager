---
sidebar_position: 2
---

# BPMN view

The **BPMN** tab draws the workflow in BPMN 2.0 notation: a pool for each participant, lanes inside it, and events, tasks, gateways and sub-processes joined by arrows. The module documents work; it does not run it, so the drawing carries no execution behaviour.

![The BPMN tab: a pool with two lanes, events, tasks, a sub-process and a failure path](../../../static/img/screenshots/workflow-bpmn.png)

## One set of steps, drawn

The drawing is made from the steps, not stored beside them. Every step, lane and connection of the [outline](./steps-and-the-outline.md) appears on it, and a step added here appears in the outline at once. The server lays the drawing out; a shape dragged to another place keeps that place, and **Arrange** clears every dragged position so the layout is the automatic one (Undo restores them).

```mermaid
flowchart LR
    Steps["Steps, lanes,<br/>connections"] -- "laid out" --> Draw["BPMN view"]
    Draw -- "a dragged shape keeps its place" --> Steps
    Draw -- "Export" --> Files["BPMN file, SVG, PNG"]
    File["BPMN 2.0 file from another tool"] -- "Import BPMN file" --> New["New draft workflow"]
```

## Working on the drawing

| Control | What it does |
| --- | --- |
| **Add step** | Opens the new step form for the type chosen (common types first, the rest under **More types**). A type can also be dragged onto the drawing |
| Drag a shape | Moves it. A step belongs to the lane it is drawn in, and is kept in its pool when it is dropped just outside it |
| Drag from a shape | Draws a connection to another shape. Its kind follows the shapes: a sequence within one pool, a message between two pools, an association with an annotation or data object |
| Select a connection | Opens its editor: change its kind (a **Failure** connection is the route taken when a task or sub-process fails and is drawn from an error boundary event on the activity), its label, or delete it |
| **Arrange** | Clears dragged positions |
| **Snap to grid** | On, a moved shape lands on the grid; hold **Shift** while dragging to reverse it once |
| **Export** | BPMN file, SVG picture or PNG picture of the stored workflow; save first when there are unsaved changes |

Choosing a shape opens the same step panel as the outline. A step that nothing connects is marked **Not connected**. The error boundary event is drawn on the edge of its activity with the symbol chosen under [Configuration](./configuration.md#workflow-settings) (a cross, a lightning bolt as BPMN 2.0 uses, or an exclamation mark), on the edge or just outside it.

## Child steps

A step with child steps is drawn as a sub-process with a small counted marker. Hovering the marker, or pressing it, shows the child steps' flow in a drawing and lists them; each row opens that step, and a row can open the sub-process itself so the view shows one level at a time. The marker shrinks as the drawing is zoomed out and is not offered below 40 per cent zoom, so a drawing with many sub-processes stays legible.

![A sub-process's child steps shown from its marker](../../../static/img/screenshots/workflow-child-peek.png)

## Importing and exporting BPMN

**Import BPMN file**, in the list's actions menu, reads a BPMN 2.0 file of at most 1 MB (from Camunda, Signavio or another tool). A preview lists what would be created (pools, lanes, steps, connections and the connections the order implies) and what the model has no field for, by kind and count; nothing is created until **Import**, which makes a new Draft. Positions in the file are not kept, because the layout is drawn from the steps. The file is read on the server with external entities and document type definitions refused, and capped in size and element count, because an uploaded file is untrusted input.

Message and timer events keep their trigger on import, and a file written by the module opens in other BPMN tools with standard BPMN 2.0 XML and no proprietary extension elements. The SVG and PNG pictures are drawn by the server from the stored workflow, so they match the screen, and a lane's actor is written only where the organisation's personal-data policy allows it.

## Seeing an earlier version

Choosing a kept version in the version control shows that version, read-only, in every tab, and a download takes the version shown. See [Approval, revisions and versions](./approval-and-versions.md).
