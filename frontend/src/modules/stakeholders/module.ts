import { createElement } from "react";

import type { TierAModuleDefinition } from "../types";
import { NEED_STATUS_LABEL, PERSONA_STATUS_LABEL, STAKEHOLDER_STATUS_LABEL } from "./types";
import { ORG_PERSONAS_SECTION_KEY, ORG_STAKEHOLDER_GROUPS_SECTION_KEY, ORG_STAKEHOLDERS_SECTION_KEY } from "./orgResourceKeys";
import { STAKEHOLDER_SCORING_SCHEME } from "./useStakeholderScheme";
import { lazyComponent } from "../../utils/lazyComponent";

/**
 * Module: modules/stakeholders/module
 *
 * The Stakeholders & Personas module's frontend registration (Persona, Stakeholder, Stakeholder Need, Engagements),
 * the mirror of `backend/app/modules/stakeholders/module.py`. `modules/registry.ts` discovers it
 * (`import.meta.glob('./*\/module.ts')`), so no core file is edited to add it.
 *
 * - `routes` (project-scoped, gated on the project's enabled modules): the People page (one list and New menu for
 *   Personas, Stakeholders and Groups; the per-type list routes redirect to it), the Needs page (the tab beside
 *   People), the Engagement list, and every record's detail page (a Need and an Engagement are project-scoped only, so
 *   they have no global route or organisation panel). A detail route is also used for an organisation record opened
 *   from a project, so a persona's weight override stays reachable.
 * - `globalRoutes`: the organisation-scoped detail pages, for an organisation record opened from Org Resources (no
 *   single project's enabled modules could gate them).
 * - `orgResourceSections`: the organisation Persona and Stakeholder lists and the Stakeholder group manager
 *   (organisation-level content); the project's own group manager is the `groups` route.
 * - `reportViews`: the custom on-screen views of reports S1 (the power/interest grid) and S4 (engagement staleness);
 *   each owns the `group_id` / `group_by` parameters so the generic form shows no raw id box. S2, S3 and S5 use the
 *   generic viewer.
 * - `orgAdminSections` / `projectAdminSections`: the Persona and Stakeholder type vocabulary tiers, and Stakeholder
 *   scoring configuration (Influence and Interest levels, default model, rating bands) through core's shared
 *   `ScoringSchemeEditor` (organisation) and `ProjectScoringSettings` (project), as Context & Strategy does for Pain
 *   Point scoring.
 */

const ProjectScoringSettings = lazyComponent(() => import("../../components/ProjectScoringSettings"), "ProjectScoringSettings");
const ScoringSchemeEditor = lazyComponent(() => import("../../components/ScoringSchemeEditor"), "ScoringSchemeEditor");
const CreateEngagementDialog = lazyComponent(() => import("./CreateLinkedRecordDialogs"), "CreateEngagementDialog", { loading: () => null });
const CreateFindingDialog = lazyComponent(() => import("./CreateLinkedRecordDialogs"), "CreateFindingDialog", { loading: () => null });
const CreateNeedDialog = lazyComponent(() => import("./CreateLinkedRecordDialogs"), "CreateNeedDialog", { loading: () => null });
const CreatePersonaDialog = lazyComponent(() => import("./CreateLinkedRecordDialogs"), "CreatePersonaDialog", { loading: () => null });
const CreateStakeholderDialog = lazyComponent(() => import("./CreateLinkedRecordDialogs"), "CreateStakeholderDialog", { loading: () => null });
const CreateStakeholderGroupDialog = lazyComponent(() => import("./CreateLinkedRecordDialogs"), "CreateStakeholderGroupDialog", { loading: () => null });
const EngagementDetailPage = lazyComponent(() => import("./EngagementDetailPage"), "EngagementDetailPage");
const EngagementStalenessReportView = lazyComponent(() => import("./EngagementStalenessReportView"), "EngagementStalenessReportView");
const NeedDetailPage = lazyComponent(() => import("./NeedDetailPage"), "NeedDetailPage");
const NeedsPage = lazyComponent(() => import("./NeedsPage"), "NeedsPage");
const OrgPersonasPanel = lazyComponent(() => import("./OrgPersonasPanel"), "OrgPersonasPanel");
const OrgPersonaTypesPanel = lazyComponent(() => import("./OrgPersonaTypesPanel"), "OrgPersonaTypesPanel");
const OrgStakeholdersPanel = lazyComponent(() => import("./OrgStakeholdersPanel"), "OrgStakeholdersPanel");
const OrgStakeholderTypesPanel = lazyComponent(() => import("./OrgStakeholderTypesPanel"), "OrgStakeholderTypesPanel");
const PersonaDetailPage = lazyComponent(() => import("./PersonaDetailPage"), "PersonaDetailPage");
const PowerInterestGridReportView = lazyComponent(() => import("./PowerInterestGridReportView"), "PowerInterestGridReportView");
const PeoplePage = lazyComponent(() => import("./PeoplePage"), "PeoplePage");
const PeopleRedirect = lazyComponent(() => import("./PeopleRedirect"), "PeopleRedirect");
const ProjectEngagementsPage = lazyComponent(() => import("./ProjectEngagementsPage"), "ProjectEngagementsPage");
const ProjectPersonaTypesPanel = lazyComponent(() => import("./ProjectPersonaTypesPanel"), "ProjectPersonaTypesPanel");
const ProjectStakeholderTypesPanel = lazyComponent(() => import("./ProjectStakeholderTypesPanel"), "ProjectStakeholderTypesPanel");
const ProjectStakeholderGroupsPage = lazyComponent(() => import("./ProjectStakeholderGroupsPage"), "ProjectStakeholderGroupsPage");
const StakeholderDetailPage = lazyComponent(() => import("./StakeholderDetailPage"), "StakeholderDetailPage");
const StakeholderGroupsPanel = lazyComponent(() => import("./StakeholderGroupsPanel"), "StakeholderGroupsPanel");

