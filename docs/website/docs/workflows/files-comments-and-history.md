---
sidebar_position: 8
---

# Files, comments, and history

## Attaching a file

Use the file picker at the bottom of a requirement's (or action's) Attachments card to upload a supporting document; click a filename to download it, or the trash icon to remove it. See [Core Features → File attachments and shared resources](../core-features/file-attachments-and-shared-resources.md) for what changes once a requirement is locked, and for organisation-wide shared resources.

## Commenting and editing comments

Every record, whatever its type (Requirements, Change requests, Actions, Decisions, Strategies, Pain points, Guiding principles, Open questions, Personas, Stakeholders, Stakeholder needs, Engagements, Risks, Enhancement requests, Traceability exceptions, and the System Architecture and Workflow Capture records), has the same **Comments** card for informal back-and-forth, distinct from the formal change log. Comments are Markdown.

- **Attach a file** with the paperclip icon while writing a comment, or while editing your own comment; there is no way to attach a file to someone else's comment.
- **Edit comment** changes your own comment; an edited comment shows "(edited)" next to its timestamp.
- **Like this comment** adds your heart, and pressing it again removes it; the number beside the heart counts the people who reacted.
- **Delete comment** removes a comment and its attachments after a confirmation. It is offered to the comment's author and to anyone who manages that type of record (a project manager, for Requirements, Change requests and Actions).

A comment notifies the record's owners and everyone [watching the record](../core-features/notifications-and-email.md#watching-a-record); a first comment subscribes its author. A locked record can still be commented on, because a comment is not part of its governed content.

## Ending, deleting and subscribing to a record

On every record's page (a requirement, action, change request, or a module record such as a Decision, Risk or Persona) the same controls sit in the same place: the **Edit** pencil and a **⋮ "\{Record\} actions"** menu at the right of the title.

