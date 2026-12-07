/**
 * Module: modules/workflow_capture/module
 *
 * The Workflow Capture module's frontend registration, the mirror of `backend/app/modules/workflow_capture/module.py`'s
 * `MODULE_DEFINITION`. `frontend/src/modules/registry.ts` discovers this file.
 *
 * - `routes` (project): the workflow list (the backend's navigation entry), a workflow's page and a step's address,
 *   which opens its workflow.
 * - `globalRoutes`: the organisation's workflow and step addresses, which no single project's modules could gate.
 * - `artefactPaths` / `orgArtefactPaths` / `artefactListPaths`: where links and search results open.
 * - `orgResourceSections`: the organisation's own workflows.
 *
 * There is no `entityAccentColor` (no list mixes these records with another kind), `linkedRecordCreators` (neither type
 * is created from the Links panel) or settings section.
 */
import { createElement } from "react";

import { lazyComponent } from "../../utils/lazyComponent";
import type { TierAModuleDefinition } from "../types";
import { ORG_WORKFLOWS_SECTION_KEY } from "./sections";
import { WORKFLOW_STATUS_LABEL } from "./types";

const OrgWorkflowsPanel = lazyComponent(() => import("./OrgWorkflowsPanel"), "OrgWorkflowsPanel");
const ProjectWorkflowsPage = lazyComponent(() => import("./ProjectWorkflowsPage"), "ProjectWorkflowsPage");
const StepRedirect = lazyComponent(() => import("./StepRedirect"), "StepRedirect");
const WorkflowDetailPage = lazyComponent(() => import("./WorkflowDetailPage"), "WorkflowDetailPage");

const projectBase = (projectId: string) => `/projects/${projectId}/modules/workflow_capture`;
const orgBase = (organizationId: string) => `/orgs/${organizationId}/modules/workflow_capture`;

export const moduleDefinition: TierAModuleDefinition = {
  key: "workflow_capture",
  artefactPaths: {
    workflow: (projectId, id) => `${projectBase(projectId)}/${id}`,
    workflow_step: (projectId, id) => `${projectBase(projectId)}/steps/${id}`,
  },
  orgArtefactPaths: {
    workflow: (organizationId, id) => `${orgBase(organizationId)}/workflows/${id}`,
    workflow_step: (organizationId, id) => `${orgBase(organizationId)}/steps/${id}`,
  },
  artefactListPaths: {
    workflow: projectBase,
    workflow_step: projectBase,
  },
  artefactStatusLabels: { workflow: WORKFLOW_STATUS_LABEL, workflow_step: WORKFLOW_STATUS_LABEL },
  artefactInactiveStatuses: { workflow: ["archived"], workflow_step: ["archived"] },
  routes: [
    { path: "/projects/:projectId/modules/workflow_capture", element: createElement(ProjectWorkflowsPage) },
    { path: "/projects/:projectId/modules/workflow_capture/:workflowId", element: createElement(WorkflowDetailPage) },
    { path: "/projects/:projectId/modules/workflow_capture/steps/:stepId", element: createElement(StepRedirect) },
  ],
  globalRoutes: [
    { path: "/orgs/:organizationId/modules/workflow_capture/workflows/:workflowId", element: createElement(WorkflowDetailPage) },
    { path: "/orgs/:organizationId/modules/workflow_capture/steps/:stepId", element: createElement(StepRedirect) },
  ],
  orgResourceSections: [
    {
      key: ORG_WORKFLOWS_SECTION_KEY,
      label: "Workflows",
      subComponent: "organization_workflows",
      render: ({ orgId }) => createElement(OrgWorkflowsPanel, { orgId }),
    },
  ],
};
