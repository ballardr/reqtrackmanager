---
sidebar_position: 4
---

# Configuration

The **Configuration** tab holds what shapes the drawings: which views the workflow shows, how drawings are labelled, and the pools, lanes, areas and stages the steps sit in. Every table here edits the same content as the outline and the drawings, so a change appears in all of them at once.

![The Configuration tab: workflow settings, pools and lanes, areas and stages](../../../static/img/screenshots/workflow-configuration.png)

## Workflow settings

| Setting | Meaning |
| --- | --- |
| Visible views | The tabs the workflow shows (Outline, BPMN, Service blueprint). Hiding a view removes its tab and keeps what it stores, such as dragged positions and stages, so showing it again loses nothing. At least one view stays |
| Lane labels | What drawings and downloads write on a pool or lane that has an actor: **Lane name**, **Lane name and actor** (the actor in brackets) or **Actor**. A lane with no actor always shows its name |
| Line names | Where the Service blueprint writes the labels of its lines: **Header column**, **Right edge** or **Hidden** |
| Connection routing | **Merge**: connections that leave a side share a point and a stretch of line. **Separate**: each has its own point and no two run along each other |
| Boundary event symbol | The mark inside an error boundary event: **Cross**, **Lightning bolt** (the BPMN 2.0 mark) or **Exclamation mark** |
| Boundary event position | **On the edge** of its activity, or **Outside the edge** so nothing overlaps the box |
| Default failure mode | What happens when an activity with no failure path of its own fails, such as who is told and what is stopped. With it, no activity needs a failure path before approval; see [Flow check](./flow-check.md) |
| Failure handled by | The step of the workflow that deals with such a failure, if one does. Available once a default failure mode is described |

The settings are saved with **Save**, and a conflict with a change made by someone else offers **Reload**. The controls are unavailable while a save is in progress and for an Approved workflow until a [revision is started](./approval-and-versions.md).

## Pools and lanes

A **pool** is a participant in the workflow, such as an organisation. A **lane** is a role or system within it; a lane can also belong to no pool. Both are rows of the BPMN and Service blueprint views. Pool names are unique in the workflow and lane names are unique within a pool.

Each row is edited in place, on two lines: the name and kind, and then the **Pool**, **Area** and **Actor** controls. The Pool column appears once the workflow has a pool, and a lane can be given **No pool**. **Add** offers a pool or a lane; a lane is added to a pool from the pool's actions menu. Drag a row by its grip, or lift it with **Space**, to reorder it. The column chooser hides Kind, Pool, Actor and Area.

**Actor** names the record the pool or lane stands for: a Persona, Stakeholder, Stakeholder Group or architecture element, offered only while its module is enabled. Naming one links the workflow to that record with an *Involves* link, shown in the Links panel of both, and changed or removed only by changing the lane. A reader sees only the actors they may view. Users and groups of the application are not offered, because a Stakeholder or Stakeholder Group stands for the people.

An organisation's own workflow names only the organisation's records. A downloaded drawing writes a Stakeholder by its code unless the organisation's personal-data policy and the reader's export permission allow the name.

## Areas

Areas are the bands of the Service blueprint, in order from the top. Each row has the **Area** name, a **Line above** checkbox that draws a dashed line above the area, and a **Line label** for the line, unavailable until a line is drawn. With no areas the table names the five standard areas and offers **Add the standard areas**. A lane's area is chosen on its row in Pools and lanes, and lanes are drawn grouped by area.

## Stages

Stages are the columns of the Service blueprint, in the order the service happens (*Book*, *Inspect*, *Report*). A step is placed in one, or continues in the stage of the step above. A stage is renamed in its row and reordered by its grip.

## Limits

A workflow holds up to 500 steps, 1,000 explicit connections, 100 pools and lanes, 100 stages and 20 areas, with steps nested up to 8 levels.
