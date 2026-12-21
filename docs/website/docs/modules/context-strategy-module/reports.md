---
sidebar_position: 20.5
---

# Reports

Context & Strategy turns its records into nine reports (R1–R9): rankings, gap lists, and registers that answer questions such as *which Pain Points matter most?* or *is every Strategy traced down to Requirements?* Reports are generated on demand from live data, shown on screen, and exported as PDF or CSV. They sit on the same **Reports** page as the requirements report, so there is one place to look for any report in the app. [Report reference](./report-reference.md) explains each one.

```mermaid
flowchart LR
    A["Open Reports<br/>(project) or Organisation<br/>Overview → Reports"] --> B[Pick a report]
    B --> C[Set options]
    C --> D["Report is generated<br/>from live data"]
    D --> E[Read it on screen]
    E --> F[Export PDF or CSV]
    D -.-> G["Same report over the API<br/>or from an AI assistant"]
```

## Generating a report

1. Click **Reports** at the top of the project overview, and pick a report from the **Report** picker. The list shows *Requirements report* first, then every Context & Strategy report that applies to this project.
2. Adjust the report's **options**, if it has any. The report re-generates each time you change one.
3. Read the result on screen: headline figures first, then the tables. A figure or table that lists problems to fix carries a **Needs attention** marker; a gap table with nothing to fix is marked **None**.
4. Select **Export** to download it.

