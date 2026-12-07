/**
 * Module: modules/workflow_capture/api
 *
 * The calls the module's pages make to `backend/app/modules/workflow_capture/{project_router,router}.py`. A record
 * belongs to a project or to the organisation and both routers serve the same paths, so a `WorkflowScope` picks the
 * base address once.
 */
import { api } from "../../api/client";
import { appendScopeParam, type ScopeListFilters } from "../../api/projectScope";
import { appendTagParams, type TagListFilters } from "../../api/tags";
import type { FileAsset } from "../../api/types";
import type {
  Capabilities, OrgApprovalSettings, Perspective, ProjectApprovalSettings, RevisionView, Step, Workflow, WorkflowDetail,
  WorkflowStatus, WorkflowVersion, WorkflowVersionDetail,
} from "./types";

export type WorkflowScope = { kind: "project"; projectId: string } | { kind: "org"; organizationId: string };

export interface WorkflowListFilters extends TagListFilters, ScopeListFilters {
  search?: string;
  status?: WorkflowStatus;
  perspective?: Perspective;
  include_archived?: boolean;
}

function base(scope: WorkflowScope): string {
  return scope.kind === "project"
    ? `/api/v1/projects/${scope.projectId}/modules/workflow_capture`
    : `/api/v1/orgs/${scope.organizationId}/modules/workflow_capture`;
}

export const workflowApi = {
  list(scope: WorkflowScope, filters: WorkflowListFilters = {}) {
    const params = new URLSearchParams();
    if (filters.search) params.set("search", filters.search);
    if (filters.status) params.set("status", filters.status);
    if (filters.perspective) params.set("perspective", filters.perspective);
    if (filters.include_archived) params.set("include_archived", "true");
    appendTagParams(params, filters);
    appendScopeParam(params, filters);
    const query = params.toString();
    return api.get<Workflow[]>(`${base(scope)}/workflows${query ? `?${query}` : ""}`);
  },
  get(scope: WorkflowScope, workflowId: string, view?: RevisionView) {
    return api.get<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}${view ? `?view=${view}` : ""}`);
  },
  transition(scope: WorkflowScope, workflowId: string, to: WorkflowStatus, rowVersion: number, comment: string) {
    return api.post<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}/transition`, { to, row_version: rowVersion, comment });
  },
  versions(scope: WorkflowScope, workflowId: string) {
    return api.get<WorkflowVersion[]>(`${base(scope)}/workflows/${workflowId}/versions`);
  },
  version(scope: WorkflowScope, workflowId: string, versionId: string) {
    return api.get<WorkflowVersionDetail>(`${base(scope)}/workflows/${workflowId}/versions/${versionId}`);
  },
  saveVersion(scope: WorkflowScope, workflowId: string, comment: string) {
    return api.post<WorkflowVersionDetail>(`${base(scope)}/workflows/${workflowId}/versions`, { comment });
  },
  restoreVersion(scope: WorkflowScope, workflowId: string, versionId: string, rowVersion: number, linkedSteps?: "keep" | "delete") {
    return api.post<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}/versions/${versionId}/restore`, {
      row_version: rowVersion, linked_steps: linkedSteps ?? null,
    });
  },
  discardRevision(scope: WorkflowScope, workflowId: string, rowVersion: number, deleteLinks = false) {
    return api.post<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}/discard-revision`, {
      row_version: rowVersion, delete_links: deleteLinks,
    });
  },
  step(scope: WorkflowScope, stepId: string) {
    return api.get<Step>(`${base(scope)}/steps/${stepId}`);
  },
  capabilities(scope: WorkflowScope) {
    return api.get<Capabilities>(`${base(scope)}/capabilities`);
  },
  files(scope: WorkflowScope, workflowId: string) {
    return api.get<FileAsset[]>(`${base(scope)}/workflows/${workflowId}/files`);
  },
  uploadFile(scope: WorkflowScope, workflowId: string, file: File) {
    return api.postFile<FileAsset>(`${base(scope)}/workflows/${workflowId}/files`, file);
  },
  removeFile(scope: WorkflowScope, workflowId: string, fileId: string) {
    return api.delete<void>(`${base(scope)}/workflows/${workflowId}/files/${fileId}`);
  },
};

export type WorkflowApi = typeof workflowApi;

export const workflowSettingsApi = {
  project(projectId: string) {
    return api.get<ProjectApprovalSettings>(`${base({ kind: "project", projectId })}/approval-settings`);
  },
  setProject(projectId: string, approvalRequired: boolean | null) {
    return api.put<ProjectApprovalSettings>(`${base({ kind: "project", projectId })}/approval-settings`, {
      approval_required: approvalRequired,
    });
  },
  organization(organizationId: string) {
    return api.get<OrgApprovalSettings>(`${base({ kind: "org", organizationId })}/approval-settings`);
  },
  setOrganization(organizationId: string, settings: OrgApprovalSettings) {
    return api.put<OrgApprovalSettings>(`${base({ kind: "org", organizationId })}/approval-settings`, settings);
  },
};

export type WorkflowSettingsApi = typeof workflowSettingsApi;
