/**
 * Module: modules/traceability/ProjectApprovalPanel
 *
 * The Approval policy section of Project Administration: for each record type with an approval gate, the roles and groups
 * that may approve it in the project, where each comes from, whether only they may, and a dialog for the project's own
 * policy. A policy limited to one type of record (a requirement, decision or workflow type) is a row listed under its
 * record type.
 *
 * Responsibilities: load the project's approval policy, show the effective approvers with their sources (a profile, this
 * project or the parent project), mark the approvers a restriction ignores and a type nobody can approve, say whether the
 * project's own row, an ancestor's or only profiles supply them, save the project's own policy or return to the
 * inherited value, add a policy for one type of record and flag one whose type is no longer in the project's list.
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
import { PolicyTable } from "../../components/PolicyTable";
import type { ApprovalPolicyValues, ApproverSource, ProjectApproval, ProjectApprovalPolicy } from "./types";
import { ListMenuItems } from "../../components/ListActions";
import { POLICY_KIND, usePolicyKindExport } from "./policyExport";

/** One row of the table: a record type's own policy (`subtype` is `null`) or the policy limited to one type of its records. */
interface ApprovalRow extends ProjectApprovalPolicy {
  specific?: boolean;
  artefact_type: string;
  label: string;
  subtype: string | null;
  /** `false` for a row whose type is no longer in the project's list. */
  available: boolean;
  /** The type names a new limited policy of the record type may name. */
  options: string[];
}

/**
 * @param data The project's approval policy.
 * @returns A row per record type, each followed by the rows limited to one type of its records.
 */
function rowsOf(data: ProjectApproval): ApprovalRow[] {
  return data.types.flatMap((type) => [
    { ...type, subtype: null, available: true, options: type.subtype_options },
    ...type.subtypes.map((sub) => ({ ...sub, artefact_type: type.artefact_type, label: type.label, options: type.subtype_options })),
  ]);
}

/**
 * @param row One row of the policy.
 * @returns Where the row's approvers come from, in words.
 */
function typeSource(row: ApprovalRow, allowed: boolean): string {
  if (row.own !== null) return allowed ? "Own" : "Own (not in effect)";
  if (row.inherited_from) return `Inherited from ${row.inherited_from}`;
  return row.subtype ? "Follows the policy for every type" : "Profiles only";
}

/** @param row One row of the policy. @returns The name the row's menu and messages use. */
function rowName(row: ApprovalRow): string {
  return row.subtype ? `${row.label} (${row.subtype})` : row.label;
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

/** @param row One row of the policy. @returns Its rule in words, empty when no approver is named. */
function ruleText(row: ApprovalRow): string {
  if (row.only_these_may_approve) return APPROVAL_RULE_LABEL.only;
  return row.effective.length > 0 ? APPROVAL_RULE_LABEL.also : "";
}

/** @param projectId The project whose approval policy is shown. */
export function ProjectApprovalPanel({ projectId }: { projectId: string }) {
  const exportItems = usePolicyKindExport("project", projectId, [POLICY_KIND.approval], "approval policy");
  const { showToast } = useToast();
  const [data, setData] = useState<ProjectApproval | null>(null);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState<ApprovalRow | null>(null);
  const [adding, setAdding] = useState<ApprovalRow | null>(null);
  const [removing, setRemoving] = useState<ApprovalRow | null>(null);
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

  async function save(row: ApprovalRow, policy: ApprovalPolicyValues | null, subtype: string | null = row.subtype) {
    setData(await projectGovernanceApi.setApprovalPolicy(projectId, row.artefact_type, policy, subtype));
    const name = subtype ? `${row.label} (${subtype})` : row.label;
    showToast(policy === null ? `Approvers of ${name} now follow the inherited value.` : `Approvers of ${name} saved.`);
    setEditing(null);
    setAdding(null);
    await definition.reload();
  }

  async function removeOwn(row: ApprovalRow) {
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
  /** The type names of a record type that have no policy of the project's own yet. */
  const freeNames = (row: ApprovalRow) => row.options.filter(
    (name) => !rows.some((r) => r.artefact_type === row.artefact_type && r.subtype === name && r.own !== null),
  );

  return (
    <div className="stack">
      <ProjectDefinitionNotice definition={definition} />
      {data.can_manage && <div className="row" style={{ justifyContent: "flex-end" }}><ListMenuItems items={exportItems} /></div>}
      <PolicyTable
        ariaLabel="Approval policy by record type"
        rows={rows}
        emptyText="No record type of this organisation has an approval gate."
        given={(row) => row.specific === true}
        onAdd={data.can_manage && definition.allowed ? setEditing : undefined}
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
                {!row.available && <Badge tone="warning">Type no longer in the list</Badge>}
              </div>
            ),
          },
          {
            key: "source", label: "Source", sortValue: (row) => typeSource(row, definition.allowed),
            render: (row) => <CellText lines={2}>{typeSource(row, definition.allowed)}</CellText>,
          },
        ]}
        rowMenu={data.can_manage ? (row) => {
          const remove = row.own === null ? [] : [{ label: "Remove own approvers", danger: true, onSelect: () => setRemoving(row) }];
          if (!definition.allowed) return remove.length > 0 ? remove : null;
          const items = [{ label: "Edit approvers", onSelect: () => setEditing(row) }, ...remove];
          return row.subtype === null && freeNames(row).length > 0
            ? [...items, { label: `Add approvers limited to one ${row.label} type`, onSelect: () => setAdding(row) }]
            : items;
        } : undefined}
        rowMenuLabel={(row) => `Actions for ${rowName(row)} approvers`}
      />
      {editing && (
        <ApprovalPolicyModal
          artefactType={editing.artefact_type} typeLabel={editing.label} subtype={editing.subtype}
          options={data.role_options} groups={data.group_options}
          initial={editing.own ?? EMPTY_APPROVAL_POLICY}
          onSave={(policy) => save(editing, policy)} onClose={() => setEditing(null)}
          allowFollowParent own={editing.own !== null} inheritedFrom={editing.inherited_from}
          fallbackLabel={editing.subtype ? `Follows the policy for every ${editing.label} type` : undefined}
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
          title={`Remove the project's own ${rowName(removing)} approvers?`}
          message="They are not in effect. Removed, they cannot be recovered if the project is allowed its own policy again."
          confirmLabel="Remove" onConfirm={() => void removeOwn(removing)} onCancel={() => setRemoving(null)}
        />
      )}
    </div>
  );
}
