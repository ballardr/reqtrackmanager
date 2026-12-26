/**
 * Module: components/DeliveryCalendar
 *
 * The calendar drawing of the delivery plan: one month grid per month of the span, with each component's whole range
 * as a bar holding the bars of its stage tracks (and stages or tracks standing alone), over the days they cover.
 *
 * Responsibilities:
 * - Draw months from `utils/deliveryCalendar.layoutMonths`: every week is a grid of seven day cells with the blocks of
 *   the groups placed over them (a block's inner bars share the day columns through a subgrid), today's cell marked
 *   with a text label as well as a colour, and an overdue bar carrying an icon and the word in its tooltip.
 * - A bar is the control that opens a record's dates (`onOpen`); a bar the person may not edit is a focusable,
 *   described group. The tooltip on a bar (hover or focus) gives the status and dates; the table view is the
 *   alternative for assistive technology, and each bar has a one-sentence accessible name.
 * - Optional dragging (`draggable`, off by default): a few pixels inside each end is the edge handle, the rest of the
 *   bar moves it. The held edge, its bar and the days it covers are highlighted, so two bars that touch can still be
 *   told apart. The drag is previewed live and reported with `onRetime` on release; Escape cancels it. A click without
 *   movement is a click, so the dialog stays the one editing path that works with a keyboard.
 *
 * Design decisions: the pointer is followed through window listeners, not pointer capture, because a bar that moves to
 * another week while it is dragged is drawn by another element. The day under the pointer is found through
 * `elementsFromPoint` and the `data-day` of the day cells, so the same code serves every span. The bar's text is the
 * shared `cell-text` clipping, with the full text in the bar's own tooltip.
 * Dependencies: `utils/deliveryCalendar`, `Tooltip`, the `.dc-*` rules in `styles/theme.css`.
 */
import { TriangleAlert } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from "react";

import { useStrings } from "../context/TerminologyContext";
import {
  layoutMonths, previewRange, REFERENCE_MONDAY, spanMonths, withPreview,
  type CalendarBar, type CalendarGroup, type CalendarSpan, type DragMode, type WeekBlock, type WeekSegment,
} from "../utils/deliveryCalendar";
import { dayNumber } from "../utils/deliveryPlan";
import { Tooltip } from "./Tooltip";

/** The words a bar carries: its tooltip (several lines) and its one-sentence accessible name. */
export interface BarWords {
  tooltip: string;
  summary: string;
}

/** A drag in progress. */
interface Drag {
  key: string;
  mode: DragMode;
  grabbed: string;
  original: { from: string; to: string };
  current: { from: string; to: string };
  moved: boolean;
}

/** The calendar day under a screen point, from the day cells beneath it, or null. */
function dayAt(x: number, y: number): string | null {
  for (const element of document.elementsFromPoint(x, y)) {
    const day = (element as HTMLElement).dataset?.day;
    if (day) return day;
  }
  return null;
}

/**
 * @param groups The groups to draw, in display order.
 * @param anchor Any day in the span shown (`YYYY-MM-DD`).
 * @param span How much to show.
 * @param today The viewer's calendar day.
 * @param describe The words of a bar (tooltip and accessible name).
 * @param onOpen Called when an editable bar is chosen (a click or Enter), to open its dates.
 * @param draggable Whether dragging is on; the bars the person may edit then have edge handles.
 * @param onRetime Called when a drag ends on a new range, with the bar, the part dragged and the whole range reached; the bar stays
 *   on that range until the promise settles, so it does not return to its old dates while they are stored.
 */
