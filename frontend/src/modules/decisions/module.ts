import { createElement } from "react";

import type { TierAModuleDefinition } from "../types";
import { COMPARISON_STATUS_LABEL } from "./comparisons/types";
import { DECISION_STATUS_LABEL } from "./types";
import { lazyComponent } from "../../utils/lazyComponent";

/**
 * Module: modules/decisions/module
 *
 * The Decision Management module's frontend registration, the mirror of `backend/app/modules/decisions/module.py`'s
 * `MODULE_DEFINITION`. `frontend/src/modules/registry.ts` discovers this file.
 *
 * `routes`: `ProjectDecisionsPage` (the list) and `DecisionDetailPage` (a Decision's full management and context
 * view); `path` matches the `nav_path` in `module.py`'s `frontend_manifest`, with React Router's
 * `:projectId`/`:decisionId` standing in for the backend's `"{project_id}"`/`"{decision_id}"`. A list row links
 * straight to `DecisionDetailPage`.
 *
 * `orgAdminSections` and `projectAdminSections`: the two tiers of the Decision Type list (`OrgDecisionTypesPanel`, the
 * organisation's list; `ProjectDecisionTypesPanel`, a project's view of it with hide and restore), beside the other
 * type lists on the organisation and project administration pages.
 *
 * `orgResourceSections`: `DecisionTemplatesPanel`, the organisation-scoped Decision Template library new decisions
 * start from, on Org Resources (authored content projects share, not configuration).
 *
 * `entityAccentColor` is not set: with no `requirementDetailSections` contribution (a requirement's Decision links are
 * shown by the shared Links panel) there is no cross-module mixed list in which this kind must be told apart, so
 * nothing would read `useEntityAccentColor("decisions")`. Add it with the change that adds such a list.
 *
 * Options comparisons (`comparisons/`) are the module's second sub-component, with a list, a page, a page per version, and
 * their own type lists and settings at both tiers. Their list is a tab of the Decisions page group.
 *
 * There is no `globalNavItems`, `standaloneWorkspaces`, `globalRoutes` or `overviewWidgets`: a Decision exists only
 * inside a project, and nothing calls for a project-overview tile.
 */

const ComparisonDetailPage = lazyComponent(() => import("./comparisons/ComparisonDetailPage"), "ComparisonDetailPage");
const ComparisonVersionPage = lazyComponent(() => import("./comparisons/ComparisonVersionPage"), "ComparisonVersionPage");
const CreateComparisonDialog = lazyComponent(
  () => import("./comparisons/CreateComparisonDialog"), "CreateComparisonDialog", { loading: () => null },
);
const OrgComparisonSettingsPanel = lazyComponent(() => import("./comparisons/ComparisonSettingsPanel"), "OrgComparisonSettingsPanel");
const OrgComparisonTypesPanel = lazyComponent(() => import("./comparisons/ComparisonTypesPanel"), "OrgComparisonTypesPanel");
const ProjectComparisonSettingsPanel = lazyComponent(
  () => import("./comparisons/ComparisonSettingsPanel"), "ProjectComparisonSettingsPanel",
);
const ProjectComparisonTypesPanel = lazyComponent(() => import("./comparisons/ComparisonTypesPanel"), "ProjectComparisonTypesPanel");
const ProjectComparisonsPage = lazyComponent(() => import("./comparisons/ProjectComparisonsPage"), "ProjectComparisonsPage");
const CreateDecisionDialog = lazyComponent(() => import("./CreateDecisionDialog"), "CreateDecisionDialog", { loading: () => null });
const DecisionDetailPage = lazyComponent(() => import("./DecisionDetailPage"), "DecisionDetailPage");
const DecisionTemplatesPanel = lazyComponent(() => import("./DecisionTemplatesPanel"), "DecisionTemplatesPanel");
const OrgDecisionTypesPanel = lazyComponent(() => import("./OrgDecisionTypesPanel"), "OrgDecisionTypesPanel");
const ProjectDecisionTypesPanel = lazyComponent(() => import("./ProjectDecisionTypesPanel"), "ProjectDecisionTypesPanel");
const ProjectDecisionsPage = lazyComponent(() => import("./ProjectDecisionsPage"), "ProjectDecisionsPage");

