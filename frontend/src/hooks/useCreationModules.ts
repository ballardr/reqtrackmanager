/**
 * Module: hooks/useCreationModules
 *
 * Loads the Modules step of New project: the modules a project would start with for the organisation, template and
 * parent chosen in the dialog, and whether the creator may choose (`POST /projects/creation-modules`).
 *
 * Responsibilities: fetch again whenever the organisation, template or parent changes and drop a stale answer;
 * report `null` while loading and when the request fails, so the dialog offers no Modules step rather than a broken one.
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
 * @returns The step's rows for the current choices, or `null` while they load or are unavailable.
 */
export function useCreationModules(
  organizationId: string, templateProjectId: string, parentProjectId: string, active: boolean,
): ProjectCreationModules | null {
  const [loaded, setLoaded] = useState<{ key: string; value: ProjectCreationModules } | null>(null);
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
        if (!stale) setLoaded(Array.isArray(value?.modules) ? { key, value } : null);
      })
      .catch(() => {
        if (!stale) setLoaded(null);
      });
    return () => {
      stale = true;
    };
  }, [active, organizationId, templateProjectId, parentProjectId, key]);

  return active && loaded?.key === key ? loaded.value : null;
}
