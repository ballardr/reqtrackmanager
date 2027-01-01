/**
 * Module: testing/storybook-helpers
 *
 * Shared fixtures and decorators for Storybook stories. Components under test
 * need the `api` REST client (frontend/src/api/client.ts), `AuthContext` and
 * `TerminologyContext`'s `ProjectContext`; this module is the one seam for all
 * three. `api`'s methods are spied directly with `spyOn` from "storybook/test"
 * in each story's `beforeEach`/`play`; this module provides only the fixture
 * data shapes and the context providers.
 */
import type { Decorator } from "@storybook/react-vite";
import { userEvent, within } from "storybook/test";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import type { EndState } from "../api/endState";
import type { ScoringScheme } from "../api/scoring";
import type { EffectiveTypeRow } from "../components/TypeVocabularyPanels";
import { AuthContext, type AuthContextValue } from "../context/AuthContextValue";
import { PolicyAcceptanceContext } from "../context/PolicyAcceptanceValue";
import { ProjectContext } from "../context/ProjectContextValue";
import { ThemeProvider } from "../context/ThemeContext";
import { StatefulAuthProvider } from "./StatefulAuthProvider";
import type {
  ActionTypeDefinition,
  Announcement,
  Category,
  ComponentPhases,
  PhasePlan,
  PhasePlans,
  MemberPolicy,
  PendingPolicy,
  Policy,
  PolicyBody,
  PolicySummary,
  ComponentTrack,
  ChangeEntry,
  ChangeRequest,
  Comment,
  Component,
  FileAsset,
  LinkTypeDefinition,
  ProjectLinkType,
  ProjectLinkTypes,
  Notification,
  Project,
  PublicPolicy,
  ProposedLink,
  ProjectFile,
  ProjectListItem,
  UnjoinedProjectListItem,
  ProjectStage,
  StageWorkflow,
  ProjectStatusDefinition,
  Requirement,
  RequirementAction,
  RequirementLink,
  User,
} from "../api/types";

let idCounter = 0;
function nextId(prefix: string): string {
  idCounter += 1;
  return `${prefix}-${idCounter}`;
}

export function buildUser(overrides: Partial<User> = {}): User {
  return {
    id: nextId("user"),
    email: "alex.morgan@example.com",
    display_name: "Alex Morgan",
    is_server_admin: false,
    is_active: true,
    landing_preference: "projects",
    theme_preference: "light",
    pronouns: null,
    avatar_file_id: null,
    display_name_locked: false,
    is_2fa_enabled: false,
    email_digest_mode: "instant",
    ui_preferences: {},
    ...overrides,
  };
}

export function buildProject(overrides: Partial<Project> = {}): Project {
  return {
    id: nextId("project"),
    organization_id: nextId("org"),
    name: "Atlas Platform",
    code: "ATLAS",
    summary: "Core platform requirements for the Atlas programme.",
    report_name: null,
    created_at: "2026-01-05T09:00:00Z",
    updated_at: "2026-03-01T14:30:00Z",
    is_archived: false,
    is_template: false,
    allow_member_change_requests: true,
    require_change_request_for_approved_links: false,
    exempt_from_org_link_lock: false,
    allow_ai_approvals: false,
    visibility: "only_specified",
    terminology: {},
    status_id: "status-1",
    parent_project_id: null,
    role_inheritance_mode: "none",
    role_inheritance_filter_role: null,
    can_be_parent: false,
    ...overrides,
  };
}

/** A two-axis-plus-confidence scoring scheme shaped like Context &
 * Strategy's `pain_point` scheme, for the generic scoring components. */
