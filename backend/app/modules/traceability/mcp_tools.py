"""
Module: modules.traceability.mcp_tools

MCP tool declarations of the module (`docs/modules.md` section 6); each proxies a route of the module's organisation
or project router, so its permission check, sub-component gate and audit event apply. `build_mcp_tools` declares read tools
and write tools for governance health, the project's profile choices and approval, review and baseline policy, the
organisation's profiles with their policy and health default, and traceability: rules, record status, matrices, coverage
and exception requests.

Design decisions:
- Writes need `MCP_WRITES_ENABLED` and the caller's own right (`manage_project_governance` or `manage_org_governance`).
- No tool can approve, reject or finalise a blocked transition or baseline: none of this module's routes does either.
  Approving, rejecting and withdrawing an exception are marked as human decisions on their routes; a tool only requests one.
- Rules and matrices can be listed and created, not changed or deleted: each change to an existing rule can lift what it
  enforces, so it stays a person's act in the application.
- Required groups are listed and never changed by a tool: requiring a group grants project access, which a personal
  access token cannot do. For the same reason a profile tool that would grant or withdraw access through required groups
  is refused (403).
- What projects may define for themselves is read, never changed, by a tool: allowing and disallowing can each lift a
  control.
- Deleting a profile and adding or removing an exemption are not tools. Each lifts a control an organisation enforces, so
  they stay a person's act in the application (a stated integrity reason, as an approval is a person's act).

Dependencies: `modules.registry` (`McpToolDefinition`), `modules.traceability._shared`.
"""

from __future__ import annotations

from app.modules.registry import McpToolDefinition
from app.modules.traceability._shared import TRACEABILITY_MODULE_KEY
from app.modules.traceability.reports_definitions import REPORT_DEFINITIONS
from app.services.mcp_comment_tools import comment_tools
from app.services.report_framework import report_mcp_tools

_ORG = f"/api/v1/orgs/{{organization_id}}/modules/{TRACEABILITY_MODULE_KEY}"
_PROJECT = f"/api/v1/projects/{{project_id}}/modules/{TRACEABILITY_MODULE_KEY}"


def _path(name: str, type_: str, description: str) -> dict:
    return {"name": name, "type": type_, "required": True, "in": "path", "description": description}


def _body(name: str, type_: str, description: str, *, required: bool = False, nullable: bool = False) -> dict:
    return {
        "name": name, "type": type_, "required": required, "in": "body", "description": description,
        "nullable": nullable,
    }


def _query(name: str, type_: str, description: str, *, required: bool = False) -> dict:
    return {"name": name, "type": type_, "required": required, "in": "query", "description": description}


_LINK_REVIEW_RULES = [
    _body(
        "rules", "array",
        "Rows `{artefact_type, link_type_id, review_required, not_valid, notify}`. `artefact_type` is the record that holds "
        "the link (null for every type) and `link_type_id` the link type (null for every type). `review_required` refuses "
        "the record's approval, baselines and forward moves while a marked link is unhandled; `not_valid` stops a marked "
        "link counting towards traceability rules; `notify` false stops the notice to the owner and project managers.",
        nullable=True,
    ),
]

_CONFIGURATION_ROWS = [
    _body(
        "rows", "array",
        "Rows `{kind, key, sub_component, level, enforcement, value}`. `kind` is `module` (`key` is the module key and "
        "`sub_component` an optional part of it), `type` (`key` is a record type from the `types` the read lists and "
        "`sub_component` the name its list of types must offer, an existing one or a new one), `check` (`key` is the "
        "namespaced check key the policy read lists, such as `compliance:standard_assigned`) or `setting` (`key` is a "
        "namespaced setting key from the `settings` the read lists, such as `workflow_capture:content_rule`; a profile's rows "
        "only). `sub_component` is null for a check and a setting. "
        "`level` is `informational` (shown as Note), `warning` (Warning) or `required` (Blocking); `required` refuses a stage or manual baseline "
        "while the requirement is not met. `enforcement` is `check` (report only, the default), `apply` (write the value once; the "
        "project may change it later and the check then reports the drift) or `lock` (write it and refuse the project's own "
        "change; on a module row it keeps the module on, on a type row it adds or restores the name and refuses its rename, hiding "
        "and deletion). A check takes `check` only and so does a setting the read marks "
        "check only. `value` is for a setting: text for a choice, a list of text for a set, an object of text for a mapping, "
        "as the setting's `value_type` says.",
        nullable=True,
    ),
]

