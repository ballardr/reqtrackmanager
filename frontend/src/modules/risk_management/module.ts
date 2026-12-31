import { createElement } from "react";

import type { TierAModuleDefinition } from "../types";
import { RISK_SCORING_SCHEME, RISK_STATUS_LABEL } from "./types";
import { lazyComponent } from "../../utils/lazyComponent";

/**
 * Module: modules/risk_management/module
 *
 * The Risk Management module's frontend registration, the mirror of `backend/app/modules/risk_management/module.py`'s
 * `MODULE_DEFINITION`. `registry.ts` discovers this file; no core file is edited to add it.
 *
 * - `routes` (project-scoped, gated on the project's enabled modules): the register (`.../risks`, the path the backend
 *   `frontend_manifest` nav entry points at) and a risk's detail page (`.../risks/:riskId`, also the `artefactPaths`
 *   target that other records' links follow).
 * - `orgAdminSections` / `projectAdminSections`: the two tiers of the Risk type vocabulary, and Risk scoring
 *   configuration (Likelihood, Consequence and Detectability levels, default model, rating bands and per-cell
 *   ratings) through core's shared `ScoringSchemeEditor` (organisation) and `ProjectScoringSettings` (project), as
 *   Stakeholders and Pain Points do.
 * - Notifications about a risk deep-link through `artefactPaths` (the generic `record` notification target), so core
 *   has no per-module case.
 *
 * `entityAccentColor` is not set: no mixed cross-module list shows a risk row (its links are shown by the shared
 * Links panel).
 */

const ProjectScoringSettings = lazyComponent(() => import("../../components/ProjectScoringSettings"), "ProjectScoringSettings");
const ScoringSchemeEditor = lazyComponent(() => import("../../components/ScoringSchemeEditor"), "ScoringSchemeEditor");
const CreateRiskDialog = lazyComponent(() => import("./CreateRiskDialog"), "CreateRiskDialog", { loading: () => null });
const OrgRiskTypesPanel = lazyComponent(() => import("./OrgRiskTypesPanel"), "OrgRiskTypesPanel");
const ProjectRiskTypesPanel = lazyComponent(() => import("./ProjectRiskTypesPanel"), "ProjectRiskTypesPanel");
const ProjectRisksPage = lazyComponent(() => import("./ProjectRisksPage"), "ProjectRisksPage");
const RiskDetailPage = lazyComponent(() => import("./RiskDetailPage"), "RiskDetailPage");

/** The Risk settings share one expandable entry in the project and organisation admin menus. */
const RISK_ADMIN_GROUP = { key: "risk-management", label: "Risk Management" };

export const moduleDefinition: TierAModuleDefinition = {
  key: "risk_management",
  linkedRecordCreators: {
    risk: { label: "Risk", render: (props) => createElement(CreateRiskDialog, props) },
  },
  artefactPaths: {
    risk: (projectId, id) => `/projects/${projectId}/modules/risk_management/risks/${id}`,
  },
  artefactListPaths: {
    risk: (projectId) => `/projects/${projectId}/modules/risk_management/risks`,
  },
  artefactStatusLabels: { risk: RISK_STATUS_LABEL },
  artefactInactiveStatuses: { risk: ["completed", "withdrawn", "abandoned", "rejected"] },
  routes: [
    { path: "/projects/:projectId/modules/risk_management/risks", element: createElement(ProjectRisksPage) },
    { path: "/projects/:projectId/modules/risk_management/risks/:riskId", element: createElement(RiskDetailPage) },
  ],
  orgAdminSections: [
    {
      key: "risk-management-types",
      label: "Risk types",
      group: RISK_ADMIN_GROUP,
      render: ({ orgId }) => createElement(OrgRiskTypesPanel, { orgId }),
    },
    {
      key: "risk-management-scoring",
      label: "Risk scoring",
      group: RISK_ADMIN_GROUP,
      render: ({ orgId }) => createElement(ScoringSchemeEditor, { orgId, schemeKey: RISK_SCORING_SCHEME }),
    },
  ],
  projectAdminSections: [
    {
      key: "risk-management-types",
      label: "Risk types",
      group: RISK_ADMIN_GROUP,
      render: ({ projectId }) => createElement(ProjectRiskTypesPanel, { projectId }),
    },
    {
      key: "risk-management-scoring",
      label: "Risk scoring",
      group: RISK_ADMIN_GROUP,
      render: ({ projectId }) => createElement(ProjectScoringSettings, { projectId, schemeKey: RISK_SCORING_SCHEME }),
    },
  ],
};
