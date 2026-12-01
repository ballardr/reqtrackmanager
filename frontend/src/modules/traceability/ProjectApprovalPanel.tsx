/**
 * Module: modules/traceability/ProjectApprovalPanel
 *
 * The Approval policy section of Project Administration: for each record type with an approval gate, the roles and groups
 * that may approve it in the project, where each comes from, whether only they may, and a dialog for the project's own
 * policy.
 *
 * Responsibilities: load the project's approval policy, show the effective approvers with their sources (a profile, this
 * project or the parent project), mark the approvers a restriction ignores and a type nobody can approve, say whether the
 * project's own row, an ancestor's or only profiles supply them, and save the project's own policy or return to the
 * inherited value.
 *
 * Design decisions: a person without `manage_project_governance` sees the same table with no row menu. A value inherited
 * from a tier names the tier (docs/ux-style-guide.md, Principle 2).
 *
 * Dependencies: `projectGovernanceApi` (`./api`), `PolicyTable`, `ApprovalPolicyModal`.
 */
import { useCallback, useState } from "react";

import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { LoadFailed } from "../../components/LoadFailed";
import { ProjectDefinitionNotice } from "../../components/ProjectDefinitionNotice";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useProjectDefinition } from "../../hooks/useProjectDefinition";
import { projectGovernanceApi } from "./api";
import { ApprovalPolicyModal } from "./ApprovalPolicyModal";
import { APPROVAL_RULE_LABEL, EMPTY_APPROVAL_POLICY, groupId, roleId, sourceLabel } from "./approverRoles";
import { PolicyTable } from "./PolicyTable";
import type { ApprovalPolicyValues, ApproverSource, ProjectApproval, ProjectApprovalType } from "./types";

/**
 * @param type One record type's policy.
 * @returns Where the type's approvers come from, in words.
 */
function typeSource(type: ProjectApprovalType, allowed: boolean): string {
  if (type.own !== null) return allowed ? "Own" : "Own (not in effect)";
  if (type.inherited_from) return `Inherited from ${type.inherited_from}`;
  return "Profiles only";
}

/** @param entry An effective approver. @returns Its group's or role's name. */
function approverName(entry: ApproverSource): string {
  return entry.group?.name ?? entry.role?.label ?? "";
}

/** @param entry An effective approver. @returns A key unique within one type's approvers. */
function approverKey(entry: ApproverSource): string {
  if (entry.group) return groupId(entry.group);
  return entry.role ? roleId(entry.role) : "";
}

/** @param type One record type's policy. @returns Its rule in words, empty when no approver is named. */
function ruleText(type: ProjectApprovalType): string {
  if (type.only_these_may_approve) return APPROVAL_RULE_LABEL.only;
  return type.effective.length > 0 ? APPROVAL_RULE_LABEL.also : "";
}

/** @param projectId The project whose approval policy is shown. */
export function ProjectApprovalPanel({ projectId }: { projectId: string }) {
  const { showToast } = useToast();
  const [data, setData] = useState<ProjectApproval | null>(null);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState<ProjectApprovalType | null>(null);
  const [removing, setRemoving] = useState<ProjectApprovalType | null>(null);
  const definition = useProjectDefinition(projectId, "approval");

  const load = useCallback(async () => {
    setFailed(false);
    try {
      setData(await projectGovernanceApi.approval(projectId));
    } catch {
      setFailed(true);
    }
  }, [projectId]);
  useLoadOnChange(load, [projectId]);

  async function save(type: ProjectApprovalType, policy: ApprovalPolicyValues | null) {
    setData(await projectGovernanceApi.setApprovalPolicy(projectId, type.artefact_type, policy));
    showToast(policy === null ? `Approvers of ${type.label} now follow the inherited value.` : `Approvers of ${type.label} saved.`);
    setEditing(null);
    await definition.reload();
  }

  async function removeOwn(type: ProjectApprovalType) {
    setRemoving(null);
    try {
      await save(type, null);
    } catch (err) {
      showToast(toErrorMessage(err, "The approvers could not be removed."), "error");
    }
  }

  if (failed && !data) return <LoadFailed message="The approval policy could not be loaded." onRetry={() => void load()} />;
  if (!data) return <Spinner />;

  return (
    <div className="stack">
      <ProjectDefinitionNotice definition={definition} />
      <PolicyTable
        ariaLabel="Approval policy by record type"
        rows={data.types}
        emptyText="No record type of this organisation has an approval gate."
        columns={[
          {
            key: "effective", label: "Effective approvers",
            sortValue: (row) => row.effective.map(approverName).join(", "),
            render: (row) => row.effective.length === 0 ? <span className="text-muted">None</span> : (
              <div className="stack" style={{ gap: "var(--space-1)" }}>
                {row.effective.map((e) => {
                  const from = `${e.sources.map(sourceLabel).join(", ")}${e.applies ? "" : " (ignored)"}`;
                  return (
                    <div key={approverKey(e)} className="row" style={{ gap: "var(--space-2)" }}>
                      <Badge className={e.applies ? undefined : "text-muted"}>{approverName(e)}</Badge>
                      <CellText
                        lines={2} maxWidth="14rem" className="text-muted"
                        detail={e.applies ? `Given by: ${from}` : `Ignored: another source allows only its own approvers. Given by: ${e.sources.map(sourceLabel).join(", ")}`}
                      >
                        {from}
                      </CellText>
                    </div>
                  );
                })}
              </div>
            ),
          },
          {
            key: "rule", label: "Rule", sortValue: ruleText,
            render: (row) => ruleText(row) === "" ? <span className="text-muted">Not set</span> : (
              <div className="stack" style={{ gap: "var(--space-1)" }}>
                <span>{ruleText(row)}</span>
                {row.restricted_by.length > 0 && (
                  <CellText lines={2} maxWidth="12rem" className="text-muted">{`Set by ${row.restricted_by.map(sourceLabel).join(", ")}`}</CellText>
                )}
                {row.no_approver && <Badge tone="warning">Nobody can approve</Badge>}
              </div>
            ),
          },
          {
            key: "source", label: "Source", sortValue: (row) => typeSource(row, definition.allowed),
            render: (row) => <CellText lines={2}>{typeSource(row, definition.allowed)}</CellText>,
          },
        ]}
        rowMenu={data.can_manage ? (row) => {
          if (definition.allowed) return [{ label: "Edit approvers", onSelect: () => setEditing(row) }];
          return row.own === null ? null : [{ label: "Remove own approvers", danger: true, onSelect: () => setRemoving(row) }];
        } : undefined}
        rowMenuLabel={(row) => `Actions for ${row.label} approvers`}
      />
      {editing && (
        <ApprovalPolicyModal
          artefactType={editing.artefact_type} typeLabel={editing.label} options={data.role_options} groups={data.group_options}
          initial={editing.own ?? EMPTY_APPROVAL_POLICY}
          onSave={(policy) => save(editing, policy)} onClose={() => setEditing(null)}
          allowFollowParent own={editing.own !== null} inheritedFrom={editing.inherited_from}
        />
      )}
      {removing && (
        <ConfirmDialog
          title={`Remove the project's own ${removing.label} approvers?`}
          message="They are not in effect. Removed, they cannot be recovered if the project is allowed its own policy again."
          confirmLabel="Remove" onConfirm={() => void removeOwn(removing)} onCancel={() => setRemoving(null)}
        />
      )}
    </div>
  );
}
