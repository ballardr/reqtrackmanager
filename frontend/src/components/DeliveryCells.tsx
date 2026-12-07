/**
 * Module: components/DeliveryCells
 *
 * The cells the two delivery status tables share (`StagePlanTable`, `ComponentTracksList`), so a control repeated down
 * the rows is in the same place and the same size on every row (docs/ux-style-guide.md, "Pattern: selects").
 *
 * Responsibilities:
 * - `StatusCell`: the status picker, or the status as text for a person who cannot change it, in one fixed-width column.
 * - `CurrentDatesCell`: the current status's expected dates on one line with the dates button beside them, and the overdue
 *   badge (the badge may wrap, the dates and the button not).
 * - `ExpectedCell`: the expected range of the whole stage, with a dates button of its own beside it.
 * - `DateRange`: two expected dates, or a dash where neither is set.
 * - `ScheduleAction`: the dates button, which the timeline also places on its rows.
 *
 * Design decision: the column, not the options, decides the picker's width (`DirectoryColumn.fixedWidth` with
 * `InlineSelect fixedWidth="100%"`): a workflow's longest status name does not change one row's width.
 */
import { CalendarRange } from "lucide-react";

import { useStrings } from "../context/TerminologyContext";
import { formatDay, type DeliveryRow } from "../utils/deliveryPlan";
import { Badge } from "./Badge";
import { CellText } from "./CellText";
import { IconAction } from "./IconAction";
import { InlineSelect, type InlineSelectOption } from "./LabeledSelect";

/**
 * The status of a stage or a component's track.
 *
 * @param ariaLabel The picker's accessible name.
 * @param value The current status's identifier.
 * @param text The current status's name, shown as text where the person cannot change it.
 * @param options The picker's choices (`utils/phaseOptions`).
 * @param canChange Whether to offer the picker; without it the status is text, in the same place and height.
 * @param disabled Whether the picker is unavailable while a move runs.
 * @param onChange Called with the chosen status's identifier.
 */
export function StatusCell({
  ariaLabel, value, text, options, canChange, disabled, onChange,
}: {
  ariaLabel: string;
  value: string;
  text: string;
  options: InlineSelectOption[];
  canChange: boolean;
  disabled: boolean;
  onChange: (next: string) => void;
}) {
  if (!canChange) return <span className="delivery-status-text"><CellText>{text}</CellText></span>;
  return (
    <InlineSelect ariaLabel={ariaLabel} value={value} placeholder={null} fixedWidth="100%" className="delivery-status-picker" disabled={disabled} onChange={onChange} options={options} />
  );
}

/** A button that opens the dates of a row's statuses: its accessible name and what it does. */
export interface ScheduleControl {
  label: string;
  onClick: () => void;
}

/** A range on one line with its dates button beside it, in a box of one width so the button has one place down the rows. */
function DatesWithButton({ from, to, schedule }: { from: string | null; to: string | null; schedule?: ScheduleControl }) {
  return (
    <span className="delivery-current__pair">
      <span className="delivery-current__range"><DateRange from={from} to={to} /></span>
      {schedule && <ScheduleAction label={schedule.label} onClick={schedule.onClick} />}
    </span>
  );
}

/**
 * The expected range of a row's whole stage.
 *
 * @param row The delivery row (`utils/deliveryPlan`).
 * @param schedule The dates button; omit for a person who cannot set dates.
 */
export function ExpectedCell({ row, schedule }: { row: DeliveryRow; schedule?: ScheduleControl }) {
  return <DatesWithButton from={row.expectedFrom} to={row.expectedTo} schedule={schedule} />;
}

/**
 * The current status's expected dates, a dates button, and the overdue badge.
 *
 * @param row The delivery row (`utils/deliveryPlan`).
 * @param schedule The dates button; omit for a person who cannot set dates.
 */
export function CurrentDatesCell({ row, schedule }: { row: DeliveryRow; schedule?: ScheduleControl }) {
  const t = useStrings().deliveryPlan;
  return (
    <span className="delivery-current">
      <DatesWithButton from={row.currentFrom} to={row.currentTo} schedule={schedule} />
      {row.overdue && <Badge tone="danger">{t.overdue}</Badge>}
    </span>
  );
}

/**
 * Two expected dates on one line, a missing one shown as an ellipsis; a dash where neither is set, read as "No dates set"
 * by assistive technology.
 */
export function DateRange({ from, to }: { from: string | null; to: string | null }) {
  const t = useStrings().deliveryPlan;
  if (!from && !to) {
    return (
      <span className="text-muted">
        <span aria-hidden="true">{t.noDatesMark}</span>
        <span className="sr-only">{t.noDates}</span>
      </span>
    );
  }
  return <span style={{ whiteSpace: "nowrap" }}>{t.expectedRange(from ? formatDay(from) : "…", to ? formatDay(to) : "…")}</span>;
}

/**
 * The icon button that opens the expected dates of a row's statuses.
 *
 * @param label The button's accessible name and tooltip (`strings.deliveryPlan.scheduleAria`).
 * @param onClick Opens the host's editor.
 */
export function ScheduleAction({ label, onClick }: { label: string; onClick: () => void }) {
  return <IconAction label={label} onClick={onClick}><CalendarRange /></IconAction>;
}