/** The Persona and Stakeholder settings share one expandable entry in the project and organisation admin menus. */
const STAKEHOLDER_ADMIN_GROUP = { key: "stakeholders", label: "Personas and stakeholders" };

export const moduleDefinition: TierAModuleDefinition = {
  key: "stakeholders",
  linkedRecordCreators: {
    persona: { label: "Persona", render: (props) => createElement(CreatePersonaDialog, props) },
    stakeholder: { label: "Stakeholder", render: (props) => createElement(CreateStakeholderDialog, props) },
    stakeholder_group: { label: "Stakeholder Group", render: (props) => createElement(CreateStakeholderGroupDialog, props) },
    stakeholder_need: { label: "Stakeholder Need", render: (props) => createElement(CreateNeedDialog, props) },
    engagement: { label: "Engagement", render: (props) => createElement(CreateEngagementDialog, props) },
    research_finding: { label: "Finding", render: (props) => createElement(CreateFindingDialog, props) },
  },
  artefactPaths: {
    persona: (projectId, id) => `/projects/${projectId}/modules/stakeholders/personas/${id}`,
    stakeholder: (projectId, id) => `/projects/${projectId}/modules/stakeholders/stakeholders/${id}`,
    stakeholder_need: (projectId, id) => `/projects/${projectId}/modules/stakeholders/needs/${id}`,
    stakeholder_group: (projectId, id) => `/projects/${projectId}/modules/stakeholders/groups?group=${id}`,
    // A finding opens its engagement: the list route redirects `?finding=<id>`.
    engagement: (projectId, id) => `/projects/${projectId}/modules/stakeholders/engagements/${id}`,
    research_finding: (projectId, id) => `/projects/${projectId}/modules/stakeholders/engagements?finding=${id}`,
  },
  artefactListPaths: {
    persona: (projectId) => `/projects/${projectId}/modules/stakeholders/people?kind=persona`,
    stakeholder: (projectId) => `/projects/${projectId}/modules/stakeholders/people?kind=stakeholder`,
    stakeholder_need: (projectId) => `/projects/${projectId}/modules/stakeholders/needs`,
    stakeholder_group: (projectId) => `/projects/${projectId}/modules/stakeholders/groups`,
    engagement: (projectId) => `/projects/${projectId}/modules/stakeholders/engagements`,
    // Findings are read on their engagement; the engagements list is the page that holds them.
    research_finding: (projectId) => `/projects/${projectId}/modules/stakeholders/engagements`,
  },
  artefactStatusLabels: {
    persona: PERSONA_STATUS_LABEL,
    stakeholder: STAKEHOLDER_STATUS_LABEL,
    stakeholder_need: NEED_STATUS_LABEL,
  },
  artefactInactiveStatuses: { persona: ["withdrawn"], stakeholder: ["withdrawn"], stakeholder_need: ["withdrawn"] },
  routes: [
    { path: "/projects/:projectId/modules/stakeholders/people", element: createElement(PeoplePage) },
    // The per-type lists were merged into People; these keep old bookmarks working.
    { path: "/projects/:projectId/modules/stakeholders/personas", element: createElement(PeopleRedirect, { kind: "persona" }) },
    { path: "/projects/:projectId/modules/stakeholders/personas/:personaId", element: createElement(PersonaDetailPage) },
    {
      path: "/projects/:projectId/modules/stakeholders/stakeholders",
      element: createElement(PeopleRedirect, { kind: "stakeholder" }),
    },
    {
      path: "/projects/:projectId/modules/stakeholders/stakeholders/:stakeholderId",
      element: createElement(StakeholderDetailPage),
    },
    { path: "/projects/:projectId/modules/stakeholders/groups", element: createElement(ProjectStakeholderGroupsPage) },
    { path: "/projects/:projectId/modules/stakeholders/needs", element: createElement(NeedsPage) },
    { path: "/projects/:projectId/modules/stakeholders/needs/:needId", element: createElement(NeedDetailPage) },
    { path: "/projects/:projectId/modules/stakeholders/engagements", element: createElement(ProjectEngagementsPage) },
    {
      path: "/projects/:projectId/modules/stakeholders/engagements/:engagementId",
      element: createElement(EngagementDetailPage),
    },
  ],
  globalRoutes: [
    { path: "/orgs/:organizationId/modules/stakeholders/personas/:personaId", element: createElement(PersonaDetailPage) },
    {
      path: "/orgs/:organizationId/modules/stakeholders/stakeholders/:stakeholderId",
      element: createElement(StakeholderDetailPage),
    },
  ],
  reportViews: {
    s1: { component: PowerInterestGridReportView, ownedParams: ["group_id", "group_by"] },
    s4: { component: EngagementStalenessReportView, ownedParams: ["group_id", "group_by"] },
  },
  orgResourceSections: [
    {
      key: ORG_PERSONAS_SECTION_KEY,
      label: "Personas",
      render: ({ orgId }) => createElement(OrgPersonasPanel, { orgId }),
    },
    {
      key: ORG_STAKEHOLDERS_SECTION_KEY,
      label: "Stakeholders",
      render: ({ orgId }) => createElement(OrgStakeholdersPanel, { orgId }),
    },
    {
      key: ORG_STAKEHOLDER_GROUPS_SECTION_KEY,
      label: "Stakeholder groups",
      render: ({ orgId }) => createElement(StakeholderGroupsPanel, { organizationId: orgId }),
    },
  ],
  orgAdminSections: [
    {
      key: "stakeholders-persona-types",
      label: "Persona types",
      group: STAKEHOLDER_ADMIN_GROUP,
      render: ({ orgId }) => createElement(OrgPersonaTypesPanel, { orgId }),
    },
    {
      key: "stakeholders-stakeholder-types",
      label: "Stakeholder types",
      group: STAKEHOLDER_ADMIN_GROUP,
      render: ({ orgId }) => createElement(OrgStakeholderTypesPanel, { orgId }),
    },
    {
      key: "stakeholders-stakeholder-scoring",
      label: "Stakeholder scoring",
      group: STAKEHOLDER_ADMIN_GROUP,
      render: ({ orgId }) => createElement(ScoringSchemeEditor, { orgId, schemeKey: STAKEHOLDER_SCORING_SCHEME }),
    },
  ],
  projectAdminSections: [
    {
      key: "stakeholders-persona-types",
      label: "Persona types",
      group: STAKEHOLDER_ADMIN_GROUP,
      render: ({ projectId }) => createElement(ProjectPersonaTypesPanel, { projectId }),
    },
    {
      key: "stakeholders-stakeholder-types",
      label: "Stakeholder types",
      group: STAKEHOLDER_ADMIN_GROUP,
      render: ({ projectId }) => createElement(ProjectStakeholderTypesPanel, { projectId }),
    },
    {
      key: "stakeholders-stakeholder-scoring",
      label: "Stakeholder scoring",
      group: STAKEHOLDER_ADMIN_GROUP,
      render: ({ projectId }) =>
        createElement(ProjectScoringSettings, { projectId, schemeKey: STAKEHOLDER_SCORING_SCHEME }),
    },
  ],
};
