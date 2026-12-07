/**
 * Module: utils/deliveryCalendar
 *
 * The pure logic behind the calendar view of the delivery plan: which months a span shows, how the bars of
 * components, stages and component tracks are grouped, how a group is laid out week by week, and how dragging a bar's
 * edge or body changes the expected dates of its statuses.
 *
 * Responsibilities:
 * - Month geometry: the months of a span, stepping through time, Monday-first weeks with blank cells outside the month.
 * - Grouping: a component's whole range (outer bar) holding its stage tracks (inner bars); stage rows and tracks
 *   standing alone as the `Show` choice requires.
 * - Layout: per week, each group is a block spanning the columns it covers, placed in the first lane that is free;
 *   inner bars take sub-rows inside their block.
 * - Retiming: `previewRange` (what a drag shows while it is in progress) and `retimeStatuses` (the status dates saved
 *   when it ends). A whole range is derived from its statuses, so a drag edits the statuses that define it.
 *
 * Time shape: expected dates are calendar dates (`YYYY-MM-DD`) handled as whole days since the epoch
 * (`utils/deliveryPlan.dayNumber`), so no timezone enters a date.
 * Dependencies: `utils/deliveryPlan` (day arithmetic, `StatusDates`, `DeliveryRow`).
 */
import { dayNumber, dayString, type DeliveryRow, type StatusDates } from "./deliveryPlan";

/** How much time the calendar shows at once. */
export type CalendarSpan = "month" | "quarter" | "year";

/** Which levels the calendar draws: both nested, a component's whole range only, or stages and tracks only. */
export type CalendarShow = "both" | "components" | "stages";

/** What a bar stands for. */
export type CalendarBarKind = "component" | "track" | "stage";

/** One bar of the calendar: a calendar range with the record it stands for. */
export interface CalendarBar {
  /** Stable key: `c:{componentId}` for a component, `t:{componentId}:{stageId}` for a track, `s:{stageId}` for a stage. */
  key: string;
  kind: CalendarBarKind;
  title: string;
  subtitle: string | null;
  from: string;
  to: string;
  componentId: string | null;
  stageId: string | null;
  /** The plan row of a track or a stage; null for a component's whole range. */
  row: DeliveryRow | null;
  overdue: boolean;
  /** Whether the person may change its dates (a project manager, on a bar that stands for one stage or track). */
  editable: boolean;
  /** For a component's whole range, how many dated tracks it covers; 0 for any other bar. */
  members: number;
}

/** A component's whole range with the tracks inside it, or one bar standing alone. */
export interface CalendarGroup {
  key: string;
  outer: CalendarBar | null;
  inner: CalendarBar[];
}

/** One bar clipped to one week: columns `start` to `end` (1 to 7), and whether the week holds the bar's own first and last day. */
export interface WeekSegment {
  bar: CalendarBar;
  start: number;
  end: number;
  startsHere: boolean;
  endsHere: boolean;
  /** Whether assistive technology reads this segment (the first one drawn for the bar); the rest repeat it. */
  primary: boolean;
}

/** A group in one week: the block's columns, its lane, and where its bars sit inside it. */
export interface WeekBlock {
  group: CalendarGroup;
  lane: number;
  start: number;
  end: number;
  outer: WeekSegment | null;
  inner: { segment: WeekSegment; subRow: number }[];
  /** How many rows the inner bars need. */
  subRows: number;
}

/** One week of a month: seven days (null outside the month) and the blocks drawn in it. */
export interface CalendarWeek {
  days: (string | null)[];
  blocks: WeekBlock[];
  lanes: number;
}

/** One month with its weeks. */
export interface CalendarMonth {
  key: string;
  year: number;
  month: number;
  weeks: CalendarWeek[];
}

/** The pad character of a two digit number. */
const two = (n: number) => String(n).padStart(2, "0");

/**
 * The first day of the month that holds `day`.
 *
 * @param day A `YYYY-MM-DD` calendar date.
 */
export function monthStart(day: string): string {
  return `${day.slice(0, 7)}-01`;
}

/**
 * The months a span shows around an anchor: the month, the calendar quarter or the calendar year that holds it.
 *
 * @param anchor Any `YYYY-MM-DD` day in the span.
 * @param span How much to show.
 * @returns Each month as `{ year, month }` with `month` 0 to 11, in order.
 */
export function spanMonths(anchor: string, span: CalendarSpan): { year: number; month: number }[] {
  const year = Number(anchor.slice(0, 4));
  const month = Number(anchor.slice(5, 7)) - 1;
  if (span === "month") return [{ year, month }];
  const first = span === "quarter" ? Math.floor(month / 3) * 3 : 0;
  const count = span === "quarter" ? 3 : 12;
  return Array.from({ length: count }, (_, i) => ({ year, month: first + i }));
}

