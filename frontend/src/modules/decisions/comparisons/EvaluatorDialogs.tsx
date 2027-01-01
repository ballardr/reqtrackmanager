/**
 * Module: modules/decisions/comparisons/EvaluatorDialogs
 *
 * The forms of the Evaluators tab: adding an evaluator, choosing the criteria one scores, and opening or reopening the scores.
 *
 * Design decisions: no criterion chosen means every criterion, those added later included, so the field says "Every criterion"
 * while it is empty.
 *
 * External dependencies: `PrincipalFormField`, `MultiSelectDropdown`.
 */
import { useState } from "react";

import type { OrgUser, PrincipalRef } from "../../../api/types";
import { FieldCaption } from "../../../components/FieldHelp";
import { FormActions } from "../../../components/FormActions";
import { CheckboxField, TextAreaField } from "../../../components/FormFields";
import { Modal } from "../../../components/Modal";
import { MultiSelectDropdown } from "../../../components/MultiSelectDropdown";
import { PrincipalFormField } from "../../../components/PrincipalFormField";
import { COMPARISONS_HELP } from "./help";
import type { Evaluator, EvaluatorAddValues } from "./partTypes";
import type { Criterion } from "./types";

const FILTER_FROM = 10;

/** A choice of some of the criteria or evaluators; none means every one. */
function ChoiceField({ id, label, help, everyLabel, items, chosen, onChange }: {
  id: string; label: string; help: string; everyLabel: string; items: { id: string; label: string }[]; chosen: string[];
  onChange: (chosen: string[]) => void;
}) {
  return (
    <div className="stack" style={{ gap: "var(--space-1)" }}>
      <FieldCaption label={label} help={help} htmlFor={id} />
      <MultiSelectDropdown
        id={id} triggerLabel={label} emptyLabel={everyLabel} filterable={items.length > FILTER_FROM} summaryMaxLength={60}
        options={items.map((item) => ({
          value: item.id, label: item.label, optionLabel: item.label, checked: chosen.includes(item.id),
          onToggle: () => onChange(chosen.includes(item.id) ? chosen.filter((other) => other !== item.id) : [...chosen, item.id]),
        }))}
      />
    </div>
  );
}

/**
 * @param criteria The comparison's criteria.
 * @param orgUsers / organizationId / projectId Where the person or group is chosen from.
 * @param error The message of the last refused save.
 * @param onSave Receives the evaluator, or each member of the group, and the criteria.
 * @param onClose Closes the dialog.
 */
export function AddEvaluatorDialog({ criteria, orgUsers, organizationId, projectId, error, onSave, onClose }: {
  criteria: Criterion[];
  orgUsers: OrgUser[];
  organizationId: string;
  projectId: string;
  error?: string | null;
  onSave: (values: EvaluatorAddValues) => void;
  onClose: () => void;
}) {
  const [evaluator, setEvaluator] = useState<PrincipalRef | null>(null);
  const [eachMember, setEachMember] = useState(false);
  const [chosen, setChosen] = useState<string[]>([]);
  const isGroup = evaluator !== null && evaluator.type !== "user";
  return (
    <Modal title="Add evaluator" onClose={onClose}>
      <div className="stack">
        <PrincipalFormField
          required help={COMPARISONS_HELP.evaluator} label="Evaluator" ariaLabel="Evaluator" orgUsers={orgUsers} organizationId={organizationId}
          projectId={projectId} value={evaluator} onChange={setEvaluator}
        />
        {isGroup && (
          <CheckboxField label="Add each member separately" help={COMPARISONS_HELP.eachMember} checked={eachMember} onChange={setEachMember} />
        )}
        <ChoiceField
          id="evaluator-criteria" label="Criteria to score" help={COMPARISONS_HELP.evaluatorCriteria} everyLabel="Every criterion" items={criteria}
          chosen={chosen} onChange={setChosen}
        />
        <FormActions
          error={error} onCancel={onClose} saveLabel="Add" saveDisabled={evaluator === null}
          onSave={() => evaluator && onSave({ evaluator, each_member: isGroup && eachMember, criterion_ids: chosen })}
        />
      </div>
    </Modal>
  );
}

