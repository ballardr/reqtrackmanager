/**
 * Module: modules/traceability/LinkReviewSettingsFields
 *
 * The field group that edits a link review policy: the rows that say what a mark on a link causes, for one record type and
 * link type (a link whose other record was withdrawn, rejected, cancelled or archived). A profile's tab and a project's
 * section both edit through it, so a change reaches both.
 *
 * Responsibilities:
 * - Hold no state besides the open dialog: the caller owns the rows and receives each change.
 * - Add or edit one row in a dialog and remove one from the list; a record type or link type the offered options no longer
 *   contain still shows under its key and can be removed.
 *
 * Design decisions: a row is identified by its record type and link type, which a policy holds at most once, so saving
 * a row for a choice that exists replaces it. The add control opens on request; no empty pickers sit under the list.
 *
 * Dependencies: `FormFields`, `LabeledSelect`, `ItemRowList`, `ActionMenu`, `GOVERNANCE_HELP`.
 */
import { useState } from "react";

import { ActionMenu } from "../../components/ActionMenu";
import { FormActions } from "../../components/FormActions";
import { CheckboxField } from "../../components/FormFields";
import { HeadedSection } from "../../components/HeadedSection";
import { ItemRowList } from "../../components/ItemRowList";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { GOVERNANCE_HELP } from "./help";
import { linkReviewKey } from "./policyText";
import type { LinkReviewLinkType, LinkReviewRecordType, LinkReviewRule } from "./types";

/**
 * @param rules The rows being edited.
 * @param onChange Called with the new rows after any change.
 * @param recordTypes The record types a row may name.
 * @param linkTypes The link types a row may name.
 * @param nested Whether the group sits inside another headed group, so its heading is one level lower.
 */
export function LinkReviewSettingsFields({
  rules, onChange, recordTypes, linkTypes, nested = false,
}: {
  rules: LinkReviewRule[];
  onChange: (rules: LinkReviewRule[]) => void;
  recordTypes: LinkReviewRecordType[];
  linkTypes: LinkReviewLinkType[];
  nested?: boolean;
}) {
  const [editing, setEditing] = useState<LinkReviewRule | "new" | null>(null);
  const recordLabel = (type: string | null) =>
    type === null ? "Every record type" : recordTypes.find((t) => t.artefact_type === type)?.label ?? type;
  const linkLabel = (id: string | null) =>
    id === null ? "Every link type" : linkTypes.find((t) => t.id === id)?.forward_name ?? "A link type that no longer exists";
  const effects = (rule: LinkReviewRule) => [
    rule.review_required ? "Review required" : null,
    rule.not_valid ? "Not valid" : null,
    rule.notify === false ? "Not notified" : "Notified",
  ].filter((text): text is string => text !== null).join(" · ");

  function save(next: LinkReviewRule, previous: LinkReviewRule | null) {
    const others = rules.filter((r) => linkReviewKey(r) !== linkReviewKey(next) && (previous === null || linkReviewKey(r) !== linkReviewKey(previous)));
    onChange([...others, next]);
    setEditing(null);
  }

  return (
    <HeadedSection
      title="Links to records that left force" help={GOVERNANCE_HELP.linkReviewRules} level={nested ? 4 : 3}
      actions={<button type="button" className="btn" onClick={() => setEditing("new")}>Add rule</button>}
    >
      {rules.length === 0 && <p className="text-muted">No rule is set: a marked link is reported and its owner and project managers are told.</p>}
      <ItemRowList
        label="Link review rules" emptyName="Rule"
        items={rules.map((rule) => ({
          id: linkReviewKey(rule),
          name: `${recordLabel(rule.artefact_type)} · ${linkLabel(rule.link_type_id)}`,
          detail: effects(rule),
          actions: (
            <ActionMenu
              triggerLabel={`Actions for ${recordLabel(rule.artefact_type)}, ${linkLabel(rule.link_type_id)}`}
              items={[
                { label: "Edit rule", onSelect: () => setEditing(rule) },
                { label: "Remove", danger: true, onSelect: () => onChange(rules.filter((r) => linkReviewKey(r) !== linkReviewKey(rule))) },
              ]}
            />
          ),
        }))}
      />
      {editing !== null && (
        <LinkReviewRuleModal
          initial={editing === "new" ? null : editing} recordTypes={recordTypes} linkTypes={linkTypes}
          onClose={() => setEditing(null)} onSave={(next) => save(next, editing === "new" ? null : editing)}
        />
      )}
    </HeadedSection>
  );
}

/**
 * The dialog that adds or edits one row.
 *
 * @param initial The row being edited, `null` for a new one.
 * @param recordTypes The record types a row may name.
 * @param linkTypes The link types a row may name.
 * @param onSave Called with the row.
 * @param onClose Closes the dialog.
 */
function LinkReviewRuleModal({
  initial, recordTypes, linkTypes, onSave, onClose,
}: {
  initial: LinkReviewRule | null;
  recordTypes: LinkReviewRecordType[];
  linkTypes: LinkReviewLinkType[];
  onSave: (rule: LinkReviewRule) => void;
  onClose: () => void;
}) {
  const [recordType, setRecordType] = useState(initial?.artefact_type ?? "");
  const [linkType, setLinkType] = useState(initial?.link_type_id ?? "");
  const [reviewRequired, setReviewRequired] = useState(initial?.review_required ?? false);
  const [notValid, setNotValid] = useState(initial?.not_valid ?? false);
  const [notify, setNotify] = useState(initial?.notify !== false);

  return (
    <Modal title={initial ? "Edit rule" : "Add rule"} onClose={onClose}>
      <div className="stack">
        <FormActions
          onCancel={onClose} saveLabel={initial ? "Save" : "Add"}
          onSave={() => onSave({
            artefact_type: recordType || null, link_type_id: linkType || null, review_required: reviewRequired,
            not_valid: notValid, notify,
          })}
        />
        <LabeledSelect
          label="Record type" help={GOVERNANCE_HELP.linkReviewRecordType} value={recordType} onChange={setRecordType}
          placeholder="Every record type" options={recordTypes.map((t) => ({ value: t.artefact_type, label: t.label }))}
        />
        <LabeledSelect
          label="Link type" help={GOVERNANCE_HELP.linkReviewLinkType} value={linkType} onChange={setLinkType}
          placeholder="Every link type" options={linkTypes.map((t) => ({ value: t.id, label: t.forward_name }))}
        />
        <CheckboxField label="Review required" help={GOVERNANCE_HELP.linkReviewRequired} checked={reviewRequired} onChange={setReviewRequired} />
        <CheckboxField label="Not valid" help={GOVERNANCE_HELP.linkReviewNotValid} checked={notValid} onChange={setNotValid} />
        <CheckboxField label="Notify" help={GOVERNANCE_HELP.linkReviewNotify} checked={notify} onChange={setNotify} />
      </div>
    </Modal>
  );
}
