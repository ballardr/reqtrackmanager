import { createElement } from "react";

import type { TierAModuleDefinition } from "../types";
import {
  GUIDING_PRINCIPLE_STATUS_LABEL, OPEN_QUESTION_STATUS_LABEL, PAIN_POINT_STATUS_LABEL, STRATEGY_STATUS_LABEL,
} from "./types";
import { ORG_GUIDING_PRINCIPLES_SECTION_KEY, ORG_STRATEGIES_SECTION_KEY } from "./orgResourceKeys";
import { lazyComponent } from "../../utils/lazyComponent";

/**
 * Module: modules/context_strategy/module
 *
 * The Context & Strategy module's frontend registration, the mirror of `backend/app/modules/context_strategy/module.py`'s
 * `MODULE_DEFINITION`. `frontend/src/modules/registry.ts` discovers this file through
 * `import.meta.glob('./*\/module.ts', { eager: true })`.
 *
 * Four artefact types (Strategy, Pain Point, Guiding Principle, Open Question) each have their own top-level nav-rail
 * entry, not one grouped entry with tabs. A Future State is a Strategy of the type "Future state"; the addresses of the
 * former Future State pages redirect to the Strategy list of that type and to the Strategy (`FutureStateRedirects.tsx`). Each type adds its `routes` / `globalRoutes` entries here
 * and an `additional_nav_entries` row on the backend's `MODULE_DEFINITION.frontend_manifest`
 * (`app.modules.registry.ModuleFrontendManifest`; see `docs/decisions.md`).
 *
 * `routes` (project-scoped, gated on the project's enabled modules, `buildModuleRoutes.tsx`): the list and detail
 * pages of each type; `path` matches the `nav_path` declared in `module.py`.
 *
 * `globalRoutes` (always mounted, as in `modules/compliance/module.ts`): `StrategyDetailPage` and
 * `GuidingPrincipleDetailPage` at organisation-scoped paths
 * (`/orgs/:organizationId/modules/context_strategy/{strategies,guiding-principles}/:id`). An
 * organisation-scoped record has no single project whose enabled modules could gate a route, and each detail page is
 * one scope-aware component reading whichever of `projectId`/`organizationId` the route supplies.
 *
 * `orgResourceSections`: `OrgStrategiesPanel` and `OrgGuidingPrinciplesPanel` (placement reasoning in
 * `OrgStrategiesPanel.tsx`).
 *
 * Pain Point and Open Question are project-scoped only: `routes` has their pages, with no `globalRoutes` or
 * `orgResourceSections` entry. Pain Point has a two-tier type vocabulary: `orgAdminSections` has
 * `OrgPainPointTypesPanel` and `projectAdminSections` has `ProjectPainPointTypesPanel`. Strategy has one too
 * (`OrgStrategyTypesPanel`, `ProjectStrategyTypesPanel`, with a code prefix per type). Guiding Principle and Open
 * Question have no type vocabulary.
 *
 * There is no `globalNavItems`, `standaloneWorkspaces`, `overviewWidgets`, `requirementDetailSections` or
 * `entityAccentColor`: none of the types is a cross-organisation standalone entity, a project-overview tile or a row
 * in a mixed list of entity kinds.
 *
 * Pain point scoring configuration (the backend's `pain_point` scoring scheme) is edited through core's
 * `ScoringSchemeEditor` (organisation) and `ProjectScoringSettings` (project) under a "Pain point scoring" admin
 * section beside Pain point types: scoring configuration sits with the feature it scores and core stays generic.
 */

