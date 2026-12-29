/**
 * Module: components/ComponentTracksList
 *
 * Every component's track through the stages when component statuses are on, with a status picker each: shared by
 * project administration (which also edits a track) and the "Project status" page (where a track's owner moves
 * theirs).
 *
 * - One row per component and stage (component always; stage, status, owner, notes and, with `plans`, progress, the
 *   current status's expected dates and the whole stage's range by default; workflow on request through the column
 *   chooser), filterable by stage and by "tracks I
 *   can move". With `plans` the rows are the two-line rows of `StagePlanTable` (`deliveryLines`), the notes under the
 *   component's name with no heading; without, one line. Each note explains itself in a tooltip.
 * - A track that does not apply says so in place of its status.
 * - Moving a track (a closed status first asks whether to complete the approved requirements too) is reported
 *   through `onChanged`. The server decides who may move (`can_move`); a person who may not sees the status as text,
 *   and a locked-status move by someone who cannot make it is not offered. A status the project's lifecycle does not
 *   allow the track to move to is shown unavailable (`utils/phaseOptions`).
 * - With `plans`, it shows progress, expected dates and overdue state (`utils/deliveryPlan`) and a timeline view
 *   (`view="timeline"`); `onSchedule` adds a button beside the current status's dates and one beside the whole stage's,
 *   each opening the dates of every status, absent on a track that does not apply. Editing a track is offered only where the host passes `onEdit`, in a
 *   last column of its own.
 */
import { Pencil } from "lucide-react";
import { useMemo, useState } from "react";

import type { Component, ComponentPhases, ComponentTrack, PhasePlan, ProjectStage, StageWorkflow } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useOptionalColumns } from "../hooks/useOptionalColumns";
import { usePhaseMove } from "../hooks/usePhaseMove";
import { useTableSort } from "../hooks/useTableSort";
import { trackRows, type DeliveryRow } from "../utils/deliveryPlan";
import { phaseOptions } from "../utils/phaseOptions";
import { Badge } from "./Badge";
import { CellText } from "./CellText";
import { CurrentDatesCell, ExpectedCell, ScheduleAction, StatusCell, type ScheduleControl } from "./DeliveryCells";
import { DELIVERY_STATUS_WIDTH, deliveryActionsColumn, deliveryLines } from "./deliveryColumns";
import { DeliveryTimeline } from "./DeliveryTimeline";
import { DirectoryTable, type DirectoryColumn } from "./DirectoryTable";
import { ProgressMeter } from "./ProgressMeter";
import { FilterCheckbox } from "./FilterPanel";
import { FilteredList } from "./FilteredList";
import { FilterSelect } from "./FilterSelect";
import { IconAction } from "./IconAction";
import { PrincipalBadge } from "./PrincipalBadge";
import { Tooltip } from "./Tooltip";

/**
 * @param projectId The project.
 * @param state The component-phases state (its tracks).
 * @param stages The project's stages, in order.
 * @param components The project's components.
 * @param workflows The workflows the project may use (each track's phases come from its workflow).
 * @param onChanged Called after a move, so the host reloads.
 * @param onEdit Opens the host's track editor; omit it where the person cannot edit a track.
 * @param plans The project's phase plan rows; when given the list shows progress and dates.
 * @param view `"table"` (default) or `"timeline"`; the filters above apply to both.
 * @param onSchedule Opens the host's editor of a track's expected dates (used with `plans`); omit it where the person cannot.
 */
