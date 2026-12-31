/**
 * Module: components/PhaseSchedulePanel
 *
 * Project administration of the phase schedule. The reminder lead time (days before a phase's expected start
 * that its reminder is sent) is set once for the project; each stage then lists the phases of its workflow
 * (or, when component phases are on, of a chosen component's track) with an expected range, the actual start and
 * completion, and a badge for the current phase and for one that is overdue. A stage's owner is the user or
 * group reminded; with none, the project managers are. The lead time and each stage's owner are settings groups with a
 * Save of their own; a phase's dates are saved from their dialog.
 *
 * Time shapes: the expected range is two calendar dates compared with the viewer's own day; the actual dates are
 * UTC instants shown in the viewer's timezone.
 */
import { Pencil } from "lucide-react";
import { useCallback, useState } from "react";

import { api } from "../api/client";
import type {
  Component, ComponentPhases, OrgUser, PhasePlan, PhasePlans, PrincipalRef, ProjectStage, StageWorkflow,
} from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage } from "../context/ToastContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { useDisclosureState } from "../hooks/useDisclosureState";
import { usePhaseRangeEditor } from "../hooks/usePhaseRangeEditor";
import { formatDay } from "../utils/deliveryPlan";
import { localToday } from "../utils/localDate";
import { Badge } from "./Badge";
import { DisclosureRow } from "./DisclosureRow";
import { HeadedSection } from "./HeadedSection";
import { LabeledSelect } from "./LabeledSelect";
import { PrincipalFormField } from "./PrincipalFormField";
import { SettingsForm } from "./SettingsForm";

const INHERIT = "inherit";
const STAGE_SCOPE = "stage";
const USUAL_LEAD_DAYS = [0, 1, 2, 3, 5, 7, 10, 14, 21, 28, 30, 60, 90];

/** Whole calendar days from `expectedTo` (a date) to the local day `completedAt` falls on. */
function daysLate(expectedTo: string, completedAt: string): number {
  const [year, month, date] = expectedTo.split("-").map(Number);
  const done = new Date(completedAt);
  const doneDay = Date.UTC(done.getFullYear(), done.getMonth(), done.getDate());
  return Math.round((doneDay - Date.UTC(year, month - 1, date)) / 86_400_000);
}

/**
 * @param projectId The project being administered.
 * @param organizationId Its organisation (owner picker).
 * @param orgUsers The organisation's users (owner picker).
 * @param onChanged Called after any change, so a page showing stage state elsewhere can reload.
 */