/**
 * Moves an anchor by one span.
 *
 * @param anchor A `YYYY-MM-DD` day.
 * @param span The span being stepped (a month, three months or twelve).
 * @param direction `-1` for earlier, `1` for later.
 * @returns The first day of the month reached.
 */
export function shiftAnchor(anchor: string, span: CalendarSpan, direction: -1 | 1): string {
  const step = span === "month" ? 1 : span === "quarter" ? 3 : 12;
  const total = Number(anchor.slice(0, 4)) * 12 + Number(anchor.slice(5, 7)) - 1 + step * direction;
  return `${Math.floor(total / 12)}-${two((total % 12) + 1)}-01`;
}

/**
 * The weeks of a month, Monday first. Days outside the month are null so each day is drawn once in the grid that owns it.
 *
 * @param year The year.
 * @param month The month, 0 to 11.
 */
export function monthWeeks(year: number, month: number): (string | null)[][] {
  const first = Date.UTC(year, month, 1) / 86_400_000;
  const length = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const lead = (new Date(first * 86_400_000).getUTCDay() + 6) % 7;
  const cells: (string | null)[] = [
    ...Array.from({ length: lead }, () => null),
    ...Array.from({ length }, (_, i) => dayString(first + i)),
  ];
  while (cells.length % 7 !== 0) cells.push(null);
  return Array.from({ length: cells.length / 7 }, (_, w) => cells.slice(w * 7, w * 7 + 7));
}

/** A Monday, from which the next six days give the weekday headings in the viewer's language. */
export const REFERENCE_MONDAY = "2026-11-02";

/** The range a bar covers, as both ends of a row (a row with only one end set stands for both ends). */
function rowRange(row: DeliveryRow): { from: string; to: string } | null {
  const from = row.expectedFrom ?? row.expectedTo;
  const to = row.expectedTo ?? row.expectedFrom;
  return from && to ? { from, to } : null;
}

/** One row's bar, or null when it has no expected dates (the view says how many rows that leaves out). */
function barOf(
  kind: CalendarBarKind, key: string, title: string, subtitle: string | null, row: DeliveryRow, editable: boolean,
): CalendarBar | null {
  if (row.notApplicable) return null;
  const range = rowRange(row);
  if (!range) return null;
  return {
    key, kind, title, subtitle, ...range, componentId: row.componentId, stageId: row.stageId, row, overdue: row.overdue, editable, members: 0,
  };
}

/** What `buildGroups` reads for one stage. */
export interface CalendarStageInput {
  id: string;
  name: string;
  row: DeliveryRow | undefined;
}

/** What `buildGroups` reads for one component track. */
export interface CalendarTrackInput {
  componentId: string;
  componentName: string;
  stageId: string;
  stageName: string;
  row: DeliveryRow | undefined;
}

/**
 * The calendar's groups and how many rows were left out for having no expected dates.
 *
 * @param show Which levels to draw.
 * @param stages The stage rows, in project order.
 * @param tracks The component tracks, in component then stage order.
 * @param components The components, in order (`id`, `name`), so a component with no dated track draws nothing.
 * @param canEdit Whether the person may change dates.
 * @returns `groups` in display order and `undated`, the rows that have no dates (not applicable rows are not counted).
 */
export function buildGroups(
  show: CalendarShow, stages: CalendarStageInput[], tracks: CalendarTrackInput[], components: { id: string; name: string }[], canEdit: boolean,
): { groups: CalendarGroup[]; undated: number } {
  const groups: CalendarGroup[] = [];
  let undated = 0;
  const count = (row: DeliveryRow | undefined, bar: CalendarBar | null) => {
    if (row && !row.notApplicable && !bar) undated += 1;
  };

  if (show !== "components") {
    for (const stage of stages) {
      if (!stage.row) continue;
      const bar = barOf("stage", `s:${stage.id}`, stage.name, null, stage.row, canEdit);
      count(stage.row, bar);
      if (bar) groups.push({ key: bar.key, outer: null, inner: [bar] });
    }
  }

  const byComponent = new Map<string, CalendarTrackInput[]>();
  for (const track of tracks) byComponent.set(track.componentId, [...(byComponent.get(track.componentId) ?? []), track]);

  for (const component of components) {
    const own = byComponent.get(component.id) ?? [];
    const inner = own.flatMap((track) => {
      if (!track.row) return [];
      const bar = barOf("track", `t:${track.componentId}:${track.stageId}`, track.stageName, null, track.row, canEdit);
      count(track.row, bar);
      return bar ? [bar] : [];
    });
    if (inner.length === 0) continue;
    if (show === "stages") {
      for (const bar of inner) {
        const track = own.find((t) => bar.key === `t:${t.componentId}:${t.stageId}`);
        groups.push({
          key: bar.key, outer: null,
          inner: [{ ...bar, title: `${track?.componentName ?? ""} · ${bar.title}`, subtitle: track?.componentName ?? null }],
        });
      }
      continue;
    }
    const outer = wholeBar(component, inner, show === "components");
    groups.push({ key: outer.key, outer, inner: show === "both" ? inner : [] });
  }
  return { groups, undated };
}

