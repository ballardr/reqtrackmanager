/**
 * Module: modules/decisions/DecisionFormModal
 *
 * Create/edit dialog for a Decision's content fields, shared by `ProjectDecisionsPage.tsx` (create) and
 * `DecisionDetailPanel.tsx` (edit) and distinguished by whether `initial` is passed, as
 * `modules/compliance/EvidenceFormModals.tsx` and `StandardFormModal.tsx` are.
 *
 * Create mode only: a Decision Template picker pre-fills the seven free-text fields with the template's guidance
 * prompts, editable immediately. `Decision` holds no foreign key to the template, so edit mode has no picker, and
 * re-picking a template overwrites the seven fields' text (it is not merged), as "a starting point, not a permanent
 * link".
 */
import { useState } from "react";

import type { OrgUser, PrincipalRef } from "../../api/types";
import { principalRef, savedPrincipalDisplay, userPrincipal } from "../../api/types";
import type { CollectedLink } from "../../api/artefactLinks";
import { FormActions } from "../../components/FormActions";
import { DateField, TextAreaField, TextField } from "../../components/FormFields";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { QuickLinkField } from "../../components/QuickLinkField";
import { TagField } from "../../components/TagField";
import { PrincipalFormField } from "../../components/PrincipalFormField";
import { useRecordCode } from "../../hooks/useRecordCode";
import { useStrings } from "../../context/TerminologyContext";
import type { Decision, DecisionFieldValues, DecisionTemplate, DecisionTypeEntry } from "./types";
import { DECISIONS_HELP } from "./help";

type PromptKey =
  | "context_prompt" | "options_considered_prompt" | "chosen_option_prompt" | "rationale_prompt"
  | "consequences_prompt" | "assumptions_prompt" | "constraints_prompt";

const PROMPT_TO_FIELD: { promptKey: PromptKey; fieldKey: keyof DecisionFieldValues; label: string }[] = [
  { promptKey: "context_prompt", fieldKey: "context", label: "Context" },
  { promptKey: "options_considered_prompt", fieldKey: "options_considered", label: "Options considered" },
  { promptKey: "chosen_option_prompt", fieldKey: "chosen_option", label: "Chosen option" },
  { promptKey: "rationale_prompt", fieldKey: "rationale", label: "Rationale" },
  { promptKey: "consequences_prompt", fieldKey: "consequences", label: "Consequences" },
  { promptKey: "assumptions_prompt", fieldKey: "assumptions", label: "Assumptions" },
  { promptKey: "constraints_prompt", fieldKey: "constraints", label: "Constraints" },
];

