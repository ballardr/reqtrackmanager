/**
 * Module: api/exports
 *
 * The export of a project or an organisation as a bundle. `request` asks for it: a small one is answered with the
 * address to download at once, a large one with the background run that prepares it (`ReportRun`), which the caller
 * then follows through `reportRunsApi`. `recent` lists the caller's own runs of the same export.
 */
import { api } from "./client";
import type { ReportRun } from "./reports";

/** What is exported: one project, or a whole organisation. */
export type BundleScope = { kind: "project" | "organization"; id: string; name: string };

/** How a requested export is delivered (`ExportRequestOut`). */
export interface ExportRequest {
  /** The job preparing a large export, or null when the file can be downloaded at once. */
  run: ReportRun | null;
  download_path: string;
}

export const exportsApi = {
  request: (scope: BundleScope) =>
    api.post<ExportRequest>(`/api/v1/${scope.kind === "project" ? "projects" : "orgs"}/${scope.id}/exports`),
  recent: (scope: BundleScope) =>
    api.get<ReportRun[]>(
      `/api/v1/report-runs?kind=${scope.kind}_export&${scope.kind === "project" ? "project_id" : "organization_id"}=${scope.id}`,
    ),
};
