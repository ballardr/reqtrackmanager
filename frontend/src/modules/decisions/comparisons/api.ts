/**
 * Module: modules/decisions/comparisons/api
 *
 * Every call the options comparison screens make to `backend/app/modules/decisions/comparisons/`, for a project and for an
 * organisation.
 *
 * Design decisions: every write to a comparison quotes the `row_version` the person was looking at, so a change made meanwhile
 * is refused and not overwritten. Comments, tags, links, end states and the copy use the shared record calls.
 */
import { api } from "../../../api/client";
import { appendScopeParam, type ScopeListFilters } from "../../../api/projectScope";
import { appendTagParams, type TagListFilters } from "../../../api/tags";
import type { FileAsset } from "../../../api/types";
import type { HiddenDefinition } from "../../../components/RestoreOrgDefaultsButton";
import type {
  Comparison,
  ComparisonCreateValues,
  ComparisonSettings,
  ComparisonSettingsChoices,
  ComparisonStatus,
  ComparisonTypeEntry,
  ComparisonUpdateValues,
  ComparisonVersion,
  ComparisonVersionsPage,
  ConcludeValues,
  ConclusionCheck,
  ConclusionWarning,
  Criteria,
  DecisionCreated,
  OrgComparisonSettings,
  OrgComparisonType,
  Ranking,
  SupportingComparison,
  TypeTemplate,
} from "./types";

const projectBase = (projectId: string) => `/api/v1/projects/${projectId}/modules/decisions`;
const orgBase = (organizationId: string) => `/api/v1/orgs/${organizationId}/modules/decisions`;
/** The address of one comparison. */
export const comparisonUrl = (projectId: string, comparisonId: string) => `${projectBase(projectId)}/comparisons/${comparisonId}`;

// --- records ----------------------------------------------------------------------------------------------------------

export interface ComparisonListFilters extends TagListFilters, ScopeListFilters {
  comparison_type_id?: string;
  status?: ComparisonStatus;
  /** The caller's own comparisons and those of the groups they belong to. */
  owner_mine?: boolean;
  /** Unfinished ones past their due date. */
  overdue?: boolean;
  search?: string;
  include_archived?: boolean;
}

export function listComparisons(projectId: string, filters: ComparisonListFilters = {}) {
  const params = new URLSearchParams();
  if (filters.comparison_type_id) params.set("comparison_type_id", filters.comparison_type_id);
  if (filters.status) params.set("status", filters.status);
  if (filters.owner_mine) params.set("owner_mine", "true");
  if (filters.overdue) params.set("overdue", "true");
  if (filters.search) params.set("search", filters.search);
  if (filters.include_archived) params.set("include_archived", "true");
  appendTagParams(params, filters);
  appendScopeParam(params, filters);
  const query = params.toString();
  return api.get<Comparison[]>(`${projectBase(projectId)}/comparisons${query ? `?${query}` : ""}`);
}

export function createComparison(projectId: string, values: ComparisonCreateValues) {
  return api.post<Comparison>(`${projectBase(projectId)}/comparisons`, values);
}

export function getComparison(projectId: string, comparisonId: string) {
  return api.get<Comparison>(comparisonUrl(projectId, comparisonId));
}

export function updateComparison(projectId: string, comparison: Comparison, values: ComparisonUpdateValues) {
  return api.put<Comparison>(comparisonUrl(projectId, comparison.id), { row_version: comparison.row_version, ...values });
}

/** The comparisons that support a Decision, each with what it recommends. */
export function listSupportingComparisons(projectId: string, decisionId: string) {
  return api.get<SupportingComparison[]>(`${projectBase(projectId)}/${decisionId}/comparisons`);
}

// --- parts ------------------------------------------------------------------------------------------------------------

export function getCriteria(projectId: string, comparisonId: string) {
  return api.get<Criteria>(`${comparisonUrl(projectId, comparisonId)}/criteria`);
}

export function getRanking(projectId: string, comparisonId: string) {
  return api.get<Ranking>(`${comparisonUrl(projectId, comparisonId)}/ranking`);
}

/** Gives a comparison with no criteria of its own those of its type's template. */
export function applyTemplate(projectId: string, comparison: Comparison) {
  return api.post<{ criteria_added: number; notices: string[] }>(
    `${comparisonUrl(projectId, comparison.id)}/apply-template`, { row_version: comparison.row_version },
  );
}

// --- moves ------------------------------------------------------------------------------------------------------------

export function startComparison(projectId: string, comparison: Comparison) {
  return api.post<Comparison>(`${comparisonUrl(projectId, comparison.id)}/start`, { row_version: comparison.row_version });
}

export function getConclusionCheck(projectId: string, comparisonId: string) {
  return api.get<ConclusionCheck>(`${comparisonUrl(projectId, comparisonId)}/conclusion-check`);
}

/** Concludes the comparison; the answer names the version stored and repeats its warnings. */
export function concludeComparison(projectId: string, comparison: Comparison, values: ConcludeValues) {
  return api.post<Comparison & { version_number: number; warnings: ConclusionWarning[] }>(
    `${comparisonUrl(projectId, comparison.id)}/conclude`, { row_version: comparison.row_version, ...values },
  );
}

export function approveComparison(projectId: string, comparison: Comparison, comment?: string) {
  return api.post<Comparison>(`${comparisonUrl(projectId, comparison.id)}/approve`, {
    row_version: comparison.row_version, comment: comment || null,
  });
}