_ORG_ID = _path("organization_id", "uuid", "The organisation.")
_PROJECT_ID = _path("project_id", "uuid", "The project.")
_PROFILE_ID = _path("profile_id", "uuid", "The governance profile (`list_governance_profiles`).")
_TYPE = _path("artefact_type", "string", "The registered record type, as the policy read lists it (for example `requirement`).")
_POLICY_TYPE = _path(
    "artefact_type", "string",
    "The registered record type, as the policy read lists it (for example `requirement`), or `*` for the general row that "
    "every type without a row of its own takes.",
)
_MODE = (
    "`on_demand` (computed for each viewer), `snapshot_interval` (a stored snapshot refreshed every interval) or "
    "`snapshot_on_change` (a stored snapshot recomputed on the next read after a change)."
)
_INTERVAL = "Snapshot interval in hours: 1, 6, 12, 24, 48, 72, 120, 168, 240 or 336."
_POLICY_ROLES = _body(
    "roles", "array",
    'Roles that may approve the type: `[{"kind": "project" | "module" | "custom", "key": ...}]` (the read lists the '
    "`role_options`). `[]` names none.",
    required=True,
)
_PROJECT_POLICY_ROLES = _body(
    "roles", "array",
    'Roles that may approve the type in the project: `[{"kind": "project" | "module" | "custom", "key": ...}]`; `[]` names '
    "none; null removes the project's own policy so it follows the nearest ancestor project's.",
    nullable=True,
)
_POLICY_GROUPS = _body(
    "groups", "array",
    'Groups that may approve the type, by effective membership: `[{"kind": ..., "id": uuid}]` taken from the read\'s '
    "`group_options`. Default `[]`.",
)
_POLICY_ONLY = _body(
    "only_these_may_approve", "boolean",
    "true: nobody but the named roles and groups may approve the type (name at least one). Default false: they approve "
    "beside the type's usual approvers. Turning it off again, or naming more approvers of a restricted type, needs a "
    "signed-in person and is refused here.",
)
_POLICY_CHANGE_REQUESTS = _body(
    "covers_change_requests", "boolean",
    "With `only_these_may_approve` on requirements: approving a change request also needs one of these approvers. Default "
    "true.",
)
_POLICY_SUBTYPE = _body(
    "subtype", "string",
    "Limits the policy to one kind of record (a requirement, decision or workflow type named in the read's "
    "`subtype_options`); the policy then applies to that kind and the type's own policy to the rest. Omit it for the whole "
    "type. The most specific policy of one source wins; no source relaxes another.",
    nullable=True,
)
_APPROVAL_EXTRA = [_POLICY_SUBTYPE, _POLICY_GROUPS, _POLICY_ONLY, _POLICY_CHANGE_REQUESTS]
_REVIEW_SETTINGS = [
    _body("interval_days", "integer", "Longest gap between reviews, 1 to 3650 days."),
    _body("lead_days", "integer", "Days before the due date the reminder is sent, 0 to 365."),
    _body("default_owner", "object", 'Who is reminded when a record has no reviewer: {"type": "user" | "org_group" | "project_group", "id": uuid}.'),
]
_BASELINE_SETTINGS = [
    _body("applies_to_stage", "boolean", "Run the checks before a stage baseline (default true)."),
    _body("applies_to_manual", "boolean", "Run the checks before a manual baseline (default false)."),
    _body(
        "applies_to_moves", "boolean",
        "Run the required-fields check when a record moves forward on its state path, such as submitted for review or "
        "approved, for any record type with a state path (default false). A move off the path (reject, withdraw, retire) is "
        "never refused.",
    ),
    _body(
        "approval_checks", "string",
        "Which approvals the checks also run before: off (default), manual (a person approving one record), automated (a "
        "stage approved because its review deadline passed) or manual_and_automated. At least one baseline kind, approval or "
        "record move is chosen.",
    ),
    _body("notify_managers", "boolean", "Tell the project's managers when a check refuses a stage's automatic approval (default true)."),
    _body("checks", "array", "Namespaced check keys to run, from the read's `check_options` (for example `traceability:required_fields`)."),
    _body(
        "required_fields", "array",
        'Fields the required-fields check demands: `[{"artefact_type": ..., "field_key": ..., "subtype": ...}]`. `subtype` is '
        "optional: a name from the read's `subtype_options` limits the field to that kind of record (for example one workflow "
        "type); leave it out for every record of the type. The read's `types` lists the record types a field can be required of.",
    ),
]


def build_mcp_tools() -> tuple[McpToolDefinition, ...]:
    """The module's MCP tools: project health and policy, the organisation's profiles and policy, then traceability."""
    return (
        *_governance_tools(), *_traceability_tools(), *report_mcp_tools(REPORT_DEFINITIONS, project_router_prefix=_PROJECT),
    )