export function buildScoringScheme(overrides: Partial<ScoringScheme> = {}): ScoringScheme {
  const bands = [
    { label: "Low", min_score: 0, tone: "muted" as const },
    { label: "Medium", min_score: 0.2, tone: "info" as const },
    { label: "High", min_score: 0.4, tone: "warning" as const },
    { label: "Critical", min_score: 0.6, tone: "danger" as const },
  ];
  return {
    key: "pain_point", label: "Pain point scoring", module_key: "context_strategy",
    axes: [
      { key: "severity", label: "Severity", description: "How badly the problem affects the persona.", per_target: true, levels: [
        { id: "sev-1", name: "Cosmetic", description: "Task unaffected.", weight: 1 },
        { id: "sev-2", name: "Minor", description: null, weight: 2 },
        { id: "sev-3", name: "Moderate", description: null, weight: 3 },
        { id: "sev-4", name: "Major", description: null, weight: 4 },
        { id: "sev-5", name: "Blocker", description: "Unusable for this persona; no workaround.", weight: 5 },
      ] },
      { key: "frequency", label: "Frequency", description: null, per_target: true, levels: [
        { id: "freq-1", name: "Rare", description: null, weight: 1 },
        { id: "freq-2", name: "Occasional", description: null, weight: 2 },
        { id: "freq-3", name: "Frequent", description: null, weight: 3 },
        { id: "freq-4", name: "Constant", description: null, weight: 4 },
      ] },
      { key: "confidence", label: "Confidence", description: null, per_target: true, levels: [
        { id: "conf-1", name: "Low", description: null, weight: 0.5 },
        { id: "conf-2", name: "High", description: null, weight: 1 },
      ] },
    ],
    models: [
      { key: "sxf", label: "Severity × Frequency", axis_keys: ["severity", "frequency"], bands, bands_source: "system", cell_ratings: [], cell_ratings_source: "none" },
      { key: "sxfxc", label: "Severity × Frequency × Confidence", axis_keys: ["severity", "frequency", "confidence"], bands, bands_source: "system", cell_ratings: [], cell_ratings_source: "none" },
    ],
    system_default_model_key: "sxfxc", default_model_key: "sxfxc", default_model_source: "system",
    target_label: "persona",
    ...overrides,
  };
}

/**
 * A scheme that takes custom criteria (as the Product Feedback request scheme does): a built-in Impact axis, a
 * built-in Demand axis worked out from demand (levels carry thresholds), an organisation-defined Strategic fit axis,
 * a built-in product model, an organisation-defined weighted-sum model, and one hidden built-in model to restore.
 */
export function buildCustomCriteriaScheme(overrides: Partial<ScoringScheme> = {}): ScoringScheme {
  const bands = [
    { label: "Low", min_score: 0, tone: "muted" as const },
    { label: "High", min_score: 0.5, tone: "accent" as const },
  ];
  const levels = (prefix: string, names: string[], thresholds?: number[]) => names.map((name, i) => ({
    id: `${prefix}-${i + 1}`, name, description: null, weight: i + 1, ...(thresholds ? { threshold: thresholds[i], org_threshold: thresholds[i] } : {}),
  }));
  return {
    key: "enhancement_request", label: "Request scoring", module_key: "product_feedback",
    allow_custom_criteria: true, side_by_side_models: true,
    axes: [
      { key: "impact", label: "Impact", description: null, origin: "built_in", levels: levels("imp", ["Low", "Medium", "High"]) },
      { key: "demand", label: "Demand", description: null, origin: "built_in", derived_source: "weighted_demand", thresholds_source: "organisation", levels: levels("dem", ["None", "Some", "Lots"], [0, 3, 10]) },
      { key: "c_strategic_fit", label: "Strategic fit", description: "How well it fits the plan.", origin: "org", owner_project_id: null, levels: levels("fit", ["Weak", "Strong"]) },
    ],
    models: [
      { key: "ice", label: "ICE", axis_keys: ["impact", "demand"], combination: "product", origin: "built_in", bands, bands_source: "system", cell_ratings: [], cell_ratings_source: "none" },
      {
        key: "m_weighted_value", label: "Weighted value", axis_keys: ["impact", "c_strategic_fit"], combination: "weighted_sum", origin: "org",
        owner_project_id: null, importance: { impact: 60, c_strategic_fit: 40 }, inverted_axis_keys: [], bands, bands_source: "system", cell_ratings: [], cell_ratings_source: "none",
      },
    ],
    system_default_model_key: "ice", default_model_key: "ice", default_model_source: "system",
    enabled_model_keys: ["ice", "m_weighted_value"], enabled_models_source: "system",
    hidden_criteria: [{ kind: "model", key: "rice", label: "RICE" }],
    ...overrides,
  };
}

