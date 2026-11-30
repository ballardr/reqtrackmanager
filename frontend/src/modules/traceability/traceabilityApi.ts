/**
 * Module: modules/traceability/traceabilityApi
 *
 * Thin wrappers over `api` (frontend/src/api/client.ts) for the traceability rule, status, matrix and coverage
 * endpoints of `backend/app/modules/traceability/{rules_router,matrix_router}.py`: a profile's rules and matrices under
 * the organisation, a project's own with the ones in effect for it, record status, matrix views and files, and coverage.
 * A change to a rule notifies `api/recordChanges`, since every status computed from it is then stale.
 */
import { api } from "../../api/client";
import { projectScopeQuery, type ProjectScope } from "../../api/projectScope";
import { notifyRecordRelationsChanged } from "../../api/recordChanges";
import type { ReportFileKind } from "../../api/reports";
import { inIdBatches } from "../../utils/idBatches";
import type {
  Coverage,
  EffectiveMatrix,
  EffectiveRule,
  Hierarchy,
  Matrix,
  MatrixDefinition,
  MatrixLayout,
  MatrixOptions,
  MatrixValues,
  MatrixView,
  PresetValues,
  ProjectMatrices,
  ProjectRules,
  RecordStatus,
  Rule,
  RuleEvaluation,
  RuleNode,
  RuleOptions,
  RuleValues,
  StatusPageQuery,
  TypeStatus,
} from "./ruleTypes";

const orgBase = (organizationId: string) => `/api/v1/orgs/${organizationId}/modules/traceability`;
const projectBase = (projectId: string) => `/api/v1/projects/${projectId}/modules/traceability`;
const profileBase = (organizationId: string, profileId: string) => `${orgBase(organizationId)}/profiles/${profileId}`;

/** Marks every computed status stale, then passes the answer on. */
function changed<T>(answer: T): T {
  notifyRecordRelationsChanged();
  return answer;
}

/** Rules a governance profile owns. */
export const profileRuleApi = {
  options: (organizationId: string) => api.get<RuleOptions>(`${orgBase(organizationId)}/rules/options`),
  preset: (organizationId: string, key: string, values: PresetValues) =>
    api.post<{ requires: RuleNode | null }>(`${orgBase(organizationId)}/rules/presets/${key}`, values),
  list: (organizationId: string, profileId: string) => api.get<Rule[]>(`${profileBase(organizationId, profileId)}/rules`),
  create: (organizationId: string, profileId: string, values: RuleValues) =>
    api.post<Rule>(`${profileBase(organizationId, profileId)}/rules`, values),
  update: (organizationId: string, profileId: string, ruleId: string, values: Partial<RuleValues>) =>
    api.patch<Rule>(`${profileBase(organizationId, profileId)}/rules/${ruleId}`, values),
  remove: (organizationId: string, profileId: string, ruleId: string) =>
    api.delete<void>(`${profileBase(organizationId, profileId)}/rules/${ruleId}`),
};

/** The rules in effect for a project, and what they find. */
export const ruleApi = {
  list: (projectId: string) => api.get<ProjectRules>(`${projectBase(projectId)}/rules`),
  options: (projectId: string) => api.get<RuleOptions>(`${projectBase(projectId)}/rules/options`),
  preset: (projectId: string, key: string, values: PresetValues) =>
    api.post<{ requires: RuleNode | null }>(`${projectBase(projectId)}/rules/presets/${key}`, values),
  create: (projectId: string, values: RuleValues) =>
    api.post<EffectiveRule>(`${projectBase(projectId)}/rules`, values).then(changed),
  update: (projectId: string, ruleId: string, values: Partial<RuleValues>) =>
    api.patch<EffectiveRule>(`${projectBase(projectId)}/rules/${ruleId}`, values).then(changed),
  remove: (projectId: string, ruleId: string) => api.delete<void>(`${projectBase(projectId)}/rules/${ruleId}`).then(changed),
  hide: (projectId: string, ruleId: string) =>
    api.post<EffectiveRule>(`${projectBase(projectId)}/rules/${ruleId}/hide`).then(changed),
  restore: (projectId: string, ruleIds: string[] | null) =>
    api.post<ProjectRules>(`${projectBase(projectId)}/rules/restore`, { rule_ids: ruleIds }).then(changed),
  evaluation: (projectId: string, ruleId: string, scope: ProjectScope) => {
    const query = projectScopeQuery(scope);
    return api.get<RuleEvaluation>(`${projectBase(projectId)}/rules/${ruleId}/evaluation${query ? `?${query}` : ""}`);
  },
  hierarchy: (projectId: string) => api.get<Hierarchy>(`${projectBase(projectId)}/rules/hierarchy`),
};