/**
 * A component's whole range: the earliest start to the latest end of its tracks. It reads as overdue only where its tracks are
 * not drawn inside it, so an overdue track is the one marked and the range around it is not.
 */
function wholeBar(component: { id: string; name: string }, inner: CalendarBar[], markOverdue: boolean): CalendarBar {
  return {
    key: `c:${component.id}`, kind: "component", title: component.name, subtitle: null,
    from: inner.map((b) => b.from).sort()[0], to: inner.map((b) => b.to).sort().slice(-1)[0],
    componentId: component.id, stageId: null, row: null, overdue: markOverdue && inner.some((b) => b.overdue), editable: false, members: inner.length,
  };
}

/**
 * The days a bar spans inside one week, as columns.
 *
 * @returns The first and last column (1 to 7) and whether the week holds the bar's own ends, or null when it misses the week.
 */
function clip(week: (string | null)[], bar: CalendarBar): { start: number; end: number; startsHere: boolean; endsHere: boolean } | null {
  const inside = week.flatMap((day, index) => (day !== null && day >= bar.from && day <= bar.to ? [index + 1] : []));
  if (inside.length === 0) return null;
  const start = inside[0];
  const end = inside[inside.length - 1];
  return { start, end, startsHere: week[start - 1] === bar.from, endsHere: week[end - 1] === bar.to };
}

/** Places segments in the first row whose last bar ends before the segment starts. */
function packRows<T extends { start: number; end: number }>(items: T[]): { item: T; row: number }[] {
  const ends: number[] = [];
  return [...items].sort((a, b) => a.start - b.start || a.end - b.end).map((item) => {
    let row = ends.findIndex((last) => last < item.start);
    if (row === -1) row = ends.length;
    ends[row] = item.end;
    return { item, row };
  });
}

/**
 * Lays the groups out over the weeks of the months a span shows.
 *
 * @param months The months to draw.
 * @param groups The groups, in display order.
 * @returns Each month with its weeks, each week with its blocks placed in lanes.
 */
export function layoutMonths(months: { year: number; month: number }[], groups: CalendarGroup[]): CalendarMonth[] {
  const seen = new Set<string>();
  return months.map(({ year, month }) => ({
    key: `${year}-${two(month + 1)}`, year, month,
    weeks: monthWeeks(year, month).map((days) => {
      const placed = groups.flatMap((group) => {
        const outerClip = group.outer ? clip(days, group.outer) : null;
        const inner = group.inner.flatMap((bar) => {
          const c = clip(days, bar);
          return c ? [{ bar, ...c }] : [];
        });
        if (!outerClip && inner.length === 0) return [];
        const start = Math.min(...[outerClip?.start, ...inner.map((i) => i.start)].filter((n): n is number => n !== undefined));
        const end = Math.max(...[outerClip?.end, ...inner.map((i) => i.end)].filter((n): n is number => n !== undefined));
        const segment = (bar: CalendarBar, c: { start: number; end: number; startsHere: boolean; endsHere: boolean }): WeekSegment => {
          const primary = !seen.has(bar.key);
          seen.add(bar.key);
          return { bar, ...c, primary };
        };
        const outer = group.outer && outerClip ? segment(group.outer, outerClip) : null;
        const packed = packRows(inner.map((i) => ({ ...i, segment: segment(i.bar, i) })));
        return [{
          group, start, end, outer, inner: packed.map((p) => ({ segment: p.item.segment, subRow: p.row })),
          subRows: packed.length === 0 ? 0 : Math.max(...packed.map((p) => p.row)) + 1,
        }];
      });
      const lanes = packRows(placed);
      return {
        days,
        blocks: lanes.map(({ item, row }) => ({ ...item, lane: row })),
        lanes: lanes.length === 0 ? 0 : Math.max(...lanes.map((l) => l.row)) + 1,
      };
    }),
  }));
}

