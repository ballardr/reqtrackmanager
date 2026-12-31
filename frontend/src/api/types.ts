/**
 * TypeScript mirrors of the backend's Pydantic response schemas
 * (backend/app/schemas/*.py). Kept as plain interfaces rather than a
 * generated client so the frontend has zero build-time dependency on the
 * backend (I-A-01: loosely coupled).
 */

import { applyTerminology } from "../i18n/terminology";
import type { ProjectScopedRow } from "./projectScope";
import type { ServiceUserFlag } from "./serviceUsers";

export type ProjectRole = "project_manager" | "project_administrator" | "stakeholder" | "member";
export type OrgRole = "org_admin" | "project_creator" | "member";
// Module system. `server_admin` mirrors
// `User.is_server_admin` for display purposes only — see `ServerRole`'s
// backend docstring — it is never granted/revoked through the
// `/server-roles` endpoints this type also describes, only through the
// existing `/server-admin` boolean endpoint.
export type ServerRole = "server_admin" | "module_administrator" | "subscription_manager" | "subscription_removal_authority";
/** The server roles granted by row (every `ServerRole` except `server_admin`). */
export type GrantableServerRole = Exclude<ServerRole, "server_admin">;
export type ModuleEntitlementPolicy = "open" | "closed";
/** What a stage workflow phase does, whatever it is called (backend `StagePhaseKind`). */
export type StagePhaseKind = "open" | "review" | "locked" | "on_hold" | "closed";
// Hierarchical projects: forward (parent -> child) RBAC-cascade mode — see
// backend/app/models/enums.py::ProjectRoleInheritanceMode and
// docs/decisions.md's "Hierarchical projects" entry.
export type ProjectRoleInheritanceMode = "none" | "mirror_all" | "mirror_role" | "member_only";

/** Kind labels; a phase's own name is free text, so the kind is what a filter or a legend shows. */
export const STAGE_PHASE_KIND_LABEL: Record<StagePhaseKind, string> = {
  open: "Open",
  review: "Review",
  locked: "Locked",
  on_hold: "On hold",
  closed: "Closed",
};
export const STAGE_PHASE_KINDS = Object.keys(STAGE_PHASE_KIND_LABEL) as StagePhaseKind[];

export interface StageWorkflowPhase {
  id: string;
  name: string;
  kind: StagePhaseKind;
  sort_order: number;
}

/** A stage workflow: `scope` says whether the organisation or only this project defines it. */
export interface StageWorkflow {
  id: string;
  name: string;
  scope: "organisation" | "project";
  sort_order: number;
  phases: StageWorkflowPhase[];
  in_use: boolean;
  /** Who follows it: in a project, that project's stage names and counts; at the organisation tier, counts only. */
  used_by: { stage_names: string[]; stage_count: number; track_count: number; project_count: number };
  /** In a project's list, whether it may be chosen for a stage or track; `false` for one listed only because a stage
   * follows it or because it is kept without effect. Absent means it may. */
  offered?: boolean;
  /** The project's own workflow, kept while the organisation does not allow the project its own. */
  not_in_effect?: boolean;
  /** A parent project's workflow, changed in that project. */
  inherited?: boolean;
}

/** A phase as saved: `id` is set for an existing phase so it keeps its identity. */
export interface StageWorkflowPhaseWrite {
  id?: string;
  name: string;
  kind: StagePhaseKind;
}
// C-G-11: completion is an overlay marker independent of lifecycle status
// (`Requirement.is_completed`, below), not a `RequirementStatus` value —
// see docs/decisions.md's entry on this rework. `"completed"` deliberately
// does not appear here any more.
export type RequirementStatus = "draft" | "under_review" | "approved" | "withdrawn" | "abandoned";
export const REQUIREMENT_STATUS_LABEL: Record<RequirementStatus, string> = {
  draft: "Draft",
  under_review: "Under review",
  approved: "Approved",
  withdrawn: "Withdrawn",
  abandoned: "Abandoned",
};
export type RequirementLevel = "requirement" | "recommended" | "optional";
export const REQUIREMENT_LEVEL_LABEL: Record<RequirementLevel, string> = {
  requirement: "Requirement",
  recommended: "Recommended",
  optional: "Optional",
};
/** `remove_action` (closing the
 * asymmetry `unlink_action` had with `add_action`'s already-gated add
 * side) and `add_link`/`remove_link` (an opt-in sibling gate for
 * `RequirementLink`, see `Project.require_change_request_for_approved_links`
 * and `Organization.force_require_change_request_for_approved_links`). */
export type ChangeRequestKind =
  | "new_requirement"
  | "modify_requirement"
  | "add_action"
  | "remove_action"
  | "add_link"
  | "remove_link";
export type ChangeRequestStatus = "draft" | "under_review" | "approved" | "rejected" | "withdrawn" | "abandoned";
export const CHANGE_REQUEST_STATUS_LABEL: Record<ChangeRequestStatus, string> = {
  draft: "Draft",
  under_review: "Under review",
  approved: "Approved",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
  abandoned: "Abandoned",
};
/** Where an action's recorded results stand as a whole: the vocabulary of the Actions list's Results filter. */
export type RequirementActionOutcome = "pending" | "completed" | "failed";
export const REQUIREMENT_ACTION_OUTCOME_LABEL: Record<RequirementActionOutcome, string> = {
  pending: "Not recorded",
  completed: "All passed",
  failed: "Has a failed result",
};

/** The result an action has for one requirement it serves. */
export type ActionResultValue = "passed" | "failed";
export const ACTION_RESULT_LABEL: Record<ActionResultValue, string> = { passed: "Passed", failed: "Failed" };

/** One recorded result: `requirement_id` is null for an action that serves no requirement. */
export interface ActionResult {
  requirement_id: string | null;
  result: ActionResultValue;
  note: string | null;
  recorded_by: string | null;
  recorded_at: string;
}

/** How many of the requirements an action serves have a result. */
export interface ActionResultSummary {
  uses: number;
  recorded: number;
  passed: number;
  failed: number;
}

/**
 * The whole-action standing of a result summary.
 *
 * @param summary The action's `result_summary`.
 * @returns `failed` with any Failed result, `completed` when every requirement served (or the action alone) has a Passed
 *   result, otherwise `pending`.
 */
export function actionOutcomeOf(summary: ActionResultSummary): RequirementActionOutcome {
  if (summary.failed > 0) return "failed";
  const needed = Math.max(summary.uses, 1);
  return summary.passed >= needed ? "completed" : "pending";
}

/** The Results column's text: "2 of 3 recorded" with the failed count when there is one. */
export function actionResultsText(summary: ActionResultSummary): string {
  const total = Math.max(summary.uses, summary.recorded, 1);
  const base = `${summary.recorded} of ${total} recorded`;
  return summary.failed > 0 ? `${base}, ${summary.failed} failed` : base;
}

// Status colour: one of 5 tones, each backed by a `.badge--<tone>` CSS modifier (styles/theme.css). muted = not
// yet actionable (draft/withdrawn/abandoned); info = awaiting a decision (in review/pending; not --color-warning,
// which is reserved for things needing attention); accent = a positive terminal outcome (approved/completed);
// danger = a negative terminal outcome (rejected/failed); warning = needs attention (scoring rating bands, e.g.
// a "High" pain point; the backend's `SCORING_BAND_TONES` mirrors this set). Every status/outcome enum shown as
// a badge has a *_TONE map beside its *_LABEL map, never an inline colour at the call site.
export type BadgeTone = "muted" | "info" | "accent" | "warning" | "danger";
/** Where a background custom report run is (`GeneratedReport.status`). */
export type ReportRunStatus = "queued" | "running" | "ready" | "failed" | "expired";
export const REPORT_RUN_STATUS_LABEL: Record<ReportRunStatus, string> = {
  queued: "Waiting",
  running: "Preparing",
  ready: "Ready",
  failed: "Failed",
  expired: "Expired",
};
export const REPORT_RUN_STATUS_TONE: Record<ReportRunStatus, BadgeTone> = {
  queued: "muted",
  running: "info",
  ready: "accent",
  failed: "danger",
  expired: "muted",
};
export const REQUIREMENT_STATUS_TONE: Record<RequirementStatus, BadgeTone> = {
  draft: "muted",
  under_review: "info",
  approved: "accent",
  withdrawn: "muted",
  abandoned: "muted",
};
export const CHANGE_REQUEST_STATUS_TONE: Record<ChangeRequestStatus, BadgeTone> = {
  draft: "muted",
  under_review: "info",
  approved: "accent",
  rejected: "danger",
  withdrawn: "muted",
  abandoned: "muted",
};
/** What became of a link proposed on a change request */
export type ProposedLinkOutcome = "pending" | "merged" | "declined" | "skipped";
export const PROPOSED_LINK_OUTCOME_LABEL: Record<ProposedLinkOutcome, string> = {
  pending: "Pending",
  merged: "Merged",
  declined: "Left out",
  skipped: "Not valid",
};
export const PROPOSED_LINK_OUTCOME_TONE: Record<ProposedLinkOutcome, BadgeTone> = {
  pending: "info",
  merged: "accent",
  declined: "muted",
  skipped: "danger",
};
export const REQUIREMENT_ACTION_OUTCOME_TONE: Record<RequirementActionOutcome, BadgeTone> = {
  pending: "info",
  completed: "accent",
  failed: "danger",
};
export const ACTION_RESULT_TONE: Record<ActionResultValue, BadgeTone> = { passed: "accent", failed: "danger" };

// Entity-type accent: a left-border stripe (`.entity-accent-row`/`.entity-accent-card`, styles/theme.css) on
// each list row or card of these kinds, so a mixed list (e.g. a requirement's Links card) shows the entity kind
// at a glance.
//
// Covers only the 3 entity kinds core owns (requirement/action/change_request). A module's accent colour (e.g.
// Compliance's) is never added to this closed core map or to `theme.css`: that is a per-module hand edit of a
// core file (the module boundary rule in CLAUDE.md). A module registers its colour on its `module.ts`
// (`TierAModuleDefinition.entityAccentColor`), resolved by `modules/entityAccentColor.ts`'s
// `useEntityAccentColor` (see `modules/compliance/module.ts` for the reference example).
export type EntityAccentKind = "requirement" | "action" | "change_request";
export const ENTITY_ACCENT_COLOR: Record<EntityAccentKind, string> = {
  requirement: "var(--color-entity-requirement)",
  action: "var(--color-entity-action)",
  change_request: "var(--color-entity-change-request)",
};
// Compliance module enums/label maps live in this module's
// own `frontend/src/modules/compliance/types.ts`, not here — see that
// file's own docstring for why a module's enum is that module's own display
// concern rather than a core one, mirroring the backend's identical
// `modules.compliance.labels` split from `app.services.labels`.

// Sentence-cased per the Australian Government Style Manual's "minimal
// capitalisation" rule — see docs/decisions.md. Every raw enum value
// rendered directly into the UI should go through one of these maps
// (or ENTITY_TYPE_LABEL/activityActionLabel below) rather than appearing
// verbatim; `?? value` fallbacks exist only as a safety net, not a design.
/** The project roles from the highest down: the order every role picker and role list shows them in. */
export const PROJECT_ROLE_ORDER: ProjectRole[] = ["project_manager", "project_administrator", "stakeholder", "member"];

export const PROJECT_ROLE_LABEL: Record<ProjectRole, string> = {
  project_manager: "Project manager",
  project_administrator: "Project administrator",
  stakeholder: "Stakeholder",
  member: "Member",
};
export const ORG_ROLE_LABEL: Record<OrgRole, string> = {
  org_admin: "Org admin",
  project_creator: "Project creator",
  member: "Member",
};
/** Where the footer of the signed-out pages sits (the values the backend stores). */
export type FooterPosition = "after_content" | "bottom_of_page";
export const FOOTER_POSITION_LABEL: Record<FooterPosition, string> = {
  after_content: "After the content",
  bottom_of_page: "Bottom of the page",
};
export const SERVER_ROLE_LABEL: Record<ServerRole, string> = {
  server_admin: "Server admin",
  module_administrator: "Module administrator",
  subscription_manager: "Platform subscription manager",
  subscription_removal_authority: "Subscription removal authority",
};

/**
 * Collapses a user's held `ProjectRole` set to the precedence of style guide "Pattern: role display"
 * (effective highest role only), for compact summaries (a list row, a header badge). `project_manager` is the
 * sole top tier: if held, it alone is shown. Otherwise `project_administrator` and `stakeholder` are an
 * equal second tier, both shown if both are held. Otherwise `member` is the floor. Not applied to `OrgRole`, an
 * unordered three-value enum with no defined precedence.
 *
 * Access-audit views apply it too: Org Admin's "View access" panel shows it as each project row's default, with
 * a per-row toggle revealing the full set (docs/decisions.md; `docs/ux-style-guide.md`'s "Pattern: role display").
 */
export function collapseProjectRoles(roles: ProjectRole[]): ProjectRole[] {
  if (roles.includes("project_manager")) return ["project_manager"];
  const tierTwo = roles.filter((r) => r === "project_administrator" || r === "stakeholder");
  if (tierTwo.length > 0) return tierTwo;
  if (roles.includes("member")) return ["member"];
  return [];
}
export const CUSTOM_FIELD_TYPE_LABEL: Record<CustomFieldType, string> = {
  short_text: "Short text",
  long_text: "Long text",
  checkbox: "Checkbox",
  list: "List",
};

// Activity-feed labels (project overview/history, and the requirement/CR
// side-panel activity list) — shown as a standalone badge next to the
// actor/action text, so sentence-cased like every other badge in the app.
// Covers the `entity_type`/`action` values `services/changes.py` can
// actually surface in a project's activity feed; anything unmapped falls
// back to a humanised version of the raw value rather than looking broken.
export const ENTITY_TYPE_LABEL: Record<string, string> = {
  requirement: "{Requirement}",
  change_request: "{ChangeRequest}",
  change_request_task: "{ChangeRequest} task",
  change_request_vote: "{ChangeRequest} vote",
  project: "{Project}",
  project_stage: "{Project} {stage}",
  baseline: "Baseline",
  project_component: "{Component}",
  project_category: "{Category}",
  project_group: "{Project} group",
  user_project_role: "{Project} role",
  custom_field_definition: "Custom field",
  requirement_link: "{Requirement} link",
  file_asset: "File",
  project_status_definition: "{Project} status",
  requirement_link_type_definition: "Link type",
  action_type_definition: "Action type",
  requirement_action: "Action",
  requirement_action_link: "Action link",
  artefact_link: "Link",
  tag: "Tag",
  tag_settings: "Tag settings",
  requirement_alias_settings: "{Requirement} alias settings",
};

