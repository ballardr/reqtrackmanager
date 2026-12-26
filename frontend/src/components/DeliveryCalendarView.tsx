/**
 * Module: components/DeliveryCalendarView
 *
 * The Calendar view of the Project status page: the expected dates of stages and component tracks on month grids, with
 * its own controls (span, what to show, the stage filter, movable only, dragging) and the same editing as the table.
 *
 * Responsibilities:
 * - Compose the groups from the page's bulk reads (`utils/deliveryPlan` rows, `utils/deliveryCalendar.buildGroups`);
 *   the filters match the table's (a stage, "tracks I can move") and `Show` chooses components with their stages inside,
 *   components only, or stages and tracks as separate bars. Span, month, Show and the filters live in the URL.
 * - A click or Enter on a bar the person may edit opens the dates of every status (`onOpen`, the dialog of the table's
 *   buttons). Dragging is a switch that starts off: a drag edits the statuses that define the bar's whole range
 *   (`retimeStatuses`) and saves them in one request.
 * - Keep the view options (span, Show, stage filter, movable only) in a gear popover whose label states the current choice;
 *   the drag switch stays on the toolbar because it changes what a press on a bar does.
 * - Offer the legend (`CalendarLegend`) from the toolbar, closed until asked for.
 * - Say how many rows are left out for having no dates, so a missing bar is never a silent omission.
 *
 * Design decisions: the whole range of a component is derived from its tracks, so only a stage or a track bar can be
 * dragged. Nothing here talks to the server except through the `datesEditor` the page owns.
 * Dependencies: `DeliveryCalendar`, `utils/deliveryCalendar`, `utils/deliveryPlan`, `hooks/usePhaseDatesEditor`, `FilterSelect`.
 */
import { ChevronLeft, ChevronRight, Move } from "lucide-react";
import { useMemo, useState } from "react";

import type { Component, ComponentPhases, PhasePlan, ProjectStage, StageWorkflow } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useUrlChoice, useUrlFlag, useUrlText } from "../hooks/useUrlFilter";
import type { usePhaseDatesEditor } from "../hooks/usePhaseDatesEditor";
import {
  buildGroups, monthStart, retimeStatuses, shiftAnchor,
  type CalendarBar, type CalendarShow, type CalendarSpan, type DragMode,
} from "../utils/deliveryCalendar";
import { formatDay, stageRows, statusDates, trackRows, type DeliveryRow } from "../utils/deliveryPlan";
import { localToday } from "../utils/localDate";
import { CalendarLegend } from "./CalendarLegend";
import { DeliveryCalendar, type BarWords } from "./DeliveryCalendar";
import { FilterSelect } from "./FilterSelect";
import { CheckboxField } from "./FormFields";
import { SettingsPopoverButton } from "./SettingsPopoverButton";
import { ToggleButton } from "./ToggleButton";

/** The name of the item with `id` in `list`, or an empty text. */
const nameOf = (list: { id: string; name: string }[], id: string | null) => list.find((item) => item.id === id)?.name ?? "";

const SPANS = ["month", "quarter", "year"] as const;
const SHOWS = ["both", "components", "stages"] as const;

/**
 * @param stages The project's stages, in order.
 * @param state The component-phases state (its tracks and whether component statuses are on).
 * @param components The project's components.
 * @param workflows Every workflow a stage or track may follow.
 * @param plans The project's phase plan rows.
 * @param canManage Whether the caller manages the project (may change dates).
 * @param datesEditor The page's dates editor: `open` for the dialog, `apply` for a drag.
 * @param today The viewer's calendar day; defaults to `localToday()` (tests pass a fixed day).
 */
