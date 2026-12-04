/**
 * Module: components/ProjectTrail
 *
 * The nested-project trail drawn above every project page: the parent projects the person may open, outermost first, as
 * links, ending in the current project's name ("Programme / Workstream / Release"). It answers "where am I in the
 * project tree" and nothing else; the back link keeps meaning "back to the list" (docs/ux-style-guide.md, "Pattern:
 * navigation controls").
 *
 * Design decisions:
 * - Mounted once by `Layout` for every `/projects/:id/...` address, so no page draws its own trail.
 * - Nothing is drawn for a project with no parent the person may open: the trail is for nested projects only. The
 *   server truncates the chain at the first ancestor the person cannot open and applies the credential's project scope,
 *   so the trail never names a project the person has no access to.
 * - The ancestors are read on every route change, so a renamed project shows its new name; the previous trail stays in
 *   place until the new one arrives. A refused or failed read draws nothing.
 *
 * External dependencies: `GET /projects/{id}/ancestors`, `GET /projects/{id}` (only when the project has ancestors).
 */
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { api } from "../api/client";
import type { Project, ProjectAncestor } from "../api/types";
import { useStrings } from "../context/TerminologyContext";

interface Trail {
  forId: string;
  ancestors: ProjectAncestor[];
  name: string;
}

/**
 * Reads the project's ancestors and, for a nested project, its own name.
 *
 * @param projectId The project whose trail is wanted.
 * @returns The trail for `projectId`, or `null` while it is unread, unavailable or not nested.
 */
function useProjectTrail(projectId: string): Trail | null {
  const { pathname } = useLocation();
  const [trail, setTrail] = useState<Trail | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const ancestors = await api.get<ProjectAncestor[]>(`/api/v1/projects/${projectId}/ancestors`);
        const name = ancestors.length > 0 ? (await api.get<Project>(`/api/v1/projects/${projectId}`)).name : "";
        if (!cancelled) setTrail({ forId: projectId, ancestors, name });
      } catch {
        if (!cancelled) setTrail(null);
      }
    })();
    return () => { cancelled = true; };
  }, [projectId, pathname]);

  return trail?.forId === projectId && trail.ancestors.length > 0 ? trail : null;
}

/**
 * @param projectId The project the page shows.
 */
export function ProjectTrail({ projectId }: { projectId: string }) {
  const strings = useStrings();
  const trail = useProjectTrail(projectId);
  if (!trail) return null;
  return (
    <nav aria-label={strings.nav.projectTrail} className="project-trail text-muted">
      <ol>
        {trail.ancestors.map((a) => (
          <li key={a.id}>
            <Link to={`/projects/${a.id}`}>{a.name}</Link>
            <span aria-hidden="true" className="project-trail__separator">/</span>
          </li>
        ))}
        <li aria-current="page">{trail.name}</li>
      </ol>
    </nav>
  );
}
