/**
 * Module: components/OrgLifecyclesPanel
 *
 * The Lifecycles group of Organisation Administration: one table of rules, a row for the ban on skipping steps (every
 * record type) and a row for each record type of an enabled module that has optional states. A row's Rule cell holds its
 * switches (a checkbox per state that makes it required in every project), its Exempt projects cell the projects the
 * rule does not bind, and its menu adds or removes an exemption.
 *
 * Responsibilities:
 * - Read the organisation's lifecycles and skip rule and save them: one type's required states, the ban on skipping,
 *   and the exemptions of each (`LifecyclesApi`); `api` and `loadProjects` are injectable for stories.
 * - Offer an exemption through a dialog (a project and whether its nested projects are exempt too), never as empty fields
 *   in the layout. The dialog and the cell are one component for the ban and for each type.
 * - Show the "Inactive records" group (`StalePolicySection`) and the Approval section (`OrgApprovalSeparationSection`)
 *   after the table.
 *
 * Design decisions: a required state binds every project, including nested ones; an exempt project keeps its own choice
 * (see `ProjectLifecyclesPanel`). Only an optional state can be required. The rows are a `PolicyTable`, so the table
 * sorts, reads and menus like every other policy table.
 */
import { ALL_TYPES } from "./PolicyTable";
import { useCallback, useMemo, useState } from "react";

import { approvalSeparationApi, type ApprovalSeparationApi } from "../api/approvalSeparation";
import { lifecyclesApi, loadOrgProjects, type LifecyclesApi, type LoadOrgProjects, type OrgLifecycle, type OrgSkip } from "../api/lifecycles";
import { stalePolicyApi, type StalePolicyApi } from "../api/stalePolicy";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { CheckboxField } from "./FormFields";
import { HeadedSection } from "./HeadedSection";
import { exemptionMenuItems } from "./exemptionMenu";
import { ExemptionCell, ExemptionDialog } from "./LifecycleExemptions";
import { OrgApprovalSeparationSection } from "./OrgApprovalSeparationSection";
import { PolicyTable, type PolicyColumn, type PolicyRow } from "./PolicyTable";
import { Spinner } from "./Spinner";
import { StalePolicySection } from "./StalePolicySection";

/** A row of the rules table: the ban on skipping steps (`type` is `null`) or one record type's required states. */
interface RuleRow extends PolicyRow {
  type: OrgLifecycle | null;
}

/**
 * @param organizationId The organisation whose lifecycles are configured.
 * @param api The calls (the live ones by default).
 * @param loadProjects Lists the organisation's projects for the exemption dialog (the live call by default).
 * @param separationApi The approval separation calls (the live ones by default).
 * @param staleApi The inactivity threshold calls (the live ones by default).
 */
