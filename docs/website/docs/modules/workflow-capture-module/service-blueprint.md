---
sidebar_position: 3
---

# Service blueprint

The **Service blueprint** tab draws the same steps as a grid: **stages** across the top in the order the service happens, **lanes** down the side grouped into **areas**, and a step in each cell. It shows what a customer sees and what happens out of their sight, with dashed lines marking the boundaries between areas.

![The Service blueprint tab: five stages, lanes grouped into customer and backstage areas, steps in cells and a line of visibility](../../../static/img/screenshots/workflow-blueprint.png)

## Structure

```mermaid
flowchart TB
    subgraph Grid["Service blueprint"]
        direction TB
        A1["Area: Customer actions<br/>lane: Pilot"]
        L["Line of visibility<br/>(a dashed line above an area, optionally named)"]
        A2["Area: Backstage actions<br/>lane: Analyst"]
        A1 --- L --- A2
    end
    Stage["Stages: Book, Inspect, Report"] --> Grid
    Cell["A step sits in one stage and one lane"] --> Grid
```

- **Areas** are the bands of the grid, in order from the top. The five standard areas are Physical evidence, Customer actions, Frontstage actions, Backstage actions and Support processes; **Add the standard areas** creates them in one step, and an area can be added, renamed and reordered like any other.
- **Lines** are optional dashed lines above an area, with an optional label such as *Line of interaction*, *Line of visibility* or *Line of internal interaction*. The **Line names** setting writes the label in the header column, at the right edge or not at all.
- **Lanes** are the rows. Each lane is placed in an area on the [Configuration](./configuration.md) tab.
- **Stages** are the columns, and a step is placed in one.
- A step with no stage or lane in effect is drawn in the **No stage** column or **No lane** row. Each appears first, in muted italics, only while a step is in it. Choose a stage or lane in the step's editor, or drag the step to one.

## Working on the grid

| Control | What it does |
| --- | --- |
| **Add** | Adds a **Step** (to the stage and lane of the selected step, or the first cell), a **Lane** or a **Stage** |
| Select a step, lane, stage or connection | Opens its editor over the grid, a dialog that can be moved; the step form is the one the outline uses |
| Drag a step | Moves it to another stage or lane. Once a step is selected, the arrow keys move it, and **Delete** removes it |
| **Export** | SVG picture or PNG picture of the stored workflow |
| Zoom | The toolbar buttons, the keys **+**, **-**, **0** and **F**, or a pinch scale the grid. A step with child steps shows a counted marker that opens the same preview as the [BPMN view](./bpmn-view.md#child-steps) |

Every stage, lane and step can be reached with **Tab**, so the grid needs no pointer. The drawing keeps text clear of lines and connections. A step that has no stage or lane of its own takes those of the step before it.

## Pain points and tags on a step

A pain point is not a column. Link the pain point to the step where it occurs from the step's Links panel; the step's card then shows the code of each linked Pain Point the viewer may open, with the step's tags. A **fail point** or **moment of truth** is a [tag](../../core-features/tags.md) on the step. Connections are drawn for the eye and are edited as words in the step's panel.

## Seeing an earlier version, and downloads

The grid shows the version chosen in the version control, read-only. Downloads are drawn by the server from the stored workflow, so a file always matches what was saved, and a lane's actor is written only where the organisation's personal-data policy allows it.
