/**
 * Module: modules/decisions/comparisons/ComparisonFormModal
 *
 * The create and edit dialog of an options comparison, one field group for both (docs/ux-style-guide.md, "Pattern: create and
 * edit share one field group").
 *
 * Responsibilities:
 * - Create: say what the chosen type's template brings and offer to leave it out; collect links and tags.
 * - Edit: also the summary and the recommendation, which a new comparison does not have yet.
 *
 * Design decisions:
 * - The question carries a visible note about who can read the comparison, because commercial terms are most often typed there
 *   and the consequence of missing it cannot be undone.
 * - How the comparison is scored is not here: it belongs to the matrix it changes.
 *
 * External dependencies: `Modal`, the shared form fields, `QuickLinkField`, `TagField`.
 */
import { useState } from "react";

import type { CollectedLink } from "../../../api/artefactLinks";
import type { OrgUser, PrincipalRef } from "../../../api/types";
import { principalRef, savedPrincipalDisplay, userPrincipal } from "../../../api/types";
import { FormActions } from "../../../components/FormActions";
import { CheckboxField, DateField, TextAreaField, TextField } from "../../../components/FormFields";
import { FormGrid, FormGridFull } from "../../../components/FormGrid";
import { LabeledSelect } from "../../../components/LabeledSelect";
import { Modal } from "../../../components/Modal";
import { PrincipalFormField } from "../../../components/PrincipalFormField";
import { QuickLinkField } from "../../../components/QuickLinkField";
import { TagField } from "../../../components/TagField";
import { useRecordCode } from "../../../hooks/useRecordCode";
import { enforcedCriteria } from "./enforcedText";
import { COMPARISONS_HELP } from "./help";
import { templateSummary } from "./templateText";
import type { Comparison, ComparisonCreateValues, ComparisonTypeEntry, ComparisonUpdateValues } from "./types";

const READERS_NOTE = "Everyone who can read this comparison can read every option. Leave out commercial information that not all of them may see.";

type Mode =
  | { initial?: undefined; onCreate: (values: ComparisonCreateValues, quickLinks: CollectedLink[], tags: string[]) => void; onUpdate?: undefined }
  | { initial: Comparison; onUpdate: (values: ComparisonUpdateValues) => void; onCreate?: undefined };

/**
 * @param types The project's comparison types; only the enabled ones are offered, and the one a comparison holds.
 * @param orgUsers Organisation members, for the owner and moderator pickers.
 * @param organizationId / projectId Enable the group lists of the pickers.
 * @param currentUserId The viewer, the owner a new comparison starts with.
 * @param error The message of the last refused save.
 * @param onCancel Closes the dialog.
 * @param initial The comparison being edited; omitted to create one.
 * @param onCreate / onUpdate Receives the values; the caller makes the request.
 */
