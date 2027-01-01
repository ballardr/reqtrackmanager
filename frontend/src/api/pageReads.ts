/**
 * Module: api/pageReads
 *
 * The addresses each combined read answers, in the client's own spelling, so a component's request can wait for the
 * combined read that carries it. The server decides the parts (`backend/app/services/combined_reads.py` and the modules'
 * `shell_reads` and `record_page_reads`); an address here that it does not send only costs that request.
 *
 * `tests/playwright/tests/page-requests.spec.ts` fails when a page asks for one of these on its own.
 */

/** A combined read: its address and the addresses it answers. */
export interface PageRead {
  path: string;
  expected: string[];
}

/**
 * The combined read of what the application shell asks for whichever page is open.
 *
 * @param added The addresses the installed modules' navigation asks for (`TierAModuleDefinition.shellReads`).
 */
export function shellRead(added: readonly string[]): PageRead {
  return {
    path: "/api/v1/me/page-shell",
    expected: [
      "/api/v1/system/branding",
      "/api/v1/system/version",
      "/api/v1/system/client-config",
      "/api/v1/system/access",
      "/api/v1/policies/mine/pending",
      "/api/v1/announcements/active",
      "/api/v1/notifications",
      "/api/v1/report-runs?active=true",
      "/api/v1/me/reviews/due?limit=1",
      "/api/v1/orgs?mine=true",
      "/api/v1/projects?archived=false&include_templates=true",
      ...added,
    ],
  };
}

/** The combined read of what the application shell asks for when a project is opened. */
export function projectShellRead(projectId: string): PageRead {
  const project = `/api/v1/projects/${projectId}`;
  return {
    path: `${project}/page-shell`,
    expected: [
      project, `${project}/enabled-modules`, `${project}/nav-labels`, `${project}/ancestors`,
      `${project}/member-role-visibility`, `${project}/stage-usage`,
    ],
  };
}

/**
 * The combined read of a record's detail page.
 *
 * @param record The page's record.
 * @param added The addresses the installed modules' cards ask for (`TierAModuleDefinition.recordPageReads`).
 */
export function recordPageRead(record: { projectId: string; artefactType: string; artefactId: string }, added: readonly string[]): PageRead {
  const { projectId, artefactType, artefactId } = record;
  const project = `/api/v1/projects/${projectId}`;
  const own = `${project}/artefacts/${artefactType}/${artefactId}`;
  return {
    path: `${own}/page-panels`,
    expected: [
      `${own}/tags`, `${own}/placements`, `${own}/external-references`, `${own}/end-state`, `${own}/subscription`, `${own}/watchers`,
      `${own}/review`, `${own}/link-graph?depth=1&direction=both`, `${own}/link-types`, `${own}/rights`, `${project}/review-types`,
      `${project}/records/${artefactType}/columns`, `${project}/records/${artefactType}/extensions?record_id=${artefactId}`,
      `${project}/components`, `${project}/categories`, ...added,
    ],
  };
}
