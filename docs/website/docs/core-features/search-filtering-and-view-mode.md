---
sidebar_position: 8
---

# Search, filtering, and view-mode persistence

## Search and filters

To find a record of any kind without knowing where it lives, use the search box in the top bar; see [Global search](./global-search.md). This page is about the filters on each list.

The **Projects** list is searchable by name/summary and filterable by active/archived status, by role on the project, by the project's current stage status, and — for anyone belonging to more than one organisation — by which organisation it's in. Favourited projects always sort to the top regardless of any other filter or search applied. The **Requirements** and **Change Requests** lists work the same way: search by name or ID (change requests also match on their reason and target requirement), and click a status (or target-stage) badge to filter the list to it — click it again to clear the filter, rather than needing a separate "clear filters" control. Every record list also has a **Tags** filter once the project has [tags](tags.md).

| Projects dashboard |
| --- |
| Favourites, role/stage filters, and a choice of tile, list, or tree view |
| ![Projects dashboard with filters and a tile-view layout](../../static/img/screenshots/projects-page.png) |

## Coming back to a list

A list keeps its place. Open a record from a list and come back (the browser's **Back**, or the record's own back link) and the list shows the same rows at the same scroll position, with the same search and filters, including rows you had loaded with **Load more**. The filters are part of the page address, so you can also copy a filtered list's link to share it or bookmark it. Opening a list from the navigation starts at the top with no filters, as before.

```mermaid
flowchart LR
    A["List: filtered, scrolled"] -->|"open a record"| B["Record"]
    B -->|"Back or back link"| C["Same filters, rows and position"]
    D["Open the list from the navigation"] --> E["Top of the list, default filters"]
```

## Sorting a list

Every record list has a **Sort by** and an **Order** field in its filter panel, and the column headers sort the same way: every column that shows data can be sorted, including **Target**, **Component** and **External references**, and a record with no value in the column comes last in ascending order. **Sort by** offers the table's sortable columns, then **Created** and **Modified**; **Modified** is when the record was last changed, including a new version. Hover or focus the field's **(?)** to read what each choice orders by. The order is **Code, ascending** until you choose another, with the numbers read by value (`REQ-2` before `REQ-10`).

- Click a column heading to sort by it ascending, and click it again to switch between descending and ascending; the fields follow the headings, and the other way round. To return to the default, choose **Code** and **Ascending**.
- The sort is part of the page address, so a copied link opens in the same order, and your last choice for each list is remembered with your account and applies when you open the list again with no sort in the address.
- The list's **Export**, **Download report** and bulk edit grid follow the sort, like the filters.
- The **Requirements** list is sorted by component, then category, then the project's own order unless you choose otherwise: that order is the choice **Component and category**, which has no direction. Choose **Created** with **Descending** to put the newest requirement at the top.
- A new record can be found at once: after you create a record from a list, the confirmation names it by its code (for example *Decision DEC-004 created*) and its button (**Open DEC-004**) goes straight to it, even when the sort or a filter keeps it off the visible rows.

```mermaid
flowchart LR
    A["Sort in the address"] --> D["Sort in force"]
    B["Your last choice for this list"] --> D
    C["Code, ascending"] --> D
    D --> E["Column headings, Sort by and Order"]
    D --> F["Export, Download report, bulk edit grid"]
```

Read left to right in priority: the address wins, then your remembered choice, then the default.

## Choosing columns

A list with five or more columns has a **Choose columns** button beside its actions menu. It opens a list of the columns you can show or hide; the name or title, the code and the status are always shown. A column that few people need, such as the **Switches** count on Diagrams or **Version** on Strategies, starts hidden. **Show the default columns** returns the list to how it began. The choice is kept for you on each list and follows you to another browser. It changes the screen only: **Sort by** still offers a hidden column, and **Export** still contains it.

The name or title keeps a readable width. When the columns shown do not fit, the table scrolls sideways and the name stays in view; hide the columns you do not need to avoid the scrolling.

## Hiding the filter panel

Every list page with a filter panel has a round collapse button in the panel's **Filters** header. Collapsing it gives the list the full width; a **Filters** button beside the **List actions** menu on the title row brings it back. Collapsing never clears a filter, and the panel opens again on your next visit.

## Filters on administration lists

The lists in the administration pages and dialogs (organisation **Users** and **Groups**, project **Members** and **Groups**, the history lists and **Access review**) choose how to show their filters by the room the list has, not by the window:

```mermaid
flowchart TD
    A["List with filter fields"] --> B{"Room for a side panel?"}
    B -->|"Yes"| C["Filter panel beside the list: count, search, labelled fields"]
    B -->|"No"| D["One toolbar: search and count, Filters button, list controls"]
    D --> E["Each filter in use is a chip that removes it"]
```

With room, the filters are a panel beside the list. Without room, the search and result count sit above the list with a **Filters** button that opens the fields; the button shows how many filters are in use, and each one appears below as a chip. Select a chip to remove its filter, or **Clear all filters**. A list whose only filter is the search always uses the toolbar. The organisation **Users** table shows each person in two lines (roles above the handle, status above the last sign-in), with a service user's badges wrapping under the name.

## Listing records from parent and child projects

