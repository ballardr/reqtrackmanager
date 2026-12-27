import { createElement, type ReactNode } from "react";

import { CollapsibleSection } from "../../components/CollapsibleSection";
import type { TierAModuleDefinition } from "../types";
import { exceptionListPath, exceptionPath } from "./paths";
import { EXCEPTION_STATUS_LABEL } from "./types";
import { lazyComponent } from "../../utils/lazyComponent";

/**
 * Module: modules/traceability/module
 *
 * The Traceability & Governance module's frontend registration, the mirror of
 * `backend/app/modules/traceability/module.py`'s `MODULE_DEFINITION`. `frontend/src/modules/registry.ts` discovers this
 * file; no core file is edited to add it.
 *
 * - `routes` (project-scoped, gated on the project's enabled modules): the Traceability page
 *   (`.../modules/traceability/overview`: coverage, matrices, hierarchy, exceptions), the path the backend
 *   `frontend_manifest` nav entry points at, and one traceability exception's own page
 *   (`.../modules/traceability/exceptions/:exceptionId`).
 * - `projectPageTabs`: the Governance health tab of the core Project status page.
 * - `artefactPaths`, `artefactListPaths`, `artefactStatusLabels`, `artefactInactiveStatuses`: where a link, search result
 *   or notification about a `traceability_exception` opens and how its status reads.
 * - `orgAdminSections`, all in the Governance group: the organisation's governance profiles (with each profile's
 *   lifecycle, approval, review and baseline policy), which kinds of policy projects define for themselves with the
 *   exempt projects, the required groups in place with whether adding one needs the
 *   right to grant its roles, which links into parent and child projects status screens count and
 *   the default way of keeping governance health.
 * - `projectAdminSections`, all in the Governance group, the Overview first so the group opens on it: every governance
 *   setting of the project with its source, lock and the people who can change it; the profiles that reach the project with its choices, the profiles
 *   the project owns (each reaching it and the projects nested in it), the project's approval, review and baseline policy, its traceability rules and its health settings. Each section appears
 *   only while its sub-component is in effect. A profile's rules and matrices are tabs of the profile.
 * - `recordListColumns`: the Traceability status column on every record list.
 * - `recordDetailCards`: the Traceability and Exceptions cards on every record detail page.
 *
 * A project's lifecycle policy stays in the core Lifecycles group, which already names the profiles that require a state.
 */

const ExceptionDetailPage = lazyComponent(() => import("./ExceptionDetailPage"), "ExceptionDetailPage");
const GovernanceOverviewPanel = lazyComponent(() => import("./GovernanceOverviewPanel"), "GovernanceOverviewPanel");
const GovernanceHealthTab = lazyComponent(() => import("./GovernanceHealthTab"), "GovernanceHealthTab");
const OrgCrossProjectPanel = lazyComponent(() => import("./OrgCrossProjectPanel"), "OrgCrossProjectPanel");
const OrgProjectPolicyPanel = lazyComponent(() => import("./OrgProjectPolicyPanel"), "OrgProjectPolicyPanel");
const OrgHealthDefaultsPanel = lazyComponent(() => import("./OrgHealthDefaultsPanel"), "OrgHealthDefaultsPanel");
const OrgProfilesPanel = lazyComponent(() => import("./OrgProfilesPanel"), "OrgProfilesPanel");
const OrgGrantAuthorityPanel = lazyComponent(() => import("./OrgGrantAuthorityPanel"), "OrgGrantAuthorityPanel");
const ProjectApprovalPanel = lazyComponent(() => import("./ProjectApprovalPanel"), "ProjectApprovalPanel");
const ProjectBaselinePanel = lazyComponent(() => import("./ProjectBaselinePanel"), "ProjectBaselinePanel");
const ProjectHealthSettingsPanel = lazyComponent(() => import("./ProjectHealthSettingsPanel"), "ProjectHealthSettingsPanel");
const ProjectOwnProfilesPanel = lazyComponent(() => import("./ProjectOwnProfilesPanel"), "ProjectOwnProfilesPanel");
const ProjectProfilesPanel = lazyComponent(() => import("./ProjectProfilesPanel"), "ProjectProfilesPanel");
const ProjectRulesPanel = lazyComponent(() => import("./ProjectRulesPanel"), "ProjectRulesPanel");
const RecordExceptionsCard = lazyComponent(() => import("./RecordExceptionsCard"), "RecordExceptionsCard", { loading: () => null });
const RecordTraceabilityCard = lazyComponent(() => import("./RecordTraceabilityCard"), "RecordTraceabilityCard", { loading: () => null });
const TraceabilityPage = lazyComponent(() => import("./TraceabilityPage"), "TraceabilityPage");
const ProjectReviewPanel = lazyComponent(() => import("./ProjectReviewPanel"), "ProjectReviewPanel");
const ProjectConfigurationPanel = lazyComponent(() => import("./ProjectConfigurationPanel"), "ProjectConfigurationPanel");
const ProjectLinkReviewPanel = lazyComponent(() => import("./ProjectLinkReviewPanel"), "ProjectLinkReviewPanel");

