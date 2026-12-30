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
import type { HiddenDefinition } from "../../components/RestoreOrgDefaultsButton";
import type { DrawingPlace } from "./drawingPlaces";
import type {
  ActorType, Area, AreaValues, BpmnFileFormat, CopyValues, BpmnImportPreview, CallTarget, Capabilities,
  ContentRule, Flow, FlowCheck, FlowValues, Lane, LaneActor, LaneValues, Marker,
  OrgContentSettings, OrgReviewSettings, OrgStepTypeSettings, OrgTypeSettings, ProjectContentSettings, ProjectStepTypeSettings,
  ProjectTypeSettings, StepType, TypeRule,
  WorkflowTypeDefinition, WorkflowTypeOption,
  ProjectReviewSettings, PublishPreview, PublishSource, PublishValues, RelatedRecords, Stage, Step,
  SettingChanges, StepPlace, StepValues, ViewKind, Workflow, WorkflowDetail, WorkflowRef, WorkflowStatus, WorkflowValues,
  WorkflowVersion, WorkflowVersionDetail,
} from "./types";

export type WorkflowScope = { kind: "project"; projectId: string } | { kind: "org"; organizationId: string };

export interface WorkflowListFilters extends TagListFilters, ScopeListFilters {
  search?: string;
  status?: WorkflowStatus;
  include_archived?: boolean;
  /** Names of workflow types; a workflow matches when its type is any of them. */
  types?: string[];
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
    if (filters.include_archived) params.set("include_archived", "true");
    filters.types?.forEach((name) => params.append("type", name));
    appendTagParams(params, filters);
    appendScopeParam(params, filters);
    const query = params.toString();
    return api.get<Workflow[]>(`${base(scope)}/workflows${query ? `?${query}` : ""}`);
  },
  /** One workflow; with `versionId`, the content of that kept version (read-only). */
  get(scope: WorkflowScope, workflowId: string, versionId?: string) {
    return api.get<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}${versionId ? `?version_id=${versionId}` : ""}`);
  },
  create(scope: WorkflowScope, values: WorkflowValues) {
    return api.post<WorkflowDetail>(`${base(scope)}/workflows`, values);
  },
  update(scope: WorkflowScope, workflowId: string, rowVersion: number, values: WorkflowValues) {
    return api.put<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}`, { ...values, row_version: rowVersion });
  },
  /** Stores some of the workflow's settings and nothing else; the body quotes the `row_version` it was based on (409 if stale). */
  updateSettings(scope: WorkflowScope, workflowId: string, rowVersion: number, changes: SettingChanges) {
    return api.put<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}`, { ...changes, row_version: rowVersion });
  },
  remove(scope: WorkflowScope, workflowId: string, deleteLinks = false) {
    return api.delete<void>(`${base(scope)}/workflows/${workflowId}${deleteLinks ? "?delete_links=true" : ""}`);
  },
  setViews(scope: WorkflowScope, workflowId: string, hiddenViews: ViewKind[]) {
    return api.put<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}/views`, { hidden_views: hiddenViews });
  },
  markers(scope: WorkflowScope, workflowId: string, versionId?: string) {
    return api.get<Marker[]>(`${base(scope)}/workflows/${workflowId}/markers${versionId ? `?version_id=${versionId}` : ""}`);
  },
  /** A BPMN 2.0 file or a picture of the BPMN view, or the picture of the Blueprint view. */
  viewFile(
    scope: WorkflowScope, workflowId: string, view: "bpmn" | "blueprint", format: BpmnFileFormat, versionId?: string,
  ) {
    const query = new URLSearchParams({
      ...(view === "bpmn" ? { format } : {}), ...(versionId ? { version_id: versionId } : {}),
    });
    const text = query.toString();
    return api.getForBlob(`${base(scope)}/workflows/${workflowId}/views/${view}${text ? `?${text}` : ""}`);
  },
  previewBpmnImport(scope: WorkflowScope, xml: string, title?: string) {
    return api.post<BpmnImportPreview>(`${base(scope)}/workflows/import-bpmn/preview`, { xml, title: title ?? null });
  },
  importBpmn(scope: WorkflowScope, xml: string, title?: string) {
    return api.post<WorkflowDetail>(`${base(scope)}/workflows/import-bpmn`, { xml, title: title ?? null });
  },
  addLane(scope: WorkflowScope, workflowId: string, values: LaneValues) {
    return api.post<Lane>(`${base(scope)}/workflows/${workflowId}/lanes`, values);
  },
  updateLane(
    scope: WorkflowScope, workflowId: string, laneId: string,
    changes: Partial<LaneValues> & { position?: number },
  ) {
    return api.put<Lane>(`${base(scope)}/workflows/${workflowId}/lanes/${laneId}`, changes);
  },
  actorOptions(scope: WorkflowScope, workflowId: string) {
    return api.get<{ records: LaneActor[] }>(`${base(scope)}/workflows/${workflowId}/actor-options`);
  },
  setLaneActor(scope: WorkflowScope, workflowId: string, laneId: string, actor: { type: ActorType; id: string } | null) {
    return api.put<Lane>(`${base(scope)}/workflows/${workflowId}/lanes/${laneId}/actor`, { actor });
  },
  /** Replaces where the BPMN view draws the automatic start and end events and the error boundary events. */
  setPlaces(scope: WorkflowScope, workflowId: string, places: Record<string, DrawingPlace>) {
    return api.put<{ places: Record<string, DrawingPlace> }>(`${base(scope)}/workflows/${workflowId}/places`, { places });
  },
  removeLane(scope: WorkflowScope, workflowId: string, laneId: string) {
    return api.delete<void>(`${base(scope)}/workflows/${workflowId}/lanes/${laneId}`);
  },
  addArea(scope: WorkflowScope, workflowId: string, values: AreaValues) {
    return api.post<Area>(`${base(scope)}/workflows/${workflowId}/areas`, values);
  },
  addStandardAreas(scope: WorkflowScope, workflowId: string) {
    return api.post<Area[]>(`${base(scope)}/workflows/${workflowId}/areas/standard`, {});
  },
  updateArea(scope: WorkflowScope, workflowId: string, areaId: string, changes: Partial<AreaValues> & { position?: number }) {
    return api.put<Area>(`${base(scope)}/workflows/${workflowId}/areas/${areaId}`, changes);
  },
  removeArea(scope: WorkflowScope, workflowId: string, areaId: string) {
    return api.delete<void>(`${base(scope)}/workflows/${workflowId}/areas/${areaId}`);
  },
  addStage(scope: WorkflowScope, workflowId: string, name: string) {
    return api.post<Stage>(`${base(scope)}/workflows/${workflowId}/stages`, { name });
  },
  updateStage(scope: WorkflowScope, workflowId: string, stageId: string, changes: { name?: string; position?: number }) {
    return api.put<Stage>(`${base(scope)}/workflows/${workflowId}/stages/${stageId}`, changes);
  },
  removeStage(scope: WorkflowScope, workflowId: string, stageId: string) {
    return api.delete<void>(`${base(scope)}/workflows/${workflowId}/stages/${stageId}`);
  },
  addStep(scope: WorkflowScope, workflowId: string, values: StepValues & StepPlace) {
    return api.post<Step>(`${base(scope)}/workflows/${workflowId}/steps`, values);
  },
  updateStep(
    scope: WorkflowScope, stepId: string, rowVersion: number,
    changes: Partial<StepValues> & { bpmn_x?: number | null; bpmn_y?: number | null },
  ) {
    return api.put<Step>(`${base(scope)}/steps/${stepId}`, { ...changes, row_version: rowVersion });
  },
  moveStep(scope: WorkflowScope, stepId: string, place: StepPlace) {
    return api.put<Step>(`${base(scope)}/steps/${stepId}/move`, place);
  },
  removeStep(scope: WorkflowScope, stepId: string, options: { deleteLinks?: boolean; children?: "move_up" | "delete" } = {}) {
    const query = new URLSearchParams();
    if (options.deleteLinks) query.set("delete_links", "true");
    if (options.children) query.set("children", options.children);
    const text = query.toString();
    return api.delete<void>(`${base(scope)}/steps/${stepId}${text ? `?${text}` : ""}`);
  },
  addFlow(scope: WorkflowScope, workflowId: string, values: FlowValues) {
    return api.post<Flow>(`${base(scope)}/workflows/${workflowId}/flows`, values);
  },
  updateFlow(scope: WorkflowScope, workflowId: string, flowId: string, values: Partial<FlowValues>) {
    return api.put<Flow>(`${base(scope)}/workflows/${workflowId}/flows/${flowId}`, values);
  },
  removeFlow(scope: WorkflowScope, workflowId: string, flowId: string) {
    return api.delete<void>(`${base(scope)}/workflows/${workflowId}/flows/${flowId}`);
  },
  transition(scope: WorkflowScope, workflowId: string, to: WorkflowStatus, rowVersion: number, comment: string) {
    return api.post<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}/transition`, { to, row_version: rowVersion, comment });
  },
  /** Starts a draft revision of an Approved workflow; the approved version stays in use until the revision is approved. */
  startRevision(scope: WorkflowScope, workflowId: string, rowVersion: number) {
    return api.post<WorkflowDetail>(`${base(scope)}/workflows/${workflowId}/start-revision`, { row_version: rowVersion });
  },
  check(scope: WorkflowScope, workflowId: string, versionId?: string) {
    return api.get<FlowCheck>(`${base(scope)}/workflows/${workflowId}/check${versionId ? `?version_id=${versionId}` : ""}`);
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
  callTargets(scope: WorkflowScope, workflowId: string) {
    return api.get<CallTarget[]>(`${base(scope)}/workflows/${workflowId}/call-targets`);
  },
  publishPreview(projectId: string, workflowId: string, source?: PublishSource) {
    const query = source ? `?source=${source}` : "";
    return api.get<PublishPreview>(`${base({ kind: "project", projectId })}/workflows/${workflowId}/publish${query}`);
  },
  publish(projectId: string, workflowId: string, values: PublishValues) {
    return api.post<WorkflowRef>(`${base({ kind: "project", projectId })}/workflows/${workflowId}/publish`, values);
  },
  /** A new draft workflow that starts as a copy of another, optionally replacing it. */
  copy(scope: WorkflowScope, values: CopyValues) {
    return api.post<WorkflowDetail>(`${base(scope)}/workflows/copy`, values);
  },
  /** Records that the workflow replaces another workflow of the project; an approved workflow archives it at once. */
  supersede(projectId: string, workflowId: string, replacedWorkflowId: string) {
    return api.post<WorkflowDetail>(
      `${base({ kind: "project", projectId })}/workflows/${workflowId}/supersede`, { replaced_workflow_id: replacedWorkflowId },
    );
  },
  /** Removes the record that the workflow replaces another. */
  removeSupersession(projectId: string, workflowId: string, replacedWorkflowId: string) {
    return api.delete<WorkflowDetail>(`${base({ kind: "project", projectId })}/workflows/${workflowId}/supersede/${replacedWorkflowId}`);
  },
  /** The records linked to a source workflow (by default the first the workflow replaces) and its steps. */
  relatedRecords(projectId: string, workflowId: string, sourceWorkflowId?: string, recordType?: string) {
    const params = new URLSearchParams();
    if (sourceWorkflowId) params.set("source_workflow_id", sourceWorkflowId);
    if (recordType) params.set("record_type", recordType);
    const query = params.toString();
    return api.get<RelatedRecords>(`${base({ kind: "project", projectId })}/workflows/${workflowId}/related-records${query ? `?${query}` : ""}`);
  },
  /** Links the workflow, or one of its steps, to a Pain Point or Risk it addresses. */
  addresses(projectId: string, workflowId: string, values: { record_type: string; record_id: string; step_id?: string }) {
    return api.post<void>(`${base({ kind: "project", projectId })}/workflows/${workflowId}/addresses`, values);
  },
  linkedRecords(projectId: string, workflowId: string, recordType?: string) {
    const query = recordType ? `?record_type=${encodeURIComponent(recordType)}` : "";
    return api.get<RelatedRecords>(`${base({ kind: "project", projectId })}/workflows/${workflowId}/linked-records${query}`);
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

export const workflowTypeSettingsApi = {
  project(projectId: string) {
    return api.get<ProjectTypeSettings>(`${base({ kind: "project", projectId })}/type-settings`);
  },
  setProject(projectId: string, typeRule: TypeRule | null) {
    return api.put<ProjectTypeSettings>(`${base({ kind: "project", projectId })}/type-settings`, { type_rule: typeRule });
  },
  organization(organizationId: string) {
    return api.get<OrgTypeSettings>(`${base({ kind: "org", organizationId })}/type-settings`);
  },
  setOrganization(organizationId: string, settings: OrgTypeSettings) {
    return api.put<OrgTypeSettings>(`${base({ kind: "org", organizationId })}/type-settings`, settings);
  },
};

export type WorkflowTypeSettingsApi = typeof workflowTypeSettingsApi;

export const workflowStepTypeSettingsApi = {
  project(projectId: string) {
    return api.get<ProjectStepTypeSettings>(`${base({ kind: "project", projectId })}/step-type-settings`);
  },
  setProject(projectId: string, types: StepType[] | null) {
    return api.put<ProjectStepTypeSettings>(`${base({ kind: "project", projectId })}/step-type-settings`, { common_step_types: types });
  },
  organization(organizationId: string) {
    return api.get<OrgStepTypeSettings>(`${base({ kind: "org", organizationId })}/step-type-settings`);
  },
  setOrganization(organizationId: string, settings: OrgStepTypeSettings) {
    return api.put<OrgStepTypeSettings>(`${base({ kind: "org", organizationId })}/step-type-settings`, settings);
  },
};

export type WorkflowStepTypeSettingsApi = typeof workflowStepTypeSettingsApi;

/** The workflow type lists: what a form offers, and the calls the two administration panels make. */
export const workflowTypeApi = {
  /** The types a new workflow in the scope may take, in order; a project's list is its effective one. */
  async options(scope: WorkflowScope): Promise<WorkflowTypeOption[]> {
    if (scope.kind === "project") return api.get<WorkflowTypeOption[]>(`${base(scope)}/workflow-types`);
    const rows = await api.get<{ id: string; name: string; sort_order: number; is_active: boolean; definition: string | null }[]>(
      `${base(scope)}/workflow-types`,
    );
    return rows.map((row) => ({
      id: row.id, name: row.name, display_order: row.sort_order, is_enabled: row.is_active, source: "org", definition: row.definition,
    }));
  },
};

export const orgWorkflowTypeApi = {
  list(organizationId: string) {
    return api.get<WorkflowTypeDefinition[]>(`${base({ kind: "org", organizationId })}/workflow-types`);
  },
  create(organizationId: string, name: string, definition?: string) {
    return api.post<WorkflowTypeDefinition>(`${base({ kind: "org", organizationId })}/workflow-types`, {
      name, definition: definition ?? null,
    });
  },
  move(organizationId: string, typeId: string, position: number) {
    return api.post<WorkflowTypeDefinition>(`${base({ kind: "org", organizationId })}/workflow-types/${typeId}/move`, { position });
  },
  update(organizationId: string, typeId: string, values: { name?: string; is_active?: boolean; definition?: string }) {
    return api.patch<WorkflowTypeDefinition>(`${base({ kind: "org", organizationId })}/workflow-types/${typeId}`, values);
  },
  delete(organizationId: string, typeId: string) {
    return api.delete<void>(`${base({ kind: "org", organizationId })}/workflow-types/${typeId}`);
  },
};

export const projectWorkflowTypeApi = {
  list(projectId: string) {
    return api.get<WorkflowTypeOption[]>(`${base({ kind: "project", projectId })}/workflow-types`);
  },
  createLocal(projectId: string, name: string, displayOrder?: number, definition?: string) {
    return api.post<unknown>(`${base({ kind: "project", projectId })}/workflow-types`, {
      name, display_order: displayOrder ?? null, definition: definition ?? null,
    });
  },
  override(
    projectId: string, typeRefId: string,
    values: { name?: string | null; display_order?: number | null; is_enabled?: boolean | null; definition?: string | null },
  ) {
    return api.put<unknown>(`${base({ kind: "project", projectId })}/workflow-types/${typeRefId}`, values);
  },
  move(projectId: string, typeRefId: string, position: number) {
    return api.post<unknown>(`${base({ kind: "project", projectId })}/workflow-types/${typeRefId}/move`, { position });
  },
  delete(projectId: string, typeRefId: string) {
    return api.delete<void>(`${base({ kind: "project", projectId })}/workflow-types/${typeRefId}`);
  },
  listHidden(projectId: string) {
    return api.get<HiddenDefinition[]>(`${base({ kind: "project", projectId })}/workflow-types/hidden`);
  },
  restore(projectId: string, orgTypeIds?: string[]) {
    return api.post<unknown>(`${base({ kind: "project", projectId })}/workflow-types/restore`, { org_type_ids: orgTypeIds ?? null });
  },
};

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