export function buildProjectStatus(overrides: Partial<ProjectStatusDefinition> = {}): ProjectStatusDefinition {
  return { id: nextId("status"), organization_id: "org-1", name: "Active", sort_order: 0, ...overrides };
}

export function buildLinkType(overrides: Partial<LinkTypeDefinition> = {}): LinkTypeDefinition {
  return {
    id: nextId("linktype"), organization_id: "org-1", forward_name: "Depends on",
    reverse_name: "Is a dependency of", sort_order: 0, flow: "none",
    allowed_source_types: null, allowed_target_types: null, dedicated_endpoint: false,
    nesting_scope: "ancestor_either_way", ...overrides,
  };
}

/** A link type as a project sees it: organisation-wide by default, read-only, offered. */
export function buildProjectLinkType(overrides: Partial<ProjectLinkType> = {}): ProjectLinkType {
  return {
    ...buildLinkType(), scope: "organization", owner_project_id: null, owner_project_name: null, hidden: false,
    hidden_here: null, hidden_by_inherited: false, shadowed_by_scope: null, shadowed_by_name: null, editable: false,
    ...overrides,
  };
}

/** The body of `GET /projects/{id}/link-types` for these types (all organisation-wide, offered, unlocked). */
export function projectLinkTypesPayload(types: LinkTypeDefinition[] = []): ProjectLinkTypes {
  return { locked: false, items: types.map((t) => buildProjectLinkType(t)) };
}

export function buildActionType(overrides: Partial<ActionTypeDefinition> = {}): ActionTypeDefinition {
  return { id: nextId("actiontype"), project_id: "project-1", name: "Review", sort_order: 0, ...overrides };
}

export function buildProjectListItem(overrides: Partial<ProjectListItem> = {}): ProjectListItem {
  return {
    ...buildProject(),
    current_stage_name: "Build",
    current_stage_phase_name: "Scoping",
    current_stage_phase_kind: "open",
    my_roles: ["project_manager"],
    is_favorite: false,
    organization_name: "Acme Corp",
    requirement_count: 24,
    is_member: true,
    children: [],
    ...overrides,
  };
}

/** A project row for a project the caller administers the organisation of but holds no role in. */
export function buildUnjoinedProjectListItem(overrides: Partial<UnjoinedProjectListItem> = {}): UnjoinedProjectListItem {
  return {
    id: nextId("unjoined"), organization_id: "org-1", organization_name: "Acme Corp", name: "Unjoined project",
    code: "UNJ", is_archived: false, is_template: false, parent_project_id: null, parent_project_name: null,
    is_member: false, ...overrides,
  };
}

/** The organisation's Standard workflow (phase ids `phase-scoping`, `phase-review`, ...), as a new organisation has it. */
export function buildAnnouncement(overrides: Partial<Announcement> = {}): Announcement {
  return {
    id: "announcement-1", organization_id: null, title: "Planned maintenance", body: "The service restarts at night.",
    severity: "warning", starts_at: null, ends_at: null, show_on_login: true, dismissible: true, status: "active", notified_at: null,
    notified_count: null, created_at: "2026-11-01T00:00:00Z", updated_at: "2026-11-01T00:00:00Z", ...overrides,
  };
}

/** A paragraph-only policy body. */
export function buildPolicyBody(...paragraphs: string[]): PolicyBody {
  return { type: "doc", content: paragraphs.map((text) => ({ type: "paragraph", content: [{ type: "text", text }] })) };
}