def _governance_tools() -> tuple[McpToolDefinition, ...]:
    """Governance health, policy and profile tools."""
    return (
        McpToolDefinition(
            name="get_governance_health",
            description=(
                "A project's governance health: the share complete (or the count outstanding) of each record category, reviews due, "
                "and the results of the enabled baseline checks, limited to the record types the caller may read. Live for "
                "the caller in `on_demand`, else the stored snapshot with the time it was read."
            ),
            method="GET", path_template=f"{_PROJECT}/health", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="refresh_governance_health",
            description=(
                "Recomputes the project's stored health snapshot now (a snapshot mode only; the baseline checks run as the "
                "configured runner, else as the caller)."
            ),
            method="POST", path_template=f"{_PROJECT}/health/refresh", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="get_governance_health_settings",
            description=(
                "How the project's health is kept: mode, snapshot interval, baseline check runner, where each comes from, and "
                "the size guidance."
            ),
            method="GET", path_template=f"{_PROJECT}/health/settings", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="set_governance_health_settings",
            description=(
                "Sets the project's own health mode, snapshot interval and baseline check runner (null follows the organisation's"
                " default)."
            ),
            method="PUT", replaces=True, path_template=f"{_PROJECT}/health/settings",
            params=[
                _PROJECT_ID,
                _body("mode", "string", f"{_MODE} null follows the organisation's default.", nullable=True),
                _body("interval_hours", "integer", f"{_INTERVAL} null follows the organisation's default.", nullable=True),
                _body(
                    "checks_runner_id", "uuid",
                    "A user who holds a role in the project; the baseline checks of a snapshot run as them. "
                    "null: only a person who refreshes runs them.",
                    nullable=True,
                ),
            ],
        ),
        McpToolDefinition(
            name="get_project_definition_control",
            description=(
                "Which kinds of policy the organisation lets its projects define for themselves (lifecycle settings, stage "
                "workflows, approval, review and baseline policy, traceability rules and matrices), and the exempt projects. "
                "`general` is the rule for every kind with `own: false`; each entry of `settings` states what applies to its kind. "
                "Read only: a signed-in person changes it in the application."
            ),
            method="GET", path_template=f"{_ORG}/definition-control", params=[_ORG_ID],
        ),
        McpToolDefinition(
            name="get_project_definition_status",
            description=(
                "For one project, per kind of policy: whether it may define its own, what decided, whether it inherits its "
                "parent's, whether it holds rows of its own (kept but not in effect when not allowed) and whether it shares "
                "them with child projects. Check this when a policy write is refused with 409."
            ),
            method="GET", path_template=f"{_PROJECT}/definition-status", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="list_project_governance_profiles",
            description=(
                "The organisation's governance profiles that reach the project and what each does for it (enforced, default, "
                "opted in or out, available)."
            ),
            method="GET", path_template=f"{_PROJECT}/profiles", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="list_project_owned_governance_profiles",
            description=(
                "The governance profiles this project owns (each reaches the project and the projects nested in it), and whether "
                "the organisation lets the project define profiles. Needs the project's governance right."
            ),
            method="GET", path_template=f"{_PROJECT}/own-profiles", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="export_governance_policy_file",
            description=(
                "The organisation's governance profiles as one versioned policy file (profile mode, reach by project code, "
                "exemptions and every kind of policy row). Pass `profile_id` for one profile, none for all, and `kind` "
                "(`traceability:review`, ...) for one kind of policy row. Read only; the "
                "file can hold a person's email address (a review policy's default owner), so do not paste it into a "
                "shared place."
            ),
            method="GET", path_template=f"{_ORG}/policy-files/export",
            params=[
                _ORG_ID, _query("profile_id", "uuid", "One profile to export; all when omitted."),
                _query("kind", "string", "One kind of policy row (`traceability:review`); every kind when omitted."),
            ],
        ),
        McpToolDefinition(
            name="preview_governance_policy_import",
            description=(
                "What importing a policy file into the organisation's profiles would create, change, leave unchanged, refuse "
                "or skip, each changed row with its before and after, writing nothing. Applying is a person's act in the "
                "application: a token cannot apply an import."
            ),
            method="POST", path_template=f"{_ORG}/policy-files/preview",
            params=[
                _ORG_ID,
                _body("file", "object", "The policy file, as `export_governance_policy_file` or a project's export returns it.", required=True),
                _body(
                    "selections", "array",
                    'Per file profile: `[{"file_name": ..., "target_name": an existing or new profile name, "include": false to '
                    "leave it out}]`. A profile with none goes to the profile of its own name.",
                ),
            ],
        ),
        McpToolDefinition(
            name="export_project_governance_policy_file",
            description=(
                "A project's own governance profiles and its own policy rows as one versioned policy file. Pass `profile_id` "
                "for one profile, `include_own_policies` false to leave the project's own policy out, `kind` for one kind of "
                "policy row and `scope` `in_effect` for every profile that applies to the project, not only its own. Read "
                "only; the file can hold a person's email address."
            ),
            method="GET", path_template=f"{_PROJECT}/policy-files/export",
            params=[
                _PROJECT_ID, _query("profile_id", "uuid", "One of the project's profiles; all when omitted."),
                _query("include_own_policies", "boolean", "Carry the project's own policy rows (default true)."),
                _query("kind", "string", "One kind of policy row (`traceability:review`); every kind when omitted."),
                _query("scope", "string", "`own` (default) or `in_effect`."),
            ],
        ),
        McpToolDefinition(
            name="preview_project_governance_policy_import",
            description=(
                "What importing a policy file into the project's own profiles and own policy would create, change, leave "
                "unchanged, refuse or skip, writing nothing. A kind the organisation does not let the project define is "
                "skipped with the reason. Applying is a person's act in the application."
            ),
            method="POST", path_template=f"{_PROJECT}/policy-files/preview",
            params=[
                _PROJECT_ID,
                _body("file", "object", "The policy file.", required=True),
                _body("selections", "array", 'Per file profile: `[{"file_name": ..., "target_name": ..., "include": false}]`.'),
                _body("include_own_policies", "boolean", "Apply the file's own policy rows to the project (default true)."),
            ],
        ),
        McpToolDefinition(
            name="export_governance_setup_file",
            description=(
                "The organisation's whole Traceability and Governance setup as one versioned file made of named sections: "
                "module and part switches, governance policy (profiles), the control of what projects define, health and "
                "cross-project settings, requirement types, lifecycle settings and stage workflows. No records. Pass `section` "
                "(a key from the file's `sections`) to carry one section, none for all. Read only; the file can hold a "
                "person's email address, so do not paste it into a shared place."
            ),
            method="GET", path_template=f"{_ORG}/setup-files/export",
            params=[_ORG_ID, _query("section", "string", "One section key, such as `traceability:policy`; all when omitted.")],
        ),
        McpToolDefinition(
            name="preview_governance_setup_import",
            description=(
                "What importing a setup file into the organisation would create, change, remove, leave unchanged, refuse or "
                "skip, section by section and row by row with before and after, writing nothing. A section the caller lacks "
                "the right for, or whose part is not switched on, is skipped with the reason. Applying is a person's act in "
                "the application: a token cannot apply an import."
            ),
            method="POST", path_template=f"{_ORG}/setup-files/preview",
            params=[
                _ORG_ID,
                _body("file", "object", "The setup file, as `export_governance_setup_file` returns it.", required=True),
                _body(
                    "include", "object",
                    'Per section key, whether to import it: `{"traceability:policy": false}`. A section with none is imported.',
                ),
                _body(
                    "replace", "boolean",
                    "False (default) merges: what the file names is added or updated and the rest is kept. True also removes, "
                    "from each imported section, what the file lacks; the preview lists each removal.",
                ),
                _body("options", "object", "A section's own choices by key (the policy section's per-profile destinations)."),
            ],
        ),
        McpToolDefinition(
            name="export_project_governance_setup_file",
            description=(
                "A project's whole Traceability and Governance setup as one versioned file made of named sections: module and "
                "part switches, its own policy and profiles, profile choices, hidden rules and matrices, health settings, "
                "requirement types, lifecycle settings and stage workflows. No records. Pass `section` to carry one section. "
                "Read only; the file can hold a person's email address."
            ),
            method="GET", path_template=f"{_PROJECT}/setup-files/export",
            params=[_PROJECT_ID, _query("section", "string", "One section key, such as `traceability:choices`; all when omitted.")],
        ),
        McpToolDefinition(
            name="preview_project_governance_setup_import",
            description=(
                "What importing a setup file into the project would create, change, remove, leave unchanged, refuse or skip, "
                "section by section, writing nothing. Applying is a person's act in the application."
            ),
            method="POST", path_template=f"{_PROJECT}/setup-files/preview",
            params=[
                _PROJECT_ID,
                _body("file", "object", "The setup file.", required=True),
                _body("include", "object", "Per section key, whether to import it."),
                _body("replace", "boolean", "True also removes, from each imported section, what the file lacks (default false)."),
                _body("options", "object", "A section's own choices by key."),
            ],
        ),
        McpToolDefinition(
            name="create_project_governance_profile",
            description=(
                "Creates a governance profile the project owns. It reaches the project and the projects nested in it, whose "
                "managers are told. Manage it afterwards with the profile tools, giving the project's organisation id and the "
                "profile id."
            ),
            method="POST", path_template=f"{_PROJECT}/own-profiles",
            params=[
                _PROJECT_ID,
                _body("name", "string", "Unique among this project's profiles.", required=True),
                _body("mode", "string", "`enforced`, `default` or `opt_in`.", required=True),
                _body("description", "string", "A short summary."),
                _body(
                    "target_kind", "string",
                    "`all_projects` (default: this project and every project nested in it) or `selected_projects`.",
                ),
                _body(
                    "targets", "array",
                    'For `selected_projects`: `[{"project_id": uuid, "include_children": bool}]`, each this project or one nested in it.',
                ),
            ],
        ),
        McpToolDefinition(
            name="set_project_governance_profile_choice",
            description="Opts the project out of a Default profile or in to an Opt-in profile (a project cannot opt out of an Enforced profile).",
            method="PUT", replaces=True, path_template=f"{_PROJECT}/profiles/{{profile_id}}/choice",
            params=[_PROJECT_ID, _PROFILE_ID, _body("opted_in", "boolean", "true opts in, false opts out, null clears the choice.", nullable=True)],
        ),
        McpToolDefinition(
            name="get_project_approval_policies",
            description=(
                "The roles and groups that may approve each record type in the project, with where each comes from, whether "
                "only they may, whether nobody can, and the roles and groups a policy may name."
            ),
            method="GET", path_template=f"{_PROJECT}/approval-policies", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="set_project_approval_policy",
            description=(
                "Sets who may approve one record type in the project: roles and groups beside the usual approvers, or only "
                "these. Sends the whole policy, so read it first and repeat what must stay. Never performs an approval."
            ),
            method="PUT", replaces=True, path_template=f"{_PROJECT}/approval-policies/{{artefact_type}}",
            params=[_PROJECT_ID, _POLICY_TYPE, _PROJECT_POLICY_ROLES, *_APPROVAL_EXTRA],
        ),
        McpToolDefinition(
            name="get_project_review_policies",
            description=(
                "The review interval, reminder lead and default owner of each record type with a review schedule in the "
                "project, with where each comes from."
            ),
            method="GET", path_template=f"{_PROJECT}/review-policies", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="get_project_link_review_policy",
            description=(
                "What the project does with a link whose other record left force (withdrawn, rejected, cancelled or "
                "archived): its own rows, the ancestor project it follows, every row in effect with its source, and the "
                "record types and link types a row may name."
            ),
            method="GET", path_template=f"{_PROJECT}/link-review-policies", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="set_project_link_review_policy",
            description="Replaces the project's own link review rows; `rules` null or empty follows the nearest ancestor project.",
            method="PUT", replaces=True, path_template=f"{_PROJECT}/link-review-policies",
            params=[_PROJECT_ID, *_LINK_REVIEW_RULES],
        ),
        McpToolDefinition(
            name="get_project_configuration_requirements",
            description=(
                "The modules, type names and configuration checks the project must have in place: its own rows, the ancestor project it "
                "follows, every requirement in effect with its source and, for a person who manages the project's governance, how "
                "each stands now (met, not met, module not enabled or check not available) with what is missing, what the "
                "traceability rules ask for (`rule_demands`: `required` is in effect and locked by a Blocking rule, `recommended` "
                "is not) and the modules, types and checks a row may name."
            ),
            method="GET", path_template=f"{_PROJECT}/configuration-requirements", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="set_project_configuration_requirements",
            description=(
                "Replaces the project's own configuration requirements; `rows` null follows the nearest ancestor project. "
                "The rows also reach the projects nested in it that have none of their own. A row set to `apply` or `lock` changes "
                "those projects at once. A setting row is refused: a project sets its own settings directly."
            ),
            method="PUT", replaces=True, path_template=f"{_PROJECT}/configuration-requirements",
            params=[_PROJECT_ID, *_CONFIGURATION_ROWS],
        ),
        McpToolDefinition(
            name="set_project_review_policy",
            description=(
                "Sets the review settings the project gives one record type (`settings` null follows the nearest ancestor "
                "project; an object with nothing set is a choice of none)."
            ),
            method="PUT", replaces=True, path_template=f"{_PROJECT}/review-policies/{{artefact_type}}",
            params=[
                _PROJECT_ID, _POLICY_TYPE,
                _body("settings", "object", "`{interval_days, lead_days, default_owner}`, each optional; null follows the ancestor.", nullable=True),
            ],
        ),
        McpToolDefinition(
            name="get_project_baseline_policy",
            description=(
                "The checks that run before the project's baselines and the fields it requires, with where each comes from, and"
                " the options on offer."
            ),
            method="GET", path_template=f"{_PROJECT}/baseline-policy", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="set_project_baseline_policy",
            description=(
                "Sets the project's own baseline policy (`settings` null follows the nearest ancestor project; settings with no"
                " check is a choice of none)."
            ),
            method="PUT", replaces=True, path_template=f"{_PROJECT}/baseline-policy",
            params=[
                _PROJECT_ID,
                _body(
                    "settings", "object",
                    "`{applies_to_stage, applies_to_manual, applies_to_moves, approval_checks, "
                    "notify_managers, checks[], required_fields[]}`; null follows the ancestor.", nullable=True,
                ),
            ],
        ),
        McpToolDefinition(
            name="preview_baseline_checks",
            description=(
                "Runs the enabled baseline checks against what a baseline taken now would hold and lists every failing record "
                "and check, writing nothing."
            ),
            method="GET", path_template=f"{_PROJECT}/baseline-checks",
            params=[
                _PROJECT_ID,
                _query("kind", "string", "`stage` (needs stage_id) or `manual`.", required=True),
                _query("stage_id", "uuid", "The stage whose baseline is previewed (its id is in `list_stages`)."),
                _query("component_id", "uuid", "A component's own baseline of the stage."),
            ],
        ),
        McpToolDefinition(
            name="get_governance_health_defaults",
            description="The organisation's default way of keeping governance health (mode and snapshot interval).",
            method="GET", path_template=f"{_ORG}/health-defaults", params=[_ORG_ID],
        ),
        McpToolDefinition(
            name="set_governance_health_defaults",
            description="Sets the default health mode and snapshot interval of every project that sets none of its own.",
            method="PUT", replaces=True, path_template=f"{_ORG}/health-defaults",
            params=[_ORG_ID, _body("mode", "string", _MODE, required=True), _body("interval_hours", "integer", _INTERVAL)],
        ),
        McpToolDefinition(
            name="list_governance_profiles",
            description="The organisation's governance profiles with their mode, targets, exemptions and policy-row counts.",
            method="GET", path_template=f"{_ORG}/profiles", params=[_ORG_ID],
        ),
        McpToolDefinition(
            name="get_governance_profile",
            description="One governance profile with the projects it binds, offers or has been opted out of.",
            method="GET", path_template=f"{_ORG}/profiles/{{profile_id}}", params=[_ORG_ID, _PROFILE_ID],
        ),
        McpToolDefinition(
            name="create_governance_profile",
            description="Creates a governance profile. An Enforced profile binds every project it reaches as soon as it has policy rows.",
            method="POST", path_template=f"{_ORG}/profiles",
            params=[
                _ORG_ID,
                _body("name", "string", "Unique within the organisation.", required=True),
                _body("mode", "string", "`enforced`, `default` or `opt_in`.", required=True),
                _body("description", "string", "A short summary."),
                _body("target_kind", "string", "`all_projects` (default) or `selected_projects`."),
                _body("targets", "array", 'For `selected_projects`: `[{"project_id": uuid, "include_children": bool}]`.'),
            ],
        ),
        McpToolDefinition(
            name="update_governance_profile",
            description="Renames a profile or changes its description or mode; a field left out is unchanged.",
            method="PATCH", path_template=f"{_ORG}/profiles/{{profile_id}}",
            params=[
                _ORG_ID, _PROFILE_ID,
                _body("name", "string", "New name."),
                _body("description", "string", "New description."),
                _body("mode", "string", "`enforced`, `default` or `opt_in`."),
            ],
        ),
        McpToolDefinition(
            name="set_governance_profile_targets",
            description="Replaces the projects a profile reaches.",
            method="PUT", replaces=True, path_template=f"{_ORG}/profiles/{{profile_id}}/targets",
            params=[
                _ORG_ID, _PROFILE_ID,
                _body("target_kind", "string", "`all_projects` or `selected_projects`.", required=True),
                _body("targets", "array", 'For `selected_projects`: `[{"project_id": uuid, "include_children": bool}]`.'),
            ],
        ),
        McpToolDefinition(
            name="get_profile_lifecycle_policy",
            description="The lifecycle states a profile requires of each record type and whether it forbids skipping steps.",
            method="GET", path_template=f"{_ORG}/profiles/{{profile_id}}/lifecycle", params=[_ORG_ID, _PROFILE_ID],
        ),
        McpToolDefinition(
            name="set_profile_lifecycle_required",
            description="Sets the optional states a profile requires of one record type (`[]` removes the requirement).",
            method="PUT", path_template=f"{_ORG}/profiles/{{profile_id}}/lifecycle/{{artefact_type}}",
            params=[_ORG_ID, _PROFILE_ID, _TYPE, _body("required", "array", "State keys the type's projects must keep on.", required=True)],
        ),
        McpToolDefinition(
            name="set_profile_lifecycle_skip",
            description="Sets whether a profile forbids skipping steps of a record's lifecycle.",
            method="PUT", path_template=f"{_ORG}/profiles/{{profile_id}}/lifecycle/skip",
            params=[_ORG_ID, _PROFILE_ID, _body("forbidden", "boolean", "true forbids skipping.", required=True)],
        ),
        McpToolDefinition(
            name="set_profile_stale_policy",
            description=(
                "Sets the stale record thresholds a profile requires of one record type (or `*`): whole days without activity "
                "before a reminder and, optionally, before an automatic abandon. `get_profile_lifecycle_policy` reads them."
            ),
            method="POST", path_template=f"{_ORG}/profiles/{{profile_id}}/lifecycle-stale",
            params=[
                _ORG_ID, _PROFILE_ID,
                _body("artefact_type", "string", "The registered record type, or `*` for every type with a working state.", required=True),
                _body("remind_after_days", "integer", "Days without activity before the reminder (1 to 3650).", required=True),
                _body("abandon_after_days", "integer", "Days before the automatic abandon, more than the reminder; null for none.", nullable=True),
                _body("post_comment", "boolean", "Whether the reminder is also posted as a comment by the System user."),
                _body(
                    "abandon_reason_id", "uuid", "An organisation Abandoned reason to record instead of Inactive; null for Inactive.",
                    nullable=True,
                ),
            ],
        ),
        McpToolDefinition(
            name="get_profile_stage_workflow_policy",
            description=(
                "The organisation stage workflow a profile requires of its projects, how it binds them and the workflows it may "
                "name."
            ),
            method="GET", path_template=f"{_ORG}/profiles/{{profile_id}}/stage-workflow", params=[_ORG_ID, _PROFILE_ID],
        ),
        McpToolDefinition(
            name="set_profile_stage_workflow_policy",
            description=(
                "Makes a profile require an organisation stage workflow: new stages of its projects start in it and a project "
                "cannot hide it. In `restrict` mode a project may use only the workflows its profiles name."
            ),
            method="PUT", replaces=True, path_template=f"{_ORG}/profiles/{{profile_id}}/stage-workflow",
            params=[
                _ORG_ID, _PROFILE_ID,
                _body("workflow_id", "uuid", "An organisation workflow, from the read's `options`.", required=True),
                _body("mode", "string", "`default` (new stages start in it; other workflows stay usable) or `restrict`."),
            ],
        ),
        McpToolDefinition(
            name="get_profile_approval_policy",
            description="The approvers a profile sets for each record type, with the roles and groups a policy may name.",
            method="GET", path_template=f"{_ORG}/profiles/{{profile_id}}/approval", params=[_ORG_ID, _PROFILE_ID],
        ),
        McpToolDefinition(
            name="set_profile_approval_policy",
            description=(
                "Sets who may approve one record type in every project the profile applies to: beside the usual approvers, "
                "or only these. Sends the whole policy. Never performs an approval."
            ),
            method="PUT", replaces=True, path_template=f"{_ORG}/profiles/{{profile_id}}/approval/{{artefact_type}}",
            params=[_ORG_ID, _PROFILE_ID, _POLICY_TYPE, _POLICY_ROLES, *_APPROVAL_EXTRA],
        ),
        McpToolDefinition(
            name="get_profile_review_policy",
            description="The review interval, reminder lead and default owner a profile gives each record type with a review schedule.",
            method="GET", path_template=f"{_ORG}/profiles/{{profile_id}}/review", params=[_ORG_ID, _PROFILE_ID],
        ),
        McpToolDefinition(
            name="set_profile_review_policy",
            description="Sets the review settings a profile gives one record type (nothing set removes them).",
            method="PUT", replaces=True, path_template=f"{_ORG}/profiles/{{profile_id}}/review/{{artefact_type}}",
            params=[_ORG_ID, _PROFILE_ID, _POLICY_TYPE, *_REVIEW_SETTINGS],
        ),
        McpToolDefinition(
            name="get_profile_link_review_policy",
            description=(
                "What a profile does with a link whose other record left force (withdrawn, rejected, cancelled or archived): "
                "one row per dependant record type and link type, with the record types and link types a row may name."
            ),
            method="GET", path_template=f"{_ORG}/profiles/{{profile_id}}/link-review", params=[_ORG_ID, _PROFILE_ID],
        ),
        McpToolDefinition(
            name="set_profile_link_review_policy",
            description="Replaces the link review rows a profile gives (none removes them).",
            method="PUT", replaces=True, path_template=f"{_ORG}/profiles/{{profile_id}}/link-review",
            params=[_ORG_ID, _PROFILE_ID, *_LINK_REVIEW_RULES],
        ),
        McpToolDefinition(
            name="get_profile_configuration_requirements",
            description=(
                "The modules, type names, configuration checks and setting values a profile requires of its projects, each with a "
                "level, what its traceability rules ask for (`rule_demands`) and what a row may name."
            ),
            method="GET", path_template=f"{_ORG}/profiles/{{profile_id}}/configuration", params=[_ORG_ID, _PROFILE_ID],
        ),
        McpToolDefinition(
            name="apply_project_configuration_requirements",
            description=(
                "Applies the project's `apply` and `lock` configuration requirements again, including a value the project has "
                "changed since it was applied. Needs the right to manage the project's settings. Returns what was applied, left "
                "unchanged, skipped or refused for each requirement."
            ),
            method="POST", path_template=f"{_PROJECT}/configuration-requirements/apply", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="apply_profile_configuration_requirements",
            description=(
                "Applies the profile's `apply` and `lock` configuration requirements again to every project it reaches, "
                "including a value a project has changed since it was applied. A project whose settings the caller may not "
                "manage is skipped. Returns what was applied, left unchanged, skipped or refused for each requirement."
            ),
            method="POST", path_template=f"{_ORG}/profiles/{{profile_id}}/configuration/apply", params=[_ORG_ID, _PROFILE_ID],
        ),
        McpToolDefinition(
            name="set_profile_configuration_requirements",
            description=(
                "Replaces the configuration requirements a profile gives (none removes them). A module row of an Enforced "
                "profile, or set to `lock`, keeps that module on in the projects it binds; a `setting` row can require, apply or "
                "lock a value, and applies to the projects at once. Where several profiles require one setting the stricter "
                "value wins, a set takes the union and a mapping takes each entry from the first source."
            ),
            method="PUT", replaces=True, path_template=f"{_ORG}/profiles/{{profile_id}}/configuration",
            params=[_ORG_ID, _PROFILE_ID, *_CONFIGURATION_ROWS],
        ),
        McpToolDefinition(
            name="get_profile_baseline_policy",
            description="The baseline checks and required fields a profile asks of its projects, with the check options.",
            method="GET", path_template=f"{_ORG}/profiles/{{profile_id}}/baseline", params=[_ORG_ID, _PROFILE_ID],
        ),
        McpToolDefinition(
            name="set_profile_baseline_policy",
            description="Sets the baseline policy a profile gives its projects.",
            method="PUT", replaces=True, path_template=f"{_ORG}/profiles/{{profile_id}}/baseline",
            params=[_ORG_ID, _PROFILE_ID, *_BASELINE_SETTINGS],
        ),
        McpToolDefinition(
            name="list_profile_required_groups",
            description=(
                "The groups a profile requires its projects to hold (an organisation group, or a project group the profile "
                "defines), with the roles each holds there. Read only: changing them grants project access, so a person does "
                "that in the application."
            ),
            method="GET", path_template=f"{_ORG}/profiles/{{profile_id}}/required-groups", params=[_ORG_ID, _PROFILE_ID],
        ),
    )


