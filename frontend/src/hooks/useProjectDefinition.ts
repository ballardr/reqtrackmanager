/**
 * Module: hooks/useProjectDefinition
 *
 * A project's position on one kind of policy, for the screen that defines that kind: whether to offer adding and
 * editing, what to say when the organisation does not allow it, and the choice to share with child projects.
 *
 * Design decisions: until the position is read, and when it cannot be read, the screen behaves as allowed; the server
 * refuses a write that is not.
 *
 * Dependencies: `api/projectDefinitions`.
 */
import { useCallback, useState } from "react";

import { projectDefinitionsApi, type DefinitionKindStatus, type ProjectDefinitions, type ProjectDefinitionsApi } from "../api/projectDefinitions";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useLoadOnChange } from "./useLoadOnChange";

export interface ProjectDefinition {
  /** The kind's position, `null` until read. */
  status: DefinitionKindStatus | null;
  /** Whether the project may add and change its own. */
  allowed: boolean;
  /** Whether the sharing choice is offered: there are child projects and something can limit them. */
  offersSharing: boolean;
  setShared: (shared: boolean) => Promise<void>;
  /** Reads the position again, after the project's own rows change. */
  reload: () => Promise<void>;
}

/**
 * @param projectId The project, or `null` on a screen that has none (nothing is read).
 * @param kind The registered definition kind.
 * @param api The calls (the live ones by default).
 */
export function useProjectDefinition(
  projectId: string | null, kind: string, api: ProjectDefinitionsApi = projectDefinitionsApi,
): ProjectDefinition {
  const strings = useStrings();
  const { showToast } = useToast();
  const [data, setData] = useState<ProjectDefinitions | null>(null);

  const reload = useCallback(async () => {
    if (!projectId) return;
    try {
      const found = await api.get(projectId);
      setData(Array.isArray(found?.kinds) ? found : null);
    } catch {
      setData(null);
    }
  }, [api, projectId]);
  useLoadOnChange(reload, [api, projectId]);

  const setShared = useCallback(
    async (shared: boolean) => {
      if (!projectId) return;
      try {
        setData(await api.setShared(projectId, kind, shared));
      } catch (err) {
        showToast(toErrorMessage(err, strings.projectDefinitions.shareFailed), "error");
      }
    },
    [api, projectId, kind, showToast, strings.projectDefinitions.shareFailed],
  );

  const status = data?.kinds.find((entry) => entry.kind === kind) ?? null;
  return {
    status,
    allowed: status?.allowed ?? true,
    offersSharing: status !== null && data !== null && data.controlled && data.has_children,
    setShared,
    reload,
  };
}