export function buildPolicySummary(overrides: Partial<PolicySummary> = {}): PolicySummary {
  return {
    id: "policy-1", key: null, title: "Acceptable use policy", state: "draft", effective_from: null, current_version: 0,
    has_unpublished_changes: true, updated_at: "2026-11-09T01:00:00Z", requires_acknowledgement: false, ...overrides,
  };
}

export function buildPolicy(overrides: Partial<Policy> = {}): Policy {
  return { ...buildPolicySummary(), id: "policy-1", body: buildPolicyBody("Use the service responsibly."), versions: [], ...overrides };
}

/** A member's view of a published organisation policy. */
export function buildMemberPolicy(overrides: Partial<MemberPolicy> = {}): MemberPolicy {
  return {
    id: "org-policy-1", organization_id: "org-1", organization_name: "Acme", title: "Access policy", effective_from: null, version: 1,
    published_at: "2026-11-09T01:00:00Z", requires_acknowledgement: false, acknowledged: false,
    body: buildPolicyBody("Request access through your manager."), ...overrides,
  };
}

/** A required policy the signed-in person has not accepted. */
export function buildPendingPolicy(overrides: Partial<PendingPolicy> = {}): PendingPolicy {
  return {
    id: "org-policy-1", organization_id: "org-1", organization_name: "Acme", title: "Confidentiality agreement", effective_from: null,
    version: 1, published_at: "2026-11-09T01:00:00Z", body: buildPolicyBody("Keep what you learn here to yourself."), ...overrides,
  };
}

export function buildPublicPolicy(overrides: Partial<PublicPolicy> = {}): PublicPolicy {
  return {
    id: "policy-1", key: null, title: "Privacy policy", effective_from: "2026-12-01", version: 2, published_at: "2026-11-09T01:00:00Z",
    body: buildPolicyBody("We keep only what the service needs."), ...overrides,
  };
}

export function buildStageWorkflow(overrides: Partial<StageWorkflow> = {}): StageWorkflow {
  return {
    id: "workflow-1", name: "Standard", scope: "organisation", sort_order: 0, in_use: true,
    used_by: { stage_names: [], stage_count: 0, track_count: 0, project_count: 0 },
    phases: [
      { id: "phase-scoping", name: "Scoping", kind: "open", sort_order: 0 },
      { id: "phase-review", name: "Review", kind: "review", sort_order: 1 },
      { id: "phase-approved", name: "Approved", kind: "locked", sort_order: 2 },
      { id: "phase-completed", name: "Completed", kind: "closed", sort_order: 3 },
      { id: "phase-archived", name: "Archived", kind: "on_hold", sort_order: 4 },
    ],
    ...overrides,
  };
}

/** One component's track in one stage, as a component that was never customised shows it (Standard workflow, Scoping). */
export function buildComponentTrack(overrides: Partial<ComponentTrack> = {}): ComponentTrack {
  return {
    component_id: "component-1", stage_id: "stage-1", workflow_id: "workflow-1", workflow_name: "Standard",
    phase_id: "phase-scoping", phase_name: "Scoping", phase_kind: "open", not_applicable: false, customised: false,
    owner: null, approved_at: null, completed_at: null, previous_closed: false, can_move: true, ...overrides,
  };
}

/** The component-phases state a project returns: the switch and, when on, its tracks. */
export function buildComponentPhases(overrides: Partial<ComponentPhases> = {}): ComponentPhases {
  return { mode: "on", own_mode: "on", inherited: false, tracks: [buildComponentTrack()], ...overrides };
}

/** One phase's schedule row (the stage's own Scoping phase, unscheduled unless overridden). */
export function buildPhasePlan(overrides: Partial<PhasePlan> = {}): PhasePlan {
  return {
    stage_id: "stage-1", component_id: null, phase_id: "phase-scoping", expected_from: null, expected_to: null,
    started_at: null, completed_at: null, ...overrides,
  };
}

/** The phase schedule a project returns: the lead time that applies and its stored plan rows. */
export function buildPhasePlans(overrides: Partial<PhasePlans> = {}): PhasePlans {
  return { lead_days: 7, own_lead_days: null, inherited: true, plans: [], ...overrides };
}