_RULE_BODY = [
    _body("name", "string", "Unique among the owner's rules.", required=True),
    _body("source_type", "string", "The record type the rule applies to (`get_traceability_rule_options`).", required=True),
    _body(
        "requires", "object",
        'What an in-scope record must have: a tree of `{"op": "all"|"any", "children": [...]}` and link leaves '
        '`{"op": "link", "targets": [{"artefact_type": ..., "subtype": ..., "owner_scope": "any"|"organisation"|"project", '
        '"approval": "any"|"approved"|"not_approved", "conditions": [{"key": ..., "references": [{"type": ..., "id": ...}]}]}], '
        '"direction": "outgoing"|"incoming" (outgoing: the record is the link\'s source and points at the target; '
        'incoming: the record is the target), "link_types": {"mode": "any"|"untyped"|"types", "ids": [...]}, "min": 1, "max": null}`. '
        'A target\'s `owner_scope` and `approval` limit the count to records the organisation or a project owns and to records that have, '
        "or have not, passed their approval (a type with no approval is never counted by `approval`); leave them out for no limit. A target's "
        "`conditions` count only a record that meets every one of them (an Engagement that covers a persona); take each key, "
        "the types it applies to and the `references` it may name (any one is enough) from the options' `target_conditions`.",
        required=True,
    ),
    _body("source_subtype", "string", "Limit the rule to one sub-type of the source type."),
    _body("level", "string", "`informational` (Note, default), `warning` (Warning) or `required` (Blocking)."),
    _body(
        "applies_when", "object",
        'Which records are in scope: `all`, `any`, `not` and `{"op": "condition", "field": ..., "operator": ..., "value": ...}`. '
        "A group holds at least one part; leave the field out for a rule that applies to every record of the type.",
    ),
    _body("description", "string", "A short summary."),
    _body("enabled", "boolean", "Whether the rule is evaluated (default true)."),
    _body(
        "enforce_at", "array",
        "Where a Blocking rule refuses: any of `stage_baseline`, `manual_baseline`, `manual_approval`, `automated_approval`. "
        "Leave it out to enforce the rule at every point the baseline policy enables.",
    ),
    _body(
        "refuse_link", "boolean",
        "Whether a Blocking rule also refuses a link that would take a requirement past its maximum when the link is made "
        "(default true; the refusal is a 409 that names the rule). An approved exception for the record lifts it.",
    ),
    _body(
        "refuse_move", "boolean",
        "Whether a Blocking rule also refuses a record's forward change of status while the record does not meet it (default "
        "false; the refusal is a 409 that names the rule). It needs no baseline policy. The record is judged as if it already "
        "held the new status, so an `applies_when` status condition is checked before the change. A backward change, a "
        "withdrawal and an archive are never refused, and an approved exception lifts it.",
    ),
    _body(
        "refuse_move_states", "array",
        "With `refuse_move`, the status keys whose entry is checked (for example `[\"completed\"]`), from the type's "
        "`move_states` in the rule options; leave it out for every forward change.",
    ),
]
_MATRIX_DEFINITION = _body(
    "definition", "object",
    'The matrix: `{"rows": {"artefact_type": ..., "subtype": null}, "levels": [{"targets": [{"artefact_type": ..., '
    '"subtype": null}], "link_types": {"mode": "any"|"untyped"|"types", "ids": [...]}, "direction": '
    '"either"|"outgoing"|"incoming", "label": ""}]}`; one to five levels, each reached from the column before it.',
    required=True,
)
_MATRIX_BODY = [
    _body("name", "string", "Unique among the owner's matrices.", required=True), _MATRIX_DEFINITION,
    _body("description", "string", "A short summary."),
]
_VIEW_PARAMS = [
    _query("layout", "string", "`chain` (default, one row per path) or `grid` (two-column matrices only)."),
    _query("offset", "integer", "Rows to skip."),
    _query("limit", "integer", "Rows to return, at most 500 (default 100)."),
    _query("gaps_only", "boolean", "Only the rows with a missing link."),
    _query("record_filter", "array", 'Named filters on the first column, for example `["orphans"]`.'),
    _query("project_scope", "string", "`this` (default), `parents`, `children` or `both`: related projects' first-column records."),
]


