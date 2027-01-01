/**
 * Module: modules/decisions/comparisons/PartReferences
 *
 * The records a part of a comparison names: the record an option stands for, the sources of a criterion and the evidence for a
 * score. Shown as a list of links, and edited as a field that opens the record picker.
 *
 * Responsibilities:
 * - `PartReferenceList`: links to the records, with their state, and how many more the reader may not view.
 * - `ReferencesField`: the same list with a remove button each and a button that adds records.
 * - `ComparisonRecordPicker`: the shared picker over the record types a comparison can be linked with.
 *
 * Design decisions: a record the reader may not view is a count and nothing else; the server keeps it when the part is saved.
 *
 * External dependencies: `RecordPickerDialog`, `api/artefactLinks`.
 */
import { Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { artefactLinksApi } from "../../../api/artefactLinks";
import { CellText } from "../../../components/CellText";
import { FieldCaption } from "../../../components/FieldHelp";
import { IconAction } from "../../../components/IconAction";
import { LoadFailed } from "../../../components/LoadFailed";
import { Modal } from "../../../components/Modal";
import { RecordPickerDialog, type PickedRecord } from "../../../components/RecordPickerDialog";
import { ScopedRecordCode } from "../../../components/ScopedRecordCode";
import { Spinner } from "../../../components/Spinner";
import { toErrorMessage } from "../../../context/ToastContext";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import { getArtefactPath, getArtefactStatusLabel } from "../../artefactPaths";
import { chosenFromPicker, type ChosenRecord } from "./partText";
import type { PartReference } from "./types";

/** One record: its code, title and state, as a link where it has a page. */
function ReferenceText({ reference, projectId }: { reference: PartReference; projectId: string }) {
  const { record_type: type, record_id: id } = reference;
  const path = type && id && !reference.is_deleted ? getArtefactPath(type, reference.project_id ?? projectId, id) : null;
  const code = reference.unique_code && (
    <ScopedRecordCode
      record={{
        unique_code: reference.unique_code, scope: reference.organization_id && !reference.project_id ? "organization" : "project",
        organization_id: reference.organization_id,
        from_project_code: reference.project_id && reference.project_id !== projectId ? reference.project_code : null,
      }}
    />
  );
  const state = type ? getArtefactStatusLabel(type, reference.status) ?? reference.status : null;
  return (
    <span style={{ minWidth: 0, overflowWrap: "anywhere" }}>
      {code && (path ? <Link to={path}>{code}</Link> : code)} {reference.title ?? ""}
      {reference.is_deleted && <span className="text-muted"> (deleted)</span>}
      {!reference.is_deleted && state && <span className="text-muted"> · {state}</span>}
    </span>
  );
}

const hiddenText = (count: number) => `${count} more ${count === 1 ? "record" : "records"} you do not have access to`;

/** The records a part names, read-only. Nothing is drawn for none. */
export function PartReferenceList({ references, hidden, projectId }: { references: PartReference[]; hidden: number; projectId: string }) {
  if (references.length === 0 && hidden === 0) return null;
  return (
    <ul style={{ margin: 0 }}>
      {references.map((reference, index) => (
        <li key={reference.record_id ?? index}><ReferenceText reference={reference} projectId={projectId} /></li>
      ))}
      {hidden > 0 && <li className="text-muted">{hiddenText(hidden)}</li>}
    </ul>
  );
}

/**
 * @param projectId / comparisonId The comparison, for the record types offered.
 * @param title The picker's title and the text of the button that opens it.
 * @param multiple Whether several records can be named.
 * @param present The records named already, as `type:id`.
 * @param saveLabel The picker's primary button for the number chosen.
 * @param error The message of the last refused attempt.
 * @param onChoose Receives the records.
 * @param onCancel Closes the picker.
 */
export function ComparisonRecordPicker({ projectId, comparisonId, title, multiple, present, saveLabel, error, onChoose, onCancel }: {
  projectId: string;
  comparisonId: string;
  title: string;
  multiple?: boolean;
  present?: ReadonlySet<string>;
  saveLabel: (count: number) => string;
  error?: string | null;
  onChoose: (records: PickedRecord[]) => void;
  onCancel: () => void;
}) {
  const [types, setTypes] = useState<{ type: string; label: string }[] | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const load = async () => {
    try {
      const links = await artefactLinksApi.options(projectId, "options_comparison", comparisonId);
      const found = new Map(links.flatMap((link) => link.other_types.map((other) => [other.type, other.label] as const)));
      setTypes([...found].map(([type, label]) => ({ type, label })).sort((a, b) => a.label.localeCompare(b.label)));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "Could not load the record types."));
    }
  };
  useLoadOnChange(load, [projectId, comparisonId]);
  if (types === null || types.length === 0) {
    return (
      <Modal title={title} onClose={onCancel} size="lg">
        {failure && <LoadFailed message={failure} onRetry={() => { setFailure(null); void load(); }} />}
        {!failure && (types === null ? <Spinner /> : <p className="text-muted">This project has no record types a comparison can name.</p>)}
      </Modal>
    );
  }
  return (
    <RecordPickerDialog
      projectId={projectId} title={title} types={types} multiple={multiple} present={present} saveLabel={saveLabel} error={error}
      onChoose={onChoose} onCancel={onCancel}
    />
  );
}

/**
 * @param label / help The field's caption and help.
 * @param records The records named.
 * @param hidden How many more the person may not view; they are kept.
 * @param multiple Whether several can be named; with false a new one replaces the first.
 * @param onChange Receives the new list.
 */
export function ReferencesField({ label, help, records, hidden = 0, multiple = true, projectId, comparisonId, onChange }: {
  label: string;
  help: string;
  records: ChosenRecord[];
  hidden?: number;
  multiple?: boolean;
  projectId: string;
  comparisonId: string;
  onChange: (records: ChosenRecord[]) => void;
}) {
  const [picking, setPicking] = useState(false);
  const action = multiple ? "Add records…" : records.length > 0 ? "Change record…" : "Choose record…";
  return (
    <div className="stack" style={{ gap: "var(--space-1)" }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <FieldCaption label={label} help={help} />
        <button type="button" className="btn btn-sm" aria-label={`${action} (${label})`} onClick={() => setPicking(true)}>{action}</button>
      </div>
      {records.length === 0 && hidden === 0 && <span className="text-muted">None</span>}
      {records.map((record) => (
        <div key={`${record.type}:${record.id}`} className="row" style={{ justifyContent: "space-between", flexWrap: "nowrap" }}>
          {record.reference
            ? <ReferenceText reference={record.reference} projectId={projectId} />
            : <CellText lines={2}>{record.label}</CellText>}
          <IconAction
            label={`Remove ${record.label} from ${label}`}
            onClick={() => onChange(records.filter((other) => other !== record))}
          ><Trash2 /></IconAction>
        </div>
      ))}
      {hidden > 0 && <span className="text-muted">{hiddenText(hidden)}</span>}
      {picking && (
        <ComparisonRecordPicker
          projectId={projectId} comparisonId={comparisonId} title={multiple ? `Add records: ${label}` : `Choose a record: ${label}`}
          multiple={multiple} present={new Set(records.map((r) => `${r.type}:${r.id}`))}
          saveLabel={(count) => (multiple ? `Add ${count} ${count === 1 ? "record" : "records"}` : "Choose")} onCancel={() => setPicking(false)}
          onChoose={(picked) => {
            setPicking(false);
            onChange(multiple ? [...records, ...chosenFromPicker(picked)] : chosenFromPicker(picked));
          }}
        />
      )}
    </div>
  );
}