| In the menu | What it does |
| --- | --- |
| **Withdraw** / **Abandon** | Ends the record with a reason: Withdraw for a record in force, Abandon for one that is still a Draft or Under review. Ended records leave the default lists. See [Lifecycles](../core-features/lifecycles.md#end-states-how-a-record-leaves-its-path). |
| **Delete permanently** | Only on records that can be erased (an Engagement, a Stakeholder). Asks you to type the record's name first. |
| **Subscribe** / **Unsubscribe** | On requirements and change requests. Every record also has the button on its **Watching** tab. |

A record that has states also shows its **lifecycle track** under the title, described in [The lifecycle track and Promote](#the-lifecycle-track-and-promote). You only see the menu items you are allowed to use; if you have none, there is no menu.

## How a record page is laid out

Every record page (a requirement, a Decision, a Risk, a Stakeholder and the rest) follows the same order, so the same card is in the same place on every page:

1. The header: the title with the record's code after its last word, the [lifecycle track](#the-lifecycle-track-and-promote), the row of tags, components and [external references](../core-features/external-references.md) with its single **+**, and the actions menu.
2. The record's own details, then the cards most relevant to the record's purpose (the Actions card on a requirement, for example).
3. Organising information: Components and codes.
4. Supporting information: Versions, Attachments and Evidence.
5. **Comments** or **Discussion**, last, because a thread grows long.

The page opens from a list at the place you left it: **Back** (labelled with the list's name, for example **Pain Points**) returns to the same rows at the same scroll position, filters and order. A record that cannot be loaded says so instead of showing a spinner.

## The lifecycle track and Promote

A record with states (a requirement, change request, Decision, Risk, Persona and the like) shows a row of steps across the page under its title:

- The **current** step is filled, earlier steps are tinted and later steps are plain. A padlock on a step means the record cannot be edited directly in that state; hover the padlock for the reason (for example, use a change request to modify).
- A state outside the main path (Rejected, Withdrawn, Abandoned) appears as one extra step at the end while the record is in it.
- The **next step** is a button. Press it and choose **Promote to \<step\>**; the same **Promote to \<step\>** is the first item of the **⋮ "\{Record\} actions"** menu. A move that needs an approval or a comment opens a dialog.
- Every other move (Reject, Send back, Withdraw, Reinstate, Restart, Reopen) is an item of the actions menu.
- A padlock on the next step means you do not have permission to promote the record; the server checks the permission in every case. Other actions that you may not perform (edit, attach a file, an item of the actions menu) are not shown, and a list shows its **New** button only if you may create a record there.
- On a narrow screen the track shows the current step and its position ("Step 2 of 4"); press it to see the whole track.

| A Decision with its lifecycle track and the Promote popover on the next step |
| --- |
| ![Decision header with a track of Draft, Under review and Approved steps and a popover offering to promote the record to Under review](../../static/img/screenshots/lifecycle-promote.png) |

## Browsing every file in a project

A project's **Files** page lists every file the project holds — attached to requirements, change requests and actions, on discussion comments, and in the report image library — in one combined list with previews, since a file has no single natural home of its own otherwise. Its filter panel narrows the list by file name, source, type, uploader and upload day; see [File attachments](../core-features/file-attachments-and-shared-resources.md#project-files). Press a picture's thumbnail to open a larger preview with the file name, a **Download** link and **Escape** to close; a file that is not a picture shows its type icon without a backdrop.

| A picture's preview, opened from its thumbnail |
| --- |
| ![Preview dialog showing the picture flight-controller-architecture.svg with a Download link and a close button](../../static/img/screenshots/picture-preview.png) |

| Project files |
| --- |
| Every file attached within a project, in one list |
| ![Project files page listing attachments across the project](../../static/img/screenshots/project-files.png) |

## Reviewing project history

A project's **Project history** page is a unified timeline of everything that's happened — requirement and change-request version history, plus other audit events (stage transitions, group membership changes, and more). It is a table with one line per event: **Time** (the day is written once, on the first event of each day), **Type**, **Event**, **Record(s)** and **Person**. A requirement, a change request, an action or any other record you may open is named by its code and title, and links to its page. Click **Time** to put the oldest events first.

A link event reads **Created a link (Depends on)** or **Removed a link (Depends on)** in the **Event** column: the verb and the relationship. The **Record(s)** column names the two records it joins, the source above the target, each opening its own page. A record from another project is followed by that project's name. A record you may not open is shown by its type only, for example *Decision (unavailable)*, so the event is still listed without revealing the record.

The filter panel on the right narrows the table; every filter is kept in the address, so a reload, the browser's Back button and a copied link restore the same view.

| Filter | What it does |
| --- | --- |
| **Period** | Any time, Today, Last 7 days, Last 30 days, or a Custom range. A custom range uses your own time zone, and the **To** time includes the whole minute you pick. |
| **Type** | A two-level list; several types or groups may be chosen, and choosing a heading chooses all its types. **Records** has one heading per module, with Core first. **Metadata** holds what surrounds the records: Links and files, Tags and places, Access, Structure and settings, and Other. Only types the project has events for are listed. |
| **Change** | One or more of Created, Edited, Status changes (submitted, approved, rejected, completed, withdrawn, reinstated and similar) and Deleted. A link, tag, role or group event is a metadata event, so it is never counted as Created or Deleted; find it under **Type**, Metadata. |
| **Person or group** | Only what these people did. A group stands for its current members, including members of groups nested in it. |
| **Include discussion comments** | Discussion comments are left out unless ticked. |

**List actions** (the menu beside the title) downloads the filtered history as CSV, PDF, Word, ODT or ODS. The **Person** column is included only where your organisation's policy and your permission to export personal data allow it, as for every record list, and each download is recorded in the audit trail with its counts and filter names, never the entries.

| Project history |
| --- |
| A table of events with Time, Type, Event and Record, filterable by period, type, change and person or group |
| ![Project history page showing a filterable activity table](../../static/img/screenshots/project-history.png) |

Discussion comments are excluded from the timeline by default, since they're informal discussion rather than the formal change log — tick **Include discussion comments** to bring them into view alongside everything else.

## One record's timeline

Every record's detail page, whatever its type, has a panel beside the content (below it on a narrow screen), one card whose two tabs, **Links** and **Activity**, are its title. A record's own fields sit in a **Details** card under its header, with a **Version n** label beside its status badges when it keeps versions; attachments, versions and comments each have a card of their own. Activity is that one record's own timeline, newest first: who created, edited, archived or moved it through its lifecycle, and which links were added or removed. A comment typed with a step (approving a decision, addressing a Pain Point, rejecting a change request) or a change note typed with an edit is shown in quotes under that entry, cut to three lines with **Show more** when it is long; the same text appears on the project overview and the project history page. It loads 25 entries at a time; **Show more** fetches the next page. Which tab you last used is remembered for you.

```mermaid
flowchart LR
    Aside["Panel beside a record"] --> Links["Links tab:<br/>what it connects to"]
    Aside --> Activity["Activity tab:<br/>what happened to it"]
    Page["Page body"] --> Versions["Versions table:<br/>the record's saved versions"]
```

The timeline follows the same access rules as the record: you see it only if you can open the record, and a link entry appears only if you can also open the record at the other end. Discussion comments are not part of it (their text lives in the discussion thread). The wide **Versions** table stays in the page body.

## Where this fits

See [Core Features → File attachments and shared resources](../core-features/file-attachments-and-shared-resources.md) for organisation-wide shared resource files, and [Change requests and baselines](../concepts/change-requests-and-baselines.md) for why the version history this page surfaces exists in the first place.
