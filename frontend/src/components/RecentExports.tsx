/**
 * Module: components/RecentExports
 *
 * The caller's recent large exports of one project or organisation, with the state of each and when its file is
 * deleted, and the dialog of the one that is open (`ReportRunDialog`: Download, Cancel, Generate again).
 *
 * Design decision: a card of its own on the page, so a page places it beside its cards. Nothing is drawn while there are none, because a small export downloads at once and never appears here.
 * Dependencies: `useBundleExport` supplies the state, `DirectoryTable`, `CollapsibleSection`.
 */
import type { JSX } from "react";

import { REPORT_RUN_STATUS_LABEL, REPORT_RUN_STATUS_TONE } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import type { BundleExportState } from "../hooks/useBundleExport";
import { formatFileSize } from "../utils/formatFileSize";
import { Badge } from "./Badge";
import { CollapsibleSection } from "./CollapsibleSection";
import { DirectoryTable } from "./DirectoryTable";
import { ReportRunDialog } from "./ReportRunDialog";

/**
 * @param state What `useBundleExport` returned for the project or organisation.
 * @returns The list and the open dialog, or nothing when there is neither.
 */
export function RecentExports({ state }: { state: BundleExportState }): JSX.Element | null {
  const strings = useStrings();
  const { runs, opened, open } = state;
  if (runs.length === 0 && !opened) return null;
  const when = (iso: string) => new Date(iso).toLocaleString();
  return (
    <>
      {runs.length > 0 && (
        <CollapsibleSection sectionKey="recentExports" title={strings.bundleExport.recent} help={strings.bundleExport.recentHelp} collapsible={false}>
          {/* filter-not-needed: exports are deleted after a short time, so the list stays short */}
          <DirectoryTable
            ariaLabel={strings.bundleExport.recent}
            columns={[
              { key: "requested", label: strings.bundleExport.requested, render: (run) => when(run.created_at) },
              {
                key: "status", label: strings.bundleExport.status,
                render: (run) => <Badge tone={REPORT_RUN_STATUS_TONE[run.status]}>{REPORT_RUN_STATUS_LABEL[run.status]}</Badge>,
              },
              { key: "size", label: strings.bundleExport.size, render: (run) => (run.output_size === null ? "" : formatFileSize(run.output_size)) },
              {
                key: "expires", label: strings.bundleExport.availability,
                render: (run) => (run.status === "ready" && run.expires_at ? when(run.expires_at) : ""),
              },
              {
                key: "actions", label: "",
                render: (run) => (
                  <button type="button" className="btn btn-sm" aria-label={strings.bundleExport.open(when(run.created_at))} onClick={() => open(run)}>
                    {strings.bundleExport.openShort}
                  </button>
                ),
              },
            ]}
            rows={runs}
            rowKey={(run) => run.id}
            emptyState={null}
          />
        </CollapsibleSection>
      )}
      {opened && <ReportRunDialog key={opened.id} initial={opened} onClose={() => open(null)} />}
    </>
  );
}