export function ComparisonFormModal({
  types, orgUsers, organizationId, projectId, currentUserId, error, onCancel, initial, onCreate, onUpdate,
}: {
  types: ComparisonTypeEntry[];
  orgUsers: OrgUser[];
  organizationId: string;
  projectId: string;
  currentUserId?: string;
  error?: string | null;
  onCancel: () => void;
} & Mode) {
  const recordCode = useRecordCode();
  const [title, setTitle] = useState(initial?.title ?? "");
  const [question, setQuestion] = useState(initial?.question ?? "");
  const offered = types.filter((t) => t.is_enabled);
  const [typeId, setTypeId] = useState(initial?.comparison_type_id ?? "");
  // The list may arrive after the dialog opened, so the first type is the default until one is chosen.
  const chosenTypeId = typeId || offered[0]?.id || "";
  const typeOptions = offered.map((t) => ({ value: t.id, label: t.name }));
  if (initial && !typeOptions.some((o) => o.value === initial.comparison_type_id)) {
    typeOptions.push({ value: initial.comparison_type_id, label: initial.comparison_type_name ?? "Unavailable type" });
  }
  const template = types.find((t) => t.id === chosenTypeId)?.template ?? null;
  const enforced = enforcedCriteria(template).map((c) => c.label);
  const withoutTemplate = enforced.length > 0
    ? `The comparison starts with the enforced criteria only: ${enforced.join(", ")}.` : "The comparison starts without evaluation criteria.";
  const typeHint = initial && chosenTypeId !== initial.comparison_type_id && enforced.length > 0
    ? `The criteria this type enforces are added where they are missing: ${enforced.join(", ")}.` : undefined;
  const [applyTemplate, setApplyTemplate] = useState(true);
  const [owner, setOwner] = useState<PrincipalRef | null>(initial ? principalRef(initial.owner) : userPrincipal(currentUserId));
  const [moderator, setModerator] = useState<PrincipalRef | null>(principalRef(initial?.moderator));
  const [dueDate, setDueDate] = useState(initial?.due_date ?? "");
  const [summary, setSummary] = useState(initial?.summary ?? "");
  const [recommendation, setRecommendation] = useState(initial?.recommendation ?? "");
  const [quickLinks, setQuickLinks] = useState<CollectedLink[]>([]);
  const [tags, setTags] = useState<string[]>([]);

  const valid = title.trim() !== "" && chosenTypeId !== "" && owner !== null;

  function save() {
    const values = {
      title, comparison_type_id: chosenTypeId, question: question || null, owner, moderator, due_date: dueDate || null,
    };
    if (onUpdate) onUpdate({ ...values, summary: summary || null, recommendation: recommendation || null });
    else onCreate({ ...values, apply_template: applyTemplate }, quickLinks, tags);
  }

  return (
    <Modal title={initial ? `Edit ${recordCode.code(initial.unique_code)}` : "New comparison"} onClose={onCancel} size="lg">
      <div className="stack">
        <FormGrid minColumn="18rem">
          <FormGridFull>
            <TextField helpNotNeeded required label="Title" value={title} onChange={setTitle} />
          </FormGridFull>
          <FormGridFull>
            <TextAreaField markdown="math" help={COMPARISONS_HELP.question} label="Question" hint={READERS_NOTE} value={question} onChange={setQuestion} />
          </FormGridFull>
          <LabeledSelect help={COMPARISONS_HELP.type} required label="Comparison type" value={chosenTypeId} onChange={setTypeId} options={typeOptions} hint={typeHint} />
          <DateField help={COMPARISONS_HELP.dueDate} label="Due date" value={dueDate} onChange={setDueDate} />
          {!initial && template && template.criteria.length > 0 && (
            <FormGridFull>
              <CheckboxField
                help={COMPARISONS_HELP.template} label="Start with the type's template" checked={applyTemplate} onChange={setApplyTemplate}
                hint={applyTemplate ? templateSummary(template) : withoutTemplate}
              />
            </FormGridFull>
          )}
          <PrincipalFormField
            help={COMPARISONS_HELP.owner} required label="Owner" ariaLabel="Owner" orgUsers={orgUsers} organizationId={organizationId}
            projectId={projectId} value={owner} display={savedPrincipalDisplay(owner, initial?.owner)} onChange={setOwner}
          />
          <PrincipalFormField
            help={COMPARISONS_HELP.moderator} label="Moderator" ariaLabel="Moderator" orgUsers={orgUsers} organizationId={organizationId}
            projectId={projectId} value={moderator} display={savedPrincipalDisplay(moderator, initial?.moderator)} onChange={setModerator}
          />
          {initial && (
            <>
              <FormGridFull>
                <TextAreaField markdown="math" help={COMPARISONS_HELP.summary} label="Summary" value={summary} onChange={setSummary} />
              </FormGridFull>
              <FormGridFull>
                <TextAreaField markdown="math" help={COMPARISONS_HELP.recommendation} label="Recommendation" value={recommendation} onChange={setRecommendation} />
              </FormGridFull>
            </>
          )}
          {!initial && (
            <FormGridFull>
              <div className="stack">
                <QuickLinkField projectId={projectId} artefactType="options_comparison" preferredType="requirement" value={quickLinks} onChange={setQuickLinks} />
                <TagField projectId={projectId} artefactType="options_comparison" value={tags} onChange={setTags} />
              </div>
            </FormGridFull>
          )}
        </FormGrid>
        <FormActions error={error} onCancel={onCancel} onSave={save} saveDisabled={!valid} />
      </div>
    </Modal>
  );
}
