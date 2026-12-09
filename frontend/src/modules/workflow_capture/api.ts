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
  ActorType, AdoptPreview, AdoptValues, DeriveValues, LaneActor, RelatedRecords,
  Blueprint, BlueprintSave, CallTarget, Capabilities, ContentRule, Diagram, DiagramFileFormat, DiagramKind, Drawing, DrawingConvert, DrawingSave,
  Flow, FlowCheck, FlowValues, Lane, LaneValues, OrgApprovalSettings, OrgContentSettings, Perspective,
  OrgReviewSettings, ProjectApprovalSettings, PublishPreview, PublishSource, PublishValues, WorkflowRef, ProjectContentSettings, ProjectReviewSettings, RevisionView, Stage, Step,
  StepValues, Workflow, WorkflowDetail,
  WorkflowStatus, WorkflowValues, WorkflowVersion, WorkflowVersionDetail,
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

function diagramPath(scope: WorkflowScope, workflowId: string, diagramId: string): string {
  return `${base(scope)}/workflows/${workflowId}/diagrams/${diagramId}`;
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
  create(scope: WorkflowScope, values: WorkflowValues, activate = false) {
    return api.post<WorkflowDetail>(`${base(scope)}/workflows`, { ...values, activate });
  },
  update(scope: WorkflowScope, workflowId: string, rowVersion: number, values: WorkflowValues) {
    return api.put<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}`, { ...values, row_version: rowVersion });
  },
  remove(scope: WorkflowScope, workflowId: string, deleteLinks = false) {
    return api.delete<void>(`${base(scope)}/workflows/${workflowId}${deleteLinks ? "?delete_links=true" : ""}`);
  },
  addDiagram(scope: WorkflowScope, workflowId: string, name: string, isPrimary = false, kind: DiagramKind = "written") {
    return api.post<Diagram>(`${base(scope)}/workflows/${workflowId}/diagrams`, { name, kind, is_primary: isPrimary });
  },
  drawing(scope: WorkflowScope, workflowId: string, diagramId: string, view?: RevisionView) {
    return api.get<Drawing>(`${diagramPath(scope, workflowId, diagramId)}/bpmn${view ? `?view=${view}` : ""}`);
  },
  saveDrawing(scope: WorkflowScope, workflowId: string, diagramId: string, values: DrawingSave) {
    return api.put<Drawing>(`${diagramPath(scope, workflowId, diagramId)}/bpmn`, values);
  },
  blueprint(scope: WorkflowScope, workflowId: string, diagramId: string, view?: RevisionView) {
    return api.get<Blueprint>(`${diagramPath(scope, workflowId, diagramId)}/blueprint${view ? `?view=${view}` : ""}`);
  },
  saveBlueprint(scope: WorkflowScope, workflowId: string, diagramId: string, values: BlueprintSave) {
    return api.put<Blueprint>(`${diagramPath(scope, workflowId, diagramId)}/blueprint`, values);
  },
  addStage(scope: WorkflowScope, workflowId: string, diagramId: string, name: string) {
    return api.post<Stage>(`${diagramPath(scope, workflowId, diagramId)}/stages`, { name });
  },
  updateStage(
    scope: WorkflowScope, workflowId: string, diagramId: string, stageId: string,
    changes: { name?: string; position?: number },
  ) {
    return api.put<Stage>(`${diagramPath(scope, workflowId, diagramId)}/stages/${stageId}`, changes);
  },
  removeStage(scope: WorkflowScope, workflowId: string, diagramId: string, stageId: string) {
    return api.delete<void>(`${diagramPath(scope, workflowId, diagramId)}/stages/${stageId}`);
  },
  importDiagram(scope: WorkflowScope, workflowId: string, name: string, xml: string) {
    return api.post<Drawing>(`${base(scope)}/workflows/${workflowId}/diagrams/import`, { name, xml });
  },
  convertDiagram(scope: WorkflowScope, workflowId: string, diagramId: string, values: DrawingConvert) {
    return api.post<Drawing>(`${diagramPath(scope, workflowId, diagramId)}/convert`, values);
  },
  diagramFile(
    scope: WorkflowScope, workflowId: string, diagramId: string, format: DiagramFileFormat, view?: RevisionView,
  ) {
    const query = new URLSearchParams({ format, ...(view ? { view } : {}) });
    return api.getForBlob(`${diagramPath(scope, workflowId, diagramId)}/file?${query.toString()}`);
  },
  updateDiagram(
    scope: WorkflowScope, workflowId: string, diagramId: string, rowVersion: number,
    changes: { name?: string; position?: number; is_primary?: boolean },
  ) {
    return api.put<Diagram>(diagramPath(scope, workflowId, diagramId), { ...changes, row_version: rowVersion });
  },
  removeDiagram(scope: WorkflowScope, workflowId: string, diagramId: string, deleteLinks = false) {
    return api.delete<void>(`${diagramPath(scope, workflowId, diagramId)}${deleteLinks ? "?delete_links=true" : ""}`);
  },
  addLane(scope: WorkflowScope, workflowId: string, diagramId: string, values: LaneValues) {
    return api.post<Lane>(`${diagramPath(scope, workflowId, diagramId)}/lanes`, values);
  },
  updateLane(
    scope: WorkflowScope, workflowId: string, diagramId: string, laneId: string,
    changes: Partial<LaneValues> & { position?: number },
  ) {
    return api.put<Lane>(`${diagramPath(scope, workflowId, diagramId)}/lanes/${laneId}`, changes);
  },
  actorOptions(scope: WorkflowScope, workflowId: string) {
    return api.get<{ records: LaneActor[] }>(`${base(scope)}/workflows/${workflowId}/actor-options`);
  },
  setLaneActor(
    scope: WorkflowScope, workflowId: string, diagramId: string, laneId: string,
    actor: { type: ActorType; id: string } | null,
  ) {
    return api.put<Lane>(`${diagramPath(scope, workflowId, diagramId)}/lanes/${laneId}/actor`, { actor });
  },
  removeLane(scope: WorkflowScope, workflowId: string, diagramId: string, laneId: string) {
    return api.delete<void>(`${diagramPath(scope, workflowId, diagramId)}/lanes/${laneId}`);
  },
  addStep(scope: WorkflowScope, workflowId: string, diagramId: string, values: StepValues, position?: number) {
    return api.post<Step>(`${diagramPath(scope, workflowId, diagramId)}/steps`, {
      ...values, position: position ?? null,
    });
  },
  updateStep(scope: WorkflowScope, stepId: string, rowVersion: number, changes: Partial<StepValues> & { position?: number }) {
    return api.put<Step>(`${base(scope)}/steps/${stepId}`, { ...changes, row_version: rowVersion });
  },
  removeStep(scope: WorkflowScope, stepId: string, deleteLinks = false) {
    return api.delete<void>(`${base(scope)}/steps/${stepId}${deleteLinks ? "?delete_links=true" : ""}`);
  },
  addFlow(scope: WorkflowScope, workflowId: string, diagramId: string, values: FlowValues) {
    return api.post<Flow>(`${diagramPath(scope, workflowId, diagramId)}/flows`, values);
  },
  updateFlow(scope: WorkflowScope, workflowId: string, diagramId: string, flowId: string, values: FlowValues) {
    return api.put<Flow>(`${diagramPath(scope, workflowId, diagramId)}/flows/${flowId}`, values);
  },
  removeFlow(scope: WorkflowScope, workflowId: string, diagramId: string, flowId: string) {
    return api.delete<void>(`${diagramPath(scope, workflowId, diagramId)}/flows/${flowId}`);
  },
  transition(scope: WorkflowScope, workflowId: string, to: WorkflowStatus, rowVersion: number, comment: string) {
    return api.post<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}/transition`, { to, row_version: rowVersion, comment });
  },
  check(scope: WorkflowScope, workflowId: string, view?: RevisionView) {
    return api.get<FlowCheck>(`${base(scope)}/workflows/${workflowId}/check${view ? `?view=${view}` : ""}`);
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
  callTargets(scope: WorkflowScope, workflowId: string, diagramId: string) {
    return api.get<CallTarget[]>(`${diagramPath(scope, workflowId, diagramId)}/call-targets`);
  },
  publishPreview(projectId: string, workflowId: string, source?: PublishSource) {
    const query = source ? `?source=${source}` : "";
    return api.get<PublishPreview>(`${base({ kind: "project", projectId })}/workflows/${workflowId}/publish${query}`);
  },
  publish(projectId: string, workflowId: string, values: PublishValues) {
    return api.post<WorkflowRef>(`${base({ kind: "project", projectId })}/workflows/${workflowId}/publish`, values);
  },
  derive(scope: WorkflowScope, values: DeriveValues) {
    return api.post<WorkflowDetail>(`${base(scope)}/workflows/derive`, values);
  },
  adoptPreview(scope: WorkflowScope, workflowId: string) {
    return api.get<AdoptPreview>(`${base(scope)}/workflows/${workflowId}/adopt`);
  },
  adopt(scope: WorkflowScope, workflowId: string, values: AdoptValues) {
    return api.post<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}/adopt`, values);
  },
  linkedRecords(projectId: string, workflowId: string, recordType?: string) {
    const query = recordType ? `?record_type=${encodeURIComponent(recordType)}` : "";
    return api.get<RelatedRecords>(`${base({ kind: "project", projectId })}/workflows/${workflowId}/linked-records${query}`);
  },
  relatedRecords(projectId: string, proposalId: string, recordType?: string) {
    const query = recordType ? `?record_type=${encodeURIComponent(recordType)}` : "";
    return api.get<RelatedRecords>(`${base({ kind: "project", projectId })}/workflows/${proposalId}/related-records${query}`);
  },
  addresses(projectId: string, proposalId: string, values: { record_type: string; record_id: string; step_id?: string }) {
    return api.post<void>(`${base({ kind: "project", projectId })}/workflows/${proposalId}/addresses`, values);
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

export const workflowContentSettingsApi = {
  project(projectId: string) {
    return api.get<ProjectContentSettings>(`${base({ kind: "project", projectId })}/content-settings`);
  },
  setProject(projectId: string, contentRule: ContentRule | null) {
    return api.put<ProjectContentSettings>(`${base({ kind: "project", projectId })}/content-settings`, {
      content_rule: contentRule,
    });
  },
  organization(organizationId: string) {
    return api.get<OrgContentSettings>(`${base({ kind: "org", organizationId })}/content-settings`);
  },
  setOrganization(organizationId: string, settings: OrgContentSettings) {
    return api.put<OrgContentSettings>(`${base({ kind: "org", organizationId })}/content-settings`, settings);
  },
};

export type WorkflowContentSettingsApi = typeof workflowContentSettingsApi;

export const workflowReviewSettingsApi = {
  project(projectId: string) {
    return api.get<ProjectReviewSettings>(`${base({ kind: "project", projectId })}/review-settings`);
  },
  setProject(projectId: string, reviewGuard: boolean | null) {
    return api.put<ProjectReviewSettings>(`${base({ kind: "project", projectId })}/review-settings`, {
      review_guard: reviewGuard,
    });
  },
  organization(organizationId: string) {
    return api.get<OrgReviewSettings>(`${base({ kind: "org", organizationId })}/review-settings`);
  },
  setOrganization(organizationId: string, settings: OrgReviewSettings) {
    return api.put<OrgReviewSettings>(`${base({ kind: "org", organizationId })}/review-settings`, settings);
  },
};

export type WorkflowReviewSettingsApi = typeof workflowReviewSettingsApi;
