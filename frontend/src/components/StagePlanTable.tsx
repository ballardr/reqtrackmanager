/**
 * Module: components/StagePlanTable
 *
 * The project's stages on the Project status page: each stage's current status (movable in place by a project manager),
 * progress, owner, the current status's expected dates with its overdue state and the whole stage's range (the stage
 * always, and the current dates where they carry the dates button; the rest through the column chooser), as a table or,
 * with `view="timeline"`, as bars on the shared axis.
 *
 * Responsibilities: one row per stage from `utils/deliveryPlan.stageRows`; the status picker moves a stage through the
 * shared `usePhaseMove` (a closed status first asks about completing its requirements); a locked status is shown
 * unavailable with the reason to a person who cannot enter or leave it (the server enforces it), as is a status the
 * project's lifecycle does not allow (`utils/phaseOptions`); a person who may not move the stage sees the status as
 * text; for a manager, `onSchedule` adds a button beside the current status's dates and one beside the whole stage's, each
 * opening the dates of every status.
 *
 * Design decision: the same two-line rows (`deliveryLines`) and cells (`DeliveryCells`) as `ComponentTracksList`; a
 * stage's workflow, owner and name are edited in project administration.
 */
import type { PhasePlan, ProjectStage, StageWorkflow } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useOptionalColumns } from "../hooks/useOptionalColumns";
import { usePhaseMove } from "../hooks/usePhaseMove";
import { useTableSort } from "../hooks/useTableSort";
import { stageRows, type DeliveryRow } from "../utils/deliveryPlan";
import { phaseOptions } from "../utils/phaseOptions";
import { CellText } from "./CellText";
import { CurrentDatesCell, ExpectedCell, ScheduleAction, StatusCell } from "./DeliveryCells";
import { DELIVERY_STATUS_WIDTH, deliveryLines } from "./deliveryColumns";
import { DeliveryTimeline } from "./DeliveryTimeline";
import { DirectoryTable, type DirectoryColumn } from "./DirectoryTable";
import { HeadingToolbar } from "./headingActions";
import { PrincipalBadge } from "./PrincipalBadge";
import { ProgressMeter } from "./ProgressMeter";

/**
 * @param projectId The project.
 * @param stages The project's stages, in order.
 * @param workflows The workflows the stages follow (each stage's phases come from its workflow).
 * @param plans The project's phase plan rows.
 * @param canManage Whether the caller manages the project (may move a stage and set its dates). Without it a stage the
 *   caller may lock (`can_lock`) still offers its moves into and out of a locked phase.
 * @param view `"table"` (default) or `"timeline"`.
 * @param onChanged Called after a move, so the host reloads.
 * @param onSchedule Opens the host's editor of a stage's expected dates; omit it where the person cannot.
 */
