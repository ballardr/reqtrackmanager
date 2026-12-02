/**
 * Module: modules/traceability/ProfileApprovalTab
 *
 * The Approval tab of a governance profile: for each record type with an approval gate, the roles and groups the profile
 * lets approve and whether only they may, with a dialog to change them.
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
import { useCallback, useState } from "react";

import { Badge } from "../../components/Badge";
import { LoadFailed } from "../../components/LoadFailed";
import { Spinner } from "../../components/Spinner";
import { useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { profileApi } from "./api";
import { ApprovalPolicyModal } from "./ApprovalPolicyModal";
import { ApproverRoleChips } from "./ApproverRolesField";
import { APPROVAL_RULE_LABEL, EMPTY_APPROVAL_POLICY } from "./approverRoles";
import { PolicyTable } from "./PolicyTable";
import type { ApprovalPolicyValues, ProfileApproval, ProfileApprovalType } from "./types";

/** @param row A record type. @returns The names of its groups and roles, as shown. */
function approverNames(row: ProfileApprovalType): string {
  return [...(row.policy?.groups.map((g) => g.name) ?? []), ...(row.policy?.roles.map((r) => r.label) ?? [])].join(", ");
}

/** @param row A record type. @returns Its rule in words, empty when the profile sets none. */
function ruleText(row: ProfileApprovalType): string {
  if (!row.policy) return "";
  return row.policy.only_these_may_approve ? APPROVAL_RULE_LABEL.only : APPROVAL_RULE_LABEL.also;
}

/** @param row A record type. @returns Whether it allows only named approvers and every one named is an empty group. */
function onlyEmptyGroups(row: ProfileApprovalType): boolean {
  const policy = row.policy;
  return Boolean(policy?.only_these_may_approve && policy.roles.length === 0 && policy.groups.every((g) => g.member_count === 0));
}

/**
 * @param orgId The organisation that owns the profile.
 * @param profileId The profile whose approval policy is shown.
 */
export function ProfileApprovalTab({ orgId, profileId }: { orgId: string; profileId: string }) {
  const { showToast } = useToast();
  const [data, setData] = useState<ProfileApproval | null>(null);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState<ProfileApprovalType | null>(null);

  const load = useCallback(async () => {
    setFailed(false);
    try {
      setData(await profileApi.approval(orgId, profileId));
    } catch {
      setFailed(true);
    }
  }, [orgId, profileId]);
  useLoadOnChange(load, [orgId, profileId]);

  async function save(type: ProfileApprovalType, policy: ApprovalPolicyValues | null) {
    setData(await profileApi.setApprovalPolicy(orgId, profileId, type.artefact_type, policy ?? EMPTY_APPROVAL_POLICY));
    showToast(`Approvers of ${type.label} saved.`);
    setEditing(null);
  }

  if (failed && !data) return <LoadFailed message="The approval policy could not be loaded." onRetry={() => void load()} />;
  if (!data) return <Spinner />;

  return (
    <div className="stack">
      <PolicyTable
        ariaLabel="Approval policy by record type"
        rows={data.types}
        emptyText="No record type of this organisation has an approval gate."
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
        rowMenu={(row) => [{ label: "Edit approvers", onSelect: () => setEditing(row) }]}
        rowMenuLabel={(row) => `Actions for ${row.label} approvers`}
      />
      {editing && (
        <ApprovalPolicyModal
          artefactType={editing.artefact_type} typeLabel={editing.label} options={data.role_options} groups={data.group_options}
          initial={editing.policy ?? EMPTY_APPROVAL_POLICY}
          onSave={(policy) => save(editing, policy)} onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}