export function ComponentTracksList({
  projectId, state, stages, components, workflows, onChanged, onEdit, plans, view = "table", onSchedule,
}: {
  projectId: string;
  state: ComponentPhases;
  stages: ProjectStage[];
  components: Component[];
  workflows: StageWorkflow[];
  onChanged: () => void;
  onEdit?: (track: ComponentTrack) => void;
  plans?: PhasePlan[];
  view?: "table" | "timeline";
  onSchedule?: (track: ComponentTrack) => void;
}) {
  const strings = useStrings();
  const t = strings.componentPhases;
  const [stageFilter, setStageFilter] = useState("");
  const [movableOnly, setMovableOnly] = useState(false);
  const [search, setSearch] = useState("");
  const phaseMove = usePhaseMove(
    { title: t.completeStage, cascade: t.cascadeToRequirements, cascadeHelp: strings.help.cascadeToRequirementsComponent },
    "save", onChanged,
  );
  const base = `/api/v1/projects/${projectId}`;

  const rows = useMemo(() => {
    const componentOrder = new Map(components.map((c, index) => [c.id, index]));
    const stageOrder = new Map(stages.map((st, index) => [st.id, index]));
    const wanted = search.trim().toLocaleLowerCase();
    const textOf = (track: ComponentTrack) => [
      components[componentOrder.get(track.component_id) ?? -1]?.name, stages[stageOrder.get(track.stage_id) ?? -1]?.name, track.phase_name, track.owner?.label,
    ].filter(Boolean).join(" ").toLocaleLowerCase();
    return state.tracks
      .filter((track) => componentOrder.has(track.component_id) && stageOrder.has(track.stage_id))
      .filter((track) => (!stageFilter || track.stage_id === stageFilter) && (!movableOnly || track.can_move) && (!wanted || textOf(track).includes(wanted)))
      .sort((x, y) =>
        (componentOrder.get(x.component_id) ?? 0) - (componentOrder.get(y.component_id) ?? 0)
        || (stageOrder.get(x.stage_id) ?? 0) - (stageOrder.get(y.stage_id) ?? 0));
  }, [state.tracks, components, stages, stageFilter, movableOnly, search]);

  const planRows = useMemo(() => {
    const byKey = new Map<string, DeliveryRow>();
    if (plans) for (const row of trackRows(rows, workflows, plans)) byKey.set(row.key, row);
    return byKey;
  }, [plans, rows, workflows]);

  function requestMove(track: ComponentTrack, phaseId: string) {
    const phase = workflows.find((w) => w.id === track.workflow_id)?.phases.find((p) => p.id === phaseId);
    if (!phase) return;
    phaseMove.requestMove({ path: `${base}/components/${track.component_id}/stages/${track.stage_id}/transition`, phase, noun: t.nounSingular });
  }

  const nameOf = (list: { id: string; name: string }[], id: string) => list.find((item) => item.id === id)?.name ?? "";
  const planRowOf = (track: ComponentTrack) => planRows.get(`${track.component_id}:${track.stage_id}`);
  const table = useTableSort(rows, {
    component: (track) => nameOf(components, track.component_id),
    stage: (track) => nameOf(stages, track.stage_id),
    phase: (track) => (track.not_applicable ? t.notApplicableBadge : track.phase_name),
    workflow: (track) => track.workflow_name,
    owner: (track) => track.owner?.label ?? null,
    progress: (track) => (track.not_applicable ? null : planRowOf(track)?.progress ?? null),
    current: (track) => (track.not_applicable ? null : planRowOf(track)?.currentFrom ?? planRowOf(track)?.currentTo ?? null),
    expected: (track) => (track.not_applicable ? null : planRowOf(track)?.expectedFrom ?? null),
    state: (track) => stateBadges(track).join(", ") || null,
  });
  function stateBadges(track: ComponentTrack): string[] {
    return [
      ...(track.customised ? [t.customisedBadge] : []),
      ...(track.previous_closed ? [t.previousClosedBadge] : []),
    ];
  }
  const names = (track: ComponentTrack): [string, string] => [nameOf(components, track.component_id), nameOf(stages, track.stage_id)];
  const columns: DirectoryColumn<ComponentTrack>[] = [
    { key: "component", label: t.component, sortable: true, render: (track) => <strong className="delivery-name"><CellText lines={2}>{nameOf(components, track.component_id)}</CellText></strong> },
    { key: "stage", label: strings.componentPhases.stageColumn, sortable: true, optional: true, render: (track) => <span className="delivery-stage"><CellText lines={2}>{nameOf(stages, track.stage_id)}</CellText></span> },
    {
      key: "phase", label: plans ? strings.deliveryPlan.currentPhaseColumn : t.phaseColumn, help: strings.help.deliveryTrackStatus, sortable: true, optional: true, fixedWidth: DELIVERY_STATUS_WIDTH,
      render: (track) => {
        if (track.not_applicable) return <span className="delivery-status-text text-muted">{t.notApplicableBadge}</span>;
        const phases = workflows.find((w) => w.id === track.workflow_id)?.phases ?? [{ id: track.phase_id, name: track.phase_name, kind: track.phase_kind }];
        return (
          <StatusCell
            ariaLabel={t.track(nameOf(components, track.component_id), nameOf(stages, track.stage_id))} value={track.phase_id} text={track.phase_name}
            canChange={track.can_move} disabled={phaseMove.moving} onChange={(next) => requestMove(track, next)}
            options={phaseOptions(strings.stageWorkflows, phases, track)}
          />
        );
      },
    },
    ...(plans ? [] : [{ key: "workflow", label: t.workflow, sortable: true, optional: true, defaultHidden: true, render: (track: ComponentTrack) => <CellText lines={2}>{track.workflow_name}</CellText> }]),
    { key: "owner", label: t.owner, help: strings.help.componentTrackOwner, sortable: true, optional: true, render: (track) => <span className="delivery-owner"><PrincipalBadge principal={track.owner} placeholder="" lines={2} /></span> },
    ...(plans ? planColumns(planRows, strings, onSchedule && ((track, whole) => ({
      label: (whole ? strings.deliveryPlan.scheduleWholeAria : strings.deliveryPlan.scheduleAria)(...names(track)),
      onClick: () => onSchedule(track),
    }))) : []),
    {
      key: "state", label: t.stateColumn, help: `${t.customisedBadge}: ${strings.help.deliveryNoteCustomised}\n${t.previousClosedBadge}: ${strings.help.deliveryNotePreviousClosed}`, sortable: true, optional: true,
      render: (track) => stateBadges(track).length === 0 ? null : (
        <span className="row" style={{ gap: "var(--space-2)" }}>
          {track.customised && <Tooltip label={strings.help.deliveryNoteCustomised} wrap><Badge>{t.customisedBadge}</Badge></Tooltip>}
          {track.previous_closed && <Tooltip label={strings.help.deliveryNotePreviousClosed} wrap><Badge tone="info">{t.previousClosedBadge}</Badge></Tooltip>}
        </span>
      ),
    },
  ];
  if (onEdit) {
    columns.push(deliveryActionsColumn<ComponentTrack>(t.actionsColumn, (track) => (
      <IconAction label={t.editTrack(...names(track))} onClick={() => onEdit(track)}><Pencil /></IconAction>
    )));
  }

  const arranged = plans ? deliveryLines(columns) : columns;
  const chosen = useOptionalColumns("component_tracks", arranged, { empty: state.tracks.length === 0 });
  const noRows = search.trim() ? t.noMatchingTracks : movableOnly ? t.noMovable : t.noTracks;

  return (
    <div className="stack">
      <FilteredList
        sectionKey="componentTracks" total={state.tracks.length} matching={rows.length}
        search={search} onSearchChange={setSearch} searchPlaceholder={t.searchTracks}
        filters={(
          <>
            <FilterSelect
              label={t.filterStage} help={t.filterStageHelp} value={stageFilter} onChange={setStageFilter} allLabel={t.allStages}
              options={stages.map((s) => ({ value: s.id, label: s.name }))}
            />
            <FilterCheckbox help={t.movableOnlyHelp} label={t.movableOnly} checked={movableOnly} onChange={setMovableOnly} />
          </>
        )}
        activeFilters={[
          ...(stageFilter ? [{ key: "stage", label: `${t.filterStage}: ${nameOf(stages, stageFilter)}`, onRemove: () => setStageFilter("") }] : []),
          ...(movableOnly ? [{ key: "movable", label: t.movableOnly, onRemove: () => setMovableOnly(false) }] : []),
        ]}
        onClearFilters={() => { setStageFilter(""); setMovableOnly(false); }}
        toolbar={plans && view === "timeline" ? undefined : chosen.chooser}
      >
      {phaseMove.progress}
      {plans && view === "timeline" ? (
        rows.length === 0 ? (
          <div className="text-muted">{noRows}</div>
        ) : (
          <DeliveryTimeline
            items={rows.flatMap((track) => {
              const row = planRows.get(`${track.component_id}:${track.stage_id}`);
              return row ? [{ row, title: nameOf(components, track.component_id), subtitle: nameOf(stages, track.stage_id) }] : [];
            })}
            actions={onSchedule ? (item) => {
              const track = rows.find((r) => `${r.component_id}:${r.stage_id}` === item.row.key);
              return track && !track.not_applicable ? <ScheduleAction label={strings.deliveryPlan.scheduleAria(item.title, item.subtitle ?? "")} onClick={() => onSchedule(track)} /> : null;
            } : undefined}
          />
        )
      ) : (
        <DirectoryTable
          ariaLabel={plans ? strings.deliveryPlan.tracksTable : t.tracksTable} columns={chosen.columns} rows={table.rows}
          sort={table.sort} onSort={table.onSort}
          stackedSort={plans ? {
            onChange: table.setSort, columns: arranged, defaultLabel: strings.deliveryPlan.defaultOrder,
            defaultHelp: strings.deliveryPlan.trackOrderHelp,
          } : undefined}
          rowKey={(track) => `${track.component_id}:${track.stage_id}`}
          emptyState={<div className="text-muted">{noRows}</div>}
        />
      )}
      </FilteredList>
      {phaseMove.dialog}
    </div>
  );
}