/** Changes the criteria one evaluator scores; parameters as `AddEvaluatorDialog`. */
export function EvaluatorCriteriaDialog({ evaluator, criteria, error, onSave, onClose }: {
  evaluator: Evaluator; criteria: Criterion[]; error?: string | null; onSave: (criterionIds: string[]) => void; onClose: () => void;
}) {
  const [chosen, setChosen] = useState(evaluator.all_criteria ? [] : evaluator.criterion_ids);
  return (
    <Modal title={`Criteria of ${evaluator.evaluator.label}`} onClose={onClose}>
      <div className="stack">
        <ChoiceField
          id="evaluator-criteria" label="Criteria to score" help={COMPARISONS_HELP.evaluatorCriteria} everyLabel="Every criterion" items={criteria}
          chosen={chosen} onChange={setChosen}
        />
        <FormActions error={error} onCancel={onClose} onSave={() => onSave(chosen)} />
      </div>
    </Modal>
  );
}

/**
 * @param waiting The evaluators who have not submitted; a reason is needed while there are any, or none at all.
 * @param needsReason Whether a reason is needed.
 * @param error The message of the last refused attempt.
 * @param onSave Receives the reason.
 * @param onClose Closes the dialog.
 */
export function OpenScoresDialog({ waiting, needsReason, error, onSave, onClose }: {
  waiting: string[]; needsReason: boolean; error?: string | null; onSave: (reason: string | null) => void; onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  return (
    <Modal title="Open the evaluators' scores?" onClose={onClose}>
      <div className="stack">
        <p style={{ margin: 0 }}>Every evaluator, moderator and editor can then read each evaluator's scores, and the scores can no longer be changed.</p>
        {waiting.length > 0 && <p style={{ margin: 0, overflowWrap: "anywhere" }}>Not submitted: {waiting.join(", ")}.</p>}
        {needsReason && (
          <TextAreaField markdown="simple" required label="Reason" help={COMPARISONS_HELP.openReason} value={reason} onChange={setReason} />
        )}
        <FormActions
          error={error} onCancel={onClose} saveLabel="Open scores" saveDisabled={needsReason && !reason.trim()} onSave={() => onSave(reason.trim() || null)}
        />
      </div>
    </Modal>
  );
}

/**
 * @param evaluators The evaluators who count.
 * @param error The message of the last refused attempt.
 * @param onSave Receives the reason and the evaluators who score again; null for all of them.
 * @param onClose Closes the dialog.
 */
export function ReopenScoresDialog({ evaluators, error, onSave, onClose }: {
  evaluators: Evaluator[]; error?: string | null; onSave: (reason: string, evaluatorIds: string[] | null) => void; onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  const [chosen, setChosen] = useState<string[]>([]);
  return (
    <Modal title="Reopen the scoring?" onClose={onClose}>
      <div className="stack">
        <p style={{ margin: 0 }}>The scores are sealed again and the agreed scores are withheld. The result states that scores were changed after opening.</p>
        <ChoiceField
          id="reopen-evaluators" label="Evaluators who score again" help={COMPARISONS_HELP.reopenEvaluators} everyLabel="Every evaluator"
          items={evaluators.map((e) => ({ id: e.id, label: e.evaluator.label }))} chosen={chosen} onChange={setChosen}
        />
        <TextAreaField markdown="simple" required label="Reason" helpNotNeeded value={reason} onChange={setReason} />
        <FormActions
          error={error} onCancel={onClose} saveLabel="Reopen" saveDisabled={!reason.trim()}
          onSave={() => onSave(reason.trim(), chosen.length > 0 ? chosen : null)}
        />
      </div>
    </Modal>
  );
}
