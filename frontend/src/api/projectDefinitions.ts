/**
 * Module: api/projectDefinitions
 *
 * Types and calls for a project's position on each kind of policy it can define for itself: whether the organisation
 * lets it, and whether it shares its own with child projects (`/projects/{id}/definition-control`).
 *
 * {@link ProjectDefinitionsApi} is injectable so stories stay off the network.
 */
import { api } from "./client";

/** One kind of project policy, as it stands for one project. */
export interface DefinitionKindStatus {
  kind: string;
  /** The kind's name, lower case ("approval policy"). */
  label: string;
  allowed: boolean;
  /** What does not allow it, when not allowed. */
  decided_by: string | null;
  /** When not allowed, whether the project still takes a parent project's. */
  inherits: boolean;
  /** The project holds rows of its own (kept without effect when not allowed). */
  has_own: boolean;
  /** Child projects that may not define their own can take the project's. */
  shared: boolean;
  can_share: boolean;
}

export interface ProjectDefinitions {
  /** Something switched on for the organisation can limit what its projects define. */
  controlled: boolean;
  has_children: boolean;
  kinds: DefinitionKindStatus[];
}

/** The calls the project screens make; injectable for stories. */
export interface ProjectDefinitionsApi {
  get(projectId: string): Promise<ProjectDefinitions>;
  setShared(projectId: string, kind: string, shared: boolean): Promise<ProjectDefinitions>;
}

/** The live implementation of {@link ProjectDefinitionsApi}. */
export const projectDefinitionsApi: ProjectDefinitionsApi = {
  get: (projectId) => api.get<ProjectDefinitions>(`/api/v1/projects/${projectId}/definition-control`),
  setShared: (projectId, kind, shared) =>
    api.put<ProjectDefinitions>(`/api/v1/projects/${projectId}/definition-control/${kind}`, { shared }),
};
