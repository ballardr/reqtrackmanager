---
sidebar_position: 2
---

# Block diagram editor

A **block diagram** draws elements as boxes and their connections as lines. The editor has four tabs: **Drawing**, **Outline**, **Text** and **Configuration**; the diagram's comments are on the **Comments** tab of the **Selection** card beside the Drawing and the Outline. Everything drawn is a real record: a box is an [element](../../reference/glossary.md#element) and a line stands for one or more [connections](../../reference/glossary.md#connection).

## Terms used here

| Term | Meaning |
| --- | --- |
| [Attach point](../../reference/glossary.md#attach-point) | One of eight points on a box where a line meets it |
| [Vertex](../../reference/glossary.md#vertex) | A point a line passes through between its ends, so it can go round another box |
| [Line shape](../../reference/glossary.md#line-shape) | How a line runs between its ends: Straight, Curved or Spline |
| [View switch](../../reference/glossary.md#view-switch) | An on/off control that shows or hides a group of elements and connections |
| [Bridged line](../../reference/glossary.md#bridged-line) | A dashed line standing in for a hidden element |
| [Roll-up](../../reference/glossary.md#roll-up-rolled-up-line) | A line drawn between boxes for connections between elements inside them |
| [Boundary box](../../reference/glossary.md#boundary-box) | A box for a connection crossing the diagram's element boundary |
| [Realises](../../reference/glossary.md#realises) | Marks a connection as part of an interface the layer above declares |
| [Display note](../../reference/glossary.md#display-note) | A short line inside an element's box |

## Building a diagram

Choose **Add to diagram**. **Add existing elements**, to place elements already in the model, is first, with **Add note** under it; the element types follow in groups. A group opens in place when the pointer rests on its row, or when the row is chosen (Right arrow opens it from the keyboard), and one group is open at a time. Clicking elsewhere, pressing Escape or Tab closes the menu. Choose an element type to create an element at once with a default name (a type is listed under each of its [domains](elements-ports-and-connections.md#domains), and a type in no domain under **New element**). The new box is selected and its name is ready to type over in the **Selection** card, which edits the box in place. Drawing a line from one box to another creates a connection at once, with a type chosen from the elements' suggestions, to adjust in the card.

A box is never drawn smaller than its content needs: its symbol (drawn 40 units high), its code and type, and every line of its name, with a long word kept whole. When a symbol is set on an element, or set or changed on its type, a box that was too small is drawn larger, to the right and down, so no text is cut; the size stored for the box is not changed, so a diagram nobody has opened is untouched and a box you resized yourself keeps the size you chose when that is larger. A resize cannot make a box smaller than its content. The PNG and SVG exports frame a box the same way and write the whole name, with no ellipsis. On a diagram that already had cut boxes, the larger boxes can overlap a neighbour until you move it.

A line meets a box at an **attach point**. A box draws its points only while the pointer is near it, while it is selected and while a line is being drawn near it, so a drawing is not covered in dots; start a line by moving the pointer to the box's edge and dragging from a point. Switch on **Always show attach points** in the settings button to draw them on every box all the time; the choice is kept in your account and applies to both editors. A line drawn from one point to another keeps both points where it was drawn, and is stored with the layout at once, so the diagram has nothing left to save; a line released on the body of a box, away from its points, keeps the point it started from and leaves the other end automatic. A line drawn between two boxes that already have a line keeps that line's route, and a loop is placed by its own rule. Left automatic, a line uses the points of its two boxes that face each other. No two lines are drawn over one another: a point that another line already ends at is passed over for the nearest free one, and lines that still share both ends are drawn side by side in parallel. The point list in the **Selection** card shows what Automatic is for that end, for example **Automatic (Top right)**. Drag the end of a selected line, or choose a point in the card, to use another point on the same box: a point you choose is never moved, and the other lines keep clear of it. A drawing saved earlier is redrawn this way when opened, which moves only lines that shared a point; nothing stored changes. The settings button holds **Connection detail** (lines drawn with type, protocol and colour), **Show connection names** and **Line hops** (see below), **Show notes** (the display note inside each box), the comment layer and **Snap to grid**.

A line can cross a box you would rather route around. Select the line: a small dot appears on the middle of each segment. Drag it to add a **vertex**, drag a vertex to move it, and double-click it (or focus it and press Delete) to remove it; with snap to grid on, a vertex lands on the grid. The Selection card's **Vertices** list gives the same control without a pointer: each point has X and Y fields (applied when you leave the field), **Add vertex** and **Reset vertices** buttons. With vertices, an automatic end uses the point of its box nearest the vertex next to it. The route belongs to the line between two boxes, so several connections drawn as one line share it (to route one of them alone, see *Routing one connection of a merged line* below), and a line to a boundary box cannot have vertices. Vertices are stored when you save the diagram, are part of undo and redo, travel with a project export and a template, and are drawn in PNG and SVG exports; Mermaid lays the lines out itself and leaves them out. The Outline's **Vertices** column counts them.

**Auto arrange** in the toolbar places the boxes by the lines between them, in one direction you choose: **Left to right** or **Top to bottom**. Boxes with no line between them are packed into a block, and no box overlaps another. A box that a switch hides keeps its place and takes no part. Notes follow the boxes they point at, and a boundary box stays on the outside of the drawing (an output after the boxes, an input or a two-way box before them) level with the box its connection ends at. Every line's attach points and vertices, and every note leader's, return to Automatic; a line's own shape and a connection routed on its own are kept. When any attach point or vertex was chosen, a confirmation names how many first. The arrangement is one step of **Undo** and is stored only when you choose **Save**.

**Line shape.** A line runs Straight (segments through its vertices), Curved (a curve that leaves each box straight out of the side or corner it meets and bends only as much as the positions of the boxes need, so two boxes facing each other in line are joined by a straight line; it needs no vertices, and through its vertices when it has any) or as a Spline (a curve through its vertices; straight when it has none). The **Default line shape** in the settings button sets the shape of every line that has none of its own (new diagrams start at Curved), and the **Line shape** field in a line's Selection card gives that line its own shape, or **Diagram default** to follow the diagram again. It applies to connections and to note leaders. The default is a setting of the diagram, so everyone who opens it and the PNG and SVG exports see the same drawing; Mermaid lays the lines out itself and leaves the shape out. A merged line shares one shape; to shape one of its connections alone, see *Routing one connection of a merged line* below. See [Line shape](../../reference/glossary.md#line-shape).

**Connection names.** Switch on **Show connection names** in the settings button to label each line with the name of its connection. With **Connection detail** also on, the name is written above the type and protocol; with it off, the name is the whole label. A line that merges several connections (parallel connections while Connection detail is off, or a rolled-up or bridged line) lists up to three of their names, one per line in code order, then how many more (**+2 more**) and, with Connection detail off, its count (**×5**). A line that merges several connections which all have the same protocol also ends with it (**REST API ×2 · HTTPS**) when Connection detail is on; connections with different protocols show none. A connection with no name adds nothing (its code is not a name), and a name longer than 60 characters is cut with an ellipsis in the label; the full name is in the Selection card. **Show connection names** is a setting of the diagram (off by default, stored with it and changed with the same version check as Connection detail), so everyone who opens the diagram sees the same labels, and the SVG, PNG and Mermaid exports carry them.

Where two lines still cross, switch on **Line hops** in the settings button so the crossing is not read as a junction: the line that sorts later (by its identifier) is drawn with a small arc over the other. Connections and note leaders are one set of lines. No arc is drawn near the end of either line, between two lines that share an end, or where the arc would not fit between two vertices of the line that hops, and two arcs never overlap. Unlike snap to grid, **Line hops** is a setting of the diagram (off by default, stored with it and changed with the same version check as Connection detail): everyone who opens the diagram sees the same arcs, and the PNG and SVG exports draw them; Mermaid has none. See [Line hop](../../reference/glossary.md#line-hop).

**Undo** and **Redo** act on the unsaved layout. The keys are Cmd+Z and Cmd+Shift+Z on a Mac, and Ctrl+Z with Ctrl+Shift+Z or Ctrl+Y elsewhere. They work when the cursor is not in a text box and no dialog is open; in a text box the key undoes the typing. An element or connection added from the diagram is created at once, so Undo does not remove it.

**Save** stores the layout. **Auto-save** (a personal setting that applies to every diagram, workflow and overview editor, on until you turn it off) saves a few seconds after editing stops, and the status line beside the toolbar says where the work is. With it off, changes stay as a draft in this browser, restored when you open the diagram again, until you choose **Save** or press Cmd+S (Mac) or Ctrl+S. If someone else saved the diagram first, the editor says so and offers **Reload diagram**, which discards your unsaved changes.

**Delete** (or Backspace, which is the key labelled Delete on a Mac) takes the selected box, note or note line off the drawing at once, as **Remove from diagram** does; the element stays in the model, and **Undo** puts it back. It works wherever the cursor is except in a text box or while a dialog is open. After adding an element or typing a name, press **Escape** to leave the text box with the item still selected, then Delete. To delete the element itself use **Delete element** in the Selection card, which asks for its code. A connection is not removed from a drawing by the key: open the connection to delete it.

**Text** shows the diagram as lines of text that can be edited, previewed and applied, and can convert pasted Mermaid; see [Text view and Mermaid import](text-view.md).

Open another diagram of the project from the chevron beside the title (state machine diagrams have the same chevron, listing state machine diagrams). Hover the title to read what the diagram shows: the system context, or **Inside** the element it describes.

## Layers

An element's own diagram shows its children. Double-click a box, or choose **Open inside**, to open its inside; elements added there become its children. The diagram of the system context shows the top-level elements.

A connection that crosses the diagram's element boundary is drawn as a **boundary box**. Its outline shows the direction: a point on the right is an input, on the left an output, and both sides a two-way connection. Drawing a line from an inner element to a boundary box creates a connection that **realises** the outer one. The boundary box then shows as Covered, and the **Boundary coverage** report lists any connection of the layer above that nothing realises.

```mermaid
flowchart TB
    subgraph L1["Layer above: system context"]
        A["Gateway"] -- "outer connection" --> B["Orders service"]
    end
    subgraph L2["Layer below: inside Orders service"]
        BB["Boundary box: outer connection"]
        C["Orders API"] -- "realises" --> BB
    end
    B -. "open inside" .-> L2
```

## View switches

A **view switch** shows or hides elements and connections by rule (type, [domain](elements-ports-and-connections.md#domains) or tag) or by choice, for example "Security devices". Anyone viewing the diagram can flip a switch without saving. Where an element is hidden between two others, a **bridged line** (dashed) joins the two. A line between boxes that stands for connections between elements inside them is a **roll-up**.

A line that stands for several connections (two connections between the same pair of boxes while connection detail is off, or a bridged or rolled-up line) is listed in the Selection card as one compact row per connection: the code, type and protocol, then the two ends, with an **Open** link to the connection's page and, for a connection of this project, an **Edit** button that opens its form. The card never draws a wide table, so it stays readable in a narrow window. Choose a row (click, or Enter on the keyboard) to work on that one connection: the card shows its name, type, protocol and the rest of its fields to edit in place, with **Back to the 2 connections** above them. The line stays selected on the drawing. Below the connection's fields, the **Route** section holds the attach points and vertices; with a connection chosen they apply to that connection only (see below). A connection shared from another project is shown for reading only. Escape, pressed outside a text box, or choosing anything else on the drawing returns to the list.

The Selection card is titled with what is selected (for example **ELM-001 Gateway**), and the **Save** button for its fields sits beside that title, so it is in reach however long the card is. The card is never taller than the drawing: when it holds more (an element with many ports), its content scrolls inside the card while its heading and its row of actions stay in view. Its fields and ports wrap to the card's width, so nothing is cut off in a narrow card or a narrow window.

**Routing one connection of a merged line.** With a connection chosen, the **Route of CON-002** section sets that connection's attach points, line shape and vertices only, and dragging the middle of the selected line adds a vertex to that connection alone. The connection is then drawn as a line of its own, apart from the connections left on the merged line, and stays selected with its fields shown directly. Without a choice, the **Route of the line** applies to every connection on it, as before. With **Connection detail** on, two connections between one pair of boxes are already two lines, and routing one routes that connection only. **Use the shared route** (in the section's heading) removes a connection's own route, so it is drawn with the other connections again. A route is stored with the connection and the two boxes it joins: it is used only while the connection still runs between those boxes, is removed with the connection, and travels with a project export and a template. A bridged line and a line to a boundary box cannot be routed per connection, because several connections or no element pair lie behind them. The PNG and SVG exports draw each connection on its own route.

## Outline

The **Outline** lists what the drawing shows as text: the elements as a tree or a table (type, parent, display note, description and the state machine diagrams of each), the outer connections with their direction and coverage, the notes, and the lines with their direction, type, the number of connections each stands for and its **Route**:

| Route | Meaning |
| --- | --- |
| Direct | A connection between these two boxes |
| Rolled up | A connection between elements inside the boxes, shown at this level |
| Bridged | Stands in for an element hidden by a view switch |

Selecting a row selects the matching box or line on the drawing.

## Previewing what is inside a box

A box whose element has an open diagram of its inside, or a state machine diagram, shows a small **preview badge**. Choose it, or choose **Preview inside** in the Selection card or **Preview** in the Outline's **Inside** column, to open a read-only drawing beside the diagram. Checking what is inside costs neither your place nor your unsaved changes: the page underneath keeps its selection, view and edits.

| A state machine diagram previewed in the side panel while the block diagram stays as it was |
| --- |
| ![The Airframe data flow diagram with a side panel open, showing the Flight controller modes state machine diagram read only, with an Open state machine diagram button](../../../static/img/screenshots/architecture-diagram-peek.png) |

- **More than one.** When the element has several diagrams, the panel first lists them; choosing one draws it. **Back** returns to the list.
- **Going deeper.** A box inside the previewed block diagram has its own preview badge, so you can look further in; the panel lists the steps taken and **Back** removes one. A state machine diagram has no boxes to open.
- **Open.** **Open** goes to the previewed diagram's page. If the drawing you are editing has unsaved changes, you are asked first what to do with them. Double-clicking a box still opens its inside as a diagram.
- **Size.** The drawing fills the height of the panel under its title. Drag the panel's left edge, or focus it and use the arrow keys (Shift for larger steps), to change its width; the width is kept for the browser session.
- **What is shown.** Only diagrams you can read are offered, and a diagram you cannot read shows as not found. Switches are at their defaults and a state machine diagram is drawn without its validation marks.

The badge for a state machine diagram still opens that diagram's page and is reached with Tab first; the preview badge follows it.

## Approving a diagram with its parts

A diagram is made of elements and connections that each have their own state. **Activate directly** (or approving from Under review) on a diagram that has parts still in Draft or Under review opens **Approve this diagram**, which lists each part with the state it moves to.

- **Approve with N parts** moves the diagram and every listed part to Active in one action. If any part cannot be moved, nothing changes; a part that you do not have the right to approve is named on the list and the action is unavailable.
- **Approve diagram only** approves the diagram and leaves the parts as they are.
- A part another diagram also draws is approved too and shows the codes of the other diagrams that use it.
- The parts are the elements the diagram places and the connections it draws; elements that belong to the organisation or to another project are never moved.
- **Withdraw** on a diagram offers, under **Also withdraw these parts**, the Active parts that no other live diagram uses (all ticked). The reason and note apply to each; parts another diagram still uses are listed as kept in force.

Each part keeps its own audit event, and the diagram's history records how many parts moved with it.

## Copying a diagram

**Copy** in the diagram's **actions** menu makes a new draft diagram with the same layout, connections, boundaries, notes and toggles, named with *(copy)* after the original's title. See [Copying a record](../../workflows/copying-a-record.md) for what a copy carries.

## Notes, comments and export

A note is text placed on this diagram only, with a tone and any number of **leaders**. A note can have a **Title**, up to 120 characters, drawn in bold above its text. The line breaks you type in **Note text** are kept, so a note can hold several paragraphs, and a line longer than the note still wraps between words. **Alignment** (Left, Centre or Right) sets how the title and the text sit in the note. **Size** is Automatic or Manual. An Automatic note (the default for a new note) is drawn only as large as its title and text need, wrapping a long line at 320 units, so a leader that ends at the note ends next to the words; the box follows the text as you type. A Manual note keeps the size you gave it. Dragging a handle of an Automatic note, or resizing it with Alt and an arrow key, makes it Manual at that size; choosing Manual in the card keeps the size it is drawn at, and choosing Automatic again fits it to the text. A note with no text and no title keeps its stored size. Full justification is not offered, because the PNG and SVG exports cannot draw it the same way as the screen. The PNG and SVG exports draw the title in bold and each typed line; Mermaid writes the title in bold and the lines, and centres them, so alignment is not written. **Leaders** are lines from the note to a box, a connection or a spot. To draw a leader, drag from an attach point of the note onto empty canvas (a free end where you release), onto a box or onto a line (it attaches and follows it); the new leader is selected. A selected leader shows **Points at**, **Starts at** (an attach point of the note, or Automatic), a **Start style** and an **End style** (None, Arrow or Dot) and the same **Vertices** and **Smooth curve** as a connection line; drag its end to aim it elsewhere. A note's own card lists its leaders, with **Add leader** for use without a pointer. Deleting what a leader points at removes that leader and keeps the note. In the Mermaid export a leader to a box is a dotted link (a dot end is written as a plain end); a leader to a line or a spot is not written. A tone of **None** draws the words alone, with no box, for a plain label on the drawing; a faint outline shows only while you hover over the note, select it or leave it empty, and it is not in any export. Turn on **Note** in the toolbar, beside **Comment**, and each click on empty canvas places a note there with the cursor in its text; Escape or the same button turns the mode off. Note and Comment are never on together. **Add note** in the Add to diagram menu places one without the pointer. It differs from a display note, which belongs to an element. Comments are anchored to a box or a line and are listed on the Comments tab of the Selection card (its count is on the tab). Each comment thread is a round pin on the drawing; pins that would overlap at the current zoom are drawn as one pin showing how many threads it holds. Select it to list the threads (the author and first words of each), and choose one to open it. Zoom in to separate the pins; an open thread is always its own pin. A diagram exports as PNG, SVG or Mermaid (Mermaid chooses its own line routes).

A block whose element has state machine diagrams shows a small badge that opens one; see [State machine diagrams](state-machine-diagrams.md).