/** How a drag changes a bar: the start edge, the end edge, or the whole bar. */
export type DragMode = "start" | "end" | "move";

/**
 * The range a bar shows while it is dragged.
 *
 * @param original The bar's range when the drag began.
 * @param mode Which part was grabbed.
 * @param grabbedDay The day under the pointer when the drag began.
 * @param day The day under the pointer now.
 * @returns The new range; an edge never passes the other one, and a move keeps the length.
 */
export function previewRange(
  original: { from: string; to: string }, mode: DragMode, grabbedDay: string, day: string,
): { from: string; to: string } {
  if (mode === "start") return { from: day > original.to ? original.to : day, to: original.to };
  if (mode === "end") return { from: original.from, to: day < original.from ? original.from : day };
  const delta = dayNumber(day) - dayNumber(grabbedDay);
  return { from: dayString(dayNumber(original.from) + delta), to: dayString(dayNumber(original.to) + delta) };
}

/**
 * Applies a previewed range to the groups, so a block follows the pointer. A component's whole range is recomputed from its tracks.
 *
 * @param groups The groups as built.
 * @param key The dragged bar's key.
 * @param range The range to show for it.
 */
export function withPreview(groups: CalendarGroup[], key: string, range: { from: string; to: string }): CalendarGroup[] {
  return groups.map((group) => {
    if (!group.inner.some((b) => b.key === key)) return group;
    const inner = group.inner.map((b) => (b.key === key ? { ...b, ...range } : b));
    const outer = group.outer
      ? { ...group.outer, from: inner.map((b) => b.from).sort()[0], to: inner.map((b) => b.to).sort().slice(-1)[0] }
      : null;
    return { ...group, outer, inner };
  });
}

/**
 * The statuses with their dates changed so that the whole range follows a drag.
 *
 * The whole range is derived from the statuses (the earliest start to the latest end), so each drag edits the dates that
 * define it: a move shifts every date by the same number of days; the start edge sets the range's start, pulling later
 * any status date earlier than it (and setting the start of the earliest status when it moves earlier); the end edge is
 * the same at the other end. A status with a single date stands for both ends, so it keeps both when one is changed.
 *
 * @param statuses Every status of the stage or track, in order, with the dates it holds.
 * @param mode Which part of the bar was dragged.
 * @param range The whole range the drag ended on.
 * @returns The statuses with the new dates; a status the drag did not touch is returned unchanged.
 */
export function retimeStatuses(statuses: StatusDates[], mode: DragMode, range: { from: string; to: string }): StatusDates[] {
  const dated = statuses.filter((s) => s.from ?? s.to).map((s) => ({ from: (s.from ?? s.to) as string, to: (s.to ?? s.from) as string }));
  if (dated.length === 0) return statuses;
  const wholeFrom = dated.map((d) => d.from).sort()[0];
  const wholeTo = dated.map((d) => d.to).sort().slice(-1)[0];
  const full = (s: StatusDates): StatusDates => (s.from ?? s.to ? { ...s, from: s.from ?? s.to, to: s.to ?? s.from } : s);

  if (mode === "move") {
    const delta = dayNumber(range.from) - dayNumber(wholeFrom);
    const shift = (day: string | null) => (day ? dayString(dayNumber(day) + delta) : null);
    return statuses.map((s) => (delta === 0 ? s : { ...s, from: shift(s.from), to: shift(s.to) }));
  }

  if (mode === "start") {
    const start = range.from > wholeTo ? wholeTo : range.from;
    const earliest = statuses.findIndex((s) => (s.from ?? s.to) === wholeFrom);
    return statuses.map((s, index) => {
      if (!(s.from ?? s.to)) return s;
      const whole = full(s);
      let from = whole.from as string;
      let to = whole.to as string;
      if (start < wholeFrom && index === earliest) from = start;
      if (from < start) from = start;
      if (to < start) to = start;
      return from === whole.from && to === whole.to ? s : { ...s, from, to };
    });
  }

  const end = range.to < wholeFrom ? wholeFrom : range.to;
  const latest = statuses.length - 1 - [...statuses].reverse().findIndex((s) => (s.to ?? s.from) === wholeTo);
  return statuses.map((s, index) => {
    if (!(s.from ?? s.to)) return s;
    const whole = full(s);
    let from = whole.from as string;
    let to = whole.to as string;
    if (end > wholeTo && index === latest) to = end;
    if (to > end) to = end;
    if (from > end) from = end;
    return from === whole.from && to === whole.to ? s : { ...s, from, to };
  });
}