/** The module's settings share one expandable entry in the project and organisation admin menus. */
const GOVERNANCE_ADMIN_GROUP = { key: "governance", label: "Governance" };

/**
 * Draws a Governance settings panel as a headed card, like every core administration section, so its tables and forms
 * sit on the card surface (docs/ux-style-guide.md, Principle 1) and its sub-headings follow a section heading. A section
 * that also shows an opened record draws its own card (`RecordSectionCard`), because its heading depends on that.
 *
 * @param key The section's key.
 * @param title The section's heading.
 * @param panel The panel to draw inside the card.
 * @returns The card element.
 */
function inCard(key: string, title: string, panel: ReactNode): ReactNode {
  return createElement(CollapsibleSection, { sectionKey: key, title, collapsible: false, headingActions: true, children: panel });
}

export const moduleDefinition: TierAModuleDefinition = {
  key: "traceability",
  artefactPaths: {
    traceability_exception: exceptionPath,
  },
  artefactListPaths: {
    traceability_exception: exceptionListPath,
  },
  artefactStatusLabels: { traceability_exception: EXCEPTION_STATUS_LABEL },
  artefactInactiveStatuses: { traceability_exception: ["rejected", "withdrawn", "abandoned"] },
  recordListColumns: [
    {
      key: "status",
      label: "Traceability",
      // Read when a list needs it, so the module's screens are not part of the first load.
      load: async (projectId, artefactType, recordIds) =>
        (await import("./statusColumn")).loadStatusCells(projectId, artefactType, recordIds),
    },
  ],
  recordPageReads: ({ projectId, artefactType, artefactId }) => [
    `/api/v1/projects/${projectId}/modules/traceability/status/${artefactType}/${artefactId}`,
    `/api/v1/projects/${projectId}/modules/traceability/exceptions?include_archived=true&record_id=${artefactId}`,
  ],
  recordDetailCards: [
    { key: "traceability", rank: "supporting", render: (record) => createElement(RecordTraceabilityCard, record) },
    { key: "exceptions", rank: "supporting", render: (record) => createElement(RecordExceptionsCard, record) },
  ],
  routes: [
    { path: "/projects/:projectId/modules/traceability/overview", element: createElement(TraceabilityPage) },
    { path: "/projects/:projectId/modules/traceability/exceptions/:exceptionId", element: createElement(ExceptionDetailPage) },
  ],
  projectPageTabs: [
    {
      page: "project_status",
      key: "governance-health",
      label: "Governance health",
      summary: "Progress per record type, reviews due and baseline check results.",
      subComponent: "governance_health",
      render: ({ projectId }) => createElement(GovernanceHealthTab, { projectId }),
    },
  ],
  orgAdminSections: [
    {
      key: "governance-profiles",
      label: "Profiles",
      group: GOVERNANCE_ADMIN_GROUP,
      delegates: { permission: "manage_org_governance" },
      render: ({ orgId }) => createElement(OrgProfilesPanel, { orgId }),
    },
    {
      key: "governance-project-policies",
      label: "Project policies",
      group: GOVERNANCE_ADMIN_GROUP,
      delegates: { anyPermission: ["manage_org_governance", "manage_org_traceability"] },
      render: ({ orgId }) =>
        inCard("governance-project-policies", "Project policies", createElement(OrgProjectPolicyPanel, { orgId })),
    },
    {
      key: "governance-required-groups",
      label: "Required groups",
      subComponent: "required_groups",
      group: GOVERNANCE_ADMIN_GROUP,
      delegates: { permission: "manage_org_governance" },
      render: ({ orgId }) =>
        inCard("governance-required-groups", "Required groups", createElement(OrgGrantAuthorityPanel, { orgId })),
    },
    {
      key: "traceability-cross-project",
      label: "Cross-project traceability",
      subComponent: "cross_project_traceability",
      group: GOVERNANCE_ADMIN_GROUP,
      delegates: { permission: "manage_org_traceability" },
      render: ({ orgId }) =>
        inCard("traceability-cross-project", "Cross-project traceability", createElement(OrgCrossProjectPanel, { orgId })),
    },
    {
      key: "governance-health",
      label: "Health",
      subComponent: "governance_health",
      group: GOVERNANCE_ADMIN_GROUP,
      delegates: { permission: "manage_org_governance" },
      render: ({ orgId }) => inCard("governance-health", "Health", createElement(OrgHealthDefaultsPanel, { orgId })),
    },
  ],
  projectAdminSections: [
    {
      key: "governance-overview",
      label: "Governance overview",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ projectId }) => inCard("governance-overview", "Governance overview", createElement(GovernanceOverviewPanel, { projectId })),
    },
    {
      key: "governance-profiles",
      label: "Profiles",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ projectId }) => inCard("governance-profiles", "Profiles", createElement(ProjectProfilesPanel, { projectId })),
    },
    {
      key: "governance-own-profiles",
      label: "Own profiles",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ projectId }) => createElement(ProjectOwnProfilesPanel, { projectId }),
    },
    {
      key: "governance-approval",
      label: "Approval policy",
      subComponent: "approval_policies",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ projectId }) => inCard("governance-approval", "Approval policy", createElement(ProjectApprovalPanel, { projectId })),
    },
    {
      key: "governance-review",
      label: "Review policy",
      subComponent: "review_policies",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ projectId }) => inCard("governance-review", "Review policy", createElement(ProjectReviewPanel, { projectId })),
    },
    {
      key: "governance-link-review",
      label: "Link review policy",
      subComponent: "review_policies",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ projectId }) => inCard("governance-link-review", "Link review policy", createElement(ProjectLinkReviewPanel, { projectId })),
    },
    {
      key: "governance-baseline",
      label: "Baseline policy",
      subComponent: "baseline_policies",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ projectId }) => inCard("governance-baseline", "Baseline policy", createElement(ProjectBaselinePanel, { projectId })),
    },
    {
      key: "governance-configuration",
      label: "Configuration requirements",
      subComponent: "baseline_policies",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ projectId }) => inCard("governance-configuration", "Configuration requirements", createElement(ProjectConfigurationPanel, { projectId })),
    },
    {
      key: "traceability-rules",
      label: "Traceability rules",
      subComponent: "traceability_rules",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ projectId }) => inCard("traceability-rules", "Traceability rules", createElement(ProjectRulesPanel, { projectId })),
    },
    {
      key: "governance-health",
      label: "Health",
      subComponent: "governance_health",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ projectId }) => inCard("governance-health", "Health", createElement(ProjectHealthSettingsPanel, { projectId })),
    },
  ],
};