export function DeliveryCalendar({
  groups, anchor, span, today, describe, onOpen, draggable = false, onRetime,
}: {
  groups: CalendarGroup[];
  anchor: string;
  span: CalendarSpan;
  today: string;
  describe: (bar: CalendarBar) => BarWords;
  onOpen: (bar: CalendarBar) => void;
  draggable?: boolean;
  onRetime?: (bar: CalendarBar, mode: DragMode, range: { from: string; to: string }) => Promise<void>;
}) {
  const t = useStrings().deliveryPlan.calendar;
  const [drag, setDrag] = useState<Drag | null>(null);
  const [storing, setStoring] = useState<Pick<Drag, "key" | "current"> | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const dragRef = useRef<Drag | null>(null);
  const barsRef = useRef<Map<string, CalendarBar>>(new Map());
  const retimeRef = useRef(onRetime);
  const suppressClick = useRef(false);
  useEffect(() => {
    dragRef.current = drag;
    retimeRef.current = onRetime;
    barsRef.current = new Map(groups.flatMap((g) => [...(g.outer ? [g.outer] : []), ...g.inner].map((b): [string, CalendarBar] => [b.key, b])));
  });

  const shown = useMemo(() => {
    const stored = storing ? withPreview(groups, storing.key, storing.current) : groups;
    return drag ? withPreview(stored, drag.key, drag.current) : stored;
  }, [groups, storing, drag]);
  const months = useMemo(() => layoutMonths(spanMonths(anchor, span), shown), [anchor, span, shown]);
  const activeKey = drag?.key ?? hovered;
  const active = useMemo(() => {
    for (const group of shown) for (const bar of group.inner) if (bar.key === activeKey) return bar;
    return null;
  }, [shown, activeKey]);

  const dragKey = drag?.key;
  const dragMode = drag?.mode;
  useEffect(() => {
    if (!dragKey) return undefined;
    const move = (event: PointerEvent) => {
      const current = dragRef.current;
      const day = dayAt(event.clientX, event.clientY);
      if (!current || !day) return;
      const next = previewRange(current.original, current.mode, current.grabbed, day);
      if (next.from === current.current.from && next.to === current.current.to) return;
      dragRef.current = { ...current, current: next, moved: true };
      setDrag(dragRef.current);
    };
    const end = () => {
      const current = dragRef.current;
      dragRef.current = null;
      setDrag(null);
      const bar = current ? barsRef.current.get(current.key) : undefined;
      if (current?.moved && bar) {
        suppressClick.current = true;
        setTimeout(() => { suppressClick.current = false; }, 0);
        const reached = { key: current.key, current: current.current };
        setStoring(reached);
        void retimeRef.current?.(bar, current.mode, current.current).finally(() => setStoring((now) => (now === reached ? null : now)));
      }
    };
    const abandon = () => {
      dragRef.current = null;
      setDrag(null);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      // Releasing the button after an abandoned press is not a click on the bar, whether or not it reached another day.
      if (dragRef.current) {
        window.addEventListener("pointerup", () => {
          suppressClick.current = true;
          setTimeout(() => { suppressClick.current = false; }, 0);
        }, { once: true });
      }
      abandon();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", abandon);
    window.addEventListener("keydown", escape, true);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", abandon);
      window.removeEventListener("keydown", escape, true);
    };
  }, [dragKey, dragMode]);

  function begin(event: ReactPointerEvent<HTMLElement>, bar: CalendarBar, mode: DragMode) {
    if (!draggable || !bar.editable || event.button !== 0) return;
    const grabbed = dayAt(event.clientX, event.clientY);
    if (!grabbed) return;
    event.stopPropagation();
    setDrag({ key: bar.key, mode, grabbed, original: { from: bar.from, to: bar.to }, current: { from: bar.from, to: bar.to }, moved: false });
  }

  const weekdays = Array.from({ length: 7 }, (_, i) =>
    new Date((dayNumber(REFERENCE_MONDAY) + i) * 86_400_000).toLocaleDateString(undefined, { weekday: "short", timeZone: "UTC" }));
  const inActive = (day: string | null) => Boolean(day && active && day >= active.from && day <= active.to);

  function renderBar(segment: WeekSegment, block: WeekBlock, row: number) {
    const bar = segment.bar;
    const words = describe(bar);
    const canDrag = draggable && bar.editable;
    const common = {
      className: "dc-bar",
      "data-kind": bar.kind, "data-overdue": bar.overdue || undefined, "data-starts": segment.startsHere || undefined, "data-ends": segment.endsHere || undefined,
      "data-active": activeKey === bar.key || undefined, "data-dragging": drag?.key === bar.key ? drag.mode : undefined, "data-draggable": canDrag || undefined,
      "data-testid": `calendar-bar-${bar.key}`,
      "aria-label": segment.primary ? words.summary : undefined, "aria-hidden": segment.primary ? undefined : true,
      onPointerDown: (event: ReactPointerEvent<HTMLElement>) => begin(event, bar, "move"),
    };
    const handle = (mode: "start" | "end") => (
      <span
        className={`dc-handle dc-handle--${mode}`} aria-hidden="true" data-testid={`calendar-handle-${mode}`}
        onPointerDown={(event) => begin(event, bar, mode)} onPointerEnter={() => setHovered(bar.key)} onPointerLeave={() => setHovered(null)}
      />
    );
    const content = (
      <>
        {canDrag && segment.startsHere && handle("start")}
        <span className="dc-bar__text">
          {bar.overdue && <TriangleAlert aria-hidden="true" size={12} />}
          <span className="cell-text">{bar.title}</span>
        </span>
        {canDrag && segment.endsHere && handle("end")}
      </>
    );
    const style: CSSProperties = { gridColumn: `${segment.start - block.start + 1} / ${segment.end - block.start + 2}`, gridRow: row };
    return (
      <Tooltip key={`${bar.key}:${segment.start}`} label={words.tooltip} wrap className="dc-bar-trigger" style={style}>
        {bar.editable ? (
          <button
            type="button" {...common} tabIndex={segment.primary ? 0 : -1}
            onClick={() => { if (!suppressClick.current) onOpen(bar); }}
          >
            {content}
          </button>
        ) : (
          <div {...common} role={segment.primary ? "group" : undefined} tabIndex={segment.primary ? 0 : -1}>{content}</div>
        )}
      </Tooltip>
    );
  }

  function renderBlock(block: WeekBlock) {
    const outer = block.outer;
    const rows = (outer ? 1 : 0) + block.subRows;
    const style: CSSProperties = {
      gridColumn: `${block.start} / ${block.end + 1}`, gridRow: block.lane + 2, gridTemplateRows: `repeat(${Math.max(rows, 1)}, auto)`,
    };
    const outerColumns = outer ? `${outer.start - block.start + 1} / ${outer.end - block.start + 2}` : undefined;
    const outerWords = outer ? describe(outer.bar) : null;
    return (
      <div key={block.group.key} className="dc-block" style={style}>
        {outer && outerWords && (
          <>
            <span
              className="dc-outer" aria-hidden="true" data-kind="component" data-outer={outer.bar.key} data-overdue={outer.bar.overdue || undefined}
              data-starts={outer.startsHere || undefined} data-ends={outer.endsHere || undefined}
              style={{ gridColumn: outerColumns, gridRow: `1 / span ${rows}` }}
            />
            <Tooltip label={outerWords.tooltip} wrap className="dc-bar-trigger" style={{ gridColumn: outerColumns, gridRow: 1 }}>
              <div
                className="dc-outer-title" data-testid={`calendar-bar-${outer.bar.key}`}
                role={outer.primary ? "group" : undefined} aria-label={outer.primary ? outerWords.summary : undefined}
                aria-hidden={outer.primary ? undefined : true} tabIndex={outer.primary ? 0 : -1}
              >
                <span className="dc-bar__text">
                  {outer.bar.overdue && <TriangleAlert aria-hidden="true" size={12} />}
                  <span className="cell-text">{outer.bar.title}</span>
                </span>
              </div>
            </Tooltip>
          </>
        )}
        {block.inner.map(({ segment, subRow }) => renderBar(segment, block, subRow + (outer ? 2 : 1)))}
      </div>
    );
  }

  return (
    <div className="delivery-calendar" role="group" aria-label={t.aria} data-span={span} data-dragging={drag?.mode}>
      <div className="dc-months">
        {months.map((month) => {
          const title = new Date(Date.UTC(month.year, month.month, 1)).toLocaleDateString(undefined, { month: "long", year: "numeric", timeZone: "UTC" });
          return (
            <section key={month.key} className="dc-month" aria-label={title}>
              <h3 className="dc-month-title">{title}</h3>
              <div className="dc-weekdays" aria-hidden="true">{weekdays.map((name) => <span key={name}>{name}</span>)}</div>
              {month.weeks.map((week, index) => {
                const rows = Math.max(week.lanes, 1);
                return (
                  <div key={index} className="dc-week" style={{ gridTemplateRows: `1.5rem repeat(${rows}, auto)` }}>
                    {week.days.map((day, column) => (
                      <div
                        key={column} className="dc-day" data-day={day ?? undefined} data-outside={day === null || undefined}
                        data-today={day === today || undefined} data-active={inActive(day) || undefined}
                        style={{ gridColumn: column + 1, gridRow: `1 / span ${rows + 1}` }}
                      >
                        {day && (
                          <span className="dc-day-number" aria-current={day === today ? "date" : undefined}>
                            {Number(day.slice(8))}
                            {day === today && <span className="sr-only"> {t.todayCell}</span>}
                          </span>
                        )}
                      </div>
                    ))}
                    {week.blocks.map(renderBlock)}
                  </div>
                );
              })}
            </section>
          );
        })}
      </div>
    </div>
  );
}