def _traceability_tools() -> tuple[McpToolDefinition, ...]:
    """Rule, status, matrix, coverage and exception tools."""
    matrix_id = _path("matrix_id", "uuid", "The matrix (`list_traceability_matrices`).")
    return (
        McpToolDefinition(
            name="list_traceability_rules",
            description=(
                "The traceability rules in effect for a project with where each comes from, its level, where a Required "
                "rule is enforced or why it is not, and any problem that stops it being evaluated."
            ),
            method="GET", path_template=f"{_PROJECT}/rules", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="get_traceability_rule_options",
            description=(
                "What a rule may name: record types and sub-types, condition fields, conditions on a linked record "
                "(`target_conditions`), link types and levels."
            ),
            method="GET", path_template=f"{_PROJECT}/rules/options", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="create_traceability_rule",
            description=(
                "Creates a rule the project owns. A project with a rule of its own stops following its ancestor's rules. "
                "A Blocking rule can refuse baselines and approvals only while the project's baseline policy runs the traceability "
                "check; the answer's `enforced` and `not_enforced_reason` say whether it does ("
                "`baseline_policies_off`: the module's baseline policies part is off; `check_not_enabled`: no baseline or approval "
                "of the project runs the `traceability:traceability_rules` check; `type_not_covered`: the rule's record type has no "
                "baseline or approval that runs it; `rule_points_not_running`: its `enforce_at` names only points that do not run it; "
                "`rule_not_active`: the rule is disabled or not in effect; `cross_project_off`: it needs the cross-project part, which "
                "is off). "
                "With `refuse_link` (default true) a Required "
                "rule also refuses a link that would exceed a requirement's maximum when the link is made. "
                "With `refuse_move` (default false) it also refuses a forward change of status, without a baseline policy."
            ),
            method="POST", path_template=f"{_PROJECT}/rules", params=[_PROJECT_ID, *_RULE_BODY],
        ),
        McpToolDefinition(
            name="get_traceability_status",
            description=(
                "Each record of one type against the rules: `complete`, `inherited` (only carried-over links), `excepted` "
                "(an approved exception), `incomplete` or `not_applicable`, with counts. "
                "`links_left_out` true: some links lead to records in related projects you may not open and are not counted."
            ),
            method="GET", path_template=f"{_PROJECT}/status/{{artefact_type}}", params=[
                _PROJECT_ID, _TYPE,
                _query("status", "string", "Only records with this status."),
                _query("sort", "string", "`code` (default), `title`, `status`, `level`, `unmet`, `inherited` or `excepted`."),
                _query("order", "string", "`asc` (default) or `desc`."),
                _query("limit", "integer", "At most this many records (1 to 500); omitted, every record. Use it for a large type."),
                _query("offset", "integer", "Records to skip."),
            ],
        ),
        McpToolDefinition(
            name="list_traceability_matrices",
            description="The matrices in effect for a project (built-in, profile, own or inherited) with their definitions.",
            method="GET", path_template=f"{_PROJECT}/matrices", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="get_traceability_matrix_options",
            description="What a matrix may name: record types and sub-types, condition fields and link types.",
            method="GET", path_template=f"{_PROJECT}/matrices/options", params=[_PROJECT_ID],
        ),
        McpToolDefinition(
            name="get_traceability_matrix",
            description=(
                "Generates a saved matrix from the links as they are now. A cell with `not_shown` links to records you may "
                "not open, which is not a missing link."
            ),
            method="GET", path_template=f"{_PROJECT}/matrices/{{matrix_id}}/view",
            params=[_PROJECT_ID, matrix_id, *_VIEW_PARAMS],
        ),
        McpToolDefinition(
            name="generate_traceability_matrix",
            description="Generates a matrix from a definition without saving it; stores nothing.",
            method="POST", path_template=f"{_PROJECT}/matrix-view",
            params=[_PROJECT_ID, _MATRIX_DEFINITION, *_VIEW_PARAMS],
        ),
        McpToolDefinition(
            name="create_traceability_matrix",
            description="Saves a matrix the project owns.",
            method="POST", path_template=f"{_PROJECT}/matrices", params=[_PROJECT_ID, *_MATRIX_BODY],
        ),
        McpToolDefinition(
            name="get_traceability_coverage",
            description=(
                "Coverage of the project: per record type its orphans (no link at all) and standing against the rules "
                "(excepted counted apart from complete), and per matrix how many first-column records reach each column. "
                "`links_left_out` true: some links lead to records in related projects you may not open and are not counted."
            ),
            method="GET", path_template=f"{_PROJECT}/coverage",
            params=[
                _PROJECT_ID, _query("record_type", "array", "Only these record types."),
                _query("matrix_id", "array", "Only these matrices."),
                _query("include", "array", "Only these parts, `types` or `matrices`; default both. One part is quicker on a large project."),
            ],
        ),
        *comment_tools(
            noun="traceability_exception", label="traceability exception", record_path=f"{_PROJECT}/exceptions/{{exception_id}}",
            id_param="exception_id",
        ),
        McpToolDefinition(
            name="list_traceability_exceptions",
            description="The project's traceability exceptions with their record, rule, state and whether each covers.",
            method="GET", path_template=f"{_PROJECT}/exceptions",
            params=[
                _PROJECT_ID, _query("record_id", "uuid", "Only exceptions for this record."),
                _query("rule_id", "uuid", "Only exceptions to this rule."),
                _query("open_only", "boolean", "Only those awaiting a decision or in force."),
            ],
        ),
        McpToolDefinition(
            name="request_traceability_exception",
            description=(
                "Requests an exception from one rule for one record. This asks only: a person with the approval right "
                "decides in the application."
            ),
            method="POST", path_template=f"{_PROJECT}/exceptions",
            params=[
                _PROJECT_ID,
                _body("artefact_type", "string", "The record's type.", required=True),
                _body("artefact_id", "uuid", "The record.", required=True),
                _body("rule_id", "uuid", "A rule in effect for the project that applies to the record.", required=True),
                _body("reason", "string", "Why the rule should not apply.", required=True),
                _body("title", "string", "Defaults to the rule's name."),
                _body("expires_on", "string", "Last day covered, `YYYY-MM-DD`."),
                _body("review_date", "string", "When to review it, `YYYY-MM-DD`."),
            ],
        ),
        McpToolDefinition(
            name="list_profile_traceability_rules",
            description="The traceability rules a governance profile gives its projects.",
            method="GET", path_template=f"{_ORG}/profiles/{{profile_id}}/rules", params=[_ORG_ID, _PROFILE_ID],
        ),
        McpToolDefinition(
            name="create_profile_traceability_rule",
            description=(
                "Creates a rule a profile gives every project it applies to; only organisation-wide link types may be named."
            ),
            method="POST", path_template=f"{_ORG}/profiles/{{profile_id}}/rules",
            params=[_ORG_ID, _PROFILE_ID, *_RULE_BODY],
        ),
        McpToolDefinition(
            name="list_profile_traceability_matrices",
            description="The matrices a governance profile gives its projects.",
            method="GET", path_template=f"{_ORG}/profiles/{{profile_id}}/matrices", params=[_ORG_ID, _PROFILE_ID],
        ),
        McpToolDefinition(
            name="create_profile_traceability_matrix",
            description="Creates a matrix a profile gives every project it applies to.",
            method="POST", path_template=f"{_ORG}/profiles/{{profile_id}}/matrices",
            params=[_ORG_ID, _PROFILE_ID, *_MATRIX_BODY],
        ),
    )
