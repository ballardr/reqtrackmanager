/**
 * Module: components/CalendarLegend
 *
 * The legend of the delivery calendar: an icon button that opens a popover naming each kind of bar and marker, so
 * the legend takes no room until it is asked for.
 *
 * Responsibilities: draw one swatch per kind with the same attributes the calendar's bars carry (`data-kind`,
 * `data-overdue`, `data-starts`, `data-ends`), so a swatch always matches the bar it names; list the drag edge only
 * for a person who may switch dragging on.
 * Dependencies: `Popover`, `Tooltip`, the `.dc-legend*` and `.dc-bar` / `.dc-outer` rules in `styles/theme.css`.
 */
import { Info } from "lucide-react";
import { useRef, useState, type ReactElement } from "react";

import { useStrings } from "../context/TerminologyContext";
import { Popover } from "./Popover";
import { Tooltip } from "./Tooltip";

/**
 * @param canDrag Whether the person may edit dates, which adds the edge handle to the legend.
 */
export function CalendarLegend({ canDrag }: { canDrag: boolean }) {
  const t = useStrings().deliveryPlan.calendar.legend;
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const entries: { key: string; swatch: ReactElement; text: string }[] = [
    { key: "component", swatch: <span className="dc-legend-swatch dc-outer" data-kind="component" data-starts data-ends />, text: t.component },
    { key: "track", swatch: <span className="dc-legend-swatch dc-bar" data-kind="track" data-starts data-ends />, text: t.track },
    { key: "stage", swatch: <span className="dc-legend-swatch dc-bar" data-kind="stage" data-starts data-ends />, text: t.stage },
    { key: "overdue", swatch: <span className="dc-legend-swatch dc-bar" data-kind="track" data-overdue data-starts data-ends />, text: t.overdue },
    { key: "continues", swatch: <span className="dc-legend-swatch dc-bar" data-kind="track" data-ends />, text: t.continues },
    { key: "today", swatch: <span className="dc-legend-today">7</span>, text: t.today },
    ...(canDrag
      ? [{
        key: "edge",
        swatch: <span className="dc-legend-swatch dc-bar" data-kind="track" data-starts data-ends><span className="dc-handle dc-handle--end" /></span>,
        text: t.edge,
      }]
      : []),
  ];
  return (
    <>
      <Tooltip label={t.label}>
        <button
          ref={triggerRef} type="button" className={`btn btn-sm btn-icon${open ? " btn-marked" : ""}`} aria-label={t.label}
          aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        >
          <Info aria-hidden="true" />
        </button>
      </Tooltip>
      {open && (
        <Popover anchorRef={triggerRef} title={t.title} onClose={() => setOpen(false)} fit align="start">
          <ul className="dc-legend">
            {entries.map((entry) => (
              <li key={entry.key} className="dc-legend-row">
                <span className="dc-legend-key" aria-hidden="true">{entry.swatch}</span>
                <span>{entry.text}</span>
              </li>
            ))}
          </ul>
        </Popover>
      )}
    </>
  );
}