export function DecisionFormModal({
  initial,
  decisionTypes,
  templates,
  orgUsers,
  organizationId,
  projectId,
  currentUserId,
  error,
  onCancel,
  onSave,
}: {
  initial?: Decision;
  decisionTypes: DecisionTypeEntry[];
  /** Only offered in create mode — omitted (or empty) hides the picker. */
  templates?: DecisionTemplate[];
  /** Organisation members, for the owner and decision maker pickers. */
  orgUsers: OrgUser[];
  /** Enables organisation-group listing and server-side user search. */
  organizationId: string;
  /** Enables project-group listing. */
  projectId: string;
  currentUserId?: string;
  error?: string | null;
  onCancel: () => void;
  onSave: (values: DecisionFieldValues, quickLinks: CollectedLink[], tags: string[]) => void;
}) {
  const strings = useStrings();
  const recordCode = useRecordCode();
  const [templateId, setTemplateId] = useState("");
  const [quickLinks, setQuickLinks] = useState<CollectedLink[]>([]);
  const [tags, setTags] = useState<string[]>([]);
  const [title, setTitle] = useState(initial?.title ?? "");
  const [statement, setStatement] = useState(initial?.decision_statement ?? "");
  // A new or changed Decision is offered the enabled types; one already holding a disabled or hidden type keeps it.
  const offered = decisionTypes.filter((t) => t.is_enabled);
  const [decisionTypeId, setDecisionTypeId] = useState(initial?.decision_type_id ?? offered[0]?.id ?? "");
  // The types may arrive after the form opens (the page loads them in parallel): adopt the first one then, or Save
  // stays disabled. This is React's adjust-state-during-render pattern and converges in one extra render.
  if (decisionTypeId === "" && offered[0]) setDecisionTypeId(offered[0].id);
  const typeOptions = offered.map((t) => ({ value: t.id, label: t.name }));
  if (initial && !typeOptions.some((o) => o.value === initial.decision_type_id)) {
    typeOptions.push({ value: initial.decision_type_id, label: initial.decision_type_name ?? "Unavailable type" });
  }
  const [decisionDate, setDecisionDate] = useState(initial?.decision_date ?? "");
  const [decisionMaker, setDecisionMaker] = useState<PrincipalRef | null>(principalRef(initial?.decision_maker));
  const [owner, setOwner] = useState<PrincipalRef | null>(initial ? principalRef(initial.owner) : userPrincipal(currentUserId));
  const [documentText, setDocumentText] = useState(initial?.document ?? "");
  const [fields, setFields] = useState<Record<string, string>>(() =>
    Object.fromEntries(PROMPT_TO_FIELD.map((f) => [f.fieldKey, (initial?.[f.fieldKey] as string | null) ?? ""]))
  );

  function applyTemplate(id: string) {
    setTemplateId(id);
    const template = templates?.find((t) => t.id === id);
    if (!template) return;
    setFields(Object.fromEntries(PROMPT_TO_FIELD.map((f) => [f.fieldKey, template[f.promptKey] ?? ""])));
  }

  function save() {
    onSave({
      title,
      decision_statement: statement,
      decision_type_id: decisionTypeId,
      decision_date: decisionDate || null,
      decision_maker: decisionMaker,
      owner,
      document: documentText || null,
      ...(Object.fromEntries(PROMPT_TO_FIELD.map((f) => [f.fieldKey, fields[f.fieldKey] || null])) as Record<string, string | null>),
    } as DecisionFieldValues, quickLinks, tags);
  }

  const valid = title.trim() !== "" && statement.trim() !== "" && decisionTypeId !== "" && owner !== null;

  return (
    <Modal title={initial ? `Edit ${recordCode.code(initial.unique_code)}` : "New decision"} onClose={onCancel} size="lg">
      <div className="stack">
        <FormGrid minColumn="18rem">
          {!initial && templates && templates.length > 0 && (
            <FormGridFull>
              <LabeledSelect help={DECISIONS_HELP.decisionTemplate}
                label="Start from a template"
                value={templateId}
                onChange={applyTemplate}
                options={templates.map((t) => ({ value: t.id, label: t.name }))}
                placeholder="No template"
              />
            </FormGridFull>
          )}
          <FormGridFull>
            <TextField helpNotNeeded required label="Decision title" value={title} onChange={setTitle} />
          </FormGridFull>
          <FormGridFull>
            <TextAreaField markdown="math" help={strings.help.markdown} required label="Decision statement" value={statement} onChange={setStatement} />
          </FormGridFull>
          <LabeledSelect help={DECISIONS_HELP.decisionType} required
            label="Decision type"
            value={decisionTypeId}
            onChange={setDecisionTypeId}
            options={typeOptions}
          />
          <DateField help={DECISIONS_HELP.decisionDate} label="Decision date" value={decisionDate} onChange={setDecisionDate} />
          <PrincipalFormField help={DECISIONS_HELP.decisionMaker}
            label="Decision maker"
            orgUsers={orgUsers}
            organizationId={organizationId}
            projectId={projectId}
            value={decisionMaker}
            display={savedPrincipalDisplay(decisionMaker, initial?.decision_maker)}
            onChange={setDecisionMaker}
            ariaLabel="Decision maker"
          />
          <PrincipalFormField help={DECISIONS_HELP.decisionOwner} required
            label="Owner"
            orgUsers={orgUsers}
            organizationId={organizationId}
            projectId={projectId}
            value={owner}
            display={savedPrincipalDisplay(owner, initial?.owner)}
            onChange={setOwner}
            ariaLabel="Owner"
          />
          {PROMPT_TO_FIELD.map((f) => (
            <FormGridFull key={f.fieldKey}>
              <TextAreaField markdown="math" help={strings.help.markdown}
                label={f.label} value={fields[f.fieldKey]}
                onChange={(value) => setFields((prev) => ({ ...prev, [f.fieldKey]: value }))}
              />
            </FormGridFull>
          ))}
          <FormGridFull>
            <TextAreaField markdown="math" help={DECISIONS_HELP.document} rows={10} label="Document" value={documentText} onChange={setDocumentText} />
          </FormGridFull>
          {!initial && (
            <FormGridFull>
              <div className="stack">
                <QuickLinkField
                projectId={projectId} artefactType="decision" preferredType="requirement" value={quickLinks} onChange={setQuickLinks}
              />
                <TagField projectId={projectId} artefactType="decision" value={tags} onChange={setTags} />
              </div>
            </FormGridFull>
          )}
        </FormGrid>
        <FormActions error={error} onCancel={onCancel} onSave={save} saveDisabled={!valid} />
      </div>
    </Modal>
  );
}
