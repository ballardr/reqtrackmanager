import { createElement } from "react";

import type { TierAModuleDefinition } from "../types";
import { ORG_REQUEST_INBOX_SECTION_KEY } from "./orgResourceKeys";
import { REQUEST_STATUS_LABEL } from "./types";
import { lazyComponent } from "../../utils/lazyComponent";

/**
 * Module: modules/product_feedback/module
 *
 * The Product Feedback module's frontend registration, the mirror of `backend/app/modules/product_feedback/module.py`'s
 * `MODULE_DEFINITION`. `frontend/src/modules/registry.ts` discovers this file.
 *
 * `artefactPaths` / `orgArtefactPaths` / `artefactListPaths`: where a request, an inbox request and the project's
 * request list live, so links, notifications and search hits resolve without core naming this module.
 *
 * `routes`: the project list and detail pages, gated on the project's enabled modules like every Tier A route.
 * `globalRoutes`: the detail page of an inbox request at its organisation path. An organisation-owned record has no
 * single project whose enabled modules could gate the route, and `RequestDetailPage` is one scope-aware component
 * serving both paths.
 *
 * `orgResourceSections`: the inbox, as day-to-day content on Org Resources rather than configuration.
 * `orgAdminSections` / `projectAdminSections`: the scoring configuration, through core's shared scoring editors (the
 * module only names its scheme key), the project's submission setting, and the two classified lists (external systems,
 * request channels) through the shared type vocabulary panels.
 */

const ProjectScoringSettings = lazyComponent(() => import("../../components/ProjectScoringSettings"), "ProjectScoringSettings");
const ScoringSchemeEditor = lazyComponent(() => import("../../components/ScoringSchemeEditor"), "ScoringSchemeEditor");
const OrgRequestChannelsPanel = lazyComponent(() => import("./FeedbackListPanels"), "OrgRequestChannelsPanel");
const ProjectRequestChannelsPanel = lazyComponent(() => import("./FeedbackListPanels"), "ProjectRequestChannelsPanel");
const CreateRequestDialog = lazyComponent(() => import("./CreateRequestDialog"), "CreateRequestDialog", { loading: () => null });
const OrgRequestsPanel = lazyComponent(() => import("./OrgRequestsPanel"), "OrgRequestsPanel");
const ProjectRequestsPage = lazyComponent(() => import("./ProjectRequestsPage"), "ProjectRequestsPage");
const RequestDetailPage = lazyComponent(() => import("./RequestDetailPage"), "RequestDetailPage");
const SubmissionPolicyPanel = lazyComponent(() => import("./SubmissionPolicyPanel"), "SubmissionPolicyPanel");
const REQUEST_SCORING_SCHEME = "enhancement_request";

/** The Product feedback settings share one expandable entry in the project and organisation admin menus. */
const PRODUCT_FEEDBACK_ADMIN_GROUP = { key: "product-feedback", label: "Product Feedback" };

export const moduleDefinition: TierAModuleDefinition = {
  key: "product_feedback",
  linkedRecordCreators: {
    enhancement_request: { label: "Enhancement Request", render: (props) => createElement(CreateRequestDialog, props) },
  },
  artefactPaths: {
    enhancement_request: (projectId, id) => `/projects/${projectId}/modules/product_feedback/requests/${id}`,
  },
  artefactListPaths: {
    enhancement_request: (projectId) => `/projects/${projectId}/modules/product_feedback/requests`,
  },
  orgArtefactPaths: {
    enhancement_request: (orgId, id) => `/orgs/${orgId}/modules/product_feedback/requests/${id}`,
  },
  // Creating a Pain Point (or Requirement) from a request's Links panel links it with the relationship the request means.
  preferredLinkPhrases: { enhancement_request: { pain_point: "Addresses", requirement: "Realised by" } },
  artefactStatusLabels: { enhancement_request: REQUEST_STATUS_LABEL },
  artefactInactiveStatuses: { enhancement_request: ["rejected", "withdrawn", "completed"] },
  routes: [
    { path: "/projects/:projectId/modules/product_feedback/requests", element: createElement(ProjectRequestsPage) },
    { path: "/projects/:projectId/modules/product_feedback/requests/:requestId", element: createElement(RequestDetailPage) },
  ],
  globalRoutes: [
    { path: "/orgs/:organizationId/modules/product_feedback/requests/:requestId", element: createElement(RequestDetailPage) },
  ],
  orgResourceSections: [
    {
      key: ORG_REQUEST_INBOX_SECTION_KEY,
      label: "Request inbox",
      render: ({ orgId }) => createElement(OrgRequestsPanel, { orgId }),
    },
  ],
  orgAdminSections: [
    {
      key: "product-feedback-scoring",
      label: "Request scoring",
      group: PRODUCT_FEEDBACK_ADMIN_GROUP,
      render: ({ orgId }) => createElement(ScoringSchemeEditor, { orgId, schemeKey: REQUEST_SCORING_SCHEME }),
    },
    {
      key: "product-feedback-request-channels",
      label: "Request channels",
      group: PRODUCT_FEEDBACK_ADMIN_GROUP,
      delegates: { moduleRole: "feedback_list_admin" },
      render: ({ orgId }) => createElement(OrgRequestChannelsPanel, { orgId }),
    },
  ],
  projectAdminSections: [
    {
      key: "product-feedback-settings",
      label: "Submission policy",
      group: PRODUCT_FEEDBACK_ADMIN_GROUP,
      render: ({ projectId }) => createElement(SubmissionPolicyPanel, { projectId }),
    },
    {
      key: "product-feedback-scoring",
      label: "Request scoring",
      group: PRODUCT_FEEDBACK_ADMIN_GROUP,
      render: ({ projectId }) => createElement(ProjectScoringSettings, { projectId, schemeKey: REQUEST_SCORING_SCHEME }),
    },
    {
      key: "product-feedback-request-channels",
      label: "Request channels",
      group: PRODUCT_FEEDBACK_ADMIN_GROUP,
      render: ({ projectId }) => createElement(ProjectRequestChannelsPanel, { projectId }),
    },
  ],
};