export function OrgLifecyclesPanel({
  organizationId, api = lifecyclesApi, loadProjects = loadOrgProjects, separationApi = approvalSeparationApi, staleApi,
}: {
  organizationId: string; api?: LifecyclesApi; loadProjects?: LoadOrgProjects; separationApi?: ApprovalSeparationApi; staleApi?: StalePolicyApi;
}) {
  const strings = useStrings();
  const text = strings.lifecycleSettings;
  const { showToast } = useToast();
  const [types, setTypes] = useState<OrgLifecycle[] | null>(null);
  const [skip, setSkip] = useState<OrgSkip | null>(null);
  const [failed, setFailed] = useState(false);
  const stale = useMemo(() => staleApi ?? stalePolicyApi.org(organizationId), [staleApi, organizationId]);
  /** The type whose exemption is being added; `"skip"` is the ban on skipping steps. */
  const [exempting, setExempting] = useState<OrgLifecycle | "skip" | null>(null);

  const load = useCallback(async () => {
    try {
      const [loadedTypes, loadedSkip] = await Promise.all([api.organization(organizationId), api.organizationSkip(organizationId)]);
      setTypes(loadedTypes);
      setSkip(loadedSkip);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [api, organizationId]);
  useLoadOnChange(load, [api, organizationId]);

  /** Runs a change, shows its outcome and reports whether it succeeded. */
  async function run(action: () => Promise<OrgLifecycle[]>, message: string): Promise<boolean> {
    try {
      setTypes(await action());
      showToast(message);
      return true;
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
      return false;
    }
  }

  /** The same for a change to the skip rule. */
  async function runSkip(action: () => Promise<OrgSkip>, message: string): Promise<boolean> {
    try {
      setSkip(await action());
      showToast(message);
      return true;
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
      return false;
    }
  }

  if (failed && (!types || !skip)) return <p className="text-muted" role="alert">{text.loadFailed}</p>;
  if (!types || !skip) return <Spinner />;

  const rows: RuleRow[] = [
    { artefact_type: ALL_TYPES, label: text.allTypes, type: null },
    ...types.map((type) => ({ artefact_type: type.artefact_type, label: text.typeOf(type.label, type.module_name), type })),
  ];
  const removeExemption = ({ type }: RuleRow, projectId: string) => (type
    ? run(() => api.removeExemption(organizationId, type.artefact_type, projectId), text.exemptionRemoved)
    : runSkip(() => api.removeSkipExemption(organizationId, projectId), text.exemptionRemoved));
  const exemptionsOf = (row: RuleRow) => (row.type ? row.type.exemptions : skip.exemptions);
  const columns: PolicyColumn<RuleRow>[] = [
    {
      key: "rule", label: text.ruleColumn, help: strings.help.lifecycleOrgRules,
      sortValue: (row) => (row.type ? row.type.required.length : skip.forbidden ? 1 : 0),
      render: (row) => {
        const type = row.type;
        if (!type) {
          return (
            <CheckboxField
              label={text.forbidSkip} helpNotNeeded checked={skip.forbidden}
              onChange={(on) => void runSkip(() => api.setSkipForbidden(organizationId, on), text.saved)}
            />
          );
        }
        return (
          <div className="row" style={{ alignItems: "flex-start", columnGap: "var(--space-4)" }}>
            {type.states.map((state) => (
              <CheckboxField
                key={state.key} label={text.requireState(state.label)} helpNotNeeded checked={type.required.includes(state.key)}
                onChange={(on) => {
                  const next = type.states.map((s) => s.key).filter((k) => (k === state.key ? on : type.required.includes(k)));
                  void run(() => api.setRequired(organizationId, type.artefact_type, next), text.saved);
                }}
              />
            ))}
          </div>
        );
      },
    },
    {
      key: "exempt", fixedWidth: "16rem", label: text.exemptHeading, help: strings.help.lifecycleOrgExempt, sortValue: (row) => exemptionsOf(row).length,
      render: (row) => <ExemptionCell exemptions={exemptionsOf(row)} />,
    },
  ];

  return (
    <div className="stack">
      <HeadedSection title={text.rulesHeading}>
        <PolicyTable
          ariaLabel={text.tableLabel} rows={rows} columns={columns} emptyText={text.noTypes}
          given={({ type }) => type === null || type.required.length > 0 || type.exemptions.length > 0}
          rowMenu={(row) => exemptionMenuItems(
            text, exemptionsOf(row), () => setExempting(row.type ?? "skip"),
            (projectId) => void removeExemption(row, projectId),
          )}
          rowMenuLabel={(row) => text.rowActions(row.label)}
        />
        {types.length === 0 && <p className="text-muted">{text.noTypes}</p>}
      </HeadedSection>
      <StalePolicySection api={stale} />
      <OrgApprovalSeparationSection organizationId={organizationId} api={separationApi} loadProjects={loadProjects} />
      {exempting && (
        <ExemptionDialog
          title={exempting === "skip" ? text.skipExemptTitle : text.addExemptionTitle(exempting.label)}
          taken={new Set((exempting === "skip" ? skip.exemptions : exempting.exemptions).map((e) => e.project_id))}
          organizationId={organizationId} loadProjects={loadProjects} onClose={() => setExempting(null)}
          onSave={(projectId, includeChildren) => exempting === "skip"
            ? runSkip(() => api.addSkipExemption(organizationId, projectId, includeChildren), text.exemptionAdded)
            : run(() => api.addExemption(organizationId, exempting.artefact_type, projectId, includeChildren), text.exemptionAdded)}
        />
      )}
    </div>
  );
}
