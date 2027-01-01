Read, write and approve decision records (ADR-style), and the options comparisons (MCA) that give them their evidence, for a project.

Model: a project holds **decisions** with a type (`decisions_list_decision_types`), a status (`draft`, `under_review`, `approved`, `rejected`, `withdrawn`, `abandoned`), comments, files and relationships to other artefacts. An organisation holds reusable **templates** (`decisions_list_decision_templates`, e.g. Nygard / MADR / Y-Statement).

Read workflow:
1. `decisions_list_decisions` (project) to find records; `decisions_get_decision` for context, options considered, chosen option, rationale and the long-form `document`.
2. `decisions_list_decision_relationships` for what the decision supersedes or links to; `decisions_list_decision_comments` and `decisions_list_decision_files` for discussion and attachments.
3. `decisions_list_decision_types` to see the types the project can use (the organisation's list less the types the project hides, plus its own; a child project may inherit its parent's). Use only entries with `is_enabled` true.

Reports (`decisions_get_*_report`) answer cross-cutting questions, project-level only: the decision register (filter by status, type, date range), approval ageing (what has waited longest for a verdict), the decision log (decisions made in a period, with rationale) and rationale coverage (decisions with no linked artefact, requirements with no linked decision). Prefer a report over listing and fetching every decision.

Rules and gotchas:
- Decision text (statement, context, options, rationale, consequences, assumptions, constraints and `document`) is Markdown source: tables, code and lists are plain syntax, and a fenced block that starts with ```mermaid is a diagram, so read its text as the diagram's definition. Quote or summarise it; do not rewrite the marks.
- Authoring: `decisions_create_decision` makes a Draft (call `decisions_list_decision_types` for the type and, for an owner or decision maker, `find_assignees`; the owner defaults to the caller). `decisions_update_decision` edits content and keeps every field you leave out; it is refused once the decision is Approved or Withdrawn. `decisions_submit_decision_for_review` moves Draft to Under review (`decisions_propose_decision` is the same move). It approves nothing, and a person other than the owner needs the Decision role the route asks for.
- `decisions_approve_decision` and `decisions_reject_decision` are approvals, gated by AI approval (see the main skill) and by the caller holding the decision approve permission. Only call them when the user explicitly asks about that specific decision, and pass the reason the user gave.
- Check the decision's status before acting: only a decision awaiting a verdict can be approved or rejected.
- A superseded decision is history; follow its relationships to the decision that replaced it before quoting it as current.
- A project may turn off Under review; a Decision then goes from `draft` to `approved` through the same approval, with the same permission and comment. A refused move names the allowed next states.
- A person may skip steps of a record's lifecycle in the application (a project setting, with a reason); an MCP tool never does. A refused move names the allowed next states: choose one of those.

**Options comparisons (MCA).** An options comparison (`MCA-001`) sets out what has to be chosen, its type and its conclusion. It is evidence for a decision and never the decision: approving one changes no decision.
- Types: `decisions_list_comparison_types`; use only entries with `is_enabled` true. A project may have Options comparisons switched off, which answers "not found".
- Write: `decisions_create_comparison` makes a Draft (it needs the Comparison Lead role; the owner defaults to the caller). `decisions_update_comparison` edits the question, people, due date, `summary` and `recommendation`, and keeps every field you leave out.
- Every edit and move quotes the `row_version` from the last read. After a 409, read the comparison again, tell the user what changed and only then repeat it.
- Moves: `decisions_start_comparison` (Draft to In progress), `decisions_conclude_comparison` (to Concluded, which locks the content), `decisions_reopen_comparison` (back to In progress with a reason; the conclusion and approval are given again). Conclude only when the user says the comparison is finished.
- Concluding stores a numbered version that later work never changes. Name the recommended options with `recommended_option_ids`. When they are not the highest ranked, the call is refused until `recommendation_reason` holds the user's own reason: ask for it and never invent one. Report every entry of `warnings` in the answer; a warning stops nothing. The ranking is evidence and not the recommendation.
- `decisions_approve_comparison` and `decisions_return_comparison` are approval acts, gated by AI approval as for decisions, and so is reopening an Approved comparison. Call them only when the user explicitly asks about that comparison, with the user's own reason. A project may turn approval off; a Concluded comparison is then final.