export function buildStage(overrides: Partial<ProjectStage> = {}): ProjectStage {
  return {
    id: nextId("stage"),
    project_id: "project-1",
    name: "Build",
    workflow_id: "workflow-1",
    workflow_name: "Standard",
    phase_id: "phase-scoping",
    phase_name: "Scoping",
    phase_kind: "open",
    sort_order: 0,
    is_current: true,
    approved_at: null,
    completed_at: null,
    completed_by: null,
    owner: null,
    review_deadline: null,
    ...overrides,
  };
}

export function buildComponent(overrides: Partial<Component> = {}): Component {
  return {
    id: nextId("component"),
    project_id: "project-1",
    name: "Authentication",
    prefix: "AUTH",
    sort_order: 0,
    ...overrides,
  };
}

export function buildCategory(overrides: Partial<Category> = {}): Category {
  return {
    id: nextId("category"),
    project_id: "project-1",
    component_id: "component-1",
    name: "Login",
    prefix: "LOG",
    sort_order: 0,
    ...overrides,
  };
}

/** The default requirement type list of a project (`GET .../requirement-types`): the three organisation defaults. */
export function buildRequirementTypes(): EffectiveTypeRow[] {
  return ["Business Requirement", "Stakeholder Requirement", "Project Requirement"].map((name, index) => ({
    id: `requirement-type-${index + 1}`, name, display_order: index, is_enabled: true, source: "org" as const,
  }));
}

export function buildRequirement(overrides: Partial<Requirement> = {}): Requirement {
  // `is_locked`/`requires_approval` derive from `status` by the backend's rule
  // (`LOCKED_STATUSES`/`REQUIRES_APPROVAL_STATUSES` in
  // backend/app/services/requirements.py), so a story sets only `status`; an
  // explicit override wins via the trailing `...overrides` spread.
  // C-G-11: completion (`is_completed`/`completed_at`/`completed_by`) is an
  // overlay independent of `status`; a completed fixture passes
  // `is_completed: true` explicitly.
  const status = overrides.status ?? "draft";
  return {
    id: nextId("requirement"),
    project_id: "project-1",
    unique_code: "AUTH-LOG-001",
    name: "Users can reset a forgotten password",
    reasoning: "Locked-out users need a self-service recovery path.",
    clarification: "",
    description: "A user who has forgotten their password can request a reset link by email.",
    status,
    owner: { type: "user", id: "user-1", label: "Alex Morgan", member_count: null, exists: true },
    component_id: "component-1",
    category_id: "category-1",
    target_stage_id: "stage-1",
    type_id: null,
    type_name: null,
    level: "requirement",
    sort_order: 0,
    creator_id: "user-1",
    is_locked: status === "approved",
    is_completed: false,
    completed_at: null,
    completed_by: null,
    keywords: [],
    custom_fields: {},
    created_at: "2026-01-10T09:00:00Z",
    updated_at: "2026-01-10T09:00:00Z",
    is_subscribed: false,
    comment_count: 0,
    has_open_change_request: false,
    requires_approval: status === "draft" || status === "under_review",
    review_date: null,
    review_lead_days: null,
    reviewer: null,
    ...overrides,
  };
}

export function buildRequirementLink(overrides: Partial<RequirementLink> = {}): RequirementLink {
  return {
    id: nextId("link"), source_requirement_id: "requirement-1", target_requirement_id: "requirement-2",
    link_type_id: "linktype-1", direction: "outgoing", display_name: "Depends on",
    other_requirement_id: "requirement-2", other_requirement_unique_code: "AUTH-LOG-002",
    other_requirement_name: "Users can enable two-factor authentication",
    ...overrides,
  };
}

