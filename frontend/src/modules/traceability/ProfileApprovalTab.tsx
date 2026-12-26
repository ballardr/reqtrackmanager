/**
 * Module: modules/traceability/ProfileApprovalTab
 *
 * The Approval tab of a governance profile: for each record type with an approval gate, the roles and groups the profile
 * lets approve and whether only they may, with a dialog to change them. A policy limited to one type of record (a
 * requirement, decision or workflow type) is a row listed under its record type.
 *
 * Responsibilities: load the profile's approval policy, show it as a sortable table by record type, save one type's
 * policy (naming nobody without a restriction removes it) and show the response as the new state.
 *
 * Design decisions: every part of the organisation router needs the organisation governance permission, so the table is
 * always editable. A restriction that names a group with no members is marked in the table, because it can leave records
 * nobody can approve.
 *
 * Dependencies: `profileApi` (`./api`), `PolicyTable`, `ApprovalPolicyModal`.
 */
import { useStrings } from "../../context/TerminologyContext";
import type { ActionMenuItem } from "../../components/ActionMenu";
import { useCallback, useState } from "react";

import { Badge } from "../../components/Badge";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { LoadFailed } from "../../components/LoadFailed";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { profileApi } from "./api";
import { ApprovalPolicyModal } from "./ApprovalPolicyModal";
import { ApproverRoleChips } from "./ApproverRolesField";
import { APPROVAL_RULE_LABEL, EMPTY_APPROVAL_POLICY } from "./approverRoles";
import { PolicyTable } from "../../components/PolicyTable";
import type { ApprovalPolicyOut, ApprovalPolicyValues, ProfileApproval } from "./types";
import { ListMenuItems } from "../../components/ListActions";
import { POLICY_KIND, useProfileKindExport } from "./policyExport";

/** One row of the table: a record type's own policy (`subtype` is `null`) or the policy limited to one type of its records. */
interface ApprovalRow {
  artefact_type: string;
  label: string;
  subtype: string | null;
  /** `null` when the profile sets nothing for the row. */
  policy: ApprovalPolicyOut | null;
  /** The type names the organisation offers for the record type, for a new limited policy. */
  options: string[];
}

/**
 * @param data The profile's approval policy.
 * @returns A row per record type, each followed by the rows limited to one type of its records.
 */
function rowsOf(data: ProfileApproval): ApprovalRow[] {
  return data.types.flatMap((type) => [
    { artefact_type: type.artefact_type, label: type.label, subtype: null, policy: type.policy, options: type.subtype_options },
    ...type.subtypes.map((sub) => ({
      artefact_type: type.artefact_type, label: type.label, subtype: sub.subtype, policy: sub.policy, options: type.subtype_options,
    })),
  ]);
}

/** @param row One row. @returns The name its messages use. */
function rowName(row: ApprovalRow): string {
  return row.subtype ? `${row.label} (${row.subtype})` : row.label;
}

/** @param row A record type. @returns The names of its groups and roles, as shown. */
function approverNames(row: ApprovalRow): string {
  return [...(row.policy?.groups.map((g) => g.name) ?? []), ...(row.policy?.roles.map((r) => r.label) ?? [])].join(", ");
}

/** @param row A record type. @returns Its rule in words, empty when the profile sets none. */
function ruleText(row: ApprovalRow): string {
  if (!row.policy) return "";
  return row.policy.only_these_may_approve ? APPROVAL_RULE_LABEL.only : APPROVAL_RULE_LABEL.also;
}

/** @param row A record type. @returns Whether it allows only named approvers and every one named is an empty group. */
function onlyEmptyGroups(row: ApprovalRow): boolean {
  const policy = row.policy;
  return Boolean(policy?.only_these_may_approve && policy.roles.length === 0 && policy.groups.every((g) => g.member_count === 0));
}

/**
 * @param orgId The organisation that owns the profile.
 * @param profileId The profile whose approval policy is shown.
 */
