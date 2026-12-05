/**
 * Module: components/DeliveryCells
 *
 * The cells the two delivery status tables share (`StagePlanTable`, `ComponentTracksList`), so a control repeated down
 * the rows is in the same place and the same size on every row (docs/ux-style-guide.md, "Pattern: selects").
 *
 * Responsibilities:
 * - `StatusCell`: the status picker, or the status as text for a person who cannot change it, in one fixed-width column.
 * - `ExpectedCell`: the expected range on one line, with the overdue badge beside it (the badge may wrap, the range not).
 * - `ScheduleAction`: the expected-dates button, which `deliveryColumns` puts in a last, fixed-width column.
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
    <InlineSelect ariaLabel={ariaLabel} value={value} placeholder={null} fixedWidth="100%" disabled={disabled} onChange={onChange} options={options} />
  );
}

/**
 * A row's expected range, "No dates set" when it has none, and the overdue badge.
 *
 * @param row The delivery row (`utils/deliveryPlan`).
 */
export function ExpectedCell({ row }: { row: DeliveryRow }) {
  const t = useStrings().deliveryPlan;
  return (
    <span className="row" style={{ gap: "var(--space-2)" }}>
      {row.expectedFrom && row.expectedTo
        ? <span style={{ whiteSpace: "nowrap" }}>{t.expectedRange(formatDay(row.expectedFrom), formatDay(row.expectedTo))}</span>
        : <span className="text-muted" style={{ whiteSpace: "nowrap" }}>{t.noDates}</span>}
      {row.overdue && <Badge tone="danger">{t.overdue}</Badge>}
    </span>
  );
}

/**
 * The icon button that opens the expected-range editor of a row's current status.
 *
 * @param label The button's accessible name and tooltip (`strings.deliveryPlan.scheduleAria`).
 * @param onClick Opens the host's editor.
 */
export function ScheduleAction({ label, onClick }: { label: string; onClick: () => void }) {
  return <IconAction label={label} onClick={onClick}><CalendarRange /></IconAction>;
}