export function buildRequirementAction(overrides: Partial<RequirementAction> = {}): RequirementAction {
  return {
    id: nextId("action"), project_id: "project-1", unique_code: "ACT-001", action_type_id: "actiontype-1",
    title: "Review password reset flow", description: "Confirm the reset link expiry window matches policy.",
    results: [], result_summary: { uses: 1, recorded: 0, passed: 0, failed: 0 },
    assignee: { type: "user", id: "user-1", label: "Alex Morgan", member_count: null, exists: true }, due_date: "2026-04-01",
    creator_id: "user-1", status: "active", created_at: "2026-01-10T09:00:00Z", updated_at: "2026-01-10T09:00:00Z",
    comment_count: 0,
    ...overrides,
  };
}

export function buildFileAsset(overrides: Partial<FileAsset> = {}): FileAsset {
  return {
    id: nextId("file"), organization_id: "org-1", filename: "spec.pdf", content_type: "application/pdf",
    size_bytes: 10240, uploaded_by: "user-1", is_org_resource: false, confidential: false, created_at: "2026-01-10T09:00:00Z",
    ...overrides,
  };
}

/** `GET /projects/{id}/files` row (ProjectFilesPage) — defaults to a
 * requirement-attachment row; pass `source: "action_attachment"` (with
 * `action_id`/`action_unique_code`/`action_title`) or `"comment_attachment"`
 * (with `comment_id`, alongside the requirement fields) to build the other
 * two origin shapes. */
export function buildProjectFile(overrides: Partial<ProjectFile> = {}): ProjectFile {
  return {
    file: buildFileAsset(),
    uploaded_by_display_name: "Alex Morgan",
    source: "requirement_attachment",
    requirement_id: "requirement-1",
    requirement_unique_code: "SW-PERF-001",
    requirement_name: "Ship the widget",
    action_id: null,
    action_unique_code: null,
    action_title: null,
    comment_id: null,
    ...overrides,
  };
}

export function buildChangeRequest(overrides: Partial<ChangeRequest> = {}): ChangeRequest {
  return {
    id: nextId("cr"),
    project_id: "project-1",
    unique_code: "CR-001",
    requirement_id: "requirement-1",
    kind: "modify_requirement",
    status: "draft",
    creator_id: "user-1",
    proposed_name: null,
    proposed_reasoning: null,
    proposed_clarification: null,
    proposed_description: null,
    proposed_target_stage_id: null,
    proposed_type_id: null,
    proposed_type_name: null,
    proposed_level: null,
    reason: "Clarify the reset link expiry window.",
    custom_fields: {},
    submitted_at: null,
    decided_at: null,
    decided_by: null,
    decision_note: "",
    created_at: "2026-02-01T09:00:00Z",
    updated_at: "2026-02-01T09:00:00Z",
    is_subscribed: false,
    comment_count: 0,
    requires_approval: true,
    proposed_review_date: null,
    proposed_review_lead_days: null,
    proposed_reviewer: null,
    changed_fields: [],
    proposed_attachment_file_ids: [],
    proposed_action_link_id: null,
    proposed_action_title: null,
    proposed_action_description: null,
    proposed_action_type_id: null,
    proposed_action_assignee: null,
    proposed_action_due_date: null,
    proposed_links: [],
    proposed_link_count: 0,
    proposed_link_id: null,
    ...overrides,
  };
}

export function buildProposedLink(overrides: Partial<ProposedLink> = {}): ProposedLink {
  return {
    id: nextId("proposed-link"),
    link_type_id: "lt1",
    phrase: "Depends on",
    direction: "outgoing",
    other_type: "requirement",
    other_type_label: "Requirement",
    other_id: "requirement-2",
    other_label: "AUTH-002 — Passwords expire after 90 days",
    other_project_id: null,
    other_project_name: null,
    outcome: "pending",
    outcome_reason: null,
    ...overrides,
  };
}

export function buildComment(overrides: Partial<Comment> = {}): Comment {
  return {
    id: nextId("comment"),
    author_id: "user-1",
    author_display_name: "Alex Morgan",
    body: "Looks good to me.",
    created_at: "2026-02-02T10:00:00Z",
    edited_at: null,
    reaction_count: 0,
    reacted_by_me: false,
    can_delete: false,
    attachments: [],
    ...overrides,
  };
}

