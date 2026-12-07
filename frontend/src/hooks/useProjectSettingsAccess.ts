/**
 * Module: hooks/useProjectSettingsAccess
 *
 * What the caller may do on a project's settings page: manage the settings, or only read the members' roles the project's
 * "Who can see members' roles" setting discloses. `Layout.tsx` uses it to leave the settings entry out for someone with
 * neither, and `ProjectAdminPage.tsx` to show the read-only view to someone who cannot manage.
 *
 * A failed read leaves `settings` null; callers then keep the manager view and the entry, as the server enforces every
 * action regardless.
 */
import { useEffect, useState } from "react";

import { memberRoleVisibilityApi, type MemberRoleVisibilityApi, type ProjectMemberRoleVisibility } from "../api/memberRoleVisibility";

export interface ProjectSettingsAccess {
  /** `true` once the read for the current project has settled, or immediately when there is no project. */
  loaded: boolean;
  /** The effective setting and what it allows the caller; null while loading or when it could not be read. */
  settings: ProjectMemberRoleVisibility | null;
}

/**
 * @param projectId The project, or undefined outside a project.
 * @param api The calls (the live ones by default).
 * @returns Whether the read has settled and the caller's access.
 */
export function useProjectSettingsAccess(
  projectId: string | undefined, api: MemberRoleVisibilityApi = memberRoleVisibilityApi,
): ProjectSettingsAccess {
  const [state, setState] = useState<{ forId: string | undefined; settings: ProjectMemberRoleVisibility | null }>({ forId: undefined, settings: null });

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    api.projectSettings(projectId)
      .then((settings) => { if (!cancelled) setState({ forId: projectId, settings }); })
      .catch(() => { if (!cancelled) setState({ forId: projectId, settings: null }); });
    return () => { cancelled = true; };
  }, [api, projectId]);

  if (!projectId) return { loaded: true, settings: null };
  return state.forId === projectId ? { loaded: true, settings: state.settings } : { loaded: false, settings: null };
}