/** Progress and expected-date columns, read from the rows `trackRows` built; `schedule` gives a row's dates button beside
 * the current status's dates or, with `whole`, beside the whole stage's. */
function planColumns(
  rows: Map<string, DeliveryRow>, strings: ReturnType<typeof useStrings>,
  schedule: ((track: ComponentTrack, whole: boolean) => ScheduleControl) | undefined,
): DirectoryColumn<ComponentTrack>[] {
  const t = strings.deliveryPlan;
  const rowOf = (track: ComponentTrack) => (track.not_applicable ? undefined : rows.get(`${track.component_id}:${track.stage_id}`));
  return [
    {
      key: "progress", label: t.progressColumn, help: strings.help.deliveryTrackProgress, sortable: true, optional: true,
      render: (track) => {
        const row = rowOf(track);
        return row ? <ProgressMeter value={row.completedPhases} max={row.totalPhases} label={t.progress(row.completedPhases, row.totalPhases)} /> : "";
      },
    },
    {
      key: "current", label: t.currentDatesColumn, help: strings.help.deliveryCurrentDates, sortable: true, optional: !schedule,
      render: (track) => {
        const row = rowOf(track);
        return row ? <CurrentDatesCell row={row} schedule={schedule?.(track, false)} /> : "";
      },
    },
    {
      key: "expected", label: t.wholeDatesColumn, help: strings.help.deliveryTrackExpected, sortable: true, optional: true,
      render: (track) => {
        const row = rowOf(track);
        return row ? <ExpectedCell row={row} schedule={schedule?.(track, true)} /> : "";
      },
    },
  ];
}
