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
import type { Perspective, Step, Workflow, WorkflowDetail, WorkflowStatus } from "./types";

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
  get(scope: WorkflowScope, workflowId: string) {
    return api.get<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}`);
  },
  step(scope: WorkflowScope, stepId: string) {
    return api.get<Step>(`${base(scope)}/steps/${stepId}`);
  },
  capabilities(scope: WorkflowScope) {
    return api.get<{ manage_workflows: boolean }>(`${base(scope)}/capabilities`);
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
