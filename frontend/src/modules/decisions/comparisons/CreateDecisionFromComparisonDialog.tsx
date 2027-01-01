/**
 * Module: modules/decisions/comparisons/CreateDecisionFromComparisonDialog
 *
 * Creates a draft Decision from a concluded comparison: its type and title. The server writes the question, the options, the
 * recommendation and the reasons into the Decision and links the two.
 *
 * Design decisions: the Decision is always a draft and is not updated afterwards, which the dialog says, because a person may
 * expect a later conclusion to reach it.
 *
 * External dependencies: `Modal`, `LabeledSelect`, the Decision type list.
 */
import { useEffect, useState } from "react";

import { FormActions } from "../../../components/FormActions";
import { TextField } from "../../../components/FormFields";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { Modal } from "../../../components/Modal";
import { listDecisionTypes } from "../api";
import type { DecisionTypeEntry } from "../types";
import { COMPARISONS_HELP } from "./help";
import type { Comparison } from "./types";

/**
 * @param projectId The comparison's project.
 * @param comparison The concluded or approved comparison; its title is the Decision's starting title.
 * @param error The message of the last refused attempt.
 * @param onCreate Receives the type and the title; the page makes the request.
 * @param onCancel Closes the dialog.
 */
export function CreateDecisionFromComparisonDialog({ projectId, comparison, error, onCreate, onCancel }: {
  projectId: string;
  comparison: Comparison;
  error?: string | null;
  onCreate: (values: { decision_type_id: string; title: string }) => void;
  onCancel: () => void;
}) {
  const [types, setTypes] = useState<DecisionTypeEntry[]>([]);
  const [typeId, setTypeId] = useState("");
  const [title, setTitle] = useState(comparison.title);

  useEffect(() => {
    let live = true;
    listDecisionTypes(projectId)
      .then((rows) => { if (live) setTypes(rows.filter((t) => t.is_enabled)); })
      .catch(() => { if (live) setTypes([]); });
    return () => { live = false; };
  }, [projectId]);

  const chosen = typeId || types[0]?.id || "";
  return (
    <Modal title="Create a Decision from this comparison" onClose={onCancel}>
      <div className="stack">
        <p style={{ margin: 0 }}>The Decision is a draft with the text of this comparison. Later changes to the comparison do not change it.</p>
        <TextField helpNotNeeded required label="Decision title" value={title} onChange={setTitle} />
        <LabeledSelect
          required label="Decision type" help={COMPARISONS_HELP.decisionType} value={chosen} onChange={setTypeId}
          options={types.map((t) => ({ value: t.id, label: t.name }))}
        />
        <FormActions
          error={error} onCancel={onCancel} saveLabel="Create Decision" saveDisabled={!chosen || !title.trim()}
          onSave={() => onCreate({ decision_type_id: chosen, title })}
        />
      </div>
    </Modal>
  );
}