| The Reports page with the report picker |
| --- |
| One picker for the requirements report and every module report; the choice is kept in the page address (`?report=…`) so a link opens that report |
| ![Reports page with a Report picker, a branding template selector, an Export button, and the Pain Point prioritisation report's options and summary figures](../../../static/img/screenshots/cs-reports-picker.png) |

Every report is generated when you open it, so it always reflects the data as of the **generated** time shown under the title; nothing is stored or cached. A report only ever includes what you are allowed to read, and links to artefacts in projects you can't read aren't counted.

## Following a figure

The headline figures are links. Click one to see exactly what it counted, instead of working it out from a table.

| Hover a figure to see where it leads |
| --- |
| The whole row is the target and a tooltip says what it opens; a figure with nowhere sensible to go (an age in days, a count of versions) stays a plain number |
| ![Summary report with the Blockers figure highlighted on hover and a tooltip reading Opens the pain points list, filtered to Blockers](../../../static/img/screenshots/cs-report-figure-hover.png) |

| Where Blockers leads |
| --- |
| The Pain Points list opens already filtered; each pre-set filter is a normal control you can untick |
| ![Pain Points list filtered to open Blockers, with Open only, Blockers only and Hide intentional limitations ticked in the filter panel](../../../static/img/screenshots/cs-figure-filtered-list.png) |

- **In a project report,** a figure opens the module page it counts, with the same filters applied: for example *Overdue* opens the Open Questions list filtered to overdue, and *Blockers* opens the Pain Points list filtered to open Blockers.
- **A gap no list can show** (for example Accepted Pain Points with no Requirement, which depends on relationships the lists don't load) opens the report's own gap table, scrolled into view.
- **In an organisation report,** a figure spans several projects, so there is no single page to open. Clicking it shows a list of the projects with their own number for that figure, biggest first. Choose a project to open its page with the filter applied; projects with a zero are listed but not clickable. The numbers add up to the figure you clicked.

| An organisation figure, by project |
| --- |
| Each project's own count; following one goes to that project's filtered list |
| ![Blockers by project dialog listing Falcon-3 Inspection Drone with 1 and two other projects with 0](../../../static/img/screenshots/cs-org-figure-projects.png) |

The filters a link applies are on the destination page as ordinary controls, so you can widen or change them. They are also readable in the address, so a filtered view can be bookmarked or shared: for example `…/pain-points?open=1&blocker=1`.

| Page | Filters it accepts in the address |
| --- | --- |
| Pain Point | `status`, `priority`, `open=1` or `0`, `intentional=hide` or `only`, `blocker=1`, `scored=yes` or `no`, `model`, `rollup` |
| Open Question | `status`, `priority`, `open=1` or `0`, `overdue=1`, `unowned=1` |
| Strategy | `status`, `type` (`future_state` for Future states), `roadmap=1`, `target_passed=1`, `no_measures=1` |
| Guiding Principle | `status` |

## Finding a report

- **One project:** the project's **Reports** page. A report is missing from the picker when the module (or the part of it the report needs, such as Open Questions) is turned off for the project, or you aren't a member of it.
- **Across the organisation:** **Organisation Overview → Reports**. This group appears only if you hold the **Organisation Context & Strategy Reports Viewer** role (organisation admins hold it by default), and it lists only the organisation-wide reports. They cover the projects you can already read.

| Organisation Overview → Reports |
| --- |
| The same viewer, run across every project you can read; the **Project** picker narrows it to one |
| ![Organisation Overview Reports group showing the Pain Point prioritisation report across all projects with a Project picker, scoring model and roll-up selectors, and the Severity by Frequency matrix](../../../static/img/screenshots/cs-org-reports.png) |

| Report | Answers | Organisation-wide |
| --- | --- | --- |
| **R1 Pain Point prioritisation** | Which open Pain Points matter most, and which are Blockers? | Yes |
| **R2 Strategy cascade and alignment** | Is every Strategy traced down to Requirements, and where are the gaps? | No |
| **R3 Pain Point coverage and ageing** | Which Accepted Pain Points have no Requirement, and how old are the open ones? | Yes |
| **R4 Open Question register** | Which questions are unresolved, overdue, or unowned? | Yes |
| **R5 Future state roadmap** | Which Strategies of type Future state are due, missed, or missing success measures? | No |
| **R6 Guiding Principle register and usage** | Which Active principles exist and how are they applied? | No |
| **R7 Strategy change history** | What changed, and which Active items have gone stale? | No |
| **R8 Summary** | Headline figures and every report's gaps in one pack | Yes |
| **R9 Upgrade drivers** | Which intentional tier limitations are most likely to drive an upgrade? | Yes |

## Options

Options are generated from what each report accepts, so a report only shows the ones that apply to it.

| Option | Applies to | Effect |
| --- | --- | --- |
| **Scoring model** | R1, R8, R9 | Which [scoring model](./pain-point-scoring.md#the-criteria) ranks Pain Points, chosen from the models the project offers (the built-in ones and any the organisation or project defined). Blank uses the project's default. |
| **Combine personas by** | R1, R8, R9 | How per-persona scores [roll up](./pain-point-scoring.md#how-personas-combine): weighted average (default), worst case, or plain average. |
| **Stale after (months)** | R7, R8 | How long an Active item can go unrevised before it is flagged stale (default 6). |
| **Changes since** | R7, R8 | Earliest version date to include in the change history. |
| **Include child projects** | Project reports | Adds the project's readable child projects. |
| **Project** | Organisation reports | Narrows the report to one project in your scope. Leave on *All projects* for the whole-organisation view. |

## Exporting

Rows that name a record lead with its code and end with its tags; see [Reports and export → How reports name records](../../core-features/reports-and-export.md#how-reports-name-records).

| Exporting a report |
| --- |
| **Format** and **Download** give PDF, Word or CSV of exactly what is on screen, with the options currently set |
| ![Report options with the Export menu open, offering Download PDF report and Download CSV report (the screenshot is refreshed with the next documentation update)](../../../static/img/screenshots/cs-report-export-menu.png) |

| Format | Contains |
| --- | --- |
| **PDF** | The report's notes and **every table** (including the matrix and gap tables), laid out for reading or circulating, with the organisation's cover, accent colour and footer if it has set them. The on-screen figure tiles are not drawn; the figures appear in the tables. Badges keep their colour: Status columns, the Band columns and the R1 matrix cells are filled in the colour the screen shows, and the word or band name is also in the cell text, so a black-and-white print still reads. R8 opens with a Headline figures table, so it is the one to circulate. |
| **Word (DOCX)** | The same content, order and branding as the PDF, as an editable Word file in landscape: real headings and tables with a repeating header row, and a footer with page numbers. |
| **CSV** | The report's **first table** only, as a flat file for a spreadsheet. Cell values that a spreadsheet could read as a formula are neutralised. |

| An exported PDF (R1 with the organisation's report look) |
| --- |
| Page 2 of the PDF: the scope and notes, then each table with the template's accent colour, and the template's footer |
| ![Exported Pain Point prioritisation PDF page showing scope notes, a Ranked Pain Points table with a blue header row, a Blockers table, and the footer Solstice Robotics Confidential](../../../static/img/screenshots/cs-report-pdf-export.png) |

The same report's CSV, which is its Ranked Pain Points table:

```csv
Model,Rank,Pain point,Project,Type,Status,Priority,Score (0–100),Band,Blocker,Note
sxf,1,Flight logs cannot be exported for audit,Falcon-3 Inspection Drone,Operator,Submitted,Medium,30,Medium,,
sxf,2,Pilots cannot tell which redundant flight controller is in command,Falcon-3 Inspection Drone,User,Accepted,High,21,Medium,Blocker: BVLOS Remote Pilot,
```

The organisation's [report look](../../core-features/reports-and-export.md) (its accent colour, cover page, logo, and footer) brands the PDF and Word file; there is no per-download choice. CSV never carries it.

## Using reports from the API or an AI assistant

Every report is also available over REST, as JSON, PDF, Word (DOCX), or CSV, and is read-only:

```bash
# Which reports can I run on this project?
curl -H "Authorization: Bearer $TOKEN" \
  "$BASE/api/v1/projects/$PROJECT_ID/report-catalogue"

# Run one (format = json | pdf | docx | csv)
curl -H "Authorization: Bearer $TOKEN" \
  "$BASE/api/v1/projects/$PROJECT_ID/modules/context_strategy/reports/pain-point-prioritisation?model_key=sxf&rollup=worst_case"

# The organisation-wide variant
curl -H "Authorization: Bearer $TOKEN" \
  "$BASE/api/v1/orgs/$ORG_ID/modules/context_strategy/reports/pain-point-prioritisation?project_id=$PROJECT_ID"
```

The catalogue lists each report's address, formats and options, so a script can discover them. Use a [personal access token](../../core-features/personal-access-tokens.md) for automation. An AI assistant reaches the same reports through the module's `get_…_report` tools: see [AI assistant (MCP) integration](./mcp-integration.md). The organisation-wide variants aren't exposed there.

## Access

| To | You need |
| --- | --- |
| Run a project report | Membership of the project, and the module (and the report's part of it) enabled. |
| Run an organisation report | The **Organisation Context & Strategy Reports Viewer** role. It covers only projects you can already read, so it never shows more than your project access does. |
| Export | The same access as running it. |

## Where this fits

See [Report reference](./report-reference.md) for what each report shows and how to act on its gaps, [Pain point scoring](./pain-point-scoring.md) for the scores behind R1 and R9, and [Reports and export](../../core-features/reports-and-export.md) for the requirements report.
