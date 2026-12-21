Capture the "why" above requirements: strategies, pain points, guiding principles and open questions.

Four artefact types, each with its own lifecycle (read the current `status` before choosing a transition tool):
- **Strategy**: `draft` -> `proposed` -> `under_review` -> `approved` -> `active` -> `withdrawn` (reason Superseded or Retired; `reinstate` brings it back).
- A **future state** is a strategy of the type "Future state": `context_strategy_list_strategy_types` lists the types and `strategy_type_id` on `create_strategy` and `update_strategy` chooses one (the project's default type, "Strategy", when omitted). A strategy has an optional `target_date` and `assumptions`.
- **Guiding principle**: `draft` -> `proposed` -> `approved` -> `active` -> `withdrawn`.
- **Pain point**: `submitted` -> `triaged` -> `accepted` -> `addressed` -> `completed`; also `rejected` (a duplicate is rejected with its original as successor) or `withdrawn`.
- **Open question**: `open` -> `investigating` -> `ready_for_decision` -> `completed`, or `cancelled`.

A person may skip steps of a record's lifecycle in the application (a project setting, with a reason); an MCP tool never does. A refused move names the allowed next states: choose one of those.

Read workflow: `list_<type>` then `get_<type>`; `list_<type>_relationships` shows how it connects to other artefacts. Reports (`..._report`) answer cross-cutting questions: prioritisation, strategy cascade and alignment gaps, coverage, roadmap, open question register, change history, summary, upgrade drivers.

Write workflow:
- `create_<type>` then `update_<type>`. Non-decisive transitions are one tool each (`propose_*`, `submit_*_for_review`, `send_*_back`, `supersede_*`, `triage_pain_point`, `accept_pain_point`, `investigate_open_question`, and so on). Call a transition only from a status that allows it; a conflict error means the status is wrong, so re-read the record.
- Link artefacts with `create_<type>_relationship` (the `kind` decides the target type; list the existing relationships first to avoid duplicates). Supersession has its own `create_*_supersession` tools.
- `context_strategy_list_pain_point_types` lists the types a Pain Point can have; `context_strategy_create_pain_point` needs one. An owner is a principal: take it from `find_assignees`.
- Pain point submission is restricted to Pain Point Managers unless the project or organisation allows any member; `context_strategy_create_pain_point` returns 403 for anyone else. Raise an Enhancement Request instead where the Product Feedback module is enabled.
- Score a pain point with `context_strategy_set_pain_point_scores`: it **replaces** all scores. Fetch the current scores and the project's scoring scheme (axes, whether each is scored per persona or for the whole Pain Point, and levels) first. Send a General entry (`target_id` null) for the whole-Pain-Point criteria and the default for the per-persona ones, plus an entry for each persona that differs; each entry's `levels` maps an axis key to a level id.

Rules and gotchas:
- Decisive tools are approvals, gated by AI approval (see the main skill): `approve_strategy`, `activate_guiding_principle`, `retire_guiding_principle`, `resolve_open_question`. Only call them when the user asked for that specific item.
- Everything here is project-scoped (`project_id`). Organisation-level strategies and principles are not reachable through MCP.
- `owner` is `{"type": "user" | "org_group" | "project_group", "id": ...}`, so a team can own a pain point, guiding principle or open question; responses return the same shape plus `label`. `null` clears it. On update, send the owner you want to keep, since an omitted owner is cleared.
- Reports take `include_children` to roll up child projects.
- Comments and file uploads are not available through MCP.
- A project may turn off an optional state (a Pain Point's Triaged, a Strategy's Proposed and Under review, a Guiding Principle's Proposed, an Open Question's Investigating); the move then goes straight past it. A refused move names the states that are allowed, so use that list rather than guessing.
