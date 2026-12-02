/**
 * Module: modules/traceability/CountingNotice
 *
 * The notice a status view shows when its figures count only the parent and child projects the viewer can open: a
 * baseline or an approval counts every link, so the two can differ and the person needs to know before relying on them.
 *
 * Design decisions: a project that has no parent and cannot be a parent has no linked project for the two to differ on,
 * so it shows nothing. Which related projects exist is not asked of the viewer's own access, since the notice matters
 * most for a project they cannot open. A project that cannot be read keeps the notice.
 *
 * Dependencies: `api/client`.
 */
import { useEffect, useState } from "react";

import { api } from "../../api/client";
import type { Project } from "../../api/types";
import { InlineMessage } from "../../components/InlineMessage";
import type { StatusCounting } from "./ruleTypes";

/**
 * @param projectId The project whose figures are shown.
 * @param counting The response's `cross_project_counting`; only `viewer` is worth a notice.
 */
export function CountingNotice({ projectId, counting }: { projectId: string; counting: StatusCounting | null | undefined }) {
  const [related, setRelated] = useState<{ projectId: string; possible: boolean } | null>(null);
  const wanted = counting === "viewer";

  useEffect(() => {
    if (!wanted) return;
    let active = true;
    api.get<Project>(`/api/v1/projects/${projectId}`)
      .then((project) => active && setRelated({ projectId, possible: !!project.parent_project_id || project.can_be_parent }))
      .catch(() => active && setRelated({ projectId, possible: true }));
    return () => {
      active = false;
    };
  }, [projectId, wanted]);

  if (!wanted || related?.projectId !== projectId || !related.possible) return null;
  return (
    <InlineMessage tone="warning">
      Links into parent and child projects are counted only for projects you can open. Baseline and approval checks count every link.
    </InlineMessage>
  );
}