In a project that has a parent or child project you can open, every record list (requirements, change requests, actions, files, and each module's lists such as risks, decisions, engagements and people) and the project **Overview** has a **Show records from** filter: *This project*, *This + parent projects*, *This + child projects*, or *This + parent and child projects*. It is not shown when the project has no relatives you can open. On the project **Overview** it is a compact select in the title row beside **New requirement**; hover or focus it to read what it covers (it is outlined while widened).

- A row from another project is labelled **From \{project\}**, its code includes that project's code (for example `PLAT-REQ-001`), and it opens in its own project. Those rows are read-only in the list: no bulk selection or reordering, so to change one you open it where it lives.
- You only ever see records you could already see in the other project: you need a role there, the feature must be switched on there, and you need permission to view that type of record. Anything else is left out, with no hint that it exists. Siblings and projects outside the tree are never included.
- Result counts cover every project the list includes. On the Overview the tiles and charts add up the projects (a line says how many; stage progress stays this project's own), and the risk matrix plots risks from every project in the list, so you can read the risk of a whole product built from sub-projects.
- The choice is remembered for each project, and starts from **Preferences → Default list scope**. If that default is wider than a project offers (for example "both" in a project with no children), the list shows the widest choice the project does offer.

```mermaid
flowchart LR
    A["Open a list"] --> B{"Project has a parent or child you can open?"}
    B -->|"no"| C["This project only; no filter shown"]
    B -->|"yes"| D["Show records from: your remembered choice, else your default"]
    D --> E["Rows from this project, then from each project you may see"]
```

## View modes

The Projects list offers **tile**, **list**, and (for an organisation with hierarchical projects) **tree** view; the other lists offer **Tile view** and **List view** wherever a record is recognised on its own: Requirements, Change Requests, Decisions, Risks, Strategies, Guiding Principles, Open Questions, Workflows, Pain Points, Product Requests, architecture diagrams and elements, Actions, Files, People, Engagements and the organisation's compliance standards. Architecture elements also have a **Tree view** (each element under its parent) and Risks a **Matrix view** (likelihood against consequence). Lists of events, messages and pairs to compare, such as History and Connections, are tables only.

A tile shows what the table row shows: the code, the name, the status and every column selected under **Columns**, with the same row menu and selection box. Filters apply to every view, and sorting to tiles and lists. A requirement tile shows the first three lines of its description as plain words, with equations drawn and no formatting marks. A list opens as a table until you choose tiles. Each page remembers its own view-mode choice independently — switching Projects to list view doesn't change what Requirements shows, and the choice persists across visits rather than resetting to a default every time the page loads.

## Changing the order of a list

A list whose order is set by people (requirement types, components, stages, the columns of a report table) has a **drag handle** at the start of each row.

- **Drag** the handle to a new place; a line shows where the row lands. On a touch screen, hold the handle for a moment first.
- **Select** the handle for a menu with **Move up** and **Move down**.
- **With the keyboard**, focus the handle and press **Space**, choose the place with the arrow keys, and press **Space** again. **Escape** cancels.

The handle is unavailable while the list is searched, filtered or sorted differently, and its tooltip says how to return to the list's own order. A list of one row has no handle.

## Project navigation order

The **Project** section of the left navigation (Overview, Requirements, Actions, and any enabled module's pages) can be reordered per user. Select the sliders icon beside the section label (in the icon-only rail, the **Customise navigation** row at the bottom of the section) to open the editor:

- **Reorder** by dragging the handle at the start of a row (see [Changing the order of a list](#changing-the-order-of-a-list)).
- **Move to More** for rarely used items. They sit behind a **More** disclosure (a popup when the rail is icon-only) and are never removed. **Overview** and **Project admin** cannot be moved into More, so there is always a way to reach admin.
- **Apply to**: *All projects* saves your personal default; *Only this project* saves a layout for that project alone. **Remove this project's own layout** drops the override.
- The page you are on is always shown, even if its link is under More.
- A module you enable later appears in its default position rather than being hidden.
- By default the section runs Overview, the core work items, any module pages, then **Project history** and **Project admin** last. A module page whose part of the module is switched off for the project (for example Pain Points under Context & Strategy) is not listed, and returns as soon as it is switched back on.

The choice is stored with your account, so it follows you across devices.

```mermaid
flowchart LR
    A["This project's own layout"] -->|"none"| B["Your default for all projects"]
    B -->|"none"| C["Product default order"]
```

## Folding navigation groups

Each group of the left navigation (**Project**, **Global**, a standard's own group and **Administration**) has a chevron beside its label. Select the label to fold the group, so the groups below it are reached with less scrolling, and select it again to unfold.

- The choice is stored with your account for each group, so it follows you across devices.
- Opening a page inside a folded group (from a link, a notification or a bookmark) unfolds it.
- Folding the group that holds the page you are on leaves just that page's entry visible.
- The icon-only rail has no chevrons and shows every entry.

## Where this fits

These controls appear throughout [Requirements management](./requirements-management.md), [Change requests](./change-requests.md), and the Workflows section's task walkthroughs (see [Authoring and reviewing requirements](../workflows/authoring-and-reviewing-requirements.md) for the requirements list in context) — this page exists as a single reference for behaviour that's otherwise repeated on nearly every list in the app.