export function StagePlanTable({
  projectId, stages, workflows, plans, canManage, view = "table", onChanged, onSchedule,
}: {
  projectId: string;
  stages: ProjectStage[];
  workflows: StageWorkflow[];
  plans: PhasePlan[];
  canManage: boolean;
  view?: "table" | "timeline";
  onChanged: () => void;
  onSchedule?: (stage: ProjectStage) => void;
}) {
  const strings = useStrings();
  const t = strings.deliveryPlan;
  const phaseMove = usePhaseMove(
    { title: strings.admin.completeStage, cascade: strings.admin.cascadeToRequirements, cascadeHelp: strings.help.cascadeToRequirementsStage },
    "move", onChanged,
  );
  const rows = new Map<string, DeliveryRow>(stageRows(stages, workflows, plans, canManage).map((row) => [row.key, row]));
  const scheduleLabel = (stage: ProjectStage) => t.scheduleAria(stage.name, "");
  const wholeLabel = (stage: ProjectStage) => t.scheduleWholeAria(stage.name, "");
  const canMove = (stage: ProjectStage) => canManage || Boolean(stage.can_lock);
  const table = useTableSort(stages, {
    stage: (stage) => stage.name,
    phase: (stage) => stage.phase_name,
    owner: (stage) => stage.owner?.label ?? null,
    progress: (stage) => rows.get(stage.id)?.progress ?? null,
    current: (stage) => rows.get(stage.id)?.currentFrom ?? rows.get(stage.id)?.currentTo ?? null,
    expected: (stage) => rows.get(stage.id)?.expectedFrom ?? null,
  });

  const columns: DirectoryColumn<ProjectStage>[] = [
    { key: "stage", label: strings.componentPhases.stageColumn, sortable: true, render: (stage) => <strong className="delivery-name"><CellText lines={2}>{stage.name}</CellText></strong> },
    {
      key: "phase", label: t.currentPhaseColumn, help: strings.help.deliveryStageStatus, sortable: true, optional: true, fixedWidth: DELIVERY_STATUS_WIDTH,
      render: (stage) => {
        const phases = workflows.find((w) => w.id === stage.workflow_id)?.phases ?? [{ id: stage.phase_id, name: stage.phase_name, kind: stage.phase_kind }];
        return (
          <StatusCell
            ariaLabel={strings.stageWorkflows.changePhaseAria(stage.name)} value={stage.phase_id} text={stage.phase_name}
            canChange={canMove(stage)} disabled={phaseMove.moving}
            onChange={(next) => {
              const phase = phases.find((p) => p.id === next);
              if (phase && phase.id !== stage.phase_id) {
                phaseMove.requestMove({
                  path: `/api/v1/projects/${projectId}/stages/${stage.id}/transition`, phase, noun: "{stage}", offerCompletion: canManage,
                });
              }
            }}
            options={phaseOptions(strings.stageWorkflows, phases, stage, Boolean(stage.can_lock), !canManage && Boolean(stage.can_lock))}
          />
        );
      },
    },
    { key: "owner", label: strings.componentPhases.owner, help: strings.help.phaseScheduleOwner, sortable: true, optional: true, render: (stage) => <span className="delivery-owner"><PrincipalBadge principal={stage.owner} placeholder="" lines={2} /></span> },
    {
      key: "progress", label: t.progressColumn, help: strings.help.deliveryStageProgress, sortable: true, optional: true,
      render: (stage) => {
        const row = rows.get(stage.id);
        return row ? <ProgressMeter value={row.completedPhases} max={row.totalPhases} label={t.progress(row.completedPhases, row.totalPhases)} /> : "";
      },
    },
    {
      key: "current", label: t.currentDatesColumn, help: strings.help.deliveryCurrentDates, sortable: true, optional: !onSchedule,
      render: (stage) => {
        const row = rows.get(stage.id);
        return row ? <CurrentDatesCell row={row} schedule={onSchedule && { label: scheduleLabel(stage), onClick: () => onSchedule(stage) }} /> : "";
      },
    },
    {
      key: "expected", label: t.wholeDatesColumn, help: strings.help.deliveryStageExpected, sortable: true, optional: true,
      render: (stage) => {
        const row = rows.get(stage.id);
        return row ? <ExpectedCell row={row} schedule={onSchedule && { label: wholeLabel(stage), onClick: () => onSchedule(stage) }} /> : "";
      },
    },
  ];

  const lines = deliveryLines(columns);
  const chosen = useOptionalColumns("stage_plan", lines, { empty: stages.length === 0 });

  if (view === "timeline") {
    return (
      <DeliveryTimeline
        items={stages.flatMap((stage) => {
          const row = rows.get(stage.id);
          return row ? [{ row, title: stage.name }] : [];
        })}
        actions={onSchedule ? (item) => {
          const stage = stages.find((s) => s.id === item.row.key);
          return stage ? <ScheduleAction label={scheduleLabel(stage)} onClick={() => onSchedule(stage)} /> : null;
        } : undefined}
      />
    );
  }

  return (
    <>
      <HeadingToolbar>{chosen.chooser}</HeadingToolbar>
      {phaseMove.progress}
      {/* filter-not-needed: one row for each stage of the project */}
      <DirectoryTable
        ariaLabel={t.stagesTable} columns={chosen.columns} rows={table.rows} rowKey={(stage) => stage.id}
        sort={table.sort} onSort={table.onSort}
        stackedSort={{ onChange: table.setSort, columns: lines, defaultLabel: t.defaultOrder, defaultHelp: t.stageOrderHelp }}
        emptyState={<div className="text-muted">{strings.stagePhases.noStages}</div>}
      />
      {phaseMove.dialog}
    </>
  );
}
