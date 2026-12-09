/**
 * Module: modules/workflow_capture/module
 *
 * The Workflow Capture module's frontend registration, the mirror of `backend/app/modules/workflow_capture/module.py`'s
 * `MODULE_DEFINITION`. `frontend/src/modules/registry.ts` discovers this file.
 *
 * - `routes` (project): the workflow list (the backend's navigation entry), the comparison of a current workflow with a
 *   proposal, a workflow's page, the editors of its BPMN
 *   diagrams and service blueprints, and a step's address, which opens its workflow.
 * - `globalRoutes`: the organisation's workflow and step addresses, which no single project's modules could gate.
 * - `artefactPaths` / `orgArtefactPaths` / `artefactListPaths`: where links and search results open.
 * - `orgResourceSections`: the organisation's own workflows.
 * - `projectAdminSections` / `orgAdminSections`: whether workflows need approval, what diagrams they need and whether
 *   changes during a review are guarded.
 * - `linkedRecordCreators`: "Create new" workflow in another record's Links panel (a step is created in its workflow).
 *
 * There is no `entityAccentColor`: no list mixes these records with another kind.
 */
import { createElement } from "react";

import { lazyComponent } from "../../utils/lazyComponent";
import type { TierAModuleDefinition } from "../types";
import { ORG_WORKFLOWS_SECTION_KEY } from "./sections";
import { WORKFLOW_STATUS_LABEL } from "./types";

const OrgWorkflowApprovalPanel = lazyComponent(() => import("./WorkflowApprovalPanel"), "OrgWorkflowApprovalPanel");
const ProjectWorkflowApprovalPanel = lazyComponent(() => import("./WorkflowApprovalPanel"), "ProjectWorkflowApprovalPanel");
const OrgWorkflowReviewPanel = lazyComponent(() => import("./WorkflowReviewPanel"), "OrgWorkflowReviewPanel");
const ProjectWorkflowReviewPanel = lazyComponent(() => import("./WorkflowReviewPanel"), "ProjectWorkflowReviewPanel");
const OrgWorkflowContentPanel = lazyComponent(() => import("./WorkflowContentPanel"), "OrgWorkflowContentPanel");
const ProjectWorkflowContentPanel = lazyComponent(() => import("./WorkflowContentPanel"), "ProjectWorkflowContentPanel");
const OrgWorkflowsPanel = lazyComponent(() => import("./OrgWorkflowsPanel"), "OrgWorkflowsPanel");
const BlueprintEditorPage = lazyComponent(() => import("./BlueprintEditorPage"), "BlueprintEditorPage");
const BpmnEditorPage = lazyComponent(() => import("./BpmnEditorPage"), "BpmnEditorPage");
const ProjectWorkflowsPage = lazyComponent(() => import("./ProjectWorkflowsPage"), "ProjectWorkflowsPage");
const StepRedirect = lazyComponent(() => import("./StepRedirect"), "StepRedirect");
const WorkflowComparePage = lazyComponent(() => import("./WorkflowComparePage"), "WorkflowComparePage");
const WorkflowDetailPage = lazyComponent(() => import("./WorkflowDetailPage"), "WorkflowDetailPage");
const CreateWorkflowDialog = lazyComponent(() => import("./NewWorkflow"), "CreateWorkflowDialog");

const projectBase = (projectId: string) => `/projects/${projectId}/modules/workflow_capture`;
const orgBase = (organizationId: string) => `/orgs/${organizationId}/modules/workflow_capture`;

export const moduleDefinition: TierAModuleDefinition = {
  key: "workflow_capture",
  activityActionLabels: {
    diagram_added: "added a diagram",
    diagram_updated: "updated a diagram",
    diagram_deleted: "deleted a diagram",
    diagram_drawn: "saved a diagram",
    diagram_converted: "converted a diagram to BPMN",
    diagram_imported: "imported a diagram",
    lane_added: "added a lane",
    lane_updated: "updated a lane",
    lane_deleted: "deleted a lane",
    flow_added: "added a connection",
    flow_updated: "updated a connection",
    flow_deleted: "deleted a connection",
    stage_added: "added a stage",
    stage_updated: "updated a stage",
    stage_deleted: "deleted a stage",
    changed_in_review: "changed it during review",
    reopened: "started a revision",
    returned_to_draft: "returned to draft",
    reinstated: "reinstated",
    revision_discarded: "discarded a revision",
    version_restored: "restored a version",
  },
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
  linkedRecordCreators: {
    workflow: { label: "Workflow", render: (props) => createElement(CreateWorkflowDialog, props) },
  },
  artefactStatusLabels: { workflow: WORKFLOW_STATUS_LABEL, workflow_step: WORKFLOW_STATUS_LABEL },
  artefactInactiveStatuses: { workflow: ["archived"], workflow_step: ["archived"] },
  routes: [
    { path: "/projects/:projectId/modules/workflow_capture", element: createElement(ProjectWorkflowsPage) },
    { path: "/projects/:projectId/modules/workflow_capture/compare", element: createElement(WorkflowComparePage) },
    { path: "/projects/:projectId/modules/workflow_capture/:workflowId", element: createElement(WorkflowDetailPage) },
    { path: "/projects/:projectId/modules/workflow_capture/steps/:stepId", element: createElement(StepRedirect) },
    { path: "/projects/:projectId/modules/workflow_capture/:workflowId/diagrams/:diagramId", element: createElement(BpmnEditorPage) },
    { path: "/projects/:projectId/modules/workflow_capture/:workflowId/blueprints/:diagramId", element: createElement(BlueprintEditorPage) },
  ],
  globalRoutes: [
    { path: "/orgs/:organizationId/modules/workflow_capture/workflows/:workflowId", element: createElement(WorkflowDetailPage) },
    { path: "/orgs/:organizationId/modules/workflow_capture/steps/:stepId", element: createElement(StepRedirect) },
    { path: "/orgs/:organizationId/modules/workflow_capture/workflows/:workflowId/diagrams/:diagramId", element: createElement(BpmnEditorPage) },
    { path: "/orgs/:organizationId/modules/workflow_capture/workflows/:workflowId/blueprints/:diagramId", element: createElement(BlueprintEditorPage) },
  ],
  orgAdminSections: [
    {
      key: "workflow-capture-settings",
      label: "Workflow Settings",
      render: ({ orgId }) => createElement(
        "div", { className: "stack" },
        createElement(OrgWorkflowApprovalPanel, { orgId }), createElement(OrgWorkflowReviewPanel, { orgId }),
        createElement(OrgWorkflowContentPanel, { orgId }),
      ),
    },
  ],
  projectAdminSections: [
    {
      key: "workflow-capture-settings",
      label: "Workflow Settings",
      subComponent: "workflow",
      render: ({ projectId }) => createElement(
        "div", { className: "stack" },
        createElement(ProjectWorkflowApprovalPanel, { projectId }), createElement(ProjectWorkflowReviewPanel, { projectId }),
        createElement(ProjectWorkflowContentPanel, { projectId }),
      ),
    },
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