const ProjectScoringSettings = lazyComponent(() => import("../../components/ProjectScoringSettings"), "ProjectScoringSettings");
const ScoringSchemeEditor = lazyComponent(() => import("../../components/ScoringSchemeEditor"), "ScoringSchemeEditor");
const CreateGuidingPrincipleDialog = lazyComponent(() => import("./CreateLinkedRecordDialogs"), "CreateGuidingPrincipleDialog", { loading: () => null });
const CreateOpenQuestionDialog = lazyComponent(() => import("./CreateLinkedRecordDialogs"), "CreateOpenQuestionDialog", { loading: () => null });
const CreateStrategyDialog = lazyComponent(() => import("./CreateLinkedRecordDialogs"), "CreateStrategyDialog", { loading: () => null });
const CreatePainPointDialog = lazyComponent(() => import("./CreatePainPointDialog"), "CreatePainPointDialog", { loading: () => null });
const GuidingPrincipleDetailPage = lazyComponent(() => import("./GuidingPrincipleDetailPage"), "GuidingPrincipleDetailPage");
const OpenQuestionDetailPage = lazyComponent(() => import("./OpenQuestionDetailPage"), "OpenQuestionDetailPage");
const OpenQuestionRegisterReportView = lazyComponent(() => import("./OpenQuestionRegisterReportView"), "OpenQuestionRegisterReportView");
const OrgStrategyTypesPanel = lazyComponent(() => import("./OrgStrategyTypesPanel"), "OrgStrategyTypesPanel");
const OrgGuidingPrinciplesPanel = lazyComponent(() => import("./OrgGuidingPrinciplesPanel"), "OrgGuidingPrinciplesPanel");
const OrgPainPointTypesPanel = lazyComponent(() => import("./OrgPainPointTypesPanel"), "OrgPainPointTypesPanel");
const OrgPainPointSubmissionPanel = lazyComponent(() => import("./PainPointSubmissionPanel"), "OrgPainPointSubmissionPanel");
const ProjectPainPointSubmissionPanel = lazyComponent(() => import("./PainPointSubmissionPanel"), "ProjectPainPointSubmissionPanel");
const OrgStrategiesPanel = lazyComponent(() => import("./OrgStrategiesPanel"), "OrgStrategiesPanel");
const PainPointDetailPage = lazyComponent(() => import("./PainPointDetailPage"), "PainPointDetailPage");
const PainPointPrioritisationReportView = lazyComponent(() => import("./PainPointPrioritisationReportView"), "PainPointPrioritisationReportView");
const ProjectStrategyTypesPanel = lazyComponent(() => import("./ProjectStrategyTypesPanel"), "ProjectStrategyTypesPanel");
const ProjectFutureStatesRedirect = lazyComponent(() => import("./FutureStateRedirects"), "ProjectFutureStatesRedirect");
const ProjectFutureStateRedirect = lazyComponent(() => import("./FutureStateRedirects"), "ProjectFutureStateRedirect");
const OrgFutureStateRedirect = lazyComponent(() => import("./FutureStateRedirects"), "OrgFutureStateRedirect");
const ProjectGuidingPrinciplesPage = lazyComponent(() => import("./ProjectGuidingPrinciplesPage"), "ProjectGuidingPrinciplesPage");
const ProjectOpenQuestionsPage = lazyComponent(() => import("./ProjectOpenQuestionsPage"), "ProjectOpenQuestionsPage");
const ProjectPainPointsPage = lazyComponent(() => import("./ProjectPainPointsPage"), "ProjectPainPointsPage");
const ProjectPainPointTypesPanel = lazyComponent(() => import("./ProjectPainPointTypesPanel"), "ProjectPainPointTypesPanel");
const ProjectStrategiesPage = lazyComponent(() => import("./ProjectStrategiesPage"), "ProjectStrategiesPage");
const StrategyDetailPage = lazyComponent(() => import("./StrategyDetailPage"), "StrategyDetailPage");
/** Backend scoring-scheme key registered by `modules/context_strategy/scoring.py`. */
const PAIN_POINT_SCORING_SCHEME = "pain_point";

/** The Pain Point settings share one expandable entry in the project and organisation admin menus. */
const PAIN_POINT_ADMIN_GROUP = { key: "pain-points", label: "Pain points" };