export function buildNotification(overrides: Partial<Notification> = {}): Notification {
  return {
    id: nextId("notification"),
    type: "comment_added",
    title: "New comment",
    body: "Alex Morgan commented on AUTH-LOG-001",
    project_id: "project-1",
    organization_id: null,
    entity_type: "requirement",
    entity_id: "requirement-1",
    created_at: "2026-02-02T10:00:00Z",
    read_at: null,
    target_kinds: ["record"],
    ...overrides,
  };
}

export function buildChangeEntry(overrides: Partial<ChangeEntry> = {}): ChangeEntry {
  return {
    timestamp: "2026-02-02T10:00:00Z",
    entity_type: "requirement",
    entity_id: "requirement-1",
    action: "updated",
    actor_id: "user-1",
    actor_display_name: "Alex Morgan",
    detail: null,
    kind: "edited",
    record_label: null,
    ...overrides,
  };
}

/** Wraps a story in `PolicyAcceptanceContext` with the policies the signed-in person must still accept. */
export function withPolicyAcceptance(pending: PendingPolicy[], reload: () => Promise<void> = async () => undefined): Decorator {
  return (Story) => (
    <PolicyAcceptanceContext.Provider value={{ pending, reload }}>
      <Story />
    </PolicyAcceptanceContext.Provider>
  );
}

/** Wraps a story in `AuthContext` with a fixture (or logged-out) user —
 * `null` matches `AuthProvider`'s own "not logged in" state. Action
 * functions default to throwing so an unmocked call fails loudly in a
 * story's `play` function rather than silently resolving `undefined`. */
export function withAuth(user: User | null, overrides: Partial<AuthContextValue> = {}): Decorator {
  const value: AuthContextValue = {
    user,
    loading: false,
    login: async () => {
      throw new Error("login() was not mocked for this story");
    },
    signup: async () => {
      throw new Error("signup() was not mocked for this story");
    },
    verify2fa: async () => {
      throw new Error("verify2fa() was not mocked for this story");
    },
    logout: () => {},
    refreshUser: async () => {},
    setUiPreference: () => {},
    setUiPreferences: async () => {},
    ...overrides,
  };
  return (Story) => (
    <AuthContext.Provider value={value}>
      <Story />
    </AuthContext.Provider>
  );
}

/**
 * Like `withAuth`, but with a stateful `setUiPreference`, for stories that
 * exercise a `useUiPreference`-backed control (view-mode toggles, collapsible
 * sections, the nav rail's collapse button) and assert the UI changes. The
 * `setUiPreference` of `withAuth` is a no-op.
 */
export function withStatefulAuth(initialUser: User, overrides: Partial<AuthContextValue> = {}): Decorator {
  return (Story) => (
    <StatefulAuthProvider initialUser={initialUser} overrides={overrides}>
      <Story />
    </StatefulAuthProvider>
  );
}

/**
 * Wraps a story of an editor that keeps a browser draft in a signed-in user with the given Auto-save choice. Pair it with
 * `clearEditorDrafts` in the story file's `beforeEach` so a draft left by one story is not restored in the next.
 */
export function withEditorChoices(autosave: boolean): Decorator {
  return withStatefulAuth(buildUser({ id: "user-1", ui_preferences: { "editor-autosave": autosave } }));
}

/**
 * Wraps a story in a project with a code, so record codes are shown by the record code rule.
 *
 * @param projectCode The project's code.
 * @param enforced Whether its organisation shows the project code everywhere.
 */
export function withProjectCode(projectCode: string, enforced = false): Decorator {
  return (Story) => (
    <ProjectContext.Provider value={{ terminology: {}, projectCode, enforceCodeEverywhere: enforced }}>
      <Story />
    </ProjectContext.Provider>
  );
}

/** Wraps a story in `TerminologyContext`'s `ProjectContext` with fixed term
 * overrides, bypassing the real per-project fetch effect. */