function capitalize(value: string): string {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

/** A sentence fragment standing on its own (a table cell, an exported cell) with a capital first letter. The Activity
 * aside, whose sentence follows a person's name, uses the fragment as it is. */
export function sentenceCase(text: string): string {
  return capitalize(text);
}

/**
 * The name of an activity entry's record type. `ENTITY_TYPE_LABEL` embeds terminology tokens, resolved here.
 *
 * @param entityType The entry's record type key.
 * @param orgLabel The deployment's word for an organisation (`useOrgLabelCapitalized`), which is not a fixed word.
 * @param terminology The project's terminology overrides (`useTerminology`); empty outside a project.
 */
export function activityEntityLabel(entityType: string, orgLabel: string, terminology: Record<string, string>): string {
  if (entityType === "organization") return orgLabel;
  const label = ENTITY_TYPE_LABEL[entityType];
  return label ? applyTerminology(label, terminology) : capitalize(entityType.replace(/_/g, " "));
}

const ACTIVITY_ACTION_LABEL: Record<string, string> = {
  created: "created",
  updated: "updated",
  archived: "archived",
  deleted: "deleted",
  submitted: "submitted",
  withdrawn: "withdrew",
  abandoned: "abandoned",
  approved: "approved",
  rejected: "rejected",
  cast: "voted",
  reordered: "reordered",
  completed: "completed",
  uncompleted: "reopened",
  completion_cleared_by_review: "cleared completion (failed review)",
  completion_cleared_via_change_request: "cleared completion via change request",
  granted: "granted",
  revoked: "revoked",
  member_added: "added a member",
  member_removed: "removed a member",
  status_changed: "changed status",
  link_confirmed: "confirmed a carried-over link",
  steps_skipped: "skipped steps",
  self_approved: "approved their own record",
  stale_reminded: "sent an inactivity reminder for",
  still_needed: "confirmed as still needed",
  review_deadline_set: "set a review deadline",
  review_recorded: "recorded a review",
  file_attached: "attached a file",
  file_linked: "linked a file",
  file_unlinked: "unlinked a file",
  requirements_imported: "imported requirements",
  settings_updated: "updated settings",
  terminology_updated: "updated terminology",
  report_config_updated: "updated the report configuration",
  comment_added: "commented on",
  comment_edited: "edited a comment on",
  comment_deleted: "deleted a comment on",
  comment_pinned: "pinned a comment on",
  comment_pin_moved: "moved a comment pin on",
  comment_thread_resolved: "resolved a comment thread on",
  comment_thread_reopened: "reopened a comment thread on",
  comment_thread_deleted: "deleted a comment thread on",
  comment_file_attached: "attached a file to a comment on",
  comment_file_removed: "removed a file from a comment on",
  moved: "reordered",
  review_response_submitted: "responded to the review",
  merged: "merged",
  reclassified: "reclassified",
  create: "created",
  added: "added",
  uploaded: "uploaded a file",
  duplicated: "duplicated",
  copied: "copied",
  imported: "imported",
  imported_from_bundle: "imported from a bundle",
  merged_from_bundle: "merged from a bundle",
  records_imported: "imported records",
  invited: "invited a person",
  signed_up: "signed up",
  renamed: "renamed",
  rename: "renamed",
  moved_to_project: "moved to another project",
  parented: "changed the parent",
  version_saved: "saved a version",
  scored: "scored",
  set: "set a value",
  owner_changed: "changed the owner",
  reassigned: "reassigned",
  principal_reassigned: "reassigned to another person or group",
  layout_changed: "changed the layout",
  code_updated: "updated the code",
  code_changed: "changed the code",
  audience_changed: "changed the audience",
  visibility_hidden: "hid a default",
  visibility_cleared: "cleared a visibility setting",
  visibility_reset: "reset the visibility",
  override_saved: "saved an override",
  override_reset: "reset an override",
  weight_override_set: "set a weight override",
  weight_override_cleared: "cleared a weight override",
  reviewed: "reviewed",
  clarified: "clarified",
  assessed: "assessed",
  treatment_assessed: "assessed the treatment",
  scheduled: "scheduled",
  branding_updated: "updated the branding",
  default_template_updated: "updated the default template",
  advanced_settings_updated: "updated the advanced settings",
  applicability_changed: "changed the applicability",
  applicability_default_changed: "changed the default applicability",
  marked_duplicate: "marked as a duplicate",
  revalidated: "revalidated",
  submitted_for_review: "submitted for review",
  submitted_for_approval: "submitted for approval",
  sent_back: "sent back",
  closed: "closed",
  resolved: "resolved",
  published: "published",
  unpublished: "unpublished",
  activated: "activated",
  retired: "retired",
  superseded: "superseded",
  proposed: "proposed",
  accepted: "accepted",
  unarchived: "unarchived",
  reinstated: "reinstated",
  restarted: "restarted",
  reopened: "reopened",
  cancelled: "cancelled",
  restored: "restored",
  investigating: "started investigating",
  triaged: "triaged",
  ready_for_decision: "marked ready for decision",
  addressed: "addressed",
  workflow_changed: "changed the workflow",
  reconciled: "reconciled",
  approval_invalidated: "invalidated the approval",
  draft_discarded: "discarded the draft",
  acknowledged: "acknowledged",
  enabled: "enabled",
  disabled: "disabled",
  treatment_needs_reassessment: "flagged the treatment for reassessment",
  linked: "created a link",
  unlinked: "removed a link",
  relationship_added: "added a relationship",
  relationship_removed: "removed a relationship",
  requirement_linked: "linked a requirement",
  requirement_unlinked: "unlinked a requirement",
  action_linked: "linked an action",
  action_unlinked: "unlinked an action",
  evidence_linked: "linked evidence",
  evidence_unlinked: "unlinked evidence",
  link_type_changed: "changed the type of a link",
  represents_added: "added a represented record",
  represents_removed: "removed a represented record",
  policy_links_changed: "changed the linked policies",
  tagged: "added a tag",
  untagged: "removed a tag",
  placed: "placed this in a component or category",
  unplaced: "removed this from a component or category",
  alias_added: "placed this in a further component",
  alias_retired: "removed this from a further component",
  alias_promoted: "made a further component its own",
  alias_made_independent: "made a further component an independent requirement",
  reference_added: "added an external reference",
  reference_updated: "changed an external reference",
  reference_removed: "removed an external reference",
  role_granted: "granted a role",
  role_revoked: "revoked a role",
  role_assigned: "assigned a role",
  nested_group_added: "added a nested group",
  manager_added: "appointed a manager",
  manager_changed: "changed a manager entry",
  manager_removed: "removed a manager",
  holder_added: "added a holder",
  holder_removed: "removed a holder",
  watcher_added: "added a watcher",
  watcher_removed: "removed a watcher",
  inherited_access_materialized: "applied inherited access",
  delete: "deleted",
  removed: "removed",
  erased: "erased",
};

/** The kinds of activity event the History page filters and labels by (`services/activity_kinds.py` holds the same keys). */
export type ActivityKind = "created" | "edited" | "status" | "links" | "tags" | "access" | "comments" | "deleted" | "other";

export const ACTIVITY_KIND_LABEL: Record<ActivityKind, string> = {
  created: "Created",
  edited: "Edited",
  status: "Status changes",
  links: "Links and files",
  tags: "Tags and places",
  access: "Access",
  comments: "Comments",
  deleted: "Deleted",
  other: "Other",
};

/**
 * Adds the wording of a module's own activity actions (`TierAModuleDefinition.activityActionLabels`). A wording already
 * held is kept, so a module cannot reword another's action.
 *
 * @param labels The wording keyed by the action the server records.
 */
export function registerActivityActionLabels(labels: Record<string, string>): void {
  for (const [action, label] of Object.entries(labels)) ACTIVITY_ACTION_LABEL[action] ??= label;
}

export function activityActionLabel(action: string): string {
  return ACTIVITY_ACTION_LABEL[action] ?? action.replace(/_/g, " ");
}
export type DigestMode = "instant" | "daily" | "none";
/** Notification types core knows by name (their labels live in `strings.notifications.types`). */
export type CoreNotificationType =
  | "project_joined"
  | "stage_scoping"
  | "stage_review"
  | "stage_approved"
  | "stage_completed"
  | "change_request_submitted"
  | "stakeholder_input_requested"
  | "change_request_approved"
  | "change_request_rejected"
  | "requirements_updated"
  | "password_changed"
  | "permission_granted"
  | "permission_revoked"
  | "comment_added"
  | "requirement_review_due"
  | "stage_review_auto_approved"
  | "stage_review_deadline"
  | "stage_baseline_refused"
  | "stage_phase_upcoming"
  | "stage_phase_overdue"
  | "stage_phase_completed"
  | "project_members_changed_by_org"
  | "system_storage_alert"
  | "system_announcement"
  | "policy_published"
  | "policy_acknowledgement_required"
  | "storage_limit_near"
  | "report_run_finished"
  | "compliance_required_action_due_soon"
  | "compliance_required_action_overdue"
  | "compliance_target_date_approaching"
  | "compliance_target_date_exceeded"
  | "compliance_approval_requested"
  | "compliance_assessment_rejected"
  | "compliance_approval_invalidated"
  | "compliance_review_due"
  | "compliance_review_overdue"
  | "compliance_evidence_expiring_soon"
  | "compliance_evidence_expired"
  | "compliance_requirement_non_compliant"
  | "compliance_standard_update_review_needed"
  | "compliance_assignment_created"
  | "record_approval_requested"
  | "record_decided"
  | "record_review_due"
  | "record_review_overdue"
  | "link_review_required"
  | "link_change_requested"
  | "record_stale_reminder"
  | "record_abandoned_stale";

/** A core type or a key a module registered (`ModuleDefinition.notification_types`);
 * the latter is labelled by the backend (`NotificationPreference.label`). */
export type NotificationType = CoreNotificationType | (string & {});

export interface Notification {
  id: string;
  type: NotificationType;
  title: string;
  body: string;
  project_id: string | null;
  /** Set for a notification about a record the organisation owns (it has no project). */
  organization_id: string | null;
  entity_type: string | null;
  entity_id: string | null;
  created_at: string;
  read_at: string | null;
  /** Where opening it leads, in order; the first kind whose data the notification carries wins (`modules/notificationTargets.ts`). */
  target_kinds: string[];
}

/** One notification with whether the person can still open what it is about (`GET /notifications/{id}`). */
export interface NotificationDetail extends Notification {
  subject_available: boolean;
}

export interface NotificationPreference {
  type: NotificationType;
  /** Set for a module-registered type; core types are labelled by the frontend. */
  label?: string | null;
  ui_enabled: boolean;
  email_enabled: boolean;
}

export interface User {
  id: string;
  email: string;
  display_name: string;
  /** Optional name parts that feed the organisation's handle rule. */
  given_name?: string | null;
  family_name?: string | null;
  is_server_admin: boolean;
  is_active: boolean;
  landing_preference: string;
  theme_preference: string;
  pronouns: string | null;
  avatar_file_id: string | null;
  display_name_locked: boolean;
  is_2fa_enabled: boolean;
  /** True after an administrator typed this account's password: the app asks for a new one before anything else. */
  must_change_password?: boolean;
  email_digest_mode: DigestMode;
  /** General-purpose key/value bag for lightweight UI display preferences
   * that don't warrant their own dedicated field — e.g. per-list tile/list
   * view mode, keyed `view_mode:<page>`. Deliberately loosely typed so a
   * new preference of this kind never needs an API type change. */
  ui_preferences: Record<string, UiPreferenceValue>;
}

/** Any JSON value a `ui_preferences` key can hold (the backend bag is open-ended JSON,
 * size-bounded server-side) — scalars for toggles, objects/lists for structured layouts
 * such as the per-user project nav order. */
export type UiPreferenceValue = string | number | boolean | UiPreferenceValue[] | { [key: string]: UiPreferenceValue };

export interface TwoFactorChallenge {
  requires_2fa: true;
  challenge_token: string;
}

/** How an organisation's project codes are formed (`code_rules.CodePolicy` on the backend). */
export type ProjectCodeKind = "letters" | "digits" | "alphanumeric";
export type ProjectCodeAssignment = "auto" | "manual";

export interface ProjectCodePolicy {
  kind: ProjectCodeKind;
  min_length: number;
  max_length: number;
  assignment: ProjectCodeAssignment;
  /** True when only an organisation administrator may change a project's code after creation. */
  locked: boolean;
}

export const PROJECT_CODE_KIND_LABEL: Record<ProjectCodeKind, string> = {
  letters: "Letters only",
  digits: "Digits only",
  alphanumeric: "Letters and digits",
};

export const PROJECT_CODE_ASSIGNMENT_LABEL: Record<ProjectCodeAssignment, string> = {
  auto: "Assigned automatically",
  manual: "Chosen by the project's creator",
};

/** A record found by its qualified code (`GET /orgs/{id}/records/by-code/{code}`). */
export interface CodedRecord {
  artefact_type: string;
  id: string;
  project_id: string;
  qualified_code: string;
  label: string;
}

export interface Organization {
  id: string;
  name: string;
  // Short code that qualifies organisation-scoped record codes (`ACME-PER-001`).
  code: string;
  // How project codes are formed, and whether a record code always shows its project
  // code. Readable by every member: the project form and the display rule need them.
  project_code_policy: ProjectCodePolicy;
  enforce_code_everywhere: boolean;
  created_at: string;
  logo_file_id: string | null;
  default_template_project_id: string | null;
  login_background_file_id: string | null;
  slug: string | null;
  is_active: boolean;
  disabled_at: string | null;
  /** Whether this organisation may store new files (the operator's switch for this tenant). */
  file_uploads_enabled?: boolean;
  accent_color_hex: string | null;
  /** The band colour behind the logo; `null` follows the platform value. */
  logo_band_color_hex: string | null;
  /** The colour of the title on the band; `null` follows the platform value, then black or white by contrast. */
  logo_band_text_color_hex: string | null;
  /** Where the footer of this organisation's sign-in page sits; `null` follows the platform value. */
  footer_position: FooterPosition | null;
  /** The accent colour of reports; `null` follows `accent_color_hex`. */
  report_accent_color_hex: string | null;
  /** Whether reports carry the organisation's logo. */
  report_include_logo: boolean;
  /** The organisation's named report colours (`null` = none set). */
  report_colour_scheme?: { name: string; colour: string }[] | null;
  header_title: string | null;
  email_footer_company_name: string | null;
  email_footer_website: string | null;
  email_footer_address: string | null;
  // Unlike most other org policy
  // toggles (behind `OrgAdvancedSettings`/`ORG_ADMIN`), readable by any
  // org member here: a project manager who isn't an org admin still needs
  // to know whether this force is active to render their own project's
  // settings correctly. See `Project.require_change_request_for_approved_links`.
  force_require_change_request_for_approved_links: boolean;
  // AI approval via MCP (docs/decisions.md) — readable by any org member
  // for the same reason as the field above: a project manager configuring
  // their own project's allow_ai_approvals needs to know whether the org
  // side of the gate is even on. See Project.allow_ai_approvals.
  allow_ai_approvals: boolean;
}

export interface OrgImportResult {
  organization: Organization;
  warnings: string[];
}

// A module's optional org-creation
// seeding choice (`app.modules.registry.OrgCreationChoiceOption`), listed
// generically by `GET /orgs/creation-choices` so this page never hardcodes
// a specific module's own choices.
export interface OrgCreationChoice {
  key: string;
  group_label: string;
  label: string;
  description: string;
  default_selected: boolean;
}

export interface MergeConflict {
  id: string;
  /** `project`, or a module's own kind (for example `compliance_standard`). */
  kind: string;
  name: string;
  existing_id: string;
}

export interface OrgMergePreviewResult {
  conflicts: MergeConflict[];
}

export interface OrgMergeResult {
  warnings: string[];
  projects_imported: number;
  projects_skipped: number;
}

export interface ServerSettings {
  accent_color_hex: string;
  /** The band colour behind the logo; `null` is the top bar colour. */
  logo_band_color_hex: string | null;
  /** The colour of the title on the band; `null` is black or white by contrast. */
  logo_band_text_color_hex: string | null;
  /** Where the footer of the signed-out pages sits. */
  footer_position: FooterPosition;
  default_logo_file_id: string | null;
  default_header_title: string | null;
  default_login_background_file_id: string | null;
  email_footer_company_name: string | null;
  email_footer_website: string | null;
  email_footer_address: string | null;
  /** Text shown before the company name in the footers ("Hosted by"). */
  footer_prefix: string | null;
  company_id_label: string | null;
  company_id: string | null;
  org_label_singular: string | null;
  org_label_plural: string | null;
  /** Whether the deployment accepts new user files (the deployment-wide switch). */
  file_uploads_enabled: boolean;
}

/** The `code` of the 403 a refused upload or file-carrying import returns. */
export const UPLOADS_DISABLED_CODE = "uploads_disabled";
/** The `code` of the 403 returned when only this organisation's own upload switch stops new files. */
export const ORGANIZATION_UPLOADS_DISABLED_CODE = "organization_uploads_disabled";
/** The `code` of the 403 returned when a file (or a bundle's files) would exceed the organisation's storage limit. */
export const STORAGE_QUOTA_EXCEEDED_CODE = "storage_quota_exceeded";

/** What stops new files: the server administrator's deployment-wide switch, or this organisation's switch. */
export type UploadsDisabledBy = "deployment" | "organization" | null;

/** An organisation's storage rules and usage (`GET /orgs/{id}/storage`). */
export interface OrgStorage {
  file_uploads_enabled: boolean;
  deployment_uploads_enabled: boolean;
  /** The organisation's own limit in bytes; null follows the server default. */
  storage_quota_bytes: number | null;
  /** No limit, whatever the server default. */
  storage_quota_unlimited: boolean;
  default_storage_quota_bytes: number | null;
  effective_quota_bytes: number | null;
  quota_source: "organization" | "server" | null;
  used_bytes: number;
  file_count: number;
  warning: boolean;
  can_edit: boolean;
}

export type SignupMode = "disabled" | "always_on" | "org_specified";

export interface SelfSignupOrg {
  id: string;
  name: string;
}

export interface SignupConfig {
  signup_mode: SignupMode;
  self_signup_organizations: SelfSignupOrg[];
}

export interface FileAsset {
  id: string;
  organization_id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  uploaded_by: string;
  is_org_resource: boolean;
  /** Marked confidential by its owner: a report never prints it (it changes nothing else). */
  confidential: boolean;
  created_at: string;
}

/** One organisation shared resource (`GET /orgs/{id}/resources`): the file, its uploader's name and how many {requirements} link it. */
export interface OrgResource extends FileAsset {
  uploaded_by_display_name: string;
  link_count: number;
}

/** Where a project's file hangs from (`ProjectFile.source`); labelled by `strings.files.sources` (the labels carry the organisation's terminology). */
export type ProjectFileSource = "requirement_attachment" | "action_attachment" | "comment_attachment" | "report_image";

/** The sources in the order the Files page's filter offers them. */
export const PROJECT_FILE_SOURCES: readonly ProjectFileSource[] = [
  "requirement_attachment", "action_attachment", "comment_attachment", "report_image",
];

/** The coarse file types the Files page filters by (`ProjectFileFilter.kind`). */
export type ProjectFileKind = "image" | "document" | "other";

/** One person who uploaded a file in a project (`GET /projects/{id}/files/uploaders`). */
export interface ProjectFileUploader extends ProjectScopedRow {
  id: string;
  display_name: string;
}

/** One project whose files the person may list (`GET /orgs/{id}/files/projects`, the organisation Files page's "Project" filter). */
export interface OrganizationFileProject {
  id: string;
  name: string;
  code: string;
  is_archived: boolean;
}

/** One row of `GET /projects/{id}/files` (ProjectFilesPage) — a file
 * reachable from a project's requirements, with the context needed to say
 * where it came from. `requirement_id`/`requirement_unique_code`/
 * `requirement_name` are set for "requirement_attachment"/
 * "comment_attachment" rows; `action_id`/`action_unique_code`/
 * `action_title` are set for "action_attachment" rows (an action may be
 * linked to zero, one, or several requirements, so it has no single owning
 * requirement to attribute the file to). See backend `ProjectFileOut`. */
export interface ProjectFile extends ProjectScopedRow {
  file: FileAsset;
  uploaded_by_display_name: string;
  source: ProjectFileSource;
  requirement_id: string | null;
  requirement_unique_code: string | null;
  requirement_name: string | null;
  action_id: string | null;
  action_unique_code: string | null;
  action_title: string | null;
  comment_id: string | null;
}

/** One available module-contributed role (`GET /orgs/{id}/module-roles` / `GET /projects/{id}/module-roles`);
 * only roles of an effectively enabled module are returned. `name`/`description` are API data set by the
 * module's author, not a frontend closed enum: render `name` directly and build no `MODULE_ROLE_LABEL`-style map
 * (Principle 12's label-map rule in `docs/ux-style-guide.md` covers enum values the frontend defines). */
export interface ModuleRoleDefinition {
  module_key: string;
  role_key: string;
  name: string;
  description: string;
}

/** One held `UserModuleRole` grant, as surfaced on `OrgUser.module_roles`/
 * `EffectiveMember.module_roles` — deliberately minimal (just enough to
 * match against a `ModuleRoleDefinition` option's `module_key`/`role_key`);
 * the caller already has the matching `ModuleRoleDefinition` loaded to
 * render `name`/`description` from. */
export interface ModuleRoleGrant {
  module_key: string;
  role_key: string;
  /** What carries the role when it was not granted itself ("Decision roles"); absent or null for a granted role. A
   * carried role ends with the role or the setting that carries it, so it cannot be revoked here. */
  through?: string | null;
}

/** The four-tier permission-atom taxonomy (Fine-Grained Access Control,
 *) —
 * mirrors `app.models.enums.PermissionLevel`'s wire values exactly. `view`
 * is its own independent atom (a role can hold it alone, a pure read-only
 * grant) rather than being implied by every write tier. */
export type PermissionLevel = "view" | "propose_create" | "manage" | "link" | "approve_baseline";
export const PERMISSION_LEVEL_LABEL: Record<PermissionLevel, string> = {
  view: "View",
  propose_create: "Propose/create",
  manage: "Manage",
  link: "Link",
  approve_baseline: "Approve/baseline",
};

/** `Permission.artefact_type` of the "every record type" atom (`*:<level>:`): held
 * once, it covers every artefact type, including ones a module registers later
 * (`app.services.permissions.ALL_ARTEFACT_TYPES`). */
export const ALL_ARTEFACT_TYPES = "*";

/** One permission atom in an organisation's valid vocabulary (Fine-Grained Access Control,
 * `GET /orgs/{id}/permissions`); mirrors `PermissionOut`. Either an artefact-type/level/sub-type atom
 * (`artefact_type`/`level` set, `subtype` set or `null` for the wildcard) or a bare administrative permission
 * (`artefact_type`/`level`/`subtype` all `null`, e.g. `"grant_roles"`). `label` is a server-supplied
 * human-readable string: render it directly, never re-derive it client-side. */
export interface Permission {
  key: string;
  label: string;
  artefact_type: string | null;
  level: PermissionLevel | null;
  subtype: string | null;
}

/** A ready-made custom role the Role Management form can start from
 * (`GET /orgs/{id}/custom-role-presets`) — mirrors `CustomRolePresetOut`. */
export interface CustomRolePreset {
  key: string;
  name: string;
  description: string;
  scope: string;
  permissions: string[];
}

/** An organisation-defined `CustomRoleDefinition` (Fine-Grained Access Control): a named, additive role composed
 * from `Permission.key` strings, grantable to a user or org group like a fixed `OrgRole`/`ProjectRole` or a
 * module-contributed role. `scope` decides whether a grant needs a `project_id` (`"project"`), a
 * `scope_entity_id` (any other value: a module-registered entity scope key from `GET /orgs/{id}/entity-scopes`,
 * e.g. `"standard"`) or neither (`"org"`), as `ModuleRoleDefinition.scope` does. It is a `string`, not a literal
 * union, because modules register further entity scopes. */
export interface CustomRoleDefinition {
  id: string;
  organization_id: string;
  name: string;
  description: string;
  scope: string;
  created_by: string | null;
  created_at: string;
  permissions: string[];
}

/** Body for `POST /orgs/{id}/custom-roles` / `PATCH .../custom-roles/{id}`
 * — `ORG_ADMIN`-only, never delegable. `CustomRoleDefinitionUpdate`
 * is a genuine partial update: an omitted field leaves it unchanged, and
 * `permissions` (when given) replaces the role's entire permission set
 * rather than merging with it — there is no separate add/remove-one
 * endpoint. */
export interface CustomRoleDefinitionCreate {
  name: string;
  description: string;
  scope: string;
  permissions: string[];
}
export interface CustomRoleDefinitionUpdate {
  name?: string;
  description?: string;
  scope?: string;
  permissions?: string[];
}

/** One held, org-scoped `UserCustomRoleGrant`, as surfaced on
 * `OrgUser.custom_roles` — deliberately minimal (just enough to match
 * against a `CustomRoleDefinition.id`), the same "held-grant marker"
 * shape `ModuleRoleGrant` already gives module-contributed roles one tier
 * up. Limited to org-scoped (`project_id` and `scope_entity_id` both null)
 * grants — see the backend `CustomRoleGrantOut` schema's own docstring for
 * why a project-scoped or entity-scoped grant has no single row on this
 * org-wide table to attach to instead. */
export interface CustomRoleGrant {
  custom_role_id: string;
  name: string;
}

/** Body for granting/revoking a `CustomRoleDefinition` to/from a user or
 * org group — mirrors the backend
 * `CustomRoleGrantTarget` schema. Exactly one of `project_id`/
 * `scope_entity_id` is required, matching whichever scope the target role
 * declares (`"project"` or a registered entity scope respectively); neither
 * is given for an `"org"`-scoped role. */
export interface CustomRoleGrantTarget {
  project_id?: string | null;
  scope_entity_id?: string | null;
}

/** One entity of a registered module-owned entity scope as listed for a specific
 * organisation. */
export interface EntityScopeEntity {
  id: string;
  name: string;
}

/** One registered module-owned entity scope (`GET /orgs/{id}/entity-scopes`)
 * — the generalised form of the project picker built for
 * project-scoped custom-role grants: the Role Management page's scope
 * dropdown and entity picker render these generically, never hardcoding a
 * specific module's scope kind (e.g. compliance's `"standard"`), mirroring
 * how `Permission`/`ModuleRoleDefinition` are already server-derived rather
 * than client-known vocabularies. */
export interface EntityScope {
  key: string;
  label: string;
  entities: EntityScopeEntity[];
}

export interface OrgUser {
  user_id: string;
  email: string;
  display_name: string;
  /** The person's handle in this organisation, without the `@`; null while the organisation hides handles. */
  handle?: string | null;
  is_active: boolean;
  is_archived: boolean;
  roles: OrgRole[];
  display_name_locked: boolean;
  last_login_at: string | null;
  is_2fa_enabled: boolean;
  /** A service user: shown with a badge, with no sign-in and so no second factor. */
  is_service_account?: boolean;
  /** False for a service user whose only address is the generated one, which a list does not show. */
  has_deliverable_email?: boolean;
  /** What the access review flags on a service user (administrators only); empty for a person. */
  service_flags?: ServiceUserFlag[];
  /** This user's org-scoped module-contributed role grants, filtered to
   * currently-enabled modules only — a grant for
   * a since-disabled module is simply omitted, not a sign it was revoked. */
  module_roles: ModuleRoleGrant[];
  /** This user's org-scoped `CustomRoleDefinition` grants (Fine-Grained
   * Access Control) — see `CustomRoleGrant`'s own docstring for
   * why this is org-scoped only. */
  custom_roles: CustomRoleGrant[];
}

/** A search result for an email not (yet) a member of the searched org —
 * only present when `Organization.external_user_policy` allows it. */
export interface ExternalUserMatch {
  email: string;
  exists: boolean;
}

export interface OrgUserSearchResult {
  members: OrgUser[];
  external: ExternalUserMatch | null;
}

export interface OutsideDomainUser {
  user_id: string;
  email: string;
  display_name: string;
}

/** Outcome of adding a project member by email — see
 * `AssignByEmailOut`'s docstring in the backend schema for what each
 * value means. */
export type AssignByEmailOutcome = "added" | "invited" | "sso_provisioned";

/** A project's outstanding (not-yet-accepted) `PendingInvite` — see
 * `PendingInviteOut`'s docstring in the backend schema. Standard
 * (non-SSO) invite flow only (docs/decisions.md); `status` is
 * computed server-side from `expires_at`, not stored. */
export type PendingInviteStatus = "pending" | "expired";
export const PENDING_INVITE_STATUS_LABEL: Record<PendingInviteStatus, string> = {
  pending: "Pending",
  expired: "Expired",
};

export interface PendingInvite {
  id: string;
  email: string;
  role: ProjectRole;
  status: PendingInviteStatus;
  created_at: string;
  expires_at: string;
}

/** An organisation's outstanding (not-yet-accepted) org-only `PendingInvite`
 * — see `OrgPendingInviteOut`'s docstring in the backend schema. The
 * org-level counterpart to `PendingInvite` above : `GET /orgs/{id}/pending-invites` only ever returns `project_id
 * IS NULL` rows, and unlike the project-level shape this carries
 * `invited_by_display_name` (surfaced in Org Admin's merged Users table). */
export interface OrgPendingInvite {
  id: string;
  email: string;
  status: PendingInviteStatus;
  created_at: string;
  expires_at: string;
  invited_by_display_name: string;
}

export interface SystemUser {
  user_id: string;
  email: string;
  display_name: string;
  is_active: boolean;
  is_banned: boolean;
  last_login_at: string | null;
  is_2fa_enabled: boolean;
  created_at: string;
  is_server_admin: boolean;
  /** Server roles granted by row (never `server_admin`, which is `is_server_admin`). */
  server_roles: GrantableServerRole[];
  has_org_membership: boolean;
  organization_count: number;
  organization_names: string[];
  group_names: string[];
  /** A service user: never a person, and never able to sign in. */
  is_service_account?: boolean;
}

export interface OrgGroup {
  id: string;
  name: string;
  member_user_ids: string[];
  member_org_group_ids: string[];
  idp_synced_group_name: string | null;
  /** Only meaningful alongside `idp_synced_group_name` — a user whose IdP
   * groups/roles claim matches it is granted this `OrgRole` at SSO login
   *. */
  granted_org_role: OrgRole | null;
  /** How many managers the group has (`GroupManager`), so a screen that grants it a role can say so. */
  manager_count: number;
}

/** A read-only "what does this user have access to" summary (2026-08 UX
 * audit, sixth pass: "No way to view a user's access") — see
 * `GET /orgs/{orgId}/users/{userId}/access`. */
export interface UserAccessGroupRef {
  id: string;
  name: string;
}

export interface UserAccessProject {
  project_id: string;
  project_name: string;
  roles: ProjectRole[];
  project_groups: UserAccessGroupRef[];
}

export interface UserAccess {
  org_groups: UserAccessGroupRef[];
  projects: UserAccessProject[];
}

/** Longest Project report name (the same limit as the project name). */
export const MAX_PROJECT_REPORT_NAME_LENGTH = 255;

export interface Project {
  id: string;
  organization_id: string;
  name: string;
  // Short upper-case code that qualifies this project's record codes (`ACME-REQ-001`).
  code: string;
  /** True when the organisation has locked project codes and the caller is not an organisation administrator
   * (sent when a single project is read, not on list rows). */
  code_change_locked?: boolean;
  summary: string;
  /** A short name some reports print in headers and titles instead of `name`; null when unset. */
  report_name: string | null;
  created_at: string;
  updated_at: string;
  is_archived: boolean;
  is_template: boolean;
  allow_member_change_requests: boolean;
  // Opt-in per-project requirement that
  // adding/removing a `RequirementLink` on an already-approved requirement
  // go through a change request (`ChangeRequestKind` `add_link`/
  // `remove_link`) instead of the direct endpoint. Effective value is
  // `require_change_request_for_approved_links || (org.
  // force_require_change_request_for_approved_links && !
  // exempt_from_org_link_lock)` — see `Organization`'s own field below.
  require_change_request_for_approved_links: boolean;
  // Escape hatch from an org-wide `Organization.
  // force_require_change_request_for_approved_links` — meaningless unless
  // that org policy is active.
  exempt_from_org_link_lock: boolean;
  // AI approval via MCP (docs/decisions.md) — project half of the
  // two-level opt-in gate. Both this AND `Organization.allow_ai_approvals`
  // must be true; there is no exemption/override here (unlike the pair
  // above), since this only ever narrows what's possible, never widens it.
  allow_ai_approvals: boolean;
  visibility: "only_specified" | "org_wide";
  terminology: Record<string, string>;
  status_id: string;
  // Hierarchical projects (docs/decisions.md). parent_project_id/
  // parent_project_name are both null unless the caller has effective view
  // access to the parent — a visibility-boundary redaction applied
  // server-side, not something this frontend needs to re-derive.
  parent_project_id: string | null;
  parent_project_name?: string | null;
  role_inheritance_mode: ProjectRoleInheritanceMode;
  role_inheritance_filter_role: ProjectRole | null;
  // Whether *this* project may be selected as a parent for other projects —
  // defaults to false; a project's own manager must opt in before the
  // "Parent project" picker elsewhere will offer it. Never redacted (unlike
  // parent_project_id/parent_project_name above) — it's this project's own
  // setting, not information about another project.
  can_be_parent: boolean;
}

/** One entry in a project's ancestor chain or direct-children list — just
 * enough to render a link/label. See `Project`'s visibility-boundary note:
 * a list of these never includes a project the caller can't view. */
export interface ProjectAncestor {
  id: string;
  name: string;
}

/** One node of the project hierarchy tree (`GET /projects/tree`). A node
 * whose real parent isn't in the caller's accessible set is rendered as a
 * root, never omitted or hinting at a hidden parent. */
export interface ProjectTreeNode {
  id: string;
  name: string;
  organization_id: string;
  is_archived: boolean;
  children: ProjectTreeNode[];
}

/** One entry in a project's member-source list (the source -> receiving RBAC mechanism): the other project
 * this project consumes members from, any same-organisation project. Managed entirely from the receiving side
 * (see docs/decisions.md). `mirror_mode`/`mirror_filter_role` control what is mirrored, with the vocabulary of
 * `role_inheritance_mode`/`role_inheritance_filter_role`'s forward mechanism applied in reverse. */
export interface ProjectMemberSource {
  source_project_id: string;
  source_project_name: string;
  mirror_mode: ProjectRoleInheritanceMode;
  mirror_filter_role: ProjectRole | null;
}

export const PROJECT_ROLE_INHERITANCE_MODE_LABEL: Record<ProjectRoleInheritanceMode, string> = {
  none: "None",
  mirror_all: "Mirror all roles",
  mirror_role: "Mirror one role",
  member_only: "Member only",
};

// Access provenance (decision 10, docs/decisions.md): why a user has a given effective role. One of six
// direct sources on this exact project (see the backend's `_direct_effective_project_roles_by_kind`),
// forward-inherited (role_inheritance_mode, with via_project_name/via_mode naming the ancestor hop), or
// member-source-inherited (via_project_name is omitted for member_source; see the backend's
// get_effective_project_members_with_provenance).
//
// `"direct_org_group_role"` means an org group holds this role on the
// project *directly* (its own `OrgGroupProjectRole` row) — distinct from
// `"direct_org_group"`, which means the org group is nested inside a
// `ProjectGroup` (C-U-12). Both are real mechanisms that coexist; only the
// naming is easy to confuse.
export type MemberSourceProvenanceKind =
  | "direct_role"
  | "direct_group"
  | "direct_org_group"
  | "direct_project_ref"
  | "direct_org_wide"
  | "direct_org_group_role"
  | "forward_inherited"
  | "member_source_inherited";

/** True only for `"direct_role"`: the one provenance kind that is both an individually revocable backing row
 * (`UserProjectRole`, deleted via `DELETE /{project_id}/roles/{user_id}/{role}`) and scoped to a single user's
 * row, so a toggle-off on that user's row affects only that user.
 *
 * `"direct_org_group_role"` (`OrgGroupProjectRole`, `DELETE /{project_id}/group-roles/{org_group_id}/{role}`) and
 * `"direct_group"` (`ProjectGroupRole`, `DELETE /{project_id}/groups/{group_id}/roles/{role}`) are also
 * individually revocable rows, but they belong to the *group's* grant: toggling one off from a single member's row
 * would revoke the role for every other member of the group. They are therefore excluded here. The group's own row
 * (`ProjectMembersTable`'s `kind: "group"`) does not use this predicate, since `GET /{project_id}/group-roles`
 * (`OrgGroupProjectRoleSummary` below) names the roles each group holds directly. See docs/decisions.md. */
export function isDirectRoleKind(kind: MemberSourceProvenanceKind): boolean {
  return kind === "direct_role";
}

export interface MemberSourceProvenance {
  kind: MemberSourceProvenanceKind;
  role: ProjectRole;
  via_project_id: string | null;
  via_project_name: string | null;
  via_mode: ProjectRoleInheritanceMode | null;
  /** Populated for `"direct_group"`/`"direct_org_group"`/
   * `"direct_org_group_role"`/`"direct_project_ref"` — the `ProjectGroup` (for `direct_group` and
   * `direct_project_ref`) or `OrgGroup` (for `direct_org_group`/`direct_org_group_role`) that
   * actually granted the role, so the UI can name it instead of only
   * saying "Via group". `null` for every other kind. */
  via_group_id: string | null;
  via_group_name: string | null;
  /** What requires the group's role (`services.managed_grants`). */
  required_by?: string[];
  /** False when the group holds the role only because of what requires it. */
  added_directly?: boolean;
}

export interface EffectiveMember {
  user_id: string;
  display_name: string;
  /** The person's handle in the project's organisation, without the `@`; null while handles are hidden. */
  handle?: string | null;
  email: string;
  effective_role: ProjectRole;
  /** A service user: shown with the Service badge. */
  is_service_account?: boolean;
  sources: MemberSourceProvenance[];
  /** This user's project-scoped module-contributed role grants, filtered
   * to currently-enabled modules only — same
   * "filter, don't delete" rule `OrgUser.module_roles` documents. */
  module_roles: ModuleRoleGrant[];
}

export interface MaterializeResult {
  created: { user_id: string; role: string }[];
  skipped: { user_id: string; role: string }[];
}

/** One organisation group holding at least one direct `OrgGroupProjectRole`
 * grant on a project (`GET /{project_id}/group-roles`) — the read
 * counterpart to `POST`/`DELETE /{project_id}/group-roles/...`,
 * so `ProjectMembersTable` can render this group as its own row instead of
 * only being visible through a member's `"direct_org_group_role"`
 * provenance line. `roles` aggregates every role this one group holds
 * directly on the project. */
export interface OrgGroupProjectRoleSummary {
  org_group_id: string;
  org_group_name: string;
  roles: ProjectRole[];
  /** What requires the group, the project roles it requires (which cannot be revoked) and the module and custom roles it gives. */
  required_by?: string[];
  /** False when the group's access in the project comes only from what requires it. */
  added_directly?: boolean;
  locked_roles?: ProjectRole[];
  module_roles?: ModuleRoleGrant[];
  custom_roles?: HeldCustomRole[];
}

/** Org-definable project status (C-G-XX) — seeded with Proposed/Active/
 * Abandoned/Completed per org, extensible/renamable/deletable like any
 * other definition list. See `docs/decisions.md` for why deletion requires
 * either zero usages or an explicit `reassign_to_id`. */
export interface ProjectStatusDefinition {
  id: string;
  organization_id: string;
  name: string;
  sort_order: number;
}

/** Org-definable, bidirectional requirement link type — a link is always
 * created from one requirement's point of view (the source), but must
 * render sensibly when viewed from either end, hence the separate forward/
 * reverse names (e.g. "Depends on" / "Is a dependency of"). */
export interface LinkTypeDefinition {
  id: string;
  organization_id: string;
  forward_name: string;
  reverse_name: string;
  sort_order: number;
  /** Which way the link points in a traceability chain; see `LINK_FLOW_LABEL`. */
  flow: LinkFlow;
  /** Artefact types a link of this type may start from; `null` = any. */
  allowed_source_types: string[] | null;
  /** Artefact types a link of this type may point at; `null` = any. */
  allowed_target_types: string[] | null;
  /** Fixed meaning with its own action (e.g. "Supersedes"); not offered as a general link. */
  dedicated_endpoint: boolean;
  /** Whether the type may join a project and its parent or child project; see `LINK_NESTING_SCOPE_LABEL`. */
  nesting_scope: LinkNestingScope;
  /** `null` for an organisation-wide type; the owning project's id for a project-level one. */
  project_id?: string | null;
}

/** Where a link type comes from, relative to the project looking at it: `organization` (shared by
 * every project), `project` (this project's own, editable) or `inherited` (an ancestor project's). */
export type LinkTypeScope = "organization" | "project" | "inherited";
export const LINK_TYPE_SCOPE_LABEL: Record<LinkTypeScope, string> = {
  organization: "Organisation",
  project: "This project",
  inherited: "Parent project",
};

/** A link type as one project sees it (`GET /projects/{id}/link-types`). */
export interface ProjectLinkType extends LinkTypeDefinition {
  scope: LinkTypeScope;
  owner_project_id: string | null;
  /** Only given when the viewer can already see the owning project. */
  owner_project_name: string | null;
  /** Effective: hidden for this project (by its own choice or an ancestor's). */
  hidden: boolean;
  /** This project's own choice: `true` hidden, `false` shown, `null` none. */
  hidden_here: boolean | null;
  hidden_by_inherited: boolean;
  /** Set when a same-named type takes precedence, so this one is not offered. */
  shadowed_by_scope: LinkTypeScope | null;
  shadowed_by_name: string | null;
  editable: boolean;
}

/** A project's link-type panel data; `locked` when the organisation forbids project-level changes. */
export interface ProjectLinkTypes {
  locked: boolean;
  items: ProjectLinkType[];
}

/** The types a project's pickers offer: not hidden, not shadowed. */
export function offeredLinkTypes(items: ProjectLinkType[]): ProjectLinkType[] {
  return items.filter((i) => !i.hidden && i.shadowed_by_scope === null);
}

/** The organisation's switches forbidding project-level customisation (`GET /orgs/{id}/project-customisation`). */
export interface ProjectCustomisation {
  locks: string[];
  local_link_type_count: number;
  local_link_type_project_count: number;
}

/** The link types worth offering for a new link from `sourceType` to `targetType`: not a dedicated
 * one (its own action makes those) and not one whose restriction excludes the pair. A convenience
 * for pickers only; the server enforces the rules (the rules of the two artefact types included). */
export function linkTypesFor(types: LinkTypeDefinition[], sourceType: string, targetType: string): LinkTypeDefinition[] {
  return types.filter(
    (t) =>
      !t.dedicated_endpoint &&
      (!t.allowed_source_types || t.allowed_source_types.includes(sourceType)) &&
      (!t.allowed_target_types || t.allowed_target_types.includes(targetType)),
  );
}

/** A registered artefact type with its display label (`GET /orgs/{id}/artefact-types`). */
export interface ArtefactTypeOption {
  type: string;
  label: string;
}

/** One artefact type's rule: the link types it may use, or `null` = any link type. */
export interface ArtefactLinkRule {
  artefact_type: string;
  label: string;
  link_type_ids: string[] | null;
}

/** A rule as a project resolves it: which scope it comes from (`null` = no rule, any link type),
 * and whether the project itself holds it (so it can be cleared to use the inherited one). */
export interface ProjectArtefactLinkRule extends ArtefactLinkRule {
  source: LinkTypeScope | null;
  source_project_name: string | null;
  own: boolean;
}

/** A link type assessed as the replacement when deleting one that is in use. */
export interface LinkTypeCandidate {
  id: string;
  forward_name: string;
  reverse_name: string;
  flow: LinkFlow;
  compatible: boolean;
  reason: string | null;
  flow_differs: boolean;
}

/** What depends on a link type (`GET .../link-types/{id}/usage`). */
export interface LinkTypeUsage {
  link_count: number;
  /** `null` when there are too many links to resolve their projects. */
  project_count: number | null;
  pending_change_requests: number;
  approved_requirement_links: number;
  rule_artefact_types: ArtefactTypeOption[];
  emptied_rule_artefact_types: ArtefactTypeOption[];
  is_dedicated: boolean;
  is_last: boolean;
  candidates: LinkTypeCandidate[];
  /** Links the chosen mode would move or remove (the rest are kept by copy in other projects). */
  moved_link_count: number;
  /** Other projects hold links, so they could keep the type by copy. */
  keep_available: boolean;
  keep_project_count: number | null;
  /** Projects holding links the caller cannot manage; blocks moving/removing without keeping. */
  unmanageable_project_count: number;
}

/** What a mode-based link type delete did. */
export interface LinkTypeDeleteOutcome {
  moved: number;
  merged: number;
  removed: number;
  copies_created: number;
  /** Names of copies that had to be renamed because the name was taken. */
  copies_renamed: string[];
}

/** Where the target of a link of a given type sits relative to its source, read
 * with the type's forward name: upstream = a source/origin of the source
 * ("Derives from"), downstream = depends on or follows from it ("Is
 * implemented by"), none = symmetric or not yet classified. */
export type LinkFlow = "none" | "forward_is_upstream" | "forward_is_downstream";
export const LINK_FLOW_LABEL: Record<LinkFlow, string> = {
  none: "No direction",
  forward_is_upstream: "Target is upstream",
  forward_is_downstream: "Target is downstream",
};
export const LINK_FLOW_VALUES: LinkFlow[] = ["none", "forward_is_upstream", "forward_is_downstream"];

/** Whether, and in which direction, a link type may join artefacts of a project and its parent or
 * child project: not at all (`same_project`), only with the upstream end (per the type's `flow`) in the
 * same or a parent project (`upstream_in_ancestor`, needs a direction), or either end in a parent
 * (`ancestor_either_way`). Narrowest first. */
export type LinkNestingScope = "same_project" | "upstream_in_ancestor" | "ancestor_either_way";
export const LINK_NESTING_SCOPE_LABEL: Record<LinkNestingScope, string> = {
  same_project: "Same project only",
  upstream_in_ancestor: "Upstream end may be in a parent project",
  ancestor_either_way: "Either end may be in a parent project",
};
export const LINK_NESTING_SCOPE_VALUES: LinkNestingScope[] = ["same_project", "upstream_in_ancestor", "ancestor_either_way"];

/** How many existing cross-project links a nesting-scope change would flag (`GET .../nesting-impact`). */
export interface LinkNestingImpact {
  flagged_link_count: number;
}

/** Project-scoped requirement-action type (e.g. Review, Test) — project-
 * scoped rather than org-scoped, matching `CustomFieldDefinition`, per
 * `docs/decisions.md`. */
export interface ActionTypeDefinition {
  id: string;
  project_id: string;
  name: string;
  sort_order: number;
}

/** How an import resolves a person its bundle names (`POST /projects/import/preview`). */
export type ImportedPersonResolution = "member" | "reassigned" | "me" | "stand_in";
export const IMPORTED_PERSON_RESOLUTION_LABEL: Record<ImportedPersonResolution, string> = {
  member: "Member",
  reassigned: "Reassigned",
  me: "Me",
  stand_in: "Imported person",
};
export const IMPORTED_PERSON_RESOLUTION_TONE: Record<ImportedPersonResolution, BadgeTone | undefined> = {
  member: undefined,
  reassigned: "info",
  me: "info",
  stand_in: "warning",
};

/** One of an organisation's imported people (`GET /orgs/{id}/imported-people`). */
export interface ImportedPersonRow {
  id: string;
  display_name: string;
  created_at: string;
  /** Whether any record, history entry or field still refers to them. */
  in_use: boolean;
  /** Whether the retention age has passed and nothing refers to them. */
  due_for_removal: boolean;
}

export interface ImportedPeopleList {
  retention_days: number | null;
  people: ImportedPersonRow[];
}

/** One person a bundle names and how the import would resolve them. */
export interface ImportedPerson {
  email: string;
  display_name: string;
  resolution: ImportedPersonResolution;
  member_id: string | null;
  member_name: string | null;
}

/** The importer's decisions about the people in a bundle (the import's `people` field). */
export interface ImportPeopleChoices {
  /** Per bundle email: `"me"`, `"stand_in"` or an organisation member's user id; absent means automatic. */
  mapping: Record<string, string>;
  keep_original_email: boolean;
}

export interface ProjectImportPreview {
  people: ImportedPerson[];
}

export interface ProjectImportResult {
  project: Project;
  warnings: string[];
}

export interface ProjectListItem extends Project {
  current_stage_name: string | null;
  current_stage_phase_name: string | null;
  current_stage_phase_kind: StagePhaseKind | null;
  my_roles: ProjectRole[];
  is_favorite: boolean;
  organization_name: string;
  requirement_count: number;
  is_member: true;
  // Direct children, filtered to ones the caller can view (visibility
  // boundary — see `Project`'s note). No count of hidden ones either.
  children: ProjectAncestor[];
}

/** A project row for an organisation the caller administers and holds no role in (`include_unjoined`): identity
 * only, never content. */
export interface UnjoinedProjectListItem {
  id: string;
  organization_id: string;
  organization_name: string;
  name: string;
  code: string;
  is_archived: boolean;
  is_template: boolean;
  parent_project_id: string | null;
  parent_project_name: string | null;
  is_member: false;
}

/** The subset of `ProjectListItem`'s fields `ProjectHierarchyLabels` actually
 * renders — `id`/`parent_project_id`/`parent_project_name`/`children`, no
 * more. `ProjectListItem` itself already satisfies this shape structurally
 * (`ProjectListPage`/`FavouritesPage` pass a `ProjectListItem` straight
 * through, unchanged), and `ProjectOverviewPage` builds one of these
 * directly from its single-`Project` GET response plus a `GET
 * /{id}/children` call, since it has no `ProjectListItem` (list-only
 * fields like `current_stage_name`/`my_roles`) of its own to reuse. */
export interface ProjectHierarchySummary {
  id: string;
  parent_project_id: string | null;
  parent_project_name?: string | null;
  children: ProjectAncestor[];
}

export type CustomFieldEntityKind = "requirement" | "change_request";
export type CustomFieldType = "short_text" | "long_text" | "checkbox" | "list";

export interface CustomFieldDefinition {
  id: string;
  project_id: string;
  entity_kind: CustomFieldEntityKind;
  name: string;
  field_type: CustomFieldType;
  options: string[] | null;
  required: boolean;
  sort_order: number;
}

export interface ProjectStage {
  id: string;
  project_id: string;
  name: string;
  workflow_id: string;
  workflow_name: string;
  phase_id: string;
  phase_name: string;
  phase_kind: StagePhaseKind;
  sort_order: number;
  is_current: boolean;
  approved_at: string | null;
  completed_at: string | null;
  completed_by: string | null;
  review_deadline: string | null;
  /** Who is reminded about the stage's phase schedule; null means the project managers. */
  owner: Principal | null;
  /** Whether the caller may move the stage into or out of a locked phase (a project manager). */
  can_lock?: boolean;
  /** Whether the caller manages the project; with `can_lock` alone only moves into or out of a locked phase are open. */
  can_manage?: boolean;
  /** Whether the caller may respond to the stage's open review (a review status with a deadline, and the stakeholder role). */
  can_respond_review?: boolean;
  /** The phases of the stage's workflow it cannot move to under the project's lifecycle. */
  unavailable_phases?: UnavailablePhase[];
}

/** A phase a stage or track cannot move to now, with the reason; `turned_off` when its kind is off in the project. */
export interface UnavailablePhase {
  phase_id: string;
  reason: string;
  turned_off: boolean;
}

export type StageReviewResponseChoice = "approved" | "rejected";

/** One component's standing in one stage (a component never customised shows the stage's defaults). */
export interface ComponentTrack {
  component_id: string;
  stage_id: string;
  workflow_id: string;
  workflow_name: string;
  phase_id: string;
  phase_name: string;
  phase_kind: StagePhaseKind;
  not_applicable: boolean;
  customised: boolean;
  owner: Principal | null;
  approved_at: string | null;
  completed_at: string | null;
  /** Whether the previous stage has reached a closed phase for this component; advisory only. */
  previous_closed: boolean;
  /** Whether the caller may move the track (a project manager, or its owner). */
  can_move: boolean;
  /** The phases of the track's workflow it cannot move to under the project's lifecycle. */
  unavailable_phases?: UnavailablePhase[];
}

/** The expected range (calendar dates) and actual dates (UTC instants) of one phase of a stage, or of a component's track. */
export interface PhasePlan {
  stage_id: string;
  /** Null for the stage's own phase. */
  component_id: string | null;
  phase_id: string;
  expected_from: string | null;
  expected_to: string | null;
  started_at: string | null;
  completed_at: string | null;
}

/** The project's phase schedule and the reminder lead time that applies. */
export interface PhasePlans {
  lead_days: number;
  /** The project's own lead time; null when it follows an ancestor (or the default). */
  own_lead_days: number | null;
  inherited: boolean;
  plans: PhasePlan[];
}

export type ComponentPhasesMode = "on" | "off";

/** The tier that decided a record code prefix. */
export type CodePrefixSource = "project" | "parent_project" | "organization" | "default";

/** One record type's code prefix in an organisation or a project (`GET .../code-prefixes`). */
export interface CodePrefixRow {
  artefact_type: string;
  label: string;
  /** The module that owns the type and its display name (the section heading); null for a core type. */
  module_key: string | null;
  module_name: string | null;
  default_prefix: string;
  /** The prefix this scope itself set; null when it follows the next tier. */
  own_prefix: string | null;
  /** What new records are numbered with here, and the tier that decided it. */
  prefix: string;
  source: CodePrefixSource;
  /** What the scope would use with none of its own (what clearing returns to). */
  inherited_prefix: string;
  inherited_source: CodePrefixSource;
}

/** One navigation entry with the names that apply to it (`GET .../nav-labels`); `path` is absent in the organisation view. */
export interface NavLabelItem {
  key: string;
  label: string;
  path?: string | null;
  module_key?: string | null;
  own?: string | null;
  inherited?: string | null;
  inherited_from?: "ancestor" | "organisation" | null;
  effective?: string | null;
}

/** The entries a project's navigation can show (or an organisation can name), in navigation order. */
export interface NavLabels {
  items: NavLabelItem[];
}

/** The project's component-phases switch and, when it is on, every track. */
export interface ComponentPhases {
  mode: ComponentPhasesMode;
  /** The project's own setting; null when it follows an ancestor. */
  own_mode: ComponentPhasesMode | null;
  inherited: boolean;
  tracks: ComponentTrack[];
}

export interface StageReviewResponseEntry {
  id: string;
  stage_id: string;
  user_id: string;
  response: StageReviewResponseChoice;
  comment: string | null;
  responded_at: string;
}

export interface Component {
  id: string;
  project_id: string;
  name: string;
  prefix: string;
  sort_order: number;
}

export interface Category {
  id: string;
  project_id: string;
  component_id: string;
  name: string;
  prefix: string;
  sort_order: number;
}

export interface OrgProjectSummary {
  id: string;
  name: string;
  is_archived: boolean;
  is_template: boolean;
}

/** An organisation's limit on large operations and what it is running (`GET /orgs/{id}/work-limit`). */
export interface OrgWorkLimit {
  /** The organisation's own limit; null follows the server default. */
  work_limit: number | null;
  /** No limit, whatever the server default. */
  work_limit_unlimited: boolean;
  default_work_limit: number | null;
  effective_limit: number | null;
  limit_source: "organization" | "server" | null;
  running: number;
  waiting: number;
  refused_last_day: number;
  can_edit: boolean;
}

/** `pages/OrgOverviewPage.tsx`'s stats header.
 * `is_full_org_total` distinguishes the two meanings the counts
 * below can have — see `OrgOverviewStatsOut`'s own backend docstring
 * (`backend/app/schemas/org.py`) for the full scoping rules. */
export interface OrgOverviewStats {
  project_count: number;
  archived_project_count: number;
  requirement_count: number;
  member_count: number;
  total_file_size_bytes: number;
  is_full_org_total: boolean;
  /** The effective storage limit in bytes; null means none. */
  storage_quota_bytes: number | null;
  /** False when the deployment-wide or the organisation's switch stops new files. */
  uploads_enabled: boolean;
  /** True when storage is at or above the warning level of the limit. */
  storage_warning: boolean;
}

export interface ProjectGroup {
  id: string;
  name: string;
  /** A group is created bare and holds zero, one or several independently revocable roles, granted/revoked via
   * `POST`/`DELETE /{project_id}/groups/{group_id}/roles`: one row per role, as `OrgGroupProjectRole` does for
   * org groups. */
  roles: ProjectRole[];
  member_user_ids: string[];
  member_org_group_ids: string[];
  /** Members defined as "the direct members of that other project" — see
   * `models.project.ProjectGroupMember.source_project_id`'s docstring. */
  member_source_project_ids: string[];
  /** The project-scoped module and custom roles the group holds, beside `roles`. */
  module_roles?: ModuleRoleGrant[];
  custom_roles?: HeldCustomRole[];
  /** What requires the group (`services.managed_grants`); while non-empty it cannot be deleted and its roles are fixed. */
  required_by?: string[];
  /** False when the group's access in the project comes only from what requires it. */
  added_directly?: boolean;
  /** How many managers the group has (`GroupManager`), so a screen that grants it a role can say so. */
  manager_count: number;
}

export interface HeldCustomRole {
  id: string;
  name: string;
}

/** A module or custom role a project group can be given (`key` is `<module key>:<role key>` or the custom role's id). */
export interface GroupRoleOption {
  kind: "module" | "custom";
  key: string;
  label: string;
}

export interface GroupRoleOptions {
  options: GroupRoleOption[];
  may_grant_custom_roles: boolean;
}

export interface StageProgress {
  stage_id: string;
  name: string;
  phase_name: string;
  phase_kind: StagePhaseKind;
  requirement_count: number;
  completed_percent: number;
}

/** One record type's count in the overview's total (largest first; types with no records are absent). */
export interface RecordTypeCount {
  type: string;
  label: string;
  count: number;
}

export interface ProjectMetrics {
  requirement_count: number;
  requirement_completed_percent: number;
  change_requests_proposed: number;
  change_requests_approved: number;
  change_requests_rejected: number;
  file_count: number;
  requirements_by_status: Record<string, number>;
  stage_progress: StageProgress[];
  /** How many projects the counts cover (1 unless the overview is widened to related projects). */
  scope_project_count: number;
  /** Every record type the caller can read, with its count; the total is their sum. */
  records_by_type: RecordTypeCount[];
  record_total: number;
}

/** A further component and category a requirement sits in, with the code of that place (`HW-IF-017`). */
export interface RequirementAlias {
  id: string;
  unique_code: string;
  component_id: string;
  category_id: string;
  is_retired: boolean;
}

export interface Requirement extends ProjectScopedRow {
  /** The phase that governs the requirement (its component's track when component phases are on, else its stage's); null when not applicable. */
  phase_name?: string | null;
  phase_kind?: StagePhaseKind | null;
  id: string;
  project_id: string;
  unique_code: string;
  name: string;
  reasoning: string;
  clarification: string;
  description: string;
  status: RequirementStatus;
  /** A user, an organisation group or a project group, resolved for display. */
  owner: Principal;
  component_id: string;
  category_id: string;
  target_stage_id: string;
  level: RequirementLevel;
  /** The requirement's type: an entry of the project's requirement type list, or null when untyped. */
  type_id: string | null;
  type_name: string | null;
  sort_order: number;
  creator_id: string;
  is_locked: boolean;
  // C-G-11 overlay marker, independent of `status` — see the note on
  // `RequirementStatus` above.
  is_completed: boolean;
  completed_at: string | null;
  completed_by: string | null;
  keywords: string[];
  /** The further places the requirement sits in, each with its own code (empty when it has none). */
  aliases?: RequirementAlias[];
  custom_fields: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  is_subscribed: boolean;
  comment_count: number;
  has_open_change_request: boolean;
  requires_approval: boolean;
  review_date: string | null;
  review_lead_days: number | null;
  /** Accountable for the scheduled review; any one member of a group may record it. */
  reviewer: Principal | null;
}

export type RequirementReviewOutcome = "met" | "failed";

export interface RequirementReview {
  id: string;
  requirement_id: string;
  reviewed_by: string;
  reviewed_at: string;
  outcome: RequirementReviewOutcome;
  comment: string | null;
}

export interface RequirementDueForReview {
  requirement_id: string;
  project_id: string;
  // Only populated by the cross-project `/me/reviews/due` listing
  // (`MyReviewsDuePage`) — its project-scoped sibling has the project in
  // context already (it's in the URL) and never sets this.
  project_name?: string | null;
  // Qualifies `unique_code` in that cross-project listing.
  project_code?: string | null;
  unique_code: string;
  name: string;
  review_date: string;
  reviewer: Principal | null;
  component_id: string;
  component_name: string;
}

export interface RequirementVersionEntry {
  version_number: number;
  name: string;
  reasoning: string;
  clarification: string;
  description: string;
  status: RequirementStatus;
  owner: Principal;
  target_stage_id: string;
  level: RequirementLevel;
  type_name: string | null;
  change_note: string;
  change_request_id: string | null;
  created_by: string;
  created_at: string;
  valid_to: string | null;
}

/**
 * A traceability link between two requirements, resolved server-side from
 * the point of view of whichever requirement `GET
 * /projects/{id}/requirements/{requirement_id}/links` was called for —
 * `direction`/`display_name`/`other_requirement_*` describe the *other*
 * end from that viewpoint, so the frontend never has to work out which
 * side it's looking from or which of `forward_name`/`reverse_name` to show.
 */
export interface RequirementLink {
  id: string;
  source_requirement_id: string;
  target_requirement_id: string;
  link_type_id: string;
  direction: "outgoing" | "incoming";
  display_name: string;
  other_requirement_id: string;
  other_requirement_unique_code: string;
  other_requirement_name: string;
}

/**
 * A required action (e.g. review, test) with its own project-scoped
 * identity (`unique_code`, like a requirement) — independent of any single
 * requirement so one action can be linked from several via
 * `RequirementActionLink` (see `routers/requirements.py`'s
 * requirement<->action linking endpoints). Never hard-deleted, only
 * withdrawn (a reason is kept with it).
 */
/** The two states of a requirement action. */
export type RequirementActionStatus = "active" | "withdrawn";
export const REQUIREMENT_ACTION_STATUS_LABEL: Record<RequirementActionStatus, string> = { active: "Active", withdrawn: "Withdrawn" };

/** A requirement an action is linked to (`GET .../actions/{id}/requirements`). */
export interface LinkedRequirement {
  id: string;
  unique_code: string;
  name: string;
}

export interface RequirementAction extends ProjectScopedRow {
  id: string;
  project_id: string;
  unique_code: string;
  action_type_id: string;
  title: string;
  description: string;
  /** The results recorded for the requirements this action serves. */
  results: ActionResult[];
  result_summary: ActionResultSummary;
  /** A user, an organisation group or a project group, resolved for display. */
  assignee: Principal | null;
  due_date: string | null;
  creator_id: string;
  /** `active` (in force) or `withdrawn` (taken out of force, with a reason). */
  status: RequirementActionStatus;
  created_at: string;
  updated_at: string;
  comment_count: number;
}

/** An action as one requirement lists it, with the link that joins them. */
export interface LinkedRequirementAction extends RequirementAction {
  link_id: string;
  /** Why the link exists when it was not authored directly (a carried-over link). */
  link_note: string | null;
  /** The action's result for this requirement, or null when none is recorded. */
  result: ActionResult | null;
}

export interface Comment {
  id: string;
  /** Null once the author's account is removed. */
  author_id: string | null;
  author_display_name: string;
  body: string;
  created_at: string;
  edited_at: string | null;
  reaction_count: number;
  reacted_by_me: boolean;
  /** The viewer may delete it: its author, or a project manager. */
  can_delete: boolean;
  attachments: FileAsset[];
}

/** Field names a MODIFY_REQUIREMENT change request may propose to change —
 * mirrors backend `CHANGEABLE_REQUIREMENT_FIELDS` (schemas/change_request.py).
 * A field not listed in `ChangeRequest.changed_fields` means "untouched",
 * not "cleared" — its `proposed_*` counterpart (if any) must be ignored. */
export const CHANGEABLE_REQUIREMENT_FIELDS = [
  "name",
  "reasoning",
  "clarification",
  "description",
  "target_stage_id",
  "level",
  "type_id",
  "review_date",
  "review_lead_days",
  "reviewer_id",
  "custom_fields",
  "attachments",
] as const;
export type ChangeableRequirementField = (typeof CHANGEABLE_REQUIREMENT_FIELDS)[number];

export const CHANGEABLE_FIELD_LABEL: Record<ChangeableRequirementField, string> = {
  name: "Name",
  reasoning: "Reasoning",
  clarification: "Clarification",
  description: "Description",
  target_stage_id: "Target version",
  level: "Level",
  type_id: "Type",
  review_date: "Review date",
  review_lead_days: "Reminder lead time",
  reviewer_id: "Assigned reviewer",
  custom_fields: "Custom fields",
  attachments: "Attachments",
};

export interface ChangeRequest extends ProjectScopedRow {
  id: string;
  project_id: string;
  unique_code: string;
  requirement_id: string | null;
  kind: ChangeRequestKind;
  status: ChangeRequestStatus;
  creator_id: string;
  proposed_name: string | null;
  proposed_reasoning: string | null;
  proposed_clarification: string | null;
  proposed_description: string | null;
  proposed_target_stage_id: string | null;
  proposed_level: RequirementLevel | null;
  proposed_type_id: string | null;
  proposed_type_name: string | null;
  reason: string;
  custom_fields: Record<string, unknown>;
  submitted_at: string | null;
  decided_at: string | null;
  decided_by: string | null;
  decision_note: string;
  created_at: string;
  updated_at: string;
  is_subscribed: boolean;
  comment_count: number;
  requires_approval: boolean;
  proposed_review_date: string | null;
  proposed_review_lead_days: number | null;
  proposed_reviewer: Principal | null;
  /** Which fields this MODIFY_REQUIREMENT change request actually proposes
   * to change — empty for NEW_REQUIREMENT change requests, which always
   * propose every field. See `CHANGEABLE_REQUIREMENT_FIELDS` above. */
  changed_fields: ChangeableRequirementField[];
  proposed_attachment_file_ids: string[];
  /** ADD_ACTION-only — either
   * `proposed_action_link_id` (link an existing action) or
   * `proposed_action_title` + `proposed_action_type_id` (create a new
   * one) is set, mutually exclusive. */
  proposed_action_link_id: string | null;
  proposed_action_title: string | null;
  proposed_action_description: string | null;
  proposed_action_type_id: string | null;
  proposed_action_assignee: Principal | null;
  proposed_action_due_date: string | null;
  /** Links this request proposes (new, modify and add-link kinds), created on
   * approval as the approver chooses. Filled on the detail read; the list view
   * carries only `proposed_link_count`. */
  proposed_links: ProposedLink[];
  proposed_link_count: number;
  /** REMOVE_LINK-only — the existing `RequirementLink` row to remove on
   * approval. */
  proposed_link_id: string | null;
  /** REMOVE_LINK only (detail read): the link to remove as the viewer reads it ("Depends on DEC-003 Title"). */
  proposed_link_label?: string | null;
}

/** One link proposed on a change request, read from the requirement's side. */
export interface ProposedLink {
  id: string;
  link_type_id: string | null;
  /** The relationship as the requirement reads it ("Depends on"); null once the link type is gone. */
  phrase: string | null;
  direction: "outgoing" | "incoming";
  other_type: string;
  other_type_label: string;
  /** Null (with the label and project) when the viewer cannot see the far end, so its identity does not leak. */
  other_id: string | null;
  /** The far end's title, or null when the viewer cannot see it. */
  other_label: string | null;
  other_project_id: string | null;
  other_project_name: string | null;
  outcome: ProposedLinkOutcome;
  outcome_reason: string | null;
}

/** A proposed link as it would merge now: `selectable` is false (with `reason`) when it cannot. */
export interface ProposedLinkPreviewRow {
  link: ProposedLink;
  selectable: boolean;
  already_linked: boolean;
  reason: string | null;
}

export interface ProposedLinkPreview {
  rows: ProposedLinkPreviewRow[];
}

export interface ChangeRequestTask {
  id: string;
  change_request_id: string;
  description: string;
  assignee: Principal | null;
  due_date: string | null;
  is_done: boolean;
  /** Whether the requesting user may mark it done: a project manager, or a member of the assignee. */
  can_mark_done: boolean;
  completed_at: string | null;
  created_by: string;
  created_at: string;
}

export type ChangeRequestVoteChoice = "approve" | "reject";

export interface ChangeRequestVote {
  id: string;
  change_request_id: string;
  user_id: string;
  vote: ChangeRequestVoteChoice;
  comment: string | null;
  voted_at: string;
}

export interface ChangeRequestVoteTally {
  votes: ChangeRequestVote[];
  approve_count: number;
  reject_count: number;
}

/** One end of a link event; the identity fields are null when the viewer cannot open the record. */
export interface LinkedRecord {
  role: "source" | "target";
  entity_type: string;
  entity_type_label: string;
  entity_id: string | null;
  label: string | null;
  project_id: string | null;
  project_name: string | null;
}

/** One event of the organisation audit log (`GET /orgs/{id}/audit-log`). */
export interface OrgAuditEntry {
  id: string;
  /** ISO 8601 UTC instant. */
  timestamp: string;
  entity_type: string;
  entity_id: string;
  action: string;
  actor_id: string | null;
  actor_display_name: string | null;
  /** The project an organisation control names, else `null`. */
  project_id: string | null;
  project_name: string | null;
  /** The name of what changed, where the event records one. */
  subject: string | null;
  /** The event's recorded values; a configuration change holds `before` and `after`. */
  detail: Record<string, unknown>;
}

/** The kind of a recorded change to a group (the History Kind filter's values). */
export type GroupHistoryCategory = "membership" | "managers" | "roles" | "settings";

/** How a change to a group came about. */
export type GroupHistorySource =
  | "manual" | "sso" | "directory" | "import" | "template" | "organisation_membership" | "system";

/** One recorded change to a group (`GET .../groups/{id}/history`, `GET /orgs/{id}/group-history`). */
export interface GroupHistoryEntry {
  id: string;
  /** ISO 8601 UTC instant. */
  timestamp: string;
  group_kind: "org_group" | "project_group";
  group_id: string;
  /** The group's name now, or the last name recorded once it has been deleted. */
  group_name: string | null;
  group_exists: boolean;
  project_id: string | null;
  project_name: string | null;
  /** `created`, `renamed`, `deleted`, `settings_changed`, `member_added`, `member_removed`, `manager_added`, `manager_changed`, `manager_removed`, `role_granted` or `role_revoked`. */
  change: string;
  category: GroupHistoryCategory;
  source: GroupHistorySource;
  /** Who made the change; `null` for provisioning or the system. */
  actor: Principal | null;
  /** The person or group a membership or manager change names. */
  member: Principal | null;
  /** The project a membership change names when the member is a source project (every member of that project is in the group); `member` is then null. */
  member_project_name: string | null;
  role_kind: string | null;
  role_key: string | null;
  role_label: string | null;
  before: unknown;
  after: unknown;
}

/** One page of a group history. */
export interface GroupHistoryPage {
  entries: GroupHistoryEntry[];
  total: number;
}

/** What the organisation audit log's filters offer. */
export interface OrgAuditFacets {
  entity_types: string[];
  actions: string[];
  total: number;
}

export interface ChangeEntry {
  timestamp: string;
  entity_type: string;
  entity_id: string;
  action: string;
  actor_id: string | null;
  actor_display_name: string | null;
  detail: Record<string, unknown> | null;
  /** How the record changed; the Event filter's value. */
  kind: ActivityKind;
  /** The record's code and title when it is of a registered type the viewer may see (requirements and change requests carry theirs in `detail`). */
  record_label: string | null;
  /** The two records a link event joins, source first (empty for any other event). */
  linked_records?: LinkedRecord[];
  /** The relationship's name ("Depends on") for a link event whose link type is known. */
  link_type_label?: string | null;
}

/** The verb phrase of a link event ("created a link") when it names both records, else `null`. A record's own
 * Activity aside (`detail.other_label`) words a generic link from that record's side instead. */
export function linkEventVerb(entry: ChangeEntry): string | null {
  if (entry.linked_records?.length !== 2 || typeof entry.detail?.other_label === "string") return null;
  if (entry.action === "deleted" || entry.action === "unlinked") return "removed a link";
  if (entry.action === "link_type_changed") return "changed the type of a link";
  return "created a link";
}

/** What a link event did, without its records ("created a link (Depends on)"): the History table's Event column, whose
 * Record column names the two records. `null` for an event that is not about a link. */
export function describeLinkEventAction(entry: ChangeEntry): string | null {
  const verb = linkEventVerb(entry);
  return verb === null ? null : `${verb}${entry.link_type_label ? ` (${entry.link_type_label})` : ""}`;
}

/** How one end of a link event reads: its label, or only its type when the viewer cannot open it; another
 * project's record is followed by that project's name when `projectId` (the project shown) differs. */
export function describeLinkedRecord(end: LinkedRecord, projectId?: string): string {
  if (end.label === null) return `${end.entity_type_label} (unavailable)`;
  const elsewhere = projectId !== undefined && end.project_id !== null && end.project_id !== projectId && end.project_name;
  return elsewhere ? `${end.label} (${end.project_name})` : end.label;
}

/** Actor + action text for one activity entry (the entity-type badge, and
 * the linked item identifier from `activityEntryLink`, are rendered
 * separately by the caller) — the one shared description used by the
 * project overview activity card, the project history page, and the
 * requirement/change-request side-panel activity list, so the three no
 * longer describe the same data three different, inconsistent ways.
 * The note or comment typed with the change is not part of the sentence;
 * `activityEntryNotes` returns it for the caller to show beneath. */
export function describeActivityEntry(entry: ChangeEntry): string {
  return `${entry.actor_display_name ?? "Someone"} ${describeActivityAction(entry)}`;
}

/** A group's membership or manager event worded as the group's own History words it ("added Alex Morgan"), or `null`
 * when the entry is another kind of event or the server named no person or group (`detail.member_label`). */
function describeGroupMemberEvent(entry: ChangeEntry): string | null {
  if (entry.entity_type !== "project_group" && entry.entity_type !== "org_group") return null;
  const label = entry.detail?.member_label;
  if (typeof label !== "string") return null;
  switch (entry.action) {
    case "member_added": return `added ${label}`;
    case "member_removed": return `removed ${label}`;
    case "manager_added": return `appointed ${label} as a manager`;
    case "manager_changed": return `changed the manager entry of ${label}`;
    case "manager_removed": return `removed ${label} as a manager`;
    default: return null;
  }
}

/** What an entry did, without who did it ("approved", `added the tag "Security"`): the Event column of the
 * project History table, and the second half of `describeActivityEntry`'s sentence, so a wording change
 * reaches the table and the record's Activity aside together. */
export function describeActivityAction(entry: ChangeEntry, projectId?: string): string {
  const linkVerb = linkEventVerb(entry);
  if (linkVerb !== null) {
    const [source, target] = entry.linked_records ?? [];
    const type = entry.link_type_label ? ` (${entry.link_type_label})` : "";
    return `${linkVerb}: ${describeLinkedRecord(source, projectId)} → ${describeLinkedRecord(target, projectId)}${type}`;
  }
  if (entry.entity_type === "artefact_link" && entry.detail && typeof entry.detail.other_label === "string") {
    if (entry.action === "link_confirmed") {
      const confirmedKind = typeof entry.detail.other_type_label === "string" ? ` (${entry.detail.other_type_label})` : "";
      return `confirmed a carried-over link with ${entry.detail.other_label}${confirmedKind}`;
    }
    const removed = entry.action === "deleted";
    const preposition = entry.detail.direction === "incoming" ? "from" : "to";
    const kind = typeof entry.detail.other_type_label === "string" ? ` (${entry.detail.other_type_label})` : "";
    return `${removed ? "removed a link" : "added a link"} ${preposition} ${entry.detail.other_label}${kind}`;
  }
  const groupChange = describeGroupMemberEvent(entry);
  if (groupChange !== null) return groupChange;
  if ((entry.action === "tagged" || entry.action === "untagged") && typeof entry.detail?.tag === "string") {
    return `${entry.action === "tagged" ? "added" : "removed"} the tag "${entry.detail.tag}"`;
  }
  if ((entry.action === "placed" || entry.action === "unplaced") && typeof entry.detail?.place === "string") {
    return `${entry.action === "placed" ? "placed this in" : "removed this from"} ${entry.detail.place}`;
  }
  if (
    ["alias_added", "alias_retired", "alias_promoted", "alias_made_independent"].includes(entry.action)
    && typeof entry.detail?.code === "string"
  ) {
    const code = entry.detail.code;
    const place = typeof entry.detail.place === "string" ? ` in ${entry.detail.place}` : "";
    const verb = {
      alias_added: "placed this in a further component with the code",
      alias_retired: "retired the code",
      alias_promoted: "made this the own code of",
      alias_made_independent: "made independent the requirement with the code",
    }[entry.action];
    return `${verb} ${code}${place}`;
  }
  if (entry.action === "steps_skipped") {
    const named = entry.detail?.skipped_labels;
    const labels = Array.isArray(named) ? named.filter((label): label is string => typeof label === "string") : [];
    if (labels.length > 0) return `skipped ${labels.length === 1 ? "the step" : "the steps"} ${labels.join(", ")}`;
  }
  const action = activityActionLabel(entry.action);
  // AI approval via MCP (docs/decisions.md): every approval/decision/
  // completion performed through the MCP server carries `detail.via ===
  // "mcp"` — surfaced here so it's visible on every one of this function's
  // callers (ActivityPanel, ProjectHistoryPage, requirement/CR Activity
  // tabs) without each needing its own change.
  const viaMcp = entry.detail?.via === "mcp" ? " (via MCP)" : "";
  return `${action}${viaMcp}`;
}

/**
 * The text a person typed with a change, for an activity entry: the comment given at a workflow step
 * (`detail.comment`, written by every module's transition and by a change request's decision) and the
 * note given with an edit (`detail.change_note`). Returned in that order, each once, empty ones left out.
 * Older change request decisions stored their comment as `detail.note`; it is read for those entries only.
 * The text is user input: render it as text, never as HTML.
 */
export function activityEntryNotes(entry: ChangeEntry): string[] {
  const detail = entry.detail;
  if (!detail) return [];
  const legacyDecisionNote = entry.entity_type === "change_request" && (entry.action === "approved" || entry.action === "rejected")
    ? detail.note
    : undefined;
  const skipReason = entry.action === "steps_skipped" ? detail.reason : undefined;
  const candidates = [detail.comment, legacyDecisionNote, detail.change_note, skipReason];
  const notes: string[] = [];
  for (const candidate of candidates) {
    if (typeof candidate !== "string") continue;
    const text = candidate.trim();
    if (text !== "" && !notes.includes(text)) notes.push(text);
  }
  return notes;
}

/**
 * The item an activity entry is about, as a link + always-present label —
 * `services/changes.py::get_project_changes` resolves `detail.unique_code`/
 * `detail.name` (requirement) and `detail.proposed_name` (change request)
 * for every entry of that entity type, from current state, regardless of
 * which of the three underlying sources produced the entry, so this is
 * never missing for those two types. `null` for entity types with no
 * per-item page to link to (project structure/role/group events, ...).
 */
export function activityEntryLink(entry: ChangeEntry, projectId: string): { to: string; label: string } | null {
  const detail = entry.detail;
  if (entry.entity_type === "requirement") {
    const code = detail && typeof detail.unique_code === "string" ? detail.unique_code : null;
    const name = detail && typeof detail.name === "string" ? detail.name : null;
    return {
      to: `/projects/${projectId}/requirements/${entry.entity_id}`,
      label: code && name ? `${code} — ${name}` : code ?? name ?? entry.entity_id,
    };
  }
  if (entry.entity_type === "change_request") {
    const name = detail && typeof detail.proposed_name === "string" ? detail.proposed_name : null;
    return { to: `/projects/${projectId}/change-requests/${entry.entity_id}`, label: name ?? entry.entity_id };
  }
  return null;
}

export type ExternalUserPolicy = "disabled" | "org_domain_only" | "anyone";

/** The SSO group→role mapping is a per-`OrgGroup` property (`OrgGroup.granted_org_role`, alongside
 * `idp_synced_group_name`), not a setting here. */
export interface OrgAdvancedSettings {
  smtp_host: string | null;
  smtp_port: number | null;
  smtp_username: string | null;
  smtp_use_tls: boolean;
  pat_max_lifetime_days: number | null;
  /** Days a background report's file is kept; `null` uses the platform default. */
  report_output_retention_days: number | null;
  /** Default file name template for a report that sets none of its own; `null` keeps each report's built-in name. */
  report_file_name: string | null;
  /** The organisation's report look, set under Configuration (the accent colour and logo are on the Branding page). */
  report_footer_text: string | null;
  report_include_cover_page: boolean;
  report_chapters_per_component: boolean;
  /** Read-only: the platform default and ceiling for `report_output_retention_days`. */
  report_output_default_retention_days: number;
  report_output_max_retention_days: number;
  require_2fa: boolean;
  allow_self_signup: boolean;
  auto_accept_email_domain: string | null;
  external_user_policy: ExternalUserPolicy;
  allow_relaxed_child_project_creation: boolean;
  // See `Organization`'s own field of
  // the same name for the full resolution.
  force_require_change_request_for_approved_links: boolean;
  // AI approval via MCP (docs/decisions.md) — see `Organization`'s own
  // field of the same name for the full resolution.
  allow_ai_approvals: boolean;
  /** Whether a project import may keep the approval state its bundle carries (approved, decided and voted records). */
  allow_imported_approval_state: boolean;
}

/** One module's state as seen by an org admin
 * (`GET`/`PUT /orgs/{id}/modules[/{module_key}]`) — the registry's static
 * description plus this organisation's own effective entitlement/
 * enablement. `enabled` is already the *effective* value (entitled AND
 * enabled) computed server-side; a non-entitled module is still included
 * in the response rather than filtered out, so the Modules admin UI can
 * grey it out with an explanatory note instead of hiding it entirely. */
/** A module's frontend integration manifest (see backend `app.modules.registry.ModuleFrontendManifest` and
 * `docs/decisions.md`'s "Module system follow-up: Tier C (Module Federation)" entries).
 * `tier === "installed"` (Tier A): route components are compiled into this bundle, registered in
 * `src/modules/registry.ts`. `tier === "remote"` (Tier B): rendered via `<ModuleFrame>` at `frame_url`, always
 * non-null for that tier. `tier === "federated"` (Tier C): the module's `TierAModuleDefinition` is loaded at
 * runtime from `remote_entry_url`/`exposed_module` (`src/modules/federatedLoader.ts`); the backend's
 * `get_frontend_manifest` guarantees this tier only for a module found through the third-party pipeline. */
/** One of a Tier A module's extra nav-rail entries beyond its manifest's own
 * primary `nav_label`/`nav_path` pair (`ModuleFrontendManifest.
 * additional_nav_entries` below) — wire shape of the backend's `app.modules.
 * registry.ModuleNavEntry`. Named `ManifestNavEntry`, not `ModuleNavEntry`,
 * to avoid colliding with this file's own pre-existing `ModuleNavEntry`
 * interface below (a different concept: "one currently-enabled module", as
 * returned by `GET /projects/{id}/enabled-modules`). */
/** The page group a navigation entry belongs to (backend `app.modules.registry.NavGroup`): entries that share a `key`
 * are one rail entry labelled `label`, and their pages share a tab strip in `order`. */
export interface ManifestNavGroup {
  key: string;
  label: string;
  order: number;
}

export interface ManifestNavEntry {
  nav_label: string;
  nav_path: string;
  /** Icon name resolved by `modules/navIcons.ts`'s `resolveNavIcon` — see
   * that file's own docstring. Optional for the same "old fixtures predate
   * the field" reason as `additional_nav_entries` below; `resolveNavIcon`
   * falls back to a generic icon when absent. */
  nav_icon?: string;
  /** Key of the module sub-component this entry leads to; the entry is hidden while that
   * sub-component is in `ModuleNavEntry.disabled_sub_components`. `null`/absent: the whole module. */
  sub_component?: string | null;
  /** For one page serving several sub-components: the entry is hidden only while every key listed
   * here is disabled. Absent/empty: no such condition. */
  sub_components_any?: string[];
  /** The page group the entry belongs to; absent or `null` for an entry of its own. */
  group?: ManifestNavGroup | null;
}

export interface ModuleFrontendManifest {
  tier: "installed" | "remote" | "federated";
  nav_label: string;
  nav_path: string;
  frame_url: string | null;
  remote_entry_url: string | null;
  exposed_module: string | null;
  /** Zero or more further nav-rail entries beyond this manifest's own
   * primary `nav_label`/`nav_path` pair (module system follow-up, Context & Strategy) — see backend `app.
   * modules.registry.ModuleFrontendManifest.additional_nav_entries`'s own
   * docstring for the full rationale. Tier A ("installed") only; always
   * empty for Tier B/C. Optional (rather than required) purely so existing
   * hand-written fixtures in this codebase's own `.stories.tsx`/test files
   * that predate this field don't all need updating — the real API always
   * sends it (defaulted `[]` server-side). `Layout.tsx` reads it as
   * `manifest.additional_nav_entries ?? []`. */
  additional_nav_entries?: ManifestNavEntry[];
  /** This manifest's own primary nav-rail entry's icon — see `ManifestNavEntry.
   * nav_icon`'s own docstring. */
  nav_icon?: string;
  /** `ManifestNavEntry.sub_component` for this manifest's own primary entry. */
  nav_sub_component?: string | null;
  /** `ManifestNavEntry.sub_components_any` for this manifest's own primary entry. */
  nav_sub_components_any?: string[];
  /** `ManifestNavEntry.group` for this manifest's own primary entry. */
  nav_group?: ManifestNavGroup | null;
}

/** `enabled` is the hard floor: `false` means no project of this organisation may use this module, and no
 * project override is possible in either direction. `default_project_enabled` is an independent tier, meaningful
 * only when `enabled` is `true`: whether a project gets this module on or off by default, absent an override of
 * its own; a project's override may diverge from it in either direction. */
export interface OrgModule {
  module_key: string;
  name: string;
  description: string;
  version: string;
  implemented: boolean;
  entitled: boolean;
  enabled: boolean;
  default_project_enabled: boolean;
  default_enabled: boolean;
  frontend_manifest: ModuleFrontendManifest | null;
}

export const MODULE_ENTITLEMENT_POLICY_LABEL: Record<ModuleEntitlementPolicy, string> = {
  open: "Open — every organisation may use every module",
  closed: "Closed — only organisations granted a module may use it",
};

/** A sensitivity tag a record-table column can carry (`RECORD_SENSITIVITY_TAGS` on the backend). */
export type RecordSensitivityTag = "personal" | "contact" | "free_text_people";

export const RECORD_SENSITIVITY_TAG_LABEL: Record<RecordSensitivityTag, string> = {
  personal: "Names and identifiers",
  contact: "Contact details",
  free_text_people: "Free text that can quote people",
};

/** One tag's server default — `GET/PUT /system/record-sensitivity-policy[/{tag}]`. */
export interface ServerRecordSensitivity {
  tag: RecordSensitivityTag;
  allowed: boolean;
}

/** One tag as an organisation sees it — `GET/PUT /orgs/{id}/record-sensitivity-policy[/{tag}]`.
 * `override` is `null` while the organisation follows the server default. */
export interface OrgRecordSensitivity {
  tag: RecordSensitivityTag;
  server_allowed: boolean;
  override: boolean | null;
  effective: boolean;
}

/** One module's server-wide default — `GET/PUT /system/module-defaults[/{module_key}]`. A
 * fresh install has every module available (`org_enabled` and `project_default_enabled` both
 * true); `has_override` is false while the registry's own default decides. */
export interface ServerModuleDefault {
  module_key: string;
  name: string;
  description: string;
  org_enabled: boolean;
  project_default_enabled: boolean;
  has_override: boolean;
}

/** One font family on the report fonts page — `GET /system/report-fonts`. */
export interface ReportFont {
  key: string;
  label: string;
  bundled: boolean;
  enabled: boolean;
  missing: boolean;
  word_name: string;
  generic: ReportFontGeneric;
  faces: { style: ReportFontStyle; permission: string }[];
}

/** A file the font scan did not use, with the reason. */
export interface ReportFontSkipped {
  file_name: string;
  reason: string;
}

/** `GET /system/report-fonts` and the answer to its changes and rescan. */
export interface ReportFontsPage {
  directory_configured: boolean;
  max_file_mb: number;
  families: ReportFont[];
  skipped: ReportFontSkipped[];
}

export type ReportFontGeneric = "sans-serif" | "serif" | "monospace";
export type ReportFontStyle = "regular" | "bold" | "italic" | "bolditalic";

export const REPORT_FONT_GENERIC_LABEL: Record<ReportFontGeneric, string> = {
  "sans-serif": "Sans-serif",
  serif: "Serif",
  monospace: "Monospace",
};

export const REPORT_FONT_STYLE_LABEL: Record<ReportFontStyle, string> = {
  regular: "Regular",
  bold: "Bold",
  italic: "Italic",
  bolditalic: "Bold italic",
};

/** Which tier decides whether a module is enabled for an organisation. */
export type ModuleEnabledSource = "organization" | "server_default" | "registry";

export const MODULE_ENABLED_SOURCE_LABEL: Record<ModuleEnabledSource, string> = {
  organization: "set by the organisation",
  server_default: "server default",
  registry: "built-in default",
};

/** One module as a server administrator sees it for one organisation —
 * `GET/PUT /system/orgs/{id}/module-entitlements[/{module_key}]`. */
export interface OrgModuleEntitlement {
  module_key: string;
  name: string;
  entitled: boolean;
  has_override: boolean;
  default_policy_used: boolean;
  enabled: boolean;
  default_project_enabled: boolean;
  enabled_source: ModuleEnabledSource;
}

/** The result of applying the server defaults to every organisation. */
export interface ApplyServerModuleDefaultsResult {
  organizations_changed: number;
  rows_written: number;
}

/** One sub-component a module declares, with this organisation's own
 * levers for it — `GET/PUT /orgs/{id}/modules/{module_key}/subcomponents
 * [/{subcomponent_key}]`. Same two levers as `OrgModule`: `enabled` (hard
 * floor) and `default_project_enabled` (copied into new projects);
 * `default_enabled` is the registry's own default. */
export interface OrgModuleSubComponent {
  module_key: string;
  subcomponent_key: string;
  name: string;
  default_enabled: boolean;
  enabled: boolean;
  default_project_enabled: boolean;
  has_org_override: boolean;
  /** Display names of the sub-components it requires that are not in effect for the organisation; empty when
   * nothing blocks it. While any is listed this one has no effect, and its own switch is kept. */
  blocked_by: string[];
}

/** What the caller may manage in an organisation (`GET /orgs/{id}/my-access`). */
export interface OrgAccess {
  is_org_admin: boolean;
  /** Administrative permissions held at organisation scope. */
  permissions: string[];
  module_roles: { module_key: string; role_key: string }[];
}

/** A module an organisation can use (`GET /orgs/{id}/enabled-modules`, readable by every member): its key and the
 * sub-components that are off. The lean counterpart of `OrgModule`, which only administrators read. */
export interface OrgEnabledModule {
  module_key: string;
  disabled_sub_components: string[];
}

/** An org's availability choice for a module or sub-component — the two
 * backend levers (`enabled`, `default_project_enabled`) collapsed into the
 * three states that are actually meaningful (the default does nothing
 * while `enabled` is false). */
export type ModuleAvailability = "off" | "opt_in" | "default_on";

export const MODULE_AVAILABILITY_LABEL: Record<ModuleAvailability, string> = {
  off: "Off",
  opt_in: "Available, off for new projects",
  default_on: "On for new projects",
};

/** Maps the two backend levers to a `ModuleAvailability`. */
export function toModuleAvailability(enabled: boolean, defaultProjectEnabled: boolean): ModuleAvailability {
  if (!enabled) return "off";
  return defaultProjectEnabled ? "default_on" : "opt_in";
}

/** Maps a `ModuleAvailability` back to the PUT payload's two levers. */
export function fromModuleAvailability(availability: ModuleAvailability): {
  enabled: boolean;
  default_project_enabled: boolean;
} {
  return { enabled: availability !== "off", default_project_enabled: availability === "default_on" };
}

/** One module's state as seen by one project — `GET/PUT /projects/{id}/
 * modules/{module_key}/enablement`, and `GET /projects/{id}/modules` for
 * the Project Admin Modules list. `effective_enabled` is the resolved
 * state; `org_default_enabled` is the org's default for new projects (a
 * project copies it at creation, so later changes don't affect it);
 * `org_hard_enabled` is the org's floor — when `false` nothing the project
 * sets can turn the module on. */
export interface ProjectModuleEnablement {
  module_key: string;
  name: string;
  effective_enabled: boolean;
  org_default_enabled: boolean;
  org_hard_enabled: boolean;
  has_project_override: boolean;
  project_override_enabled: boolean | null;
  /** The names of what keeps the module on in the project, so its switch cannot be turned off; empty or absent when
   * the project's own switch decides. `kept_on_label` says what the names are. */
  kept_on_by?: string[];
  kept_on_label?: string | null;
  /** The names of what asks for the module to be on without keeping it on, so switching it off leaves a requirement
   * unmet; `required_by_label` says what the names are. */
  required_by?: string[];
  required_by_label?: string | null;
}

/** One module as a new project would start, with its parts — a row of `POST /projects/creation-modules`. */
export interface ProjectCreationModule extends ProjectModuleEnablement {
  sub_components: ProjectModuleSubComponent[];
}

/** The Modules step of New project: whether the creator may choose, and the modules the organisation has on. */
export interface ProjectCreationModules {
  can_choose: boolean;
  modules: ProjectCreationModule[];
}

/** What the creator chose for one module: `enabled` (absent leaves it as it starts) and the parts they switched, by key. */
export interface ProjectCreateModuleChoice {
  enabled?: boolean;
  sub_components: Record<string, boolean>;
}

/** Who actively uses a module or part in an organisation — `GET /orgs/{id}/modules/{module_key}/use-summary`. */
export interface ModuleUse {
  project_count: number;
  kept_on_by: string[];
  kept_on_label: string | null;
  /** What asks for the module to be on in some of those projects without keeping it on. */
  required_by?: string[];
  required_by_label?: string | null;
}

/** One organisation that would lose a module it uses (the `.../preview` routes of the server module settings).
 * `project_count` is `null` unless the viewer administers the organisation. */
export interface ModuleUseLoss {
  organization_id: string;
  organization_name: string;
  module_key: string;
  module_name: string;
  project_count: number | null;
}

export interface ModuleUseLosses {
  losses: ModuleUseLoss[];
}

/** One choice of the project list's "Module in use" filter — `GET /projects/module-filter-options`. */
export interface ModuleFilterOption {
  value: string;
  label: string;
}

/** One sub-component a module declares, as seen from one project (Platform Foundations) — `GET/PUT /projects/{id}/
 * modules/{module_key}/subcomponents[/{subcomponent_key}]`. Same
 * "effective state alongside org default and this project's own override,
 * not just a flat boolean" shape as `ProjectModuleEnablement`, one level
 * down (a whole module can have several of these). */
export interface ProjectModuleSubComponent {
  module_key: string;
  subcomponent_key: string;
  name: string;
  effective_enabled: boolean;
  org_default_enabled: boolean;
  org_hard_enabled: boolean;
  has_project_override: boolean;
  project_override_enabled: boolean | null;
  /** Display names of the sub-components it requires that are not in effect in the project; empty when nothing
   * blocks it. While any is listed `effective_enabled` is false whatever its own switch says. */
  blocked_by: string[];
  /** As on `ProjectModuleEnablement`. */
  kept_on_by?: string[];
  kept_on_label?: string | null;
  required_by?: string[];
  required_by_label?: string | null;
}

/** One currently-enabled module, as returned by `GET /projects/{id}/enabled-
 * modules` — the lean, nav-facing shape, unlike
 * `OrgModule`'s org-admin bookkeeping view. */
export interface ModuleNavEntry {
  module_key: string;
  name: string;
  frontend_manifest: ModuleFrontendManifest | null;
  /** Keys of this module's sub-components that are off for the project. Optional for the same
   * "old fixtures predate the field" reason as `additional_nav_entries`. */
  disabled_sub_components?: string[];
}

/** A freshly-minted Tier B `<ModuleFrame>` token. */
export interface ModuleFrameToken {
  token: string;
  expires_in_minutes: number;
}

export interface PersonalAccessTokenOrgRef {
  id: string;
  name: string;
}

export interface PersonalAccessTokenProjectRef {
  id: string;
  name: string;
}

export interface PersonalAccessTokenCreateResult {
  id: string;
  name: string;
  token: string;
  token_prefix: string;
  allowed_organizations: PersonalAccessTokenOrgRef[];
  allowed_projects: PersonalAccessTokenProjectRef[];
  expires_at: string;
  created_at: string;
}

export interface PersonalAccessToken {
  id: string;
  name: string;
  token_prefix: string;
  allowed_organizations: PersonalAccessTokenOrgRef[];
  allowed_projects: PersonalAccessTokenProjectRef[];
  expires_at: string;
  revoked_at: string | null;
  last_used_at: string | null;
  created_at: string;
}

export interface OrgPersonalAccessToken {
  id: string;
  user_id: string;
  user_email: string;
  user_display_name: string;
  name: string;
  token_prefix: string;
  expires_at: string;
  other_org_count: number;
  last_used_at: string | null;
  created_at: string;
  /** The administrator who issued the token when it is not the owner's own (a service user's token). */
  created_by_display_name?: string | null;
  is_service_account?: boolean;
}

/** What `POST /system/credentials/force-reset` did (counts only). */
export interface ForceResetResult {
  accounts: number;
  marked: number;
  sessions_ended: number;
  tokens_revoked: number;
  two_factor_cleared: number;
  without_local_credential: number;
  emailed: number;
  email_failed: number;
}

export interface BulkRevokeResult {
  revoked_count: number;
}

export interface OrgSsoConfig {
  slug: string | null;
  sso_enabled: boolean;
  sso_only: boolean;
  oidc_issuer_url: string | null;
  oidc_client_id: string | null;
  oidc_required_group: string | null;
  oidc_allow_account_creation: boolean;
}

export interface ScimTokenStatus {
  enabled: boolean;
  token_prefix: string | null;
}

export interface ScimTokenCreated {
  token: string;
  token_prefix: string;
}

export interface MyOrgGroup {
  id: string;
  name: string;
  direct: boolean;
}

export interface MyProjectMembership {
  id: string;
  name: string;
  roles: ProjectRole[];
}

export interface MyOrgMembership {
  organization_id: string;
  organization_name: string;
  /** The caller's handle here, without the `@`; null while the organisation hides handles. */
  handle?: string | null;
  handles_enabled?: boolean;
  /** Whether the caller may change their own handle here (an administrator always may). */
  handles_self_service?: boolean;
  org_roles: OrgRole[];
  groups: MyOrgGroup[];
  projects: MyProjectMembership[];
}

export interface MyMemberships {
  organizations: MyOrgMembership[];
}

export interface OrgLoginInfo {
  name: string;
  slug: string;
  logo_file_id: string | null;
  /** The resolved band behind the logo (the organisation's, else the platform's, else the top bar colour). */
  logo_band_color_hex: string;
  /** The resolved title colour on the band. */
  logo_band_text_color_hex: string;
  /** The resolved footer position (the organisation's, else the platform's). */
  footer_position: FooterPosition;
  login_background_file_id: string | null;
  sso_enabled: boolean;
  sso_only: boolean;
}

/** The running backend's own build identity — `GET /api/v1/system/version`. */
export interface SystemVersion {
  version: string;
  git_sha: string;
  build_date: string;
}

/** Deployment settings for the app shell — `GET /api/v1/system/client-config`. */
export interface ClientConfig {
  help_enabled: boolean;
  help_url: string;
}

// --- Principals (users and groups on parity) ---------------------------------------------------
// A field that names "who" (an owner, assignee, reviewer) is a user, an organisation group or a
// project group; see backend `services/principals.py`.

export type PrincipalType = "user" | "org_group" | "project_group";

export const PRINCIPAL_TYPE_LABEL: Record<PrincipalType, string> = {
  user: "User",
  org_group: "Organisation group",
  project_group: "Project group",
};

/** What a form sends for a principal field. */
export interface PrincipalRef {
  type: PrincipalType;
  id: string;
}

/** A principal resolved for display (the server's `PrincipalOut`). */
export interface Principal extends PrincipalRef {
  label: string;
  /** Effective members of a group; null for a user. */
  member_count: number | null;
  /** False once a group was deleted but a history row still names it. */
  exists: boolean;
  /** True for an imported person (a stand-in for someone named in an import bundle). */
  imported?: boolean;
  /** True for a service user. */
  service?: boolean;
}

/** The server's answer to "what still names this group" (`GET .../groups/{id}/usage`). */
export interface PrincipalUsage {
  total: number;
  mandatory_total: number;
  items: { label: string; count: number; mandatory: boolean }[];
}

/** A principal as plain text for a dropdown option: a user's name, or a group's name with its kind. */
export function principalText(principal: Principal): string {
  return principal.type === "user" ? principal.label : `${principal.label} (${PRINCIPAL_TYPE_LABEL[principal.type]})`;
}

/** A user as a `PrincipalRef`, or null for an empty id (the shape older user-only fields use). */
export function userPrincipal(userId: string | null | undefined): PrincipalRef | null {
  return userId ? { type: "user", id: userId } : null;
}

/** The `PrincipalRef` of a resolved principal, or null when the field is empty (seeds a form from a record). */
export function principalRef(principal: Principal | null | undefined): PrincipalRef | null {
  return principal ? { type: principal.type, id: principal.id } : null;
}

// --- Group managers ------------------------------------------------------------------------------
// A user or group named to maintain a group's members (`GET/POST .../groups/{id}/managers`, backend
// `services/group_managers.py`); `may_appoint` is the right to add, change and remove managers.

/** One manager entry of a group. `handle` is set for a user while the organisation shows handles. */
export interface GroupManager {
  id: string;
  principal: Principal;
  handle: string | null;
  may_appoint: boolean;
  appointed_by: Principal | null;
  created_at: string;
}

/** One thing a group grants: a role, the project it applies in (null for an organisation role) and the parent group it comes through. */
export interface AccessLine {
  label: string;
  project_id: string | null;
  project_name: string | null;
  via: string | null;
}

/** A group's managers and what the caller may do (`GET .../groups/{id}/managers`). */
export interface GroupManagers {
  managers: GroupManager[];
  /** The group's users come from a directory and cannot be changed manually. */
  synced: boolean;
  can_change_members: boolean;
  can_appoint: boolean;
  /** What the group grants; null for a caller who neither administers nor manages the group. */
  access: AccessLine[] | null;
}

/** The kind of a group a person manages. */
export type ManagedGroupKind = "org_group" | "project_group";

/** A member of a managed group: a user, a nested organisation group or (read-only for a manager) a project's members. */
export interface ManagedGroupMember {
  type: "user" | "org_group" | "project";
  /** The user, group or project id; also the id the member removal route takes. */
  id: string;
  label: string;
  handle: string | null;
}

/** A group the caller manages, for the Groups I manage page (`GET /orgs/{id}/managed-groups`). */
export interface ManagedGroup {
  kind: ManagedGroupKind;
  id: string;
  name: string;
  organization_id: string;
  project_id: string | null;
  project_name: string | null;
  synced: boolean;
  can_appoint: boolean;
  manager_count: number;
  members: ManagedGroupMember[];
  managers: GroupManager[];
  access: AccessLine[];
}

/**
 * The record's own resolved view of a picked value while it is still the saved one, so `PrincipalPicker`
 * shows a group's name and member count without listing it; undefined once the value differs.
 */
export function savedPrincipalDisplay(value: PrincipalRef | null, saved: Principal | null | undefined): Principal | undefined {
  return saved && value && value.type === saved.type && value.id === saved.id ? saved : undefined;
}

/** How prominently an announcement is shown. */
export type AnnouncementSeverity = "information" | "warning" | "critical";
export const ANNOUNCEMENT_SEVERITY_LABEL: Record<AnnouncementSeverity, string> = {
  information: "Information",
  warning: "Warning",
  critical: "Critical",
};
export const ANNOUNCEMENT_SEVERITIES = Object.keys(ANNOUNCEMENT_SEVERITY_LABEL) as AnnouncementSeverity[];

/** Where an announcement stands in its window, resolved by the server. */
export type AnnouncementStatus = "scheduled" | "active" | "ended";
export const ANNOUNCEMENT_STATUS_LABEL: Record<AnnouncementStatus, string> = {
  scheduled: "Scheduled",
  active: "Active",
  ended: "Ended",
};
export const ANNOUNCEMENT_STATUS_TONE: Record<AnnouncementStatus, BadgeTone> = {
  scheduled: "info",
  active: "accent",
  ended: "muted",
};

/** An announcement as its administrators see it (`organization_id` null means platform-wide). */
export interface Announcement {
  id: string;
  organization_id: string | null;
  title: string;
  body: string;
  severity: AnnouncementSeverity;
  starts_at: string | null;
  ends_at: string | null;
  show_on_login: boolean;
  dismissible: boolean;
  status: AnnouncementStatus;
  notified_at: string | null;
  notified_count: number | null;
  created_at: string;
  updated_at: string;
}

/** The fields an administrator sets; the instants are UTC ISO 8601. */
export interface AnnouncementWrite {
  title: string;
  body: string;
  severity: AnnouncementSeverity;
  starts_at: string | null;
  ends_at: string | null;
  show_on_login: boolean;
  dismissible: boolean;
}

/** An active announcement as a reader (login page or banner) sees it. */
export interface AnnouncementNotice {
  id: string;
  title: string;
  body: string;
  severity: AnnouncementSeverity;
  scope: "server" | "organisation";
  /** False when the banner offers no close control for it. */
  dismissible: boolean;
}

// --- Policies (`backend/app/routers/policies.py`) -----------------------------------------------

/** A node of a policy body: the limited rich-text vocabulary the server validates (`services/policy_body.py`). */
export interface PolicyNode {
  type: string;
  attrs?: Record<string, unknown>;
  content?: PolicyNode[];
  text?: string;
  marks?: { type: string; attrs?: { href?: string } }[];
}

/** A policy body: a document node holding blocks. */
export interface PolicyBody {
  type: "doc";
  content: PolicyNode[];
}

export type PolicyState = "draft" | "published";
export const POLICY_STATE_LABEL: Record<PolicyState, string> = { draft: "Not published", published: "Published" };
export const POLICY_STATE_TONE: Record<PolicyState, BadgeTone> = { draft: "muted", published: "accent" };

/** Built-in server policy slots: their titles are fixed. */
export type PolicySlot = "privacy" | "data";

/** One row of the administration list; a built-in slot not yet written has a null `id`. */
export interface PolicySummary {
  id: string | null;
  key: PolicySlot | null;
  title: string;
  state: PolicyState;
  effective_from: string | null;
  current_version: number;
  has_unpublished_changes: boolean;
  updated_at: string | null;
  /** Whether each person the policy applies to must accept its current version. */
  requires_acknowledgement: boolean;
}

export interface PolicyVersion {
  version: number;
  title: string;
  effective_from: string | null;
  published_at: string;
  change_note: string;
}

/** What one stage holds and whether deleting it would be refused (`GET /projects/{id}/stages/{stage_id}/usage`). */
export interface StagePreview {
  stage_id: string;
  requirements: number;
  change_request_proposals: number;
  component_tracks: number;
  status_schedule_rows: number;
  baselines: number;
  can_delete: boolean;
  delete_blocked_reason: string | null;
}

/** One published version with its text (`GET .../policies/{id}/versions/{version}`). */
export interface PolicyVersionBody extends PolicyVersion {
  body: PolicyBody;
}

/** A policy with its working copy and version history, as administrators see it. */
export interface Policy extends PolicySummary {
  id: string;
  body: PolicyBody;
  versions: PolicyVersion[];
}

/** The fields an administrator sets (`key` only when creating a built-in slot). */
export interface PolicyWrite {
  key?: PolicySlot | null;
  title: string;
  body: PolicyBody;
  effective_from: string | null;
  /** Omitted on replace: unchanged. */
  requires_acknowledgement?: boolean;
}

/** The fields an organisation administrator sets: the audience too (empty: every member; omitted on replace: unchanged). */
export interface OrgPolicyWrite extends PolicyWrite {
  audience?: PrincipalRef[];
}

/** A row of the organisation's policy list, with who it is limited to. */
export interface OrgPolicySummary extends PolicySummary {
  audience: Principal[];
}

/** An organisation policy with its working copy, audience and version history. */
export interface OrgPolicy extends Policy {
  audience: Principal[];
}

/** An organisation's policy settings; `starter_titles` are the suggestions the add dialog offers. */
export interface OrgPolicySettings {
  allow_links: boolean;
  starter_titles: string[];
}

/** A published organisation policy in a member's list. */
export interface MemberPolicySummary {
  id: string;
  organization_id: string;
  organization_name: string;
  title: string;
  effective_from: string | null;
  version: number;
  published_at: string;
  /** Whether the caller must accept this policy, and whether they have accepted this version. */
  requires_acknowledgement: boolean;
  acknowledged: boolean;
}

export interface MemberPolicy extends MemberPolicySummary {
  body: PolicyBody;
}

/** A published policy in the public list. */
export interface PublicPolicySummary {
  id: string;
  key: PolicySlot | null;
  title: string;
  effective_from: string | null;
  version: number;
  published_at: string;
}

export interface PublicPolicy extends PublicPolicySummary {
  body: PolicyBody;
}

/** A required policy the caller has not accepted, with the text to read; `organization_id` is null for a server policy. */
export interface PendingPolicy {
  id: string;
  organization_id: string | null;
  organization_name: string | null;
  title: string;
  effective_from: string | null;
  version: number;
  published_at: string;
  body: PolicyBody;
}

/** One person in a policy's acceptance status. */
export interface PolicyAcceptanceRow {
  user_id: string;
  display_name: string;
  email: string;
  accepted_version: number | null;
  accepted_at: string | null;
  /** Whether the accepted version is the policy's current one. */
  current: boolean;
}

/** Who has and has not accepted a policy's current version. */
export interface PolicyAcceptanceStatus {
  policy_id: string;
  title: string;
  version: number;
  requires_acknowledgement: boolean;
  required: number;
  accepted: number;
  truncated: boolean;
  people: PolicyAcceptanceRow[];
  /** Service users the policy does not apply to (they cannot accept one); not counted above. */
  not_applicable?: { user_id: string; display_name: string }[];
}

/** The code the server returns with a refusal of a change while a required policy is unaccepted. */
export const POLICY_ACCEPTANCE_REQUIRED_CODE = "policy_acknowledgement_required";

// --- Project overview widgets (`backend/app/services/overview_widgets.py`) --------------------------

/** The project scopes an overview or a widget reads in (`api/projectScope.ts` has the same type). */
export type OverviewScope = "this" | "parents" | "children" | "both";

/** One widget of an overview layout; `config` is the settings of its `type`. */
export interface OverviewWidget {
  id: string;
  /** `metric_tile`, `gauge`, `status_chart`, `stage_progress`, `record_totals`, `activity`, `text` or `<module key>:<key>`. */
  type: string;
  title: string | null;
  /** Columns of the 12-column grid, 1 to 12. */
  width: number;
  /** Rows, 1 to 12; a minimum, because a row grows with its content. */
  height: number;
  /** The widget's own scope, or `null` to follow the overview's. */
  scope: OverviewScope | null;
  visible: boolean;
  config: Record<string, unknown>;
}

/** Where the layout in force comes from. */
export type OverviewLayoutSource = "own" | "ancestor" | "organisation" | "default";

/** The part of a layout the editor changes and the server stores. */
export interface OverviewLayoutBody {
  scope: OverviewScope;
  widgets: OverviewWidget[];
}

export interface OverviewLayout extends OverviewLayoutBody {
  source: OverviewLayoutSource;
  /** Where the layout would come from without the project's own (project view only). */
  inherited_source: OverviewLayoutSource | null;
  /** Whether the caller may change the layout (the server's own check). */
  can_customise: boolean;
}

/** One page of an organisation's overview dashboards. */
export interface OrgDashboard {
  /** The page id, or `overview` for the built-in first page (stored or not). */
  id: string;
  name: string;
  /** True for the built-in Overview page, which cannot be renamed or deleted. */
  is_default: boolean;
  /** True when the page is limited to its viewers. */
  restricted: boolean;
  /** Who the page is limited to; sent to an organisation administrator only. */
  viewers: Principal[];
  can_manage: boolean;
}

/** A dashboard page with the layout in force. */
export interface OrgDashboardLayout {
  dashboard: OrgDashboard;
  scope: OverviewScope;
  widgets: OverviewWidget[];
  /** True while the page shows the built-in layout (nothing stored for it). */
  built_in: boolean;
}

export interface OverviewWidgetTypeInfo {
  key: string;
  label: string;
  description: string;
  module_key: string | null;
  /** Columns (of 12) and rows a new widget of this type starts with. */
  width: number;
  height: number;
}

export interface OverviewMetricInfo {
  key: string;
  label: string;
  unit: "count" | "percent";
  scalar: boolean;
  breakdown: boolean;
  params: string[];
  module_key: string | null;
}

export interface OverviewRecordTypeOption {
  type: string;
  label: string;
  filter_params: string[];
}

/** What the widget editor offers for a project or an organisation. */
export interface OverviewCatalogue {
  widget_types: OverviewWidgetTypeInfo[];
  metrics: OverviewMetricInfo[];
  record_types: OverviewRecordTypeOption[];
  max_widgets: number;
}

export interface OverviewMetricSpec {
  id: string;
  metric: string;
  params: Record<string, unknown>;
  scope: OverviewScope;
}

export interface OverviewBreakdownRow {
  key: string;
  label: string;
  value: number;
  detail: string | null;
}

/** One figure's outcome; only `ok` carries data. `unavailable` means the caller may not read it here (never zero). */
export interface OverviewMetricResult {
  state: "ok" | "unavailable" | "timeout" | "error";
  unit: "count" | "percent" | "bytes" | null;
  label: string | null;
  /** How many projects the figure covers (1 unless its scope was widened). */
  projects: number;
  value: number | null;
  breakdown: OverviewBreakdownRow[] | null;
}

export interface OverviewMetricsResponse {
  results: Record<string, OverviewMetricResult>;
}

/** The signed-in person's server-tier access (`GET /system/access`): which server sections they may use. */
export interface ServerAccess {
  roles: ServerRole[];
  can_view_organizations: boolean;
  can_create_organizations: boolean;
  can_delete_organizations: boolean;
  can_manage_entitlements: boolean;
  can_administer_server: boolean;
}

/** An organisation's handle settings (`GET /orgs/{id}/handles/settings`). */
export interface HandleSettings {
  enabled: boolean;
  /** Members may change their own handle; when false only administrators can. */
  self_service: boolean;
  rule: string;
  presets: string[];
  reserved: string[];
}

/** One line of a handle rule preview or a regeneration plan. */
export interface HandlePreviewRow {
  user_id: string | null;
  display_name: string;
  current: string | null;
  proposed: string;
  /** The current handle was set manually, so regeneration leaves it unless chosen. */
  manual: boolean;
}

/** Organisation groups that share one name. */
export interface DuplicateGroupName {
  name: string;
  group_ids: string[];
}
