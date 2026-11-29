import { createElement, type ReactNode } from "react";

import { CollapsibleSection } from "../../components/CollapsibleSection";
import type { TierAModuleDefinition } from "../types";
import { EXCEPTION_STATUS_LABEL } from "./types";
import { lazyComponent } from "../../utils/lazyComponent";

/**
 * Module: modules/traceability/module
 *
 * The Traceability & Governance module's frontend registration, the mirror of
 * `backend/app/modules/traceability/module.py`'s `MODULE_DEFINITION`. `frontend/src/modules/registry.ts` discovers this
 * file; no core file is edited to add it.
 *
 * - `routes` (project-scoped, gated on the project's enabled modules): the Governance health page
 *   (`.../modules/traceability/health`) and the traceability exception list and record
 *   (`.../modules/traceability/exceptions[/:exceptionId]`) and the Traceability page (`.../modules/traceability/overview`:
 *   coverage, matrices, hierarchy), the paths the backend `frontend_manifest` nav entries point at.
 * - `artefactPaths`, `artefactListPaths`, `artefactStatusLabels`, `artefactInactiveStatuses`: where a link, search result
 *   or notification about a `traceability_exception` opens and how its status reads.
 * - `orgAdminSections`: the organisation's governance profiles (with each profile's lifecycle, approval, review and
 *   baseline policy), its default way of keeping governance health and, in the Traceability group, which links into
 *   parent and child projects status screens count.
 * - `projectAdminSections`: the profiles that reach the project with its choices, the project's approval, review and
 *   baseline policy, its health settings and, in the Traceability group, its traceability rules. Each section appears only
 *   while its sub-component is in effect. A profile's rules and matrices are tabs of the profile.
 * - `recordListColumns`: the Traceability status column on every record list.
 * - `recordDetailCards`: the Traceability and Exceptions cards on every record detail page.
 *
 * A project's lifecycle policy stays in the core Lifecycles group, which already names the profiles that require a state.
 */

const ExceptionDetailPage = lazyComponent(() => import("./ExceptionDetailPage"), "ExceptionDetailPage");
const GovernanceHealthPage = lazyComponent(() => import("./GovernanceHealthPage"), "GovernanceHealthPage");
const OrgCrossProjectPanel = lazyComponent(() => import("./OrgCrossProjectPanel"), "OrgCrossProjectPanel");
const OrgHealthDefaultsPanel = lazyComponent(() => import("./OrgHealthDefaultsPanel"), "OrgHealthDefaultsPanel");
const OrgProfilesPanel = lazyComponent(() => import("./OrgProfilesPanel"), "OrgProfilesPanel");
const ProjectApprovalPanel = lazyComponent(() => import("./ProjectApprovalPanel"), "ProjectApprovalPanel");
const ProjectBaselinePanel = lazyComponent(() => import("./ProjectBaselinePanel"), "ProjectBaselinePanel");
const ProjectExceptionsPage = lazyComponent(() => import("./ProjectExceptionsPage"), "ProjectExceptionsPage");
const ProjectHealthSettingsPanel = lazyComponent(() => import("./ProjectHealthSettingsPanel"), "ProjectHealthSettingsPanel");
const ProjectProfilesPanel = lazyComponent(() => import("./ProjectProfilesPanel"), "ProjectProfilesPanel");
const ProjectRulesPanel = lazyComponent(() => import("./ProjectRulesPanel"), "ProjectRulesPanel");
const RecordExceptionsCard = lazyComponent(() => import("./RecordExceptionsCard"), "RecordExceptionsCard", { loading: () => null });
const RecordTraceabilityCard = lazyComponent(() => import("./RecordTraceabilityCard"), "RecordTraceabilityCard", { loading: () => null });
const TraceabilityPage = lazyComponent(() => import("./TraceabilityPage"), "TraceabilityPage");
const ProjectReviewPanel = lazyComponent(() => import("./ProjectReviewPanel"), "ProjectReviewPanel");

