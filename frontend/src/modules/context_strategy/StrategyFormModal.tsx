/**
 * Module: modules/context_strategy/StrategyFormModal
 *
 * Create/edit dialog for a Strategy's content fields. Shared by create and edit (edit when `initial` is passed), as
 * `modules/decisions/DecisionFormModal.tsx` is, and layered over the list as a `Modal` (create-as-a-layer,
 * `docs/ux-style-guide.md`). `change_note` renders in edit mode only: a new Strategy has no prior version.
 *
 * The Type field comes first: it names the kind of Strategy ("Strategy", "Future state", or a type the organisation or
 * project added) and its code prefix numbers a new record. An edit sends the type only when the person changed it, so a
 * record holding a type the project has since hidden keeps it. The objective is optional for every type.
 */
import { useState } from "react";

import type { CollectedLink } from "../../api/artefactLinks";
import { Modal } from "../../components/Modal";
import { QuickLinkField } from "../../components/QuickLinkField";
import { TagField } from "../../components/TagField";
import { FormActions } from "../../components/FormActions";
import { TextAreaField, TextField } from "../../components/FormFields";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { DateField } from "../../components/FormFields";
import { STRATEGY_PRIORITY_LABEL, STRATEGY_TIME_HORIZON_LABEL } from "./types";
import type { Strategy, StrategyFieldValues, StrategyPriority, StrategyTimeHorizon, StrategyTypeChoice } from "./types";
import { defaultStrategyTypeId } from "./strategyTypes";
import { CONTEXT_STRATEGY_HELP } from "./help";

const TEXT_FIELDS: { key: keyof StrategyFieldValues; label: string; rows: number }[] = [
  { key: "objective", label: "Objective / strategic theme", rows: 2 },
  { key: "current_state", label: "Current state", rows: 2 },
  { key: "desired_future_state", label: "Desired future state", rows: 2 },
  { key: "rationale", label: "Rationale", rows: 2 },
  { key: "expected_outcomes", label: "Expected outcomes", rows: 2 },
  { key: "constraints", label: "Constraints", rows: 2 },
  { key: "measures_of_success", label: "Measures of success", rows: 2 },
  { key: "assumptions", label: "Assumptions", rows: 2 },
];

export function StrategyFormModal({
  initial,
  scopeLabel,
  projectId,
  types,
  error,
  onCancel,
  onSave,
}: {
  initial?: Strategy;
  /** e.g. "organisation" / a project's own name — shown in the modal title
   * so it's clear which scope a new Strategy is being created in, since
   * this same modal serves both the org-scoped and project-scoped pages. */
  scopeLabel: string;
  /** The project a new record is created in; with it a create form offers the quick-link field. Omit for the organisation scope. */
  projectId?: string;
  /** The types the owner's list offers; the field is drawn once they are loaded. */
  types: readonly StrategyTypeChoice[] | null;
  error?: string | null;
  onCancel: () => void;
  onSave: (values: StrategyFieldValues, quickLinks: CollectedLink[], tags: string[]) => void;
}) {
  const [title, setTitle] = useState(initial?.title ?? "");
  const [typeId, setTypeId] = useState(initial?.strategy_type_id ?? "");
  const [targetDate, setTargetDate] = useState(initial?.target_date ?? "");
  const [priority, setPriority] = useState<StrategyPriority>(initial?.priority ?? "medium");
  const [timeHorizon, setTimeHorizon] = useState<StrategyTimeHorizon>(initial?.time_horizon ?? "medium_term");
  const [changeNote, setChangeNote] = useState("");
  const [fields, setFields] = useState<Record<string, string>>(() =>
    Object.fromEntries(TEXT_FIELDS.map((f) => [f.key, (initial?.[f.key as keyof Strategy] as string | undefined) ?? ""]))
  );

  const [quickLinks, setQuickLinks] = useState<CollectedLink[]>([]);
  const [tags, setTags] = useState<string[]>([]);

  // A new record takes the default type until one is chosen; a record keeps its own.
  const chosenTypeId = typeId || (initial ? "" : defaultStrategyTypeId(types ?? []));
  // A record holding a type its owner's list does not offer keeps that type as an option.
  const typeOptions = [
    ...(initial?.strategy_type_id && initial.strategy_type_name && !(types ?? []).some((t) => t.id === initial.strategy_type_id)
      ? [{ value: initial.strategy_type_id, label: initial.strategy_type_name }] : []),
    ...(types ?? []).map((t) => ({ value: t.id, label: t.name })),
  ];

  function save() {
    onSave({
      title,
      strategy_type_id: initial && chosenTypeId === initial.strategy_type_id ? null : chosenTypeId || null,
      target_date: targetDate.trim() === "" ? null : targetDate,
      priority,
      time_horizon: timeHorizon,
      change_note: changeNote,
      ...(Object.fromEntries(TEXT_FIELDS.map((f) => [f.key, fields[f.key] ?? ""])) as Record<string, string>),
    } as StrategyFieldValues, quickLinks, tags);
  }

  const valid = title.trim() !== "" && types !== null;

  return (
    <Modal title={initial ? `Edit ${initial.title}` : `New Strategy (${scopeLabel})`} onClose={onCancel} size="lg">
      <div className="stack">
        <FormGrid minColumn="18rem">
          <LabeledSelect help={CONTEXT_STRATEGY_HELP.strategyType}
            label="Type"
            value={chosenTypeId}
            onChange={setTypeId}
            options={typeOptions}
          />
          <FormGridFull>
            <TextField helpNotNeeded required label="Title" ariaLabel="Strategy title" value={title} onChange={setTitle} />
          </FormGridFull>
          {TEXT_FIELDS.map((f) => (
            <FormGridFull key={f.key}>
              <TextAreaField markdown helpNotNeeded
                label={f.label} rows={f.rows} value={fields[f.key] ?? ""}
                onChange={(value) => setFields((prev) => ({ ...prev, [f.key]: value }))}
              />
            </FormGridFull>
          ))}
          <LabeledSelect help={CONTEXT_STRATEGY_HELP.priority}
            label="Priority"
            value={priority}
            onChange={(v) => setPriority(v as StrategyPriority)}
            options={Object.entries(STRATEGY_PRIORITY_LABEL).map(([value, label]) => ({ value, label }))}
          />
          <LabeledSelect help={CONTEXT_STRATEGY_HELP.strategyTimeHorizon}
            label="Time horizon"
            value={timeHorizon}
            onChange={(v) => setTimeHorizon(v as StrategyTimeHorizon)}
            options={Object.entries(STRATEGY_TIME_HORIZON_LABEL).map(([value, label]) => ({ value, label }))}
          />
          <DateField help={CONTEXT_STRATEGY_HELP.strategyTargetDate} label="Target date" ariaLabel="Target date" value={targetDate} onChange={setTargetDate} />
          {initial && (
            <FormGridFull>
              <TextField helpNotNeeded label="Change note" ariaLabel="Change note" value={changeNote} onChange={setChangeNote} />
            </FormGridFull>
          )}
          {!initial && projectId && (
            <FormGridFull>
              <div className="stack">
                <QuickLinkField projectId={projectId} artefactType="strategy" value={quickLinks} onChange={setQuickLinks} />
                <TagField projectId={projectId} artefactType="strategy" value={tags} onChange={setTags} />
              </div>
            </FormGridFull>
          )}
        </FormGrid>
        <FormActions error={error} onCancel={onCancel} onSave={save} saveDisabled={!valid} />
      </div>
    </Modal>
  );
}
