/**
 * Module: components/ProjectStagesTab
 *
 * The Stages tab of the Project status page: each stage and each component's track through the stages, its progress,
 * expected finish and overdue state, kept up to date in place without project administration.
 *
 * Responsibilities:
 * - Show stages with phase, owner, progress and dates as a table, timeline or calendar (`DeliveryCalendarView`) (`StagePlanTable`; a manager moves a stage
 *   and sets the dates of its phases, `usePhaseDatesEditor`) and, when component phases are on, every component's track (`ComponentTracksList`; a manager or the
 *   track's owner moves it).
 * - Offer a stakeholder the stage reviews they may respond to (`StageReviewResponses`).
 * - Remember the table, timeline or calendar choice per person (`useUiPreference`) and offer the link to Project Admin's stages
 *   only to someone who may change them.
 *
 * Design decisions: composed in the browser from the bulk reads, so the server alone defines who may move what
 * (`can_move`) and progress and overdue have one definition (`utils/deliveryPlan`).
 */
import { CalendarDays, ChartGantt, Settings, Table2 } from "lucide-react";
import { useCallback, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { api } from "../api/client";
import type { Component, ComponentPhases, PhasePlans, ProjectStage, StageWorkflow } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage } from "../context/ToastContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { usePhaseDatesEditor } from "../hooks/usePhaseDatesEditor";
import { useUiPreference } from "../hooks/useUiPreference";
import { statusDates } from "../utils/deliveryPlan";
import { ComponentTracksList } from "./ComponentTracksList";
import { DeliveryCalendarView } from "./DeliveryCalendarView";
import { Spinner } from "./Spinner";
import { ToggleButton } from "./ToggleButton";
import { StagePlanTable } from "./StagePlanTable";
import { StageReviewResponses } from "./StageReviewResponses";
import { Tooltip } from "./Tooltip";
import { CollapsibleSection } from "./CollapsibleSection";

/**
 * @param projectId The project whose stages and component tracks are shown.
 */
export function ProjectStagesTab({ projectId }: { projectId: string }) {
  const strings = useStrings();
  const t = strings.stagePhases;
  const [stages, setStages] = useState<ProjectStage[] | null>(null);
  const [state, setState] = useState<ComponentPhases | null>(null);
  const [components, setComponents] = useState<Component[]>([]);
  const [workflows, setWorkflows] = useState<StageWorkflow[]>([]);
  const [plans, setPlans] = useState<PhasePlans | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [storedView, setView] = useUiPreference<string>("stage_phases.view", "table");
  const view: "table" | "timeline" | "calendar" = storedView === "timeline" || storedView === "calendar" ? storedView : "table";
  const base = `/api/v1/projects/${projectId}`;

  const load = useCallback(async () => {
    try {
      const [stageList, phases, componentList, workflowList, planList] = await Promise.all([
        api.get<ProjectStage[]>(`${base}/stages`),
        api.get<ComponentPhases>(`${base}/component-stages`),
        api.get<Component[]>(`${base}/components`),
        api.get<StageWorkflow[]>(`${base}/stage-workflows`),
        api.get<PhasePlans>(`${base}/phase-plans`),
      ]);
      setStages(stageList);
      setState(phases);
      setComponents(componentList);
      setWorkflows(workflowList);
      setPlans(planList);
      setError(null);
    } catch (err) {
      setError(toErrorMessage(err, t.loadFailed));
    }
  }, [base, t.loadFailed]);
  useLoadOnChange(load, [base]);
  const datesEditor = usePhaseDatesEditor(base, load);

  if (error) return <p style={{ color: "var(--color-danger)" }}>{error}</p>;
  if (!stages || !state || !plans) return <Spinner />;

  const canManage = stages.some((stage) => stage.can_manage);
  const viewButton = (mode: "table" | "timeline" | "calendar", label: string, icon: ReactNode) => (
    <ToggleButton label={label} pressed={view === mode} onClick={() => setView(mode)}>{icon}</ToggleButton>
  );

  return (
    <>
      {/* toolbar-row-ok: switches the whole tab between its views */}
      <div className="row" role="group" aria-label={strings.deliveryPlan.viewAria} style={{ gap: "var(--space-1)", justifyContent: "flex-end" }}>
        {viewButton("table", strings.deliveryPlan.viewTable, <Table2 />)}
        {viewButton("timeline", strings.deliveryPlan.viewTimeline, <ChartGantt />)}
        {viewButton("calendar", strings.deliveryPlan.viewCalendar, <CalendarDays />)}
        {canManage && (
          <Tooltip label={t.settingsLink}>
            <Link to={`/projects/${projectId}/admin/stagesPhases`} className="btn btn-sm btn-icon" aria-label={t.settingsLink}>
              <Settings />
            </Link>
          </Tooltip>
        )}
      </div>
      <StageReviewResponses projectId={projectId} stages={stages} onResponded={() => void load()} />
      {view === "calendar" ? (
        <section className="card stack">
          <h2 style={{ margin: 0, fontSize: "1.1rem" }}>{t.calendarHeading}</h2>
          {stages.length === 0 ? (
            <p className="text-muted">{t.noStages}</p>
          ) : (
            <DeliveryCalendarView
              stages={stages} state={state} components={components} workflows={workflows} plans={plans.plans}
              canManage={canManage} datesEditor={datesEditor}
            />
          )}
        </section>
      ) : (
      <>
      <CollapsibleSection sectionKey="projectStages.stages" title={t.stagesHeading} collapsible={false} headingActions>
        {stages.length === 0 ? (
          <p className="text-muted">{t.noStages}</p>
        ) : (
          <StagePlanTable
            projectId={projectId} stages={stages} workflows={workflows} plans={plans.plans} canManage={canManage} view={view}
            onChanged={() => void load()}
            onSchedule={canManage ? (stage) => datesEditor.open({
              stageId: stage.id, componentId: null, title: strings.phaseDates.stageTitle(stage.name),
              statuses: statusDates({ stageId: stage.id, componentId: null, workflowId: stage.workflow_id, phaseId: stage.phase_id }, workflows, plans.plans),
            }) : undefined}
          />
        )}
      </CollapsibleSection>
      {state.mode !== "off" && (
        <section className="card stack">
          <h2 style={{ margin: 0, fontSize: "1.1rem" }}>{t.componentsHeading}</h2>
          {components.length === 0 || stages.length === 0 ? (
            <p className="text-muted">{strings.componentPhases.noTracks}</p>
          ) : (
            <ComponentTracksList
              projectId={projectId} state={state} stages={stages} components={components} workflows={workflows}
              plans={plans.plans} view={view} onChanged={() => void load()}
              onSchedule={canManage ? (track) => datesEditor.open({
                stageId: track.stage_id, componentId: track.component_id,
                title: strings.phaseDates.trackTitle(
                  components.find((c) => c.id === track.component_id)?.name ?? "", stages.find((st) => st.id === track.stage_id)?.name ?? "",
                ),
                statuses: statusDates(
                  { stageId: track.stage_id, componentId: track.component_id, workflowId: track.workflow_id, phaseId: track.phase_id },
                  workflows, plans.plans,
                ),
              }) : undefined}
            />
          )}
        </section>
      )}
      </>
      )}
      {datesEditor.dialog}
    </>
  );
}