/** Records' traceability status, computed on each read. */
export const statusApi = {
  record: (projectId: string, artefactType: string, recordId: string) =>
    api.get<RecordStatus>(`${projectBase(projectId)}/status/${artefactType}/${recordId}`),
  /** Every record of a type, or the records named (in batches), in the project or the projects of `scope`. */
  async type(projectId: string, artefactType: string, options: { recordIds?: string[]; scope?: ProjectScope } = {}): Promise<TypeStatus> {
    const { recordIds, scope = "this" } = options;
    const ask = (ids: string[] | undefined) => {
      const query = new URLSearchParams(projectScopeQuery(scope));
      for (const id of ids ?? []) query.append("record_id", id);
      const text = query.toString();
      return api.get<TypeStatus>(`${projectBase(projectId)}/status/${artefactType}${text ? `?${text}` : ""}`);
    };
    const parts = recordIds ? await inIdBatches(recordIds, ask) : [await ask(undefined)];
    return {
      artefact_type: artefactType,
      records: parts.flatMap((part) => part.records),
      total: parts.reduce((sum, part) => sum + part.total, 0),
      unevaluated_rules: [...new Set(parts.flatMap((part) => part.unevaluated_rules))],
      cross_project_counting: parts[0]?.cross_project_counting ?? null,
    };
  },
  /** One page of a type's records, filtered and ordered by the server, which judges only what the page needs. */
  page: (projectId: string, artefactType: string, scope: ProjectScope, query: StatusPageQuery) => {
    const params = new URLSearchParams(projectScopeQuery(scope));
    if (query.status) params.set("status", query.status);
    if (query.sort) params.set("sort", query.sort);
    if (query.order) params.set("order", query.order);
    params.set("limit", String(query.limit));
    params.set("offset", String(query.offset));
    return api.get<TypeStatus>(`${projectBase(projectId)}/status/${artefactType}?${params.toString()}`);
  },
};

/** The parts of the coverage read, each computed separately. */
export type CoveragePart = "types" | "matrices";

/** What a matrix view or file is asked for: the layout, a page of rows and the first column's list filters. */
export interface MatrixViewQuery {
  layout: MatrixLayout;
  offset?: number;
  limit?: number;
  gapsOnly?: boolean;
  /** The list filter and project scope, as `utils/listFilterParams` writes them. */
  filters?: string;
}

function viewParams(query: MatrixViewQuery): URLSearchParams {
  const params = new URLSearchParams(query.filters ?? "");
  params.set("layout", query.layout);
  if (query.offset) params.set("offset", String(query.offset));
  if (query.limit) params.set("limit", String(query.limit));
  if (query.gapsOnly) params.set("gaps_only", "true");
  return params;
}

/** A matrix to generate: a saved one by id, or a definition not saved. */
export type MatrixTarget = { id: string } | { definition: MatrixDefinition };

export const matrixApi = {
  list: (projectId: string) => api.get<ProjectMatrices>(`${projectBase(projectId)}/matrices`),
  options: (projectId: string) => api.get<MatrixOptions>(`${projectBase(projectId)}/matrices/options`),
  create: (projectId: string, values: MatrixValues) => api.post<EffectiveMatrix>(`${projectBase(projectId)}/matrices`, values),
  update: (projectId: string, matrixId: string, values: Partial<MatrixValues>) =>
    api.patch<EffectiveMatrix>(`${projectBase(projectId)}/matrices/${matrixId}`, values),
  remove: (projectId: string, matrixId: string) => api.delete<void>(`${projectBase(projectId)}/matrices/${matrixId}`),
  hide: (projectId: string, matrixId: string) => api.post<EffectiveMatrix>(`${projectBase(projectId)}/matrices/${matrixId}/hide`),
  restore: (projectId: string, matrixIds: string[] | null) =>
    api.post<ProjectMatrices>(`${projectBase(projectId)}/matrices/restore`, { matrix_ids: matrixIds }),
  view: (projectId: string, target: MatrixTarget, query: MatrixViewQuery) => {
    const params = viewParams(query).toString();
    return "id" in target
      ? api.get<MatrixView>(`${projectBase(projectId)}/matrices/${target.id}/view?${params}`)
      : api.post<MatrixView>(`${projectBase(projectId)}/matrix-view?${params}`, { definition: target.definition });
  },
  export: (projectId: string, target: MatrixTarget, query: MatrixViewQuery, format: ReportFileKind) => {
    const params = viewParams(query);
    params.set("format", format);
    return "id" in target
      ? api.getForBlob(`${projectBase(projectId)}/matrices/${target.id}/export?${params.toString()}`)
      : api.postForBlob(`${projectBase(projectId)}/matrix-export?${params.toString()}`, { definition: target.definition });
  },
  /** One part of the coverage, `types` or `matrices`; the other comes back empty. */
  coverage: (projectId: string, part: CoveragePart) => api.get<Coverage>(`${projectBase(projectId)}/coverage?include=${part}`),
};

/** Matrices a governance profile owns. */
export const profileMatrixApi = {
  options: (organizationId: string) => api.get<MatrixOptions>(`${orgBase(organizationId)}/matrices/options`),
  list: (organizationId: string, profileId: string) => api.get<Matrix[]>(`${profileBase(organizationId, profileId)}/matrices`),
  create: (organizationId: string, profileId: string, values: MatrixValues) =>
    api.post<Matrix>(`${profileBase(organizationId, profileId)}/matrices`, values),
  update: (organizationId: string, profileId: string, matrixId: string, values: Partial<MatrixValues>) =>
    api.patch<Matrix>(`${profileBase(organizationId, profileId)}/matrices/${matrixId}`, values),
  remove: (organizationId: string, profileId: string, matrixId: string) =>
    api.delete<void>(`${profileBase(organizationId, profileId)}/matrices/${matrixId}`),
};