/** The sub-component of Decisions themselves (`sub_components` in `module.py`), beside Options comparisons. */
const DECISION_SUB_COMPONENT = "decision";
const COMPARISON_SUB_COMPONENT = "options_comparison";

export const moduleDefinition: TierAModuleDefinition = {
  key: "decisions",
  linkedRecordCreators: {
    decision: { label: "Decision", render: (props) => createElement(CreateDecisionDialog, props) },
    options_comparison: { label: "Options comparison", render: (props) => createElement(CreateComparisonDialog, props) },
  },
  artefactPaths: {
    decision: (projectId, id) => `/projects/${projectId}/modules/decisions/${id}`,
    options_comparison: (projectId, id) => `/projects/${projectId}/modules/decisions/comparisons/${id}`,
  },
  artefactListPaths: {
    decision: (projectId) => `/projects/${projectId}/modules/decisions`,
    options_comparison: (projectId) => `/projects/${projectId}/modules/decisions/comparisons`,
  },
  artefactStatusLabels: { decision: DECISION_STATUS_LABEL, options_comparison: COMPARISON_STATUS_LABEL },
  artefactInactiveStatuses: { decision: ["rejected", "withdrawn"], options_comparison: ["withdrawn", "abandoned"] },
  routes: [
    { path: "/projects/:projectId/modules/decisions", element: createElement(ProjectDecisionsPage) },
    { path: "/projects/:projectId/modules/decisions/comparisons", element: createElement(ProjectComparisonsPage) },
    { path: "/projects/:projectId/modules/decisions/comparisons/:comparisonId", element: createElement(ComparisonDetailPage) },
    {
      path: "/projects/:projectId/modules/decisions/comparisons/:comparisonId/versions/:versionNumber",
      element: createElement(ComparisonVersionPage),
    },
    { path: "/projects/:projectId/modules/decisions/:decisionId", element: createElement(DecisionDetailPage) },
  ],
  orgAdminSections: [
    {
      key: "decision-types",
      label: "Decision types",
      subComponent: DECISION_SUB_COMPONENT,
      render: ({ orgId }) => createElement(OrgDecisionTypesPanel, { orgId }),
    },
    {
      key: "comparison-types",
      label: "Comparison types",
      subComponent: COMPARISON_SUB_COMPONENT,
      render: ({ orgId }) => createElement(OrgComparisonTypesPanel, { orgId }),
    },
    {
      key: "comparison-settings",
      label: "Options comparison settings",
      subComponent: COMPARISON_SUB_COMPONENT,
      render: ({ orgId }) => createElement(OrgComparisonSettingsPanel, { orgId }),
    },
  ],
  projectAdminSections: [
    {
      key: "decision-types",
      label: "Decision types",
      subComponent: DECISION_SUB_COMPONENT,
      render: ({ projectId }) => createElement(ProjectDecisionTypesPanel, { projectId }),
    },
    {
      key: "comparison-types",
      label: "Comparison types",
      subComponent: COMPARISON_SUB_COMPONENT,
      render: ({ projectId }) => createElement(ProjectComparisonTypesPanel, { projectId }),
    },
    {
      key: "comparison-settings",
      label: "Options comparison settings",
      subComponent: COMPARISON_SUB_COMPONENT,
      render: ({ projectId }) => createElement(ProjectComparisonSettingsPanel, { projectId }),
    },
  ],
  orgResourceSections: [
    {
      key: "decision-templates",
      label: "Decision templates",
      subComponent: DECISION_SUB_COMPONENT,
      render: ({ orgId }) => createElement(DecisionTemplatesPanel, { orgId }),
    },
  ],
};
