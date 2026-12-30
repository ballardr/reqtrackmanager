---
sidebar_position: 6
---

# Stages, baselining, and reviews

## Viewing a project's stages

**Project Admin → Workflows and statuses** shows a project's stage sequence (e.g. Scoping → Development → Hardening).

| Project stages |
| --- |
| The stage workflows a project can use, above its own stages and their current status |
| ![Workflows and statuses page of project administration, listing the stage workflows with their number of steps above the project stages](../../static/img/screenshots/project-stages.png) |

## Moving a stage through review to approval

Each stage row has a status picker listing the statuses of its workflow (with the standard workflow: Scoping, Review, Approved, Completed, Archived). Choose any status; moves are free in either direction.

1. Choose a Review status (**Review** in the standard workflow). Optionally set a **review deadline**.
2. While in review, stakeholders record an explicit approve/reject response from the **Project status** page, which lists the reviews awaiting their response. Stakeholders who have not responded and the project managers are reminded before the deadline. If the deadline passes with no rejection, the stage moves to the next Locked status — silence is treated as approval. An explicit rejection blocks it and leaves it for a manager to resolve.
3. Choose a Locked status (**Approved**) — baselines every open requirement still in Draft or Under review status (snapshotting its current version) and locks them: from this point, they can only change via a [change request](./change-requests.md).
4. Once the stage's work is delivered, choose a Closed status (**Completed**). The dialog offers to mark every approved requirement targeting the stage as completed too.

Only a project manager can move a stage into or out of a Locked status; a plain member's attempt is rejected server-side even if they try it directly against the API rather than through the UI. See [Stages and baselining](../core-features/stages-and-baselining.md#workflows-and-statuses) for defining your own statuses.

## Renaming and deleting a stage

Anyone who can create a stage can rename it inline or delete it. Deleting one requires picking another stage to reassign everything currently targeting it to, and a stage with an approved baseline can't be deleted at all — see [Core Features → Stages and baselining](../core-features/stages-and-baselining.md#renaming-and-deleting-stages) for the full reassignment rules.

## Scheduling and recording an individual review

Separately from a stage's own review deadline above, a single requirement can carry its own **review date** and an assigned reviewer, set from the requirement's detail page (see [Authoring and reviewing requirements](./authoring-and-reviewing-requirements.md)). Once that date passes, it appears on:

- the assigned reviewer's own **My reviews due** page, and
- the project's **Reviews due** page, filterable by component and reviewer —

until someone records an outcome: met, or failed with a required comment explaining why.

| Scheduled reviews |
| --- |
| Requirements past their review date, filterable by component and reviewer |
| ![Scheduled reviews page listing a requirement with its component, review date and reviewer](../../static/img/screenshots/reviews-due.png) |

Recording an outcome is restricted to the assigned reviewer or a project manager — a plain member attempting it is rejected, both in the UI and by the server directly.

## Where this fits

See [Change requests and baselines](../concepts/change-requests-and-baselines.md) for what a baseline is and why it's immutable, [Core Features → Stages and baselining](../core-features/stages-and-baselining.md) for the full mechanics, and [Authoring and reviewing requirements](./authoring-and-reviewing-requirements.md) for creating and editing the requirements whose reviews this page schedules.
