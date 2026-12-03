import { useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { api } from "../api/client";
import type { Organization, Project } from "../api/types";
import { DEFAULT_TERMS, pluralize, resolveTerminologyDeep, type TerminologyKey } from "../i18n/terminology";
import { t, type Strings } from "../i18n/strings";
import { ProjectContext, type ProjectContextValue } from "./ProjectContextValue";

export type { TerminologyKey };

/** What terms resolve against outside a project: no overrides. */
const NO_PROJECT_CONTEXT: ProjectContextValue = { terminology: {} };

/**
 * Provides the current project's terminology overrides (C-C-03) to everything underneath it. Fetches once per `projectId`
 * change; outside a project (projectId null) terms resolve to their default English word. An organisation page passes its
 * `organizationId`, which only gives the scope people's hover cards are read in. The organisation's logo, title
 * and accent colour are a separate concern with different resolution rules (see `BrandingContext`).
 */
export function TerminologyProvider({
  projectId, organizationId = null, children,
}: { projectId: string | null; organizationId?: string | null; children: ReactNode }) {
  const [loaded, setValue] = useState<ProjectContextValue>(NO_PROJECT_CONTEXT);
  const organizationOnly = useMemo<ProjectContextValue>(() => ({ terminology: {}, organizationId }), [organizationId]);
  const withProject = useMemo<ProjectContextValue>(() => ({ ...loaded, projectId }), [loaded, projectId]);
  const value = projectId ? withProject : organizationId ? organizationOnly : NO_PROJECT_CONTEXT;

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    api.get<Project>(`/api/v1/projects/${projectId}`).then((project) => {
      if (cancelled) return;
      setValue({
        terminology: project.terminology ?? {}, projectCode: project.code, enforceCodeEverywhere: false,
        organizationId: project.organization_id,
      });
      // The enforce flag and the organisation's code live on the organisation; codes show without them meanwhile.
      api.get<Organization>(`/api/v1/orgs/${project.organization_id}`).then((org) => {
        if (!cancelled) {
          setValue((v) => ({ ...v, enforceCodeEverywhere: org.enforce_code_everywhere, organizationCode: org.code }));
        }
      }).catch(() => undefined);
    });
    return () => { cancelled = true; };
  }, [projectId]);

  return <ProjectContext.Provider value={value}>{children}</ProjectContext.Provider>;
}

/** Resolves one standard term to the current project's override, or its
 * default English word if none is set (C-C-03). */
export function useTerm(key: TerminologyKey): string {
  const { terminology } = useContext(ProjectContext);
  return terminology[key] || DEFAULT_TERMS[key];
}

/** Pluralises (see `pluralize`) and capitalises a resolved term. Every call site uses the plural as a standalone heading
 * or nav label (the first word of its text), so capitalising here once covers all of them. */
export function useTermPlural(key: TerminologyKey): string {
  const plural = pluralize(useTerm(key));
  return plural.charAt(0).toUpperCase() + plural.slice(1);
}

/**
 * Returns the UI string table (`strings.ts`) with every terminology token (C-C-03) substituted for the current project's
 * resolved term, or its English default outside a project or where no override is set. It replaces calling `t()`
 * directly: a component whose strings include a `{requirement}`/`{Stage}` token must use this hook, or the raw token
 * renders literally. Strings with no token read identically either way.
 */
export function useStrings(): Strings {
  const { terminology } = useContext(ProjectContext);
  return useMemo(() => resolveTerminologyDeep(t(), terminology), [terminology]);
}