export const moduleDefinition: TierAModuleDefinition = {
  key: "context_strategy",
  artefactPaths: {
    strategy: (projectId, id) => `/projects/${projectId}/modules/context_strategy/strategies/${id}`,
    pain_point: (projectId, id) => `/projects/${projectId}/modules/context_strategy/pain-points/${id}`,
    guiding_principle: (projectId, id) => `/projects/${projectId}/modules/context_strategy/guiding-principles/${id}`,
    open_question: (projectId, id) => `/projects/${projectId}/modules/context_strategy/open-questions/${id}`,
  },
  // A request (or any record a link type reaches Pain Points from) can create and link one from its Links panel.
  linkedRecordCreators: {
    pain_point: { label: "Pain Point", render: (props) => createElement(CreatePainPointDialog, props) },
    strategy: { label: "Strategy", render: (props) => createElement(CreateStrategyDialog, props) },
    guiding_principle: { label: "Guiding Principle", render: (props) => createElement(CreateGuidingPrincipleDialog, props) },
    open_question: { label: "Open Question", render: (props) => createElement(CreateOpenQuestionDialog, props) },
  },
  artefactListPaths: {
    strategy: (projectId) => `/projects/${projectId}/modules/context_strategy/strategies`,
    pain_point: (projectId) => `/projects/${projectId}/modules/context_strategy/pain-points`,
    guiding_principle: (projectId) => `/projects/${projectId}/modules/context_strategy/guiding-principles`,
    open_question: (projectId) => `/projects/${projectId}/modules/context_strategy/open-questions`,
  },
  orgArtefactPaths: {
    strategy: (orgId, id) => `/orgs/${orgId}/modules/context_strategy/strategies/${id}`,
    guiding_principle: (orgId, id) => `/orgs/${orgId}/modules/context_strategy/guiding-principles/${id}`,
  },
  artefactStatusLabels: {
    strategy: STRATEGY_STATUS_LABEL,
    pain_point: PAIN_POINT_STATUS_LABEL,
    guiding_principle: GUIDING_PRINCIPLE_STATUS_LABEL,
    open_question: OPEN_QUESTION_STATUS_LABEL,
  },
  artefactInactiveStatuses: {
    strategy: ["withdrawn", "abandoned"],
    guiding_principle: ["withdrawn", "abandoned"],
    pain_point: ["rejected", "completed", "withdrawn", "abandoned"],
    open_question: ["completed", "abandoned"],
  },
  routes: [
    { path: "/projects/:projectId/modules/context_strategy/strategies", element: createElement(ProjectStrategiesPage) },
    {
      path: "/projects/:projectId/modules/context_strategy/strategies/:strategyId",
      element: createElement(StrategyDetailPage),
    },
    { path: "/projects/:projectId/modules/context_strategy/future-states", element: createElement(ProjectFutureStatesRedirect) },
    {
      path: "/projects/:projectId/modules/context_strategy/future-states/:futureStateId",
      element: createElement(ProjectFutureStateRedirect),
    },
    { path: "/projects/:projectId/modules/context_strategy/pain-points", element: createElement(ProjectPainPointsPage) },
    {
      path: "/projects/:projectId/modules/context_strategy/pain-points/:painPointId",
      element: createElement(PainPointDetailPage),
    },
    {
      path: "/projects/:projectId/modules/context_strategy/guiding-principles",
      element: createElement(ProjectGuidingPrinciplesPage),
    },
    {
      path: "/projects/:projectId/modules/context_strategy/guiding-principles/:guidingPrincipleId",
      element: createElement(GuidingPrincipleDetailPage),
    },
    {
      path: "/projects/:projectId/modules/context_strategy/open-questions",
      element: createElement(ProjectOpenQuestionsPage),
    },
    {
      path: "/projects/:projectId/modules/context_strategy/open-questions/:openQuestionId",
      element: createElement(OpenQuestionDetailPage),
    },
  ],
  globalRoutes: [
    {
      path: "/orgs/:organizationId/modules/context_strategy/strategies/:strategyId",
      element: createElement(StrategyDetailPage),
    },
    {
      path: "/orgs/:organizationId/modules/context_strategy/future-states/:futureStateId",
      element: createElement(OrgFutureStateRedirect),
    },
    {
      path: "/orgs/:organizationId/modules/context_strategy/guiding-principles/:guidingPrincipleId",
      element: createElement(GuidingPrincipleDetailPage),
    },
  ],
  reportViews: {
    r1: { component: PainPointPrioritisationReportView, ownedParams: ["model_key", "rollup"] },
    r4: { component: OpenQuestionRegisterReportView },
  },
  orgResourceSections: [
    {
      key: ORG_STRATEGIES_SECTION_KEY,
      label: "Strategies",
      render: ({ orgId }) => createElement(OrgStrategiesPanel, { orgId }),
    },
    {
      key: ORG_GUIDING_PRINCIPLES_SECTION_KEY,
      label: "Guiding principles",
      render: ({ orgId }) => createElement(OrgGuidingPrinciplesPanel, { orgId }),
    },
  ],
  orgAdminSections: [
    {
      key: "context-strategy-strategy-types",
      label: "Strategy types",
      render: ({ orgId }) => createElement(OrgStrategyTypesPanel, { orgId }),
    },
    {
      key: "context-strategy-pain-point-types",
      label: "Pain point types",
      group: PAIN_POINT_ADMIN_GROUP,
      render: ({ orgId }) => createElement(OrgPainPointTypesPanel, { orgId }),
    },
    {
      key: "context-strategy-pain-point-submission",
      label: "Pain point submission",
      group: PAIN_POINT_ADMIN_GROUP,
      render: ({ orgId }) => createElement(OrgPainPointSubmissionPanel, { orgId }),
    },
    {
      key: "context-strategy-pain-point-scoring",
      label: "Pain point scoring",
      group: PAIN_POINT_ADMIN_GROUP,
      render: ({ orgId }) => createElement(ScoringSchemeEditor, { orgId, schemeKey: PAIN_POINT_SCORING_SCHEME }),
    },
  ],
  projectAdminSections: [
    {
      key: "context-strategy-strategy-types",
      label: "Strategy types",
      render: ({ projectId }) => createElement(ProjectStrategyTypesPanel, { projectId }),
    },
    {
      key: "context-strategy-pain-point-types",
      label: "Pain point types",
      group: PAIN_POINT_ADMIN_GROUP,
      render: ({ projectId }) => createElement(ProjectPainPointTypesPanel, { projectId }),
    },
    {
      key: "context-strategy-pain-point-submission",
      label: "Pain point submission",
      group: PAIN_POINT_ADMIN_GROUP,
      render: ({ projectId }) => createElement(ProjectPainPointSubmissionPanel, { projectId }),
    },
    {
      key: "context-strategy-pain-point-scoring",
      label: "Pain point scoring",
      group: PAIN_POINT_ADMIN_GROUP,
      render: ({ projectId }) =>
        createElement(ProjectScoringSettings, { projectId, schemeKey: PAIN_POINT_SCORING_SCHEME }),
    },
  ],
};
