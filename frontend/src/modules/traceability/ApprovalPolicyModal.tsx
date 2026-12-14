/**
 * Module: modules/traceability/ApprovalPolicyModal
 *
 * The dialog that sets who may approve one record type, or one type of its records (a workflow type), for a governance
 * profile or a project: the roles and groups, and whether they approve beside the usual approvers or alone.
 *
 * Responsibilities: hold the draft while the dialog is open, warn before a restriction that removes people's right or
 * leaves nobody, block Save for a restriction that names nobody, report a failed save beside the actions, hand the policy
 * to `onSave` and, for a project, offer to follow the inherited value again (`onSave(null)`). A policy for a new type of
 * record asks which type (`subtypeChoices`) and passes it to `onSave` as the second argument; editing one names it in the
 * title (`subtype`).
 *
 * Design decisions: the tier a value falls back to is stated through the shared `OverridePill` (docs/ux-style-guide.md,
 * "Pattern: scoring and inherited settings"); returning to the inherited value acts at once and ends the dialog. The
 * warnings stay visible rather than in help, because each is read before a change that can stop approvals.
 *
 * Dependencies: `ApproverRolesField`, `ApproverGroupsField`.
 */
import { useState } from "react";

import { FormActions } from "../../components/FormActions";
import { CheckboxField } from "../../components/FormFields";
import { InlineMessage } from "../../components/InlineMessage";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { OverridePill } from "../../components/OverridePill";
import { toErrorMessage } from "../../context/ToastContext";
import { ApproverGroupsField } from "./ApproverGroupsField";
import { ApproverRolesField } from "./ApproverRolesField";
import { groupId } from "./approverRoles";
import { GOVERNANCE_HELP } from "./help";
import type { ApprovalPolicyValues, ApproverGroupOut, ApproverRoleOption } from "./types";

const MODE_OPTIONS = [
  { value: "also", label: "May also approve" },
  { value: "only", label: "Only these may approve" },
];

/**
 * @param artefactType The record type's registered key.
 * @param typeLabel The record type's singular name, for the title.
 * @param subtype The type of record the policy is limited to, shown in the title; `null` for the whole record type.
 * @param subtypeChoices The type names a new limited policy may name; when given, the dialog asks which and `onSave` gets
 *   the choice as its second argument.
 * @param fallbackLabel What the policy falls back to while the project has none of its own (default: the nearest ancestor project).
 * @param options The roles the policy may name.
 * @param groups The groups the policy may name.
 * @param initial The policy now.
 * @param onSave Saves the policy, or `null` to follow the nearest ancestor project; rejects to report a failure, which
 *   stays in the dialog.
 * @param onClose Closes the dialog.
 * @param allowFollowParent Offers the way back to the inherited value (a project's policy).
 * @param own Whether the project has a value of its own (shown through the pill); only read with `allowFollowParent`.
 * @param inheritedFrom The ancestor project whose value applies while the project has none of its own.
 */
export function ApprovalPolicyModal({
  artefactType, typeLabel, options, groups, initial, onSave, onClose, allowFollowParent = false, own = true,
  inheritedFrom = null, subtype = null, subtypeChoices, fallbackLabel,
}: {
  artefactType: string;
  typeLabel: string;
  subtype?: string | null;
  subtypeChoices?: string[];
  fallbackLabel?: string;
  options: ApproverRoleOption[];
  groups: ApproverGroupOut[];
  initial: ApprovalPolicyValues;
  onSave: (policy: ApprovalPolicyValues | null, subtype?: string) => Promise<void>;
  onClose: () => void;
  allowFollowParent?: boolean;
  own?: boolean;
  inheritedFrom?: string | null;
}) {
  const [draft, setDraft] = useState<ApprovalPolicyValues>(initial);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [chosen, setChosen] = useState<string | undefined>(subtypeChoices?.[0]);
  const only = draft.only_these_may_approve;
  const namesNobody = draft.roles.length === 0 && draft.groups.length === 0;
  const named = new Set(draft.groups.map(groupId));
  const empty = groups.filter((g) => named.has(groupId(g)) && g.member_count === 0).map((g) => g.name);

  async function save(next: ApprovalPolicyValues | null) {
    setSaving(true);
    setError(null);
    try {
      await (subtypeChoices === undefined ? onSave(next) : onSave(next, chosen));
    } catch (err) {
      setError(toErrorMessage(err, "The approvers could not be saved."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title={`Approvers: ${subtype ? `${typeLabel} (${subtype})` : typeLabel}`} onClose={onClose}>
      <div className="stack">
        <FormActions error={error} onCancel={onClose} onSave={() => void save(draft)} saveDisabled={saving || (only && namesNobody) || (subtypeChoices !== undefined && chosen === undefined)} />
        {subtypeChoices !== undefined && (
          <LabeledSelect
            required label="Limited to" help={GOVERNANCE_HELP.approvalSubtype} placeholder={null}
            options={subtypeChoices.map((name) => ({ value: name, label: name }))} value={chosen ?? ""} onChange={setChosen}
          />
        )}
        {allowFollowParent && (
          <div className="row">
            <OverridePill
              custom={own} disabled={saving} resetLabel="Use inherited value" onReset={() => void save(null)}
              defaultLabel={inheritedFrom ? `Inherited from ${inheritedFrom}` : (fallbackLabel ?? "Inherited from the nearest ancestor project")}
            />
          </div>
        )}
        <LabeledSelect
          required label="Rule" help={GOVERNANCE_HELP.approvalMode} placeholder={null} options={MODE_OPTIONS}
          value={only ? "only" : "also"} onChange={(value) => setDraft({ ...draft, only_these_may_approve: value === "only" })}
        />
        <ApproverRolesField
          label="Approver roles" help={GOVERNANCE_HELP.approvalRoles} options={options} value={draft.roles}
          onChange={(roles) => setDraft({ ...draft, roles })}
        />
        <ApproverGroupsField
          label="Approver groups" help={GOVERNANCE_HELP.approvalGroups} options={groups} value={draft.groups}
          onChange={(next) => setDraft({ ...draft, groups: next })}
        />
        {only && artefactType === "requirement" && (
          <CheckboxField
            label="Change requests also need one of these approvers" help={GOVERNANCE_HELP.approvalChangeRequests}
            checked={draft.covers_change_requests}
            onChange={(covers) => setDraft({ ...draft, covers_change_requests: covers })}
          />
        )}
        {only && (
          <InlineMessage tone="warning">
            {namesNobody
              ? "Choose at least one role or group, or nobody could approve this record type."
              : "Only the roles and groups chosen here will be able to approve. Anyone else who approves today loses that right."}
          </InlineMessage>
        )}
        {only && empty.length > 0 && (
          <InlineMessage tone="warning">
            {`No members: ${empty.join(", ")}. Until a member is added, approval relies on the other roles and groups chosen.`}
          </InlineMessage>
        )}
      </div>
    </Modal>
  );
}
