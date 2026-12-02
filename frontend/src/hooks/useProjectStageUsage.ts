/**
 * Module: hooks/useProjectStageUsage
 *
 * Whether a project uses its stages beyond the single default one every project starts with, which decides when the
 * Project status page is offered and which of its tabs opens first. Asks `GET /projects/{id}/stage-usage` (one small
 * read) on every route change, so a second stage, a schedule or component phases appear on the next navigation.
 *
 * Design decisions: a refused or failed read is reported apart from "unused". The endpoint needs a role in the project,
 * so the same answer says whether the person may be offered the page's content at all.
 */
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

import { api } from "../api/client";

/** `loading` until the server answers; `unavailable` when it refuses or the read fails. */
export type StageUsage = "loading" | "used" | "unused" | "unavailable";

/**
 * @param projectId The project whose stages are counted, or null when no project is open.
 * @returns What the server says about the project's use of its stages.
 */
export function useProjectStageUsage(projectId: string | null): StageUsage {
  const { pathname } = useLocation();
  const [result, setResult] = useState<{ forId: string; usage: StageUsage } | null>(null);

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    api.get<{ in_use: boolean }>(`/api/v1/projects/${projectId}/stage-usage`)
      .then((body) => { if (!cancelled) setResult({ forId: projectId, usage: body.in_use === true ? "used" : "unused" }); })
      .catch(() => { if (!cancelled) setResult({ forId: projectId, usage: "unavailable" }); });
    return () => { cancelled = true; };
  }, [projectId, pathname]);

  return projectId !== null && result?.forId === projectId ? result.usage : "loading";
}
