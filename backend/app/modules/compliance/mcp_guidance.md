Assess a project against compliance standards and evidence the result.

Model: an organisation owns **standards**; each standard has **versions** (`draft` -> `published` -> `retired`) holding **requirements** and **required actions**. A project is **assigned** one published version; that creates per-project requirement rows (`pcr_id`) and action assessments you then assess.

Read workflow (start here):
1. `compliance_list_standards` (org) -> `compliance_get_standard_version` / `compliance_list_requirements` for the content.
2. `compliance_get_project_status` for the project's overall position, then `compliance_list_non_compliant_requirements`, `compliance_list_pending_approvals`, `compliance_list_expiring_evidence`, `compliance_list_reviews_due` for what needs attention.
3. Identifiers: every tool that needs an id names the tool that lists it. `compliance_list_standard_versions`, `compliance_list_action_types`, `compliance_list_mapping_relationship_types`, `compliance_list_required_actions` and `compliance_list_standard_reviews` (organisation); `compliance_list_project_compliance`, `compliance_list_project_compliance_requirements`, `compliance_list_evidence`, `compliance_list_evidence_files`, `compliance_list_project_compliance_reviews` and `compliance_list_required_action_assessments` (project).
4. `compliance_get_standard_version_diff` compares two versions; `compliance_list_requirement_mappings` shows cross-standard mappings.

Write workflow, in order: assign (`compliance_assign_standard_to_project`, the project-level path; `compliance_admin_assign_standard_to_project` is the org-level admin path) -> set applicability (`compliance_update_requirement_applicability`) -> assess (`compliance_update_requirement_assessment` with a `justification`) -> attach evidence (`compliance_create_evidence`, optionally linking at creation, or `compliance_link_evidence_to_requirement`) -> `compliance_submit_requirement_for_approval`.

Rules and gotchas:
- Org-level tools (standards, versions, requirements, settings) need `organization_id`; assessment, evidence, review and project-level assignment tools need `project_id`. Use the ids from the matching list or get call.
- Edit a standard version's content while it is `draft`. Publishing (`compliance_publish_standard_version`) and retiring are deliberate steps: confirm with the user first.
- `compliance_approve_requirement` and `compliance_reject_requirement` are approvals, gated by AI approval (see the main skill). Never call them unless the user asked for that specific requirement. `compliance_submit_requirement_for_approval` only queues a decision and is not gated.
- Evidence can expire, so check `compliance_list_expiring_evidence` before reporting a project as compliant.
- Delete tools (`compliance_delete_*`) are destructive: name the item and confirm first. Prefer the `archive_*` tools (a withdrawal), which can be undone with `unarchive_*`.
- A standard `owner`, a review `owner` and a required action `assignee` are `{"type": "user" | "org_group" | "project_group", "id": ...}`, so a team can be accountable; responses return the same shape plus `label`. A standard and a standard-level review take users and organisation groups only; project reviews and assessments also take that project's groups. `null` clears an optional one; a standard always has an owner.
- Standard member/group role assignment, bulk import and evidence file upload are not available through MCP.
- **Reports.** `compliance_get_compliance_assessment_report` (a project's assessments with the evidence register, review history and mappings; optional `standard_id`, `standard_version_id`, `requirement_id`, `include_archived`) and `compliance_get_compliance_roll_up_report` (each project's assigned standards, then non-compliant requirements, pending approvals and expiring evidence) read the same figures as the downloads. They are read-only. The roll-up needs the organisation Compliance Manager role. Use `compliance_get_compliance_roll_up_report` for "what is outstanding across projects" before listing each project.
