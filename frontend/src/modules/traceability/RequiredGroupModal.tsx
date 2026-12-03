/**
 * Module: modules/traceability/RequiredGroupModal
 *
 * The dialog that adds a group a profile requires, or changes one: an existing organisation group, chosen with the shared
 * principal picker, or the name of a project group the profile defines, with the roles the group holds in each project.
 *
 * Responsibilities: hold the draft, block Save until a group and a role are given, report a failed save beside the
 * actions and hand the values to `onSave`.
 *
 * Design decisions: the kind of group and the organisation group cannot be changed once added (that is a different
 * requirement), so an existing requirement shows them and edits only the name and roles. A chosen organisation group
 * that has managers carries `ManagedGroupNotice`: whoever its managers add receives the roles required here.
 *
 * Dependencies: `PrincipalPicker`, `ApproverRolesField` (the shared role multi-select of the module),
 * `usePrincipalDirectory` for the chosen group's manager count.
 */
import { useId, useState } from "react";

import type { PrincipalType } from "../../api/types";

import { FieldShell } from "../../components/FieldHelp";
import { FormActions } from "../../components/FormActions";
import { TextField } from "../../components/FormFields";
import { LabeledSelect } from "../../components/LabeledSelect";
import { ManagedGroupNotice } from "../../components/ManagedGroupNotice";
import { Modal } from "../../components/Modal";
import { PrincipalBadge } from "../../components/PrincipalBadge";
import { PrincipalPicker } from "../../components/PrincipalPicker";
import { toErrorMessage } from "../../context/ToastContext";
import { usePrincipalDirectory } from "../../hooks/usePrincipalDirectory";
import { ApproverRolesField } from "./ApproverRolesField";
import { GOVERNANCE_HELP } from "./help";
import type { ApproverRole, ApproverRoleOption, RequiredGroup, RequiredGroupValues } from "./types";

type Kind = "org_group" | "project_group";

const ORG_GROUP_KINDS: readonly PrincipalType[] = ["org_group"];

const KIND_OPTIONS = [
  { value: "org_group", label: "Existing organisation group" },
  { value: "project_group", label: "New project group" },
];

/**
 * @param orgId The organisation whose groups can be required.
 * @param options The roles a required group can hold.
 * @param initial The requirement being changed, or `undefined` to add one.
 * @param onSave Saves the values; rejects to report a failure, which stays in the dialog. Resolving `false` keeps the
 *   dialog open (the person declined the change to project access).
 * @param onClose Closes the dialog.
 */
export function RequiredGroupModal({
  orgId, options, initial, onSave, onClose,
}: {
  orgId: string;
  options: ApproverRoleOption[];
  initial?: RequiredGroup;
  onSave: (values: RequiredGroupValues) => Promise<boolean>;
  onClose: () => void;
}) {
  const pickerId = useId();
  const [kind, setKind] = useState<Kind>(initial && initial.org_group_id === null ? "project_group" : "org_group");
  const [orgGroupId, setOrgGroupId] = useState<string | null>(initial?.org_group_id ?? null);
  const [name, setName] = useState(initial?.group_name ?? "");
  const [roles, setRoles] = useState<ApproverRole[]>(initial?.roles.map(({ kind: k, key }) => ({ kind: k, key })) ?? []);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const { orgGroups } = usePrincipalDirectory(orgId, undefined, ORG_GROUP_KINDS);
  const managerCount = kind === "org_group" ? (orgGroups.find((g) => g.id === orgGroupId)?.manager_count ?? 0) : 0;

  const complete = (kind === "org_group" ? orgGroupId !== null : name.trim() !== "") && roles.length > 0;

  async function save() {
    setSaving(true);
    setError(null);
    try {
      await onSave({
        org_group_id: kind === "org_group" ? orgGroupId : null,
        group_name: kind === "project_group" ? name.trim() : null,
        roles,
      });
    } catch (err) {
      setError(toErrorMessage(err, "The required group could not be saved."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title={initial ? "Edit required group" : "Add required group"} onClose={onClose}>
      <div className="stack">
        <FormActions error={error} onCancel={onClose} onSave={() => void save()} saveDisabled={saving || !complete} />
        {!initial && (
          <LabeledSelect
            required label="Group type" help={GOVERNANCE_HELP.requiredGroupType} value={kind} placeholder={null}
            options={KIND_OPTIONS} onChange={(value) => setKind(value as Kind)}
          />
        )}
        {kind === "org_group" && !initial && (
          <FieldShell label="Organisation group" controlId={pickerId} help={GOVERNANCE_HELP.requiredOrgGroup} required>
            <PrincipalPicker
              orgUsers={[]} organizationId={orgId} kinds={["org_group"]} ariaLabel="Organisation group" emptyLabel="No group chosen"
              value={orgGroupId ? { type: "org_group", id: orgGroupId } : null}
              onChange={(next) => setOrgGroupId(next?.id ?? null)}
            />
          </FieldShell>
        )}
        {kind === "org_group" && initial?.org_group_id && (
          <FieldShell label="Organisation group" controlId={pickerId} help={GOVERNANCE_HELP.requiredOrgGroup}>
            <PrincipalBadge
              principal={{ type: "org_group", id: initial.org_group_id, label: initial.org_group_name ?? "Group", member_count: null, exists: true }}
            />
          </FieldShell>
        )}
        {kind === "project_group" && (
          <TextField
            required label="Group name" help={GOVERNANCE_HELP.requiredGroupName} value={name} onChange={setName}
            inputProps={{ maxLength: 200 }}
          />
        )}
        <ManagedGroupNotice count={managerCount} />
        <ApproverRolesField required label="Roles" help={GOVERNANCE_HELP.requiredGroupRoles} options={options} value={roles} onChange={setRoles} />
      </div>
    </Modal>
  );
}