/** The Governance settings share one expandable entry in the project and organisation admin menus. */
const GOVERNANCE_ADMIN_GROUP = { key: "governance", label: "Governance" };

/** The Traceability settings of the organisation and project administration menus. */
const TRACEABILITY_ADMIN_GROUP = { key: "traceability", label: "Traceability" };

/**
 * Draws a Governance settings panel as a headed card, like every core administration section, so its tables and forms
 * sit on the card surface (docs/ux-style-guide.md, Principle 1) and its sub-headings follow a section heading.
 *
 * @param key The section's key.
 * @param title The section's heading.
 * @param panel The panel to draw inside the card.
 * @returns The card element.
 */
function inCard(key: string, title: string, panel: ReactNode): ReactNode {
  return createElement(CollapsibleSection, { sectionKey: key, title, collapsible: false, children: panel });
}

export const moduleDefinition: TierAModuleDefinition = {
  key: "traceability",
  artefactPaths: {
    traceability_exception: (projectId, id) => `/projects/${projectId}/modules/traceability/exceptions/${id}`,
  },
  artefactListPaths: {
    traceability_exception: (projectId) => `/projects/${projectId}/modules/traceability/exceptions`,
  },
  artefactStatusLabels: { traceability_exception: EXCEPTION_STATUS_LABEL },
  artefactInactiveStatuses: { traceability_exception: ["rejected", "withdrawn", "revoked"] },
  recordListColumns: [
    {
      key: "status",
      label: "Traceability",
      // Read when a list needs it, so the module's screens are not part of the first load.
      load: async (projectId, artefactType, recordIds) =>
        (await import("./statusColumn")).loadStatusCells(projectId, artefactType, recordIds),
    },
  ],
  recordDetailCards: [
    { key: "traceability", rank: "supporting", render: (record) => createElement(RecordTraceabilityCard, record) },
    { key: "exceptions", rank: "supporting", render: (record) => createElement(RecordExceptionsCard, record) },
  ],
  routes: [
    { path: "/projects/:projectId/modules/traceability/overview", element: createElement(TraceabilityPage) },
    { path: "/projects/:projectId/modules/traceability/health", element: createElement(GovernanceHealthPage) },
    { path: "/projects/:projectId/modules/traceability/exceptions", element: createElement(ProjectExceptionsPage) },
    { path: "/projects/:projectId/modules/traceability/exceptions/:exceptionId", element: createElement(ExceptionDetailPage) },
  ],
  orgAdminSections: [
    {
      key: "governance-profiles",
      label: "Profiles",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ orgId }) => inCard("governance-profiles", "Profiles", createElement(OrgProfilesPanel, { orgId })),
    },
    {
      key: "governance-health",
      label: "Health",
      subComponent: "governance_health",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ orgId }) => inCard("governance-health", "Health", createElement(OrgHealthDefaultsPanel, { orgId })),
    },
    {
      key: "traceability-cross-project",
      label: "Cross-project traceability",
      subComponent: "cross_project_traceability",
      group: TRACEABILITY_ADMIN_GROUP,
      render: ({ orgId }) =>
        inCard("traceability-cross-project", "Cross-project traceability", createElement(OrgCrossProjectPanel, { orgId })),
    },
  ],
  projectAdminSections: [
    {
      key: "traceability-rules",
      label: "Traceability rules",
      subComponent: "traceability_rules",
      group: TRACEABILITY_ADMIN_GROUP,
      render: ({ projectId }) => inCard("traceability-rules", "Traceability rules", createElement(ProjectRulesPanel, { projectId })),
    },
    {
      key: "governance-profiles",
      label: "Profiles",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ projectId }) => inCard("governance-profiles", "Profiles", createElement(ProjectProfilesPanel, { projectId })),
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
      key: "governance-baseline",
      label: "Baseline policy",
      subComponent: "baseline_policies",
      group: GOVERNANCE_ADMIN_GROUP,
      render: ({ projectId }) => inCard("governance-baseline", "Baseline policy", createElement(ProjectBaselinePanel, { projectId })),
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
