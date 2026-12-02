/**
 * Module: testing/projectDefinitionFixtures
 *
 * Story data for a project's position on the organisation's control of project policy.
 */
import { fn } from "storybook/test";

import type { DefinitionKindStatus, ProjectDefinitions, ProjectDefinitionsApi } from "../api/projectDefinitions";

/** One kind's position: allowed and shared unless overridden. */
export function buildDefinitionStatus(overrides: Partial<DefinitionKindStatus> = {}): DefinitionKindStatus {
  return {
    kind: "approval", label: "approval policy", allowed: true, decided_by: null, inherits: false, has_own: false,
    shared: true, can_share: true, ...overrides,
  };
}

/** A kind the organisation does not let the project define, with rows of its own. */
export function buildRefusedStatus(overrides: Partial<DefinitionKindStatus> = {}): DefinitionKindStatus {
  return buildDefinitionStatus({ allowed: false, decided_by: "the organisation setting", has_own: true, ...overrides });
}

export function buildProjectDefinitions(
  kinds: DefinitionKindStatus[], overrides: Partial<ProjectDefinitions> = {},
): ProjectDefinitions {
  return { controlled: true, has_children: false, kinds, ...overrides };
}

/** The calls, answering with the given position. */
export function buildDefinitionsApi(data: ProjectDefinitions): ProjectDefinitionsApi {
  return {
    get: fn(async () => data),
    setShared: fn(async (_projectId: string, kind: string, shared: boolean) => ({
      ...data, kinds: data.kinds.map((entry) => (entry.kind === kind ? { ...entry, shared } : entry)),
    })),
  };
}