export function withTerminology(terminology: Record<string, string> = {}): Decorator {
  return (Story) => (
    <ProjectContext.Provider value={{ terminology }}>
      <Story />
    </ProjectContext.Provider>
  );
}

/**
 * Wraps a story in a `MemoryRouter`, starting at `initialPath`. Pass
 * `routePath` (e.g. `/projects/:projectId/requirements/:requirementId`)
 * for pages that read `useParams` — defaults to a catch-all for pages that
 * only need `useNavigate`/`<Link>` to work, not real param extraction.
 * Any other address, where a page navigates on leaving, shows nothing.
 */
export function withRouter(initialPath: string, routePath = "*"): Decorator {
  return (Story) => (
    <MemoryRouter initialEntries={[initialPath]}>
      <Routes>
        <Route path={routePath} element={<Story />} />
        {routePath !== "*" && <Route path="*" element={<></>} />}
      </Routes>
    </MemoryRouter>
  );
}

/** Marks a story whose play function asserts a toast after a mutation. The real `ToastProvider` comes
 * from the global decorator in `.storybook/preview.tsx` (every component that reports a mutation reads it,
 * and `useToast()` throws outside a provider), so this adds nothing of its own: a second provider would
 * render a second toast stack. */
export function withToast(): Decorator {
  return (Story) => <Story />;
}

/** Wraps a story in a real `ThemeProvider` — for any component whose
 * `play` function exercises `useTheme()` (`modules/entityAccentColor.ts`'s
 * `useEntityAccentColor`, `PreferencesPage.tsx`'s own theme picker, ...).
 * The global `withTheme` decorator in `.storybook/preview.tsx` only sets
 * the `data-theme` DOM attribute the toolbar's light/dark toggle needs for
 * CSS — it doesn't provide `ThemeContext` itself, so any component that
 * calls `useTheme()` (not just reads CSS variables) still needs this. */
export function withThemeProvider(): Decorator {
  return (Story) => (
    <ThemeProvider>
      <Story />
    </ThemeProvider>
  );
}

/**
 * Opens every folded axis block of a scoring editor's Levels section (`ScoringAxisLevels` folds each axis to its name),
 * so a story can reach the level fields. Folded bars are `CollapsibleSection` bars (a `div` with `role="button"`).
 * Safe to call when none are folded.
 */
export async function expandScoringLevels(canvas: ReturnType<typeof within>): Promise<void> {
  const folded = canvas.queryAllByRole("button", { expanded: false }).filter((b: HTMLElement) => b.tagName === "DIV");
  for (const bar of folded) await userEvent.click(bar);
}

/**
 * Opens a `DefinitionList`'s Add dialog (docs/ux-style-guide.md, "Pattern: creation controls on demand"): clicks the
 * list's Add button and returns queries scoped to the dialog, which is named like the button and renders in a portal
 * outside the story canvas. Fill its fields by their captions, then press its "Add" button.
 *
 * @param canvas Queries over the story canvas holding the list.
 * @param name The list's add label (the button's and the dialog's accessible name).
 * @returns Queries scoped to the dialog.
 */
export async function openAddDialog(canvas: ReturnType<typeof within>, name: string): Promise<ReturnType<typeof within>> {
  await userEvent.click(await canvas.findByRole("button", { name }));
  return within(await within(document.body).findByRole("dialog", { name }));
}


/**
 * An end-state read (`GET .../end-state`) offering no move: what a story's API mock answers for a record page so the
 * Withdraw, Reinstate, Restart and Reopen rows are absent.
 *
 * @param overrides The fields a story opens (`can_withdraw: true`).
 * @returns A complete `EndState`.
 */
export function buildEndState(overrides: Partial<EndState> = {}): EndState {
  return {
    state: "approved", kind: "approved", outcome: null, can_withdraw: false, can_abandon: false, can_reinstate: false, can_restart: false,
    reopen_to: [], links_to_review: 0, has_parts: false, ...overrides,
  };
}
