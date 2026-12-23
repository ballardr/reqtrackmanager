/**
 * Module: components/BlockingRecords
 *
 * The records that stand in the way of a requirement or a refused action, as the refusal notice and a record's Traceability
 * card show them: one row each with the record's title as a link, its code and what is said about it (its type, state and
 * why it is in the way), and a count of those the person may not open. The server names only records the person may open.
 *
 * Responsibilities: `RecordCells` (the first two cells of a row, shared with the notice's reason rows) and
 * `BlockingRecords` (the list). Three columns line up down the list, so long text wraps inside its own cell.
 *
 * Dependencies: `api/refusal`, `modules/artefactPaths`, `useRecordCode`, `CellText`.
 */
import type { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";

import type { RefusalBlocker, RefusalRecord } from "../api/refusal";
import { useStrings } from "../context/TerminologyContext";
import { useRecordCode } from "../hooks/useRecordCode";
import { getArtefactPath, getArtefactStatusLabel, getOrgArtefactPath } from "../modules/artefactPaths";
import { splitArtefactCode } from "./artefactCode";
import { CellText } from "./CellText";

/** The page of a record the person may open, or `null` when no installed module says where it lives. */
function pathOf(record: RefusalRecord): string | null {
  if (record.project_id !== null) return getArtefactPath(record.artefact_type, record.project_id, record.artefact_id);
  return record.organization_id === null ? null : getOrgArtefactPath(record.artefact_type, record.organization_id, record.artefact_id);
}

/**
 * A record as the first two cells of a row: its title as a link (plain text on its own page) and its code as a muted
 * column. The row's third cell is `children`.
 *
 * @param record The record.
 * @param children The row's third cell.
 */
export function RecordCells({ record, children }: { record: RefusalRecord; children: ReactNode }) {
  const strings = useStrings();
  const recordCode = useRecordCode();
  const location = useLocation();
  const { code, title } = splitArtefactCode(record.label);
  const path = pathOf(record);
  const linked = path !== null && path !== location.pathname;
  return (
    <>
      <span className="record-row__title">
        {linked ? (
          <Link to={path} className="record-row__link" aria-label={strings.refusal.openRecord(record.label)}>
            <CellText lines={2}>{title}</CellText>
          </Link>
        ) : (
          <CellText lines={2}>{title}</CellText>
        )}
      </span>
      <span className="record-row__code text-muted">
        {code ? <CellText lines={2}>{recordCode.code(code, record.organization_code ?? record.project_code)}</CellText> : null}
      </span>
      {children}
    </>
  );
}

/**
 * @param blockers The records in the way that the person may open.
 * @param hidden How many more are in the way that the person may not open (counted, never named).
 */
export function BlockingRecords({ blockers, hidden }: { blockers: RefusalBlocker[]; hidden: number }) {
  const strings = useStrings();
  if (blockers.length === 0 && hidden === 0) return null;
  return (
    <div className="blocking-records">
      <span className="blocking-records__heading text-muted">{strings.refusal.blockersHeading}</span>
      <ul>
        {blockers.map((blocker) => (
          <li key={`${blocker.artefact_type}/${blocker.artefact_id}`} className="record-row" data-stress-row>
            <RecordCells record={blocker}>
              <span className="record-row__meta text-muted">
                {[blocker.type_label, getArtefactStatusLabel(blocker.artefact_type, blocker.status), blocker.reason].filter(Boolean).join(" · ")}
              </span>
            </RecordCells>
          </li>
        ))}
      </ul>
      {hidden > 0 && <span className="text-muted">{strings.refusal.hidden(hidden)}</span>}
    </div>
  );
}
