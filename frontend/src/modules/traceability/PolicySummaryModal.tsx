/**
 * Module: modules/traceability/PolicySummaryModal
 *
 * The dialog that writes the readable governance policy summary: the report that words every profile and policy row, run
 * for the organisation's profiles or for a project's policy in effect and downloaded as Word, PDF or CSV.
 *
 * Responsibilities: find the summary report in the scope's report catalogue and hand it to `ReportRunner` with the
 * download menu only, so the summary is produced by the report engine and its formats and file names match every report.
 *
 * Design decisions: the catalogue already omits a report the person may not run, so a person without the right to manage
 * governance sees the message below instead of a dialog that fails when run.
 *
 * Dependencies: `useReportCatalogue`, `ReportRunner`, `Modal`.
 */
import { Modal } from "../../components/Modal";
import { ReportRunner } from "../../components/ReportRunner";
import { Spinner } from "../../components/Spinner";
import { useReportCatalogue } from "../../hooks/useReportCatalogue";

/** The key the summary report is declared with. */
export const POLICY_SUMMARY_REPORT_KEY = "t4";

/**
 * @param scope The organisation or project the summary is for.
 * @param onClose Closes the dialog.
 */
export function PolicySummaryModal({
  scope, onClose,
}: { scope: { kind: "organization" | "project"; id: string }; onClose: () => void }) {
  const catalogue = useReportCatalogue(scope.kind, scope.id);
  const entry = catalogue.entries.find((e) => e.module_key === "traceability" && e.key === POLICY_SUMMARY_REPORT_KEY);
  return (
    <Modal title="Policy summary" onClose={onClose}>
      <div className="stack">
        {catalogue.loading && <Spinner />}
        {catalogue.error && <p role="alert">{catalogue.error}</p>}
        {!catalogue.loading && !catalogue.error && !entry && (
          <p className="text-muted">The policy summary is not available. It needs the right to manage governance.</p>
        )}
        {entry && <ReportRunner entry={entry} scope={scope} showResult={false} />}
      </div>
    </Modal>
  );
}
