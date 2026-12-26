/**
 * Module: hooks/useCreationModules
 *
 * Loads the Modules step of New project: the modules a project would start with for the organisation, template and
 * parent chosen in the dialog, and whether the creator may choose (`POST /projects/creation-modules`).
 *
 * Responsibilities: fetch again whenever the organisation, template or parent changes and drop a stale answer;
 * report no rows while loading and when the request fails, so the dialog offers no Modules step rather than a broken one,
 * and report `pending` until the request settles, because whether the dialog has a second step decides what its main button does.
 *
 * Design decisions: a failure is silent on purpose. The step is an optional refinement of creation; the create request
 * validates every choice again, so a missing preview never blocks creating the project.
 */
import { useEffect, useState } from "react";

import { api } from "../api/client";
import type { ProjectCreationModules } from "../api/types";

/**
 * @param organizationId The organisation the project is created in; empty while none is chosen.
 * @param templateProjectId The chosen template, or empty for a blank project.
 * @param parentProjectId The chosen parent, or empty for a top-level project.
 * @param active Whether the dialog is open; nothing is fetched while it is not.
 * @returns `modules`: the step's rows for the current choices, or `null` while they load or are unavailable; `pending`: whether
 *   the request for the current choices has yet to settle.
 */
export function useCreationModules(
  organizationId: string, templateProjectId: string, parentProjectId: string, active: boolean,
): { modules: ProjectCreationModules | null; pending: boolean } {
  const [loaded, setLoaded] = useState<{ key: string; value: ProjectCreationModules | null } | null>(null);
  const key = `${organizationId}|${templateProjectId}|${parentProjectId}`;

  useEffect(() => {
    if (!active || !organizationId) return;
    let stale = false;
    api
      .post<ProjectCreationModules>("/api/v1/projects/creation-modules", {
        organization_id: organizationId,
        template_project_id: templateProjectId || null,
        // "None" is an explicit choice: without it the organisation's default template would apply.
        use_template: templateProjectId !== "",
        parent_project_id: parentProjectId || null,
      })
      .then((value) => {
        if (!stale) setLoaded({ key, value: Array.isArray(value?.modules) ? value : null });
      })
      .catch(() => {
        if (!stale) setLoaded({ key, value: null });
      });
    return () => {
      stale = true;
    };
  }, [active, organizationId, templateProjectId, parentProjectId, key]);

  const settled = loaded?.key === key;
  return { modules: active && settled ? loaded.value : null, pending: active && organizationId !== "" && !settled };
}