export function ProfileApprovalTab({ orgId, profileId }: { orgId: string; profileId: string }) {
  const strings = useStrings();
  const exportItems = useProfileKindExport(orgId, profileId, [POLICY_KIND.approval], "approval policy");
  const { showToast } = useToast();
  const [data, setData] = useState<ProfileApproval | null>(null);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState<ApprovalRow | null>(null);
  const [adding, setAdding] = useState<ApprovalRow | null>(null);
  const [removing, setRemoving] = useState<ApprovalRow | null>(null);

  const load = useCallback(async () => {
    setFailed(false);
    try {
      setData(await profileApi.approval(orgId, profileId));
    } catch {
      setFailed(true);
    }
  }, [orgId, profileId]);
  useLoadOnChange(load, [orgId, profileId]);

  async function save(row: ApprovalRow, policy: ApprovalPolicyValues | null, subtype: string | null = row.subtype) {
    setData(await profileApi.setApprovalPolicy(orgId, profileId, row.artefact_type, policy ?? EMPTY_APPROVAL_POLICY, subtype));
    showToast(`Approvers of ${subtype ? `${row.label} (${subtype})` : row.label} saved.`);
    setEditing(null);
    setAdding(null);
  }

  async function remove(row: ApprovalRow) {
    setRemoving(null);
    try {
      await save(row, null);
    } catch (err) {
      showToast(toErrorMessage(err, "The approvers could not be removed."), "error");
    }
  }

  if (failed && !data) return <LoadFailed message="The approval policy could not be loaded." onRetry={() => void load()} />;
  if (!data) return <Spinner />;
  const rows = rowsOf(data);
  /** The type names of a record type that have no policy of the profile's yet. */
  const freeNames = (row: ApprovalRow) => row.options.filter(
    (name) => !rows.some((r) => r.artefact_type === row.artefact_type && r.subtype === name),
  );

  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: "flex-end" }}><ListMenuItems items={exportItems} /></div>
      <PolicyTable
        ariaLabel="Approval policy by record type"
        rows={rows}
        emptyText="No record type of this organisation has an approval gate."
        given={(row) => row.policy !== null || rows.some((r) => r.artefact_type === row.artefact_type && r.subtype !== null)}
        onAdd={setEditing}
        columns={[
          {
            key: "roles", label: "Approvers", sortValue: approverNames,
            render: (row) => <ApproverRoleChips groups={row.policy?.groups} roles={row.policy?.roles ?? []} />,
          },
          {
            key: "rule", label: "Rule", sortValue: ruleText,
            render: (row) => row.policy === null ? <span className="text-muted">Not set</span> : (
              <div className="row" style={{ gap: "var(--space-2)" }}>
                <span>{ruleText(row)}</span>
                {onlyEmptyGroups(row) && <Badge tone="warning">No members</Badge>}
              </div>
            ),
          },
        ]}
        rowMenu={(row) => {
          const items: ActionMenuItem[] = [{ label: "Edit approvers", onSelect: () => setEditing(row) }];
          if (row.subtype !== null) return [...items, { label: "Remove approvers", danger: true, onSelect: () => setRemoving(row) }];
          if (row.policy !== null) items.push({ label: strings.policyTable.remove, danger: true, onSelect: () => setRemoving(row) });
          return freeNames(row).length > 0
            ? [...items, { label: `Add approvers limited to one ${row.label} type`, onSelect: () => setAdding(row) }]
            : items;
        }}
        rowMenuLabel={(row) => `Actions for ${rowName(row)} approvers`}
      />
      {editing && (
        <ApprovalPolicyModal
          artefactType={editing.artefact_type} typeLabel={editing.label} subtype={editing.subtype}
          options={data.role_options} groups={data.group_options}
          initial={editing.policy ?? EMPTY_APPROVAL_POLICY}
          onSave={(policy) => save(editing, policy)} onClose={() => setEditing(null)}
        />
      )}
      {adding && (
        <ApprovalPolicyModal
          artefactType={adding.artefact_type} typeLabel={adding.label} options={data.role_options} groups={data.group_options}
          initial={EMPTY_APPROVAL_POLICY} subtypeChoices={freeNames(adding)}
          onSave={(policy, subtype) => save(adding, policy, subtype ?? null)} onClose={() => setAdding(null)}
        />
      )}
      {removing && (
        <ConfirmDialog
          title={`Remove the profile's ${rowName(removing)} approvers?`}
          message={removing.subtype === null
            ? "Records of this type then follow the All record types row, if the profile sets one."
            : "Records of this type then follow the policy for every type of this record, if the profile sets one."}
          confirmLabel="Remove" onConfirm={() => void remove(removing)} onCancel={() => setRemoving(null)}
        />
      )}
    </div>
  );
}