export function DeliveryCalendarView({
  stages, state, components, workflows, plans, canManage, datesEditor, today = localToday(),
}: {
  stages: ProjectStage[];
  state: ComponentPhases;
  components: Component[];
  workflows: StageWorkflow[];
  plans: PhasePlan[];
  canManage: boolean;
  datesEditor: ReturnType<typeof usePhaseDatesEditor>;
  today?: string;
}) {
  const strings = useStrings();
  const t = strings.deliveryPlan.calendar;
  const [spanChoice, setSpan] = useUrlChoice<CalendarSpan>("span", SPANS);
  const [showChoice, setShow] = useUrlChoice<CalendarShow>("show", SHOWS);
  const [stageFilter, setStageFilter] = useUrlText("stage");
  const [movableOnly, setMovableOnly] = useUrlFlag("movable");
  const [month, setMonth] = useUrlText("month");
  const [dragging, setDragging] = useState(false);
  const span = spanChoice || "month";
  const tracksOn = state.mode !== "off";
  const show: CalendarShow = tracksOn ? showChoice || "both" : "stages";
  const anchor = /^\d{4}-\d{2}$/.test(month) ? `${month}-01` : monthStart(today);
  const spanName = { month: t.spanMonth, quarter: t.spanQuarter, year: t.spanYear }[span].toLowerCase();

  const stageLabel = stages.find((st) => st.id === stageFilter)?.name;
  const summary = [
    { month: t.spanMonth, quarter: t.spanQuarter, year: t.spanYear }[span],
    ...(tracksOn ? [{ both: t.showBoth, components: t.showComponents, stages: t.showStages }[show]] : []),
    ...(stageLabel ? [stageLabel] : []), ...(movableOnly ? [strings.componentPhases.movableOnly] : []),
  ].join(", ");
  const stageName = (id: string | null) => nameOf(stages, id);
  const componentName = (id: string | null) => nameOf(components, id);

  const built = useMemo(() => {
    const stageRowList = new Map(stageRows(stages, workflows, plans, canManage, today).map((row) => [row.key, row]));
    const tracks = tracksOn
      ? state.tracks
        .filter((track) => components.some((c) => c.id === track.component_id) && stages.some((s) => s.id === track.stage_id))
        .filter((track) => (!stageFilter || track.stage_id === stageFilter) && (!movableOnly || track.can_move))
      : [];
    const trackRowList = new Map(trackRows(tracks, workflows, plans, today).map((row) => [row.key, row]));
    return buildGroups(
      show,
      stages.filter((s) => !stageFilter || s.id === stageFilter).map((s) => {
        const row = stageRowList.get(s.id);
        return { id: s.id, name: s.name, row: row && (!movableOnly || row.canMove) ? row : undefined };
      }),
      tracks.map((track) => ({
        componentId: track.component_id, componentName: nameOf(components, track.component_id), stageId: track.stage_id,
        stageName: nameOf(stages, track.stage_id), row: trackRowList.get(`${track.component_id}:${track.stage_id}`),
      })),
      components, canManage,
    );
  }, [stages, state, components, workflows, plans, canManage, today, stageFilter, movableOnly, show, tracksOn]);

  function rowSummary(row: DeliveryRow, name: string, within: string | null): string {
    const d = strings.deliveryPlan;
    const dates = row.expectedFrom && row.expectedTo ? d.expectedRange(formatDay(row.expectedFrom), formatDay(row.expectedTo)) : null;
    return d.rowSummary(name, within, row.phaseName, d.progress(row.completedPhases, row.totalPhases), dates, row.overdue);
  }

  function describe(bar: CalendarBar): BarWords {
    const d = strings.deliveryPlan;
    const range = d.expectedRange(formatDay(bar.from), formatDay(bar.to));
    if (!bar.row) {
      return {
        tooltip: [bar.title, t.kindComponent, t.datesLine(range), ...(bar.overdue ? [t.overdueLine] : [])].join("\n"),
        summary: t.componentSummary(bar.title, range, bar.members, bar.overdue),
      };
    }
    const row = bar.row;
    const track = bar.kind === "track";
    const name = track ? componentName(bar.componentId) : bar.title;
    const within = track ? stageName(bar.stageId) : null;
    const heading = within ? `${name} · ${within}` : name;
    const current = row.currentFrom || row.currentTo
      ? [t.currentDatesLine(d.expectedRange(formatDay((row.currentFrom ?? row.currentTo) as string), formatDay((row.currentTo ?? row.currentFrom) as string)))]
      : [];
    return {
      tooltip: [
        heading, bar.kind === "track" ? t.kindTrack : t.kindStage, t.statusLine(row.phaseName),
        t.progressLine(d.progress(row.completedPhases, row.totalPhases)), ...current, t.datesLine(range), ...(row.overdue ? [t.overdueLine] : []),
      ].join("\n"),
      summary: `${rowSummary(row, name, within)}${bar.editable ? ` ${t.openDates}` : ""}`,
    };
  }

  function target(bar: CalendarBar) {
    const row = bar.row;
    if (!row) return null;
    const holder = { stageId: row.stageId, componentId: row.componentId, workflowId: row.workflowId, phaseId: row.phaseId };
    return { holder, statuses: statusDates(holder, workflows, plans) };
  }

  function open(bar: CalendarBar) {
    const found = target(bar);
    if (!found) return;
    const { holder, statuses } = found;
    datesEditor.open({
      stageId: holder.stageId, componentId: holder.componentId, statuses,
      title: holder.componentId
        ? strings.phaseDates.trackTitle(componentName(holder.componentId), stageName(holder.stageId))
        : strings.phaseDates.stageTitle(stageName(holder.stageId)),
    });
  }

  /** Stores the dates a drag reached; settles once the calendar shows them (or the stored ones, after a refusal). */
  async function retime(bar: CalendarBar, mode: DragMode, range: { from: string; to: string }) {
    const found = target(bar);
    if (!found) return;
    const next = retimeStatuses(found.statuses, mode, range);
    const ranges = next.flatMap((s, index) => (s.from === found.statuses[index].from && s.to === found.statuses[index].to
      ? [] : [{ phase_id: s.phaseId, expected_from: s.from, expected_to: s.to }]));
    await datesEditor.apply({ stageId: found.holder.stageId, componentId: found.holder.componentId }, ranges);
  }

  const step = (direction: -1 | 1) => setMonth(shiftAnchor(anchor, span, direction).slice(0, 7));

  return (
    <div className="stack">
      <div className="row" style={{ alignItems: "center", flexWrap: "wrap" }} role="group" aria-label={t.toolbarAria}>
        <SettingsPopoverButton
          label={t.optionsLabel(summary)} title={t.optionsTitle} align="start"
          marked={span !== "month" || (tracksOn && show !== "both") || stageFilter !== "" || movableOnly}
        >
          <div className="stack" style={{ minWidth: "14rem" }}>
            <FilterSelect<CalendarSpan>
              label={t.spanLabel} help={t.spanHelp} value={span} onChange={(next) => setSpan(next === "month" ? "" : next)}
              options={[{ value: "month", label: t.spanMonth }, { value: "quarter", label: t.spanQuarter }, { value: "year", label: t.spanYear }]}
            />
            {tracksOn && (
              <FilterSelect<CalendarShow>
                label={t.showLabel} help={t.showHelp} value={show} onChange={(next) => setShow(next === "both" ? "" : next)}
                options={[{ value: "both", label: t.showBoth }, { value: "components", label: t.showComponents }, { value: "stages", label: t.showStages }]}
              />
            )}
            {tracksOn && (
              <FilterSelect
                label={strings.componentPhases.filterStage} help={strings.componentPhases.filterStageHelp} value={stageFilter}
                onChange={setStageFilter} allLabel={strings.componentPhases.allStages} options={stages.map((s) => ({ value: s.id, label: s.name }))}
              />
            )}
            <CheckboxField help={strings.componentPhases.movableOnlyHelp} label={strings.componentPhases.movableOnly} checked={movableOnly} onChange={setMovableOnly} />
          </div>
        </SettingsPopoverButton>
        <CalendarLegend canDrag={canManage} />
        {canManage && (
          <ToggleButton label={t.dragLabel} help={t.dragHelp} pressed={dragging} onClick={() => setDragging((on) => !on)} iconOnly={false}>
            <Move aria-hidden="true" /> {t.dragLabel}
          </ToggleButton>
        )}
        <span className="row" style={{ gap: "var(--space-1)", marginLeft: "auto" }}>
          <ToggleButton label={t.previous(spanName)} onClick={() => step(-1)}><ChevronLeft /></ToggleButton>
          <ToggleButton label={t.today} onClick={() => setMonth("")} iconOnly={false}>{t.today}</ToggleButton>
          <ToggleButton label={t.next(spanName)} onClick={() => step(1)}><ChevronRight /></ToggleButton>
        </span>
      </div>
      {built.undated > 0 && <p className="text-muted" style={{ margin: 0 }}>{t.undated(built.undated)}</p>}
      {built.groups.length === 0 ? (
        <p className="text-muted">{t.empty}</p>
      ) : (
        <DeliveryCalendar
          groups={built.groups} anchor={anchor} span={span} today={today} describe={describe} onOpen={open}
          draggable={dragging && canManage} onRetime={retime}
        />
      )}
    </div>
  );
}