export function PhaseSchedulePanel({
  projectId, organizationId, orgUsers, onChanged,
}: { projectId: string; organizationId: string; orgUsers: OrgUser[]; onChanged?: () => void }) {
  const strings = useStrings();
  const [plans, setPlans] = useState<PhasePlans | null>(null);
  const [stages, setStages] = useState<ProjectStage[]>([]);
  const [components, setComponents] = useState<Component[]>([]);
  const [workflows, setWorkflows] = useState<StageWorkflow[]>([]);
  const [tracks, setTracks] = useState<ComponentPhases | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [scopes, setScopes] = useState<Record<string, string>>({});
  const base = `/api/v1/projects/${projectId}`;
  // One stage is shown open; several start closed, each with its current phase on the row.
  const disclosure = useDisclosureState("phaseSchedule:stages", stages.length > 1);

  const reload = useCallback(async () => {
    try {
      const [planList, stageList, componentList, workflowList, trackList] = await Promise.all([
        api.get<PhasePlans>(`${base}/phase-plans`),
        api.get<ProjectStage[]>(`${base}/stages`),
        api.get<Component[]>(`${base}/components`),
        api.get<StageWorkflow[]>(`${base}/stage-workflows`),
        api.get<ComponentPhases>(`${base}/component-stages`),
      ]);
      setPlans(planList);
      setStages(stageList);
      setComponents(componentList);
      setWorkflows(workflowList);
      setTracks(trackList);
      setLoadError(null);
    } catch (err) {
      setLoadError(toErrorMessage(err, strings.phaseSchedule.loadFailed));
    }
  }, [base, strings.phaseSchedule.loadFailed]);

  useLoadOnChange(reload, [base]);
  const rangeEditor = usePhaseRangeEditor(base, () => { void reload(); onChanged?.(); });

  async function saveLeadDays(value: string) {
    await api.put(`${base}/phase-reminder-settings`, { lead_days: value === INHERIT ? null : Number(value) });
    await reload();
    onChanged?.();
  }

  async function saveOwner(stage: ProjectStage, owner: PrincipalRef | null) {
    await api.patch(`${base}/stages/${stage.id}`, { name: stage.name, owner });
    await reload();
    onChanged?.();
  }

  if (loadError) return <div style={{ color: "var(--color-danger)" }}>{loadError}</div>;
  if (!plans) return null;
  const today = localToday();
  const leadOptions = Array.from(new Set([...USUAL_LEAD_DAYS, plans.lead_days])).sort((a, b) => a - b);
  const componentsOn = tracks?.mode === "on";
  return (
    <div className="stack">
      <HeadedSection title={strings.phaseSchedule.reminders}>
        <LeadTimeForm
          stored={plans.own_lead_days === null ? INHERIT : String(plans.own_lead_days)} onSave={saveLeadDays}
          note={plans.own_lead_days === null ? strings.phaseSchedule.inheritedNote(plans.lead_days) : undefined}
          options={[
            ...leadOptions.map((days) => ({ value: String(days), label: strings.phaseSchedule.leadDaysOption(days) })),
            { value: INHERIT, label: strings.phaseSchedule.leadDaysInherit },
          ]}
        />
      </HeadedSection>
      {stages.length === 0 && <div className="text-muted">{strings.phaseSchedule.noStages}</div>}
      {stages.map((stage) => {
        const scope = componentsOn ? scopes[stage.id] ?? STAGE_SCOPE : STAGE_SCOPE;
        const componentId = scope === STAGE_SCOPE ? null : scope;
        const track = componentId ? tracks?.tracks.find((t) => t.component_id === componentId && t.stage_id === stage.id) : undefined;
        const workflowId = track ? track.workflow_id : stage.workflow_id;
        const currentPhaseId = track ? track.phase_id : stage.phase_id;
        const phases = workflows.find((w) => w.id === workflowId)?.phases ?? [];
        const rowFor = (phaseId: string): PhasePlan | undefined =>
          plans.plans.find((p) => p.stage_id === stage.id && p.component_id === componentId && p.phase_id === phaseId);
        return (
          <DisclosureRow
            key={stage.id} title={stage.name}
            summary={track?.not_applicable ? strings.componentPhases.notApplicableBadge : phases.find((p) => p.id === currentPhaseId)?.name}
            collapsed={disclosure.isCollapsed(stage.id)} onToggle={() => disclosure.toggle(stage.id)}
          >
            <StageOwnerForm
              stage={stage} orgUsers={orgUsers} organizationId={organizationId} projectId={projectId}
              onSave={(owner) => saveOwner(stage, owner)}
            />
            {componentsOn && (
              <LabeledSelect
                label={strings.phaseSchedule.scope} help={strings.help.phaseScheduleScope} placeholder={null} value={scope}
                onChange={(value) => setScopes((s) => ({ ...s, [stage.id]: value }))}
                options={[
                  { value: STAGE_SCOPE, label: strings.phaseSchedule.scopeStage },
                  ...components.map((c) => ({ value: c.id, label: c.name })),
                ]}
              />
            )}
            {track?.not_applicable ? (
              <Badge>{strings.componentPhases.notApplicableBadge}</Badge>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>{strings.phaseSchedule.phase}</th>
                    <th>{strings.phaseSchedule.expected}</th>
                    <th>{strings.phaseSchedule.actual}</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {phases.map((phase) => {
                    const row = rowFor(phase.id);
                    const isCurrent = phase.id === currentPhaseId;
                    const overdue = isCurrent && phase.kind !== "closed" && !!row?.expected_to && row.expected_to < today;
                    const late = row?.expected_to && row.completed_at ? daysLate(row.expected_to, row.completed_at) : null;
                    return (
                      <tr key={phase.id}>
                        <td>
                          {phase.name}{" "}
                          {isCurrent && <Badge tone="info">{strings.phaseSchedule.currentBadge}</Badge>}{" "}
                          {overdue && <Badge tone="danger">{strings.phaseSchedule.overdueBadge}</Badge>}
                        </td>
                        <td>
                          {row?.expected_from || row?.expected_to
                            ? `${row.expected_from ? formatDay(row.expected_from) : "…"} – ${row.expected_to ? formatDay(row.expected_to) : "…"}`
                            : <span className="text-muted">{strings.phaseSchedule.notScheduled}</span>}
                        </td>
                        <td>
                          {row?.started_at && <div>{strings.phaseSchedule.started(new Date(row.started_at).toLocaleDateString())}</div>}
                          {row?.completed_at && (
                            <div>
                              {strings.phaseSchedule.completed(new Date(row.completed_at).toLocaleDateString())}
                              {late !== null && (
                                <> · {late > 0 ? strings.phaseSchedule.daysLate(late) : late < 0 ? strings.phaseSchedule.daysEarly(-late) : strings.phaseSchedule.onTime}</>
                              )}
                            </div>
                          )}
                        </td>
                        <td>
                          <button
                            className="btn" aria-label={strings.phaseSchedule.editPhase(phase.name)} title={strings.phaseSchedule.editPhase(phase.name)}
                            onClick={() => rangeEditor.open({
                              stageId: stage.id, componentId, phaseId: phase.id, title: strings.phaseSchedule.editTitle(stage.name, phase.name),
                              expectedFrom: row?.expected_from ?? null, expectedTo: row?.expected_to ?? null,
                            })}
                          >
                            <Pencil />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </DisclosureRow>
        );
      })}
      {rangeEditor.dialog}
    </div>
  );
}

/**
 * The settings group of the project's reminder lead time.
 *
 * @param stored The stored choice (a number of days as text, or `INHERIT`).
 * @param options The choices.
 * @param note Text under the field saying what an inherited value is.
 * @param onSave Stores the choice; rejects to report a failure beside Save.
 */
function LeadTimeForm({
  stored, options, note, onSave,
}: { stored: string; options: Array<{ value: string; label: string }>; note?: string; onSave: (value: string) => Promise<void> }) {
  const strings = useStrings();
  const [draft, setDraft] = useState<string | null>(null);
  const value = draft ?? stored;
  return (
    <SettingsForm
      dirty={value !== stored} successMessage={strings.phaseSchedule.leadDaysSaved} saveName={strings.phaseSchedule.saveLeadDays}
      onSave={async () => { await onSave(value); setDraft(null); }}
    >
      <LabeledSelect
        label={strings.phaseSchedule.leadDays} help={strings.help.phaseScheduleLeadDays} placeholder={null} value={value}
        onChange={setDraft} options={options}
      />
      {note && value === stored && <div className="text-muted">{note}</div>}
    </SettingsForm>
  );
}

/**
 * The settings group of one stage's owner; its Save is in the stage's row.
 *
 * @param stage The stage.
 * @param organizationId The organisation whose users and groups can be chosen.
 * @param projectId The project whose groups can be chosen.
 * @param orgUsers The organisation's users.
 * @param onSave Stores the owner; rejects to report a failure beside Save.
 */
function StageOwnerForm({
  stage, organizationId, projectId, orgUsers, onSave,
}: {
  stage: ProjectStage; organizationId: string; projectId: string; orgUsers: OrgUser[]; onSave: (owner: PrincipalRef | null) => Promise<void>;
}) {
  const strings = useStrings();
  const stored: PrincipalRef | null = stage.owner ? { type: stage.owner.type, id: stage.owner.id } : null;
  /** The unsaved owner; `undefined` while it is the stored one. */
  const [draft, setDraft] = useState<PrincipalRef | null | undefined>(undefined);
  const owner = draft === undefined ? stored : draft;
  return (
    <SettingsForm
      dirty={owner?.id !== stored?.id || owner?.type !== stored?.type}
      successMessage={strings.phaseSchedule.ownerSaved} saveName={strings.phaseSchedule.saveOwner(stage.name)}
      onSave={async () => { await onSave(owner); setDraft(undefined); }}
    >
      <PrincipalFormField
        label={strings.phaseSchedule.owner} help={strings.help.phaseScheduleOwner} ariaLabel={strings.phaseSchedule.ownerAria(stage.name)}
        orgUsers={orgUsers} organizationId={organizationId} projectId={projectId}
        value={owner} display={draft === undefined ? stage.owner : undefined}
        onChange={setDraft} clearLabel={strings.phaseSchedule.unassign}
      />
    </SettingsForm>
  );
}
