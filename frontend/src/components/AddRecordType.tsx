/**
 * Module: components/AddRecordType
 *
 * The one control that gives a record type its own row in a per-type policy: a button that opens a dialog listing the
 * types that have none. A policy screen shows its general rule and only the types added this way, so rarely used types
 * take no room.
 *
 * Dependencies: `Modal`, `FormActions`, `LabeledSelect`.
 */
import { useState } from "react";
import { Plus } from "lucide-react";

import { useStrings } from "../context/TerminologyContext";
import { FormActions } from "./FormActions";
import { LabeledSelect } from "./LabeledSelect";
import { Modal } from "./Modal";

/**
 * @param options The record types with no row of their own; nothing is drawn when there are none.
 * @param onAdd Receives the chosen option's value.
 * @param copy The words for a table with a row per something else than a record type.
 */
export function AddRecordType({
  options, onAdd, copy,
}: {
  options: { value: string; label: string }[];
  onAdd: (value: string) => void;
  copy?: { add: string; field: string; help: string };
}) {
  const strings = useStrings();
  const { add, field, help } = copy ?? { add: strings.policyTable.add, field: strings.policyTable.recordType, help: strings.help.policyRecordType };
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState("");

  if (options.length === 0) return null;
  const value = options.some((option) => option.value === chosen) ? chosen : options[0].value;
  return (
    <>
      <button type="button" className="btn" onClick={() => setOpen(true)}><Plus aria-hidden="true" /> {add}</button>
      {open && (
        <Modal title={add} onClose={() => setOpen(false)}>
          <div className="stack">
            <FormActions
              onCancel={() => setOpen(false)} saveLabel={strings.policyTable.addConfirm}
              onSave={() => { setOpen(false); onAdd(value); }}
            />
            <LabeledSelect
              required label={field} help={help} value={value} onChange={setChosen}
              placeholder={null} options={options}
            />
          </div>
        </Modal>
      )}
    </>
  );
}