export function returnComparison(projectId: string, comparison: Comparison, reason: string) {
  return api.post<Comparison>(`${comparisonUrl(projectId, comparison.id)}/return`, { row_version: comparison.row_version, reason });
}

export function reopenComparison(projectId: string, comparison: Comparison, reason: string) {
  return api.post<Comparison>(`${comparisonUrl(projectId, comparison.id)}/reopen`, { row_version: comparison.row_version, reason });
}

/** Creates a draft Decision with the comparison's words and links the two. */
export function createDecisionFromComparison(projectId: string, comparisonId: string, values: { decision_type_id: string; title: string }) {
  return api.post<DecisionCreated>(`${comparisonUrl(projectId, comparisonId)}/decision`, values);
}

// --- versions ---------------------------------------------------------------------------------------------------------

export function listVersions(projectId: string, comparisonId: string, limit: number) {
  return api.get<ComparisonVersionsPage>(`${comparisonUrl(projectId, comparisonId)}/versions?limit=${limit}`);
}

export function getVersion(projectId: string, comparisonId: string, versionNumber: number) {
  return api.get<ComparisonVersion>(`${comparisonUrl(projectId, comparisonId)}/versions/${versionNumber}`);
}

// --- files ------------------------------------------------------------------------------------------------------------

export function listComparisonFiles(projectId: string, comparisonId: string) {
  return api.get<FileAsset[]>(`${comparisonUrl(projectId, comparisonId)}/files`);
}

export function uploadComparisonFile(projectId: string, comparisonId: string, file: File) {
  return api.postFile<FileAsset>(`${comparisonUrl(projectId, comparisonId)}/files`, file);
}

export function removeComparisonFile(projectId: string, comparisonId: string, fileId: string) {
  return api.delete<void>(`${comparisonUrl(projectId, comparisonId)}/files/${fileId}`);
}

// --- types ------------------------------------------------------------------------------------------------------------

/** The project's comparison types with the template in effect for each. */
export function listComparisonTypes(projectId: string) {
  return api.get<ComparisonTypeEntry[]>(`${projectBase(projectId)}/comparison-types`);
}

/** Project tier of the type list (shape expected by `ProjectTypeVocabularyPanel`). */
export const projectComparisonTypeApi = {
  list: listComparisonTypes,
  createLocal: (projectId: string, name: string, displayOrder?: number) =>
    api.post<unknown>(`${projectBase(projectId)}/comparison-types`, { name, display_order: displayOrder ?? null }),
  override: (
    projectId: string, typeRefId: string,
    values: { name?: string | null; display_order?: number | null; is_enabled?: boolean | null },
  ) => api.put<unknown>(`${projectBase(projectId)}/comparison-types/${typeRefId}`, values),
  move: (projectId: string, typeRefId: string, position: number) =>
    api.post<unknown>(`${projectBase(projectId)}/comparison-types/${typeRefId}/move`, { position }),
  delete: (projectId: string, typeRefId: string) => api.delete<void>(`${projectBase(projectId)}/comparison-types/${typeRefId}`),
  listHidden: (projectId: string) => api.get<HiddenDefinition[]>(`${projectBase(projectId)}/comparison-types/hidden`),
  restore: (projectId: string, orgTypeIds?: string[]) =>
    api.post<unknown>(`${projectBase(projectId)}/comparison-types/restore`, { org_type_ids: orgTypeIds ?? null }),
};

/** Replaces a type's template in a project: null follows the organisation's, and one without criteria gives none. */
export function setProjectTemplate(projectId: string, typeRefId: string, template: Partial<TypeTemplate> | null) {
  return api.put<unknown>(`${projectBase(projectId)}/comparison-types/${typeRefId}`, { template });
}

/** Organisation tier of the type list (shape expected by `OrgTypeVocabularyPanel`). */
export const orgComparisonTypeApi = {
  list: (orgId: string) => api.get<OrgComparisonType[]>(`${orgBase(orgId)}/comparison-types`),
  create: (orgId: string, name: string) => api.post<unknown>(`${orgBase(orgId)}/comparison-types`, { name }),
  move: (orgId: string, typeId: string, position: number) =>
    api.post<unknown>(`${orgBase(orgId)}/comparison-types/${typeId}/move`, { position }),
  update: (orgId: string, typeId: string, values: { name?: string; is_active?: boolean }) =>
    api.patch<unknown>(`${orgBase(orgId)}/comparison-types/${typeId}`, values),
  delete: (orgId: string, typeId: string) => api.delete<void>(`${orgBase(orgId)}/comparison-types/${typeId}`),
};

/** Replaces an organisation type's template; null removes it. */
export function setOrgTemplate(orgId: string, typeId: string, template: TypeTemplate | null) {
  return api.patch<unknown>(`${orgBase(orgId)}/comparison-types/${typeId}`, { template });
}

// --- settings ---------------------------------------------------------------------------------------------------------

export function getComparisonSettings(projectId: string) {
  return api.get<ComparisonSettings>(`${projectBase(projectId)}/comparison-settings`);
}

export function setComparisonSettings(projectId: string, choices: ComparisonSettingsChoices) {
  return api.put<ComparisonSettings>(`${projectBase(projectId)}/comparison-settings`, choices);
}

export function getOrgComparisonSettings(orgId: string) {
  return api.get<OrgComparisonSettings>(`${orgBase(orgId)}/comparison-settings`);
}

export function setOrgComparisonSettings(orgId: string, choices: ComparisonSettingsChoices) {
  return api.put<OrgComparisonSettings>(`${orgBase(orgId)}/comparison-settings`, choices);
}
