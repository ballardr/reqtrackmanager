/**
 * Module: components/LinkedRecordsCell
 *
 * A contributed link column's cell: each linked record as a link to its page, named as the server names it (its code, or
 * its name for a type with no code), and how many further records the viewer may not be shown.
 *
 * Dependencies: `modules/artefactPaths` (where a record of any type opens), `CappedList`, `CellText`.
 */
import { Link } from "react-router-dom";

import type { ContributedCell, ContributedReference } from "../api/recordExtensions";
import { useStrings } from "../context/TerminologyContext";
import { getArtefactPath } from "../modules/artefactPaths";
import { CappedList } from "./CappedList";
import { CellText } from "./CellText";

/** Records named in one cell before the rest move behind "Show all". */
const CELL_CAP = 5;

/**
 * @param cell The cell, or undefined for a record with nothing in the column.
 * @param projectId The project of the row, used for a record that names none.
 * @param label The column's name, which titles the full list.
 */
export function LinkedRecordsCell({ cell, projectId, label }: { cell: ContributedCell | undefined; projectId: string; label: string }) {
  const strings = useStrings().recordLinks;
  if (!cell || (cell.references.length === 0 && cell.hidden === 0)) return <>—</>;
  const list = (references: ContributedReference[]) => (
    <span className="stack" style={{ gap: 0, minWidth: 0 }}>
      {references.map((reference) => {
        const path = getArtefactPath(reference.artefact_type, reference.project_id ?? projectId, reference.record_id);
        const text = <CellText lines={2}>{reference.text}</CellText>;
        return path ? <Link key={reference.record_id} to={path}>{text}</Link> : <span key={reference.record_id}>{text}</span>;
      })}
    </span>
  );
  return (
    <span className="stack" style={{ gap: 0, minWidth: 0 }}>
      <CappedList items={cell.references} renderList={list} noun={strings.records} modalTitle={label} limit={CELL_CAP} />
      {cell.hidden > 0 && <span className="text-muted">{strings.notShown(cell.hidden)}</span>}
    </span>
  );
}
