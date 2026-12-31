/**
 * Module: components/SectionOrderEditor
 *
 * The control for arranging the sections of a record page: each section on its own row with a drag handle
 * (`RowReorder`), and a reset that returns to the layer underneath (the built-in order, or a project's default). Used for a project
 * administrator's default order and for a person's own order on the page, so both read the same.
 *
 * It only edits an array of keys; where that is saved, and how it layers over another, is the caller's
 * (`utils/sectionOrder`).
 */
import { AlignedRows } from "./AlignedRows";
import { flatRows, moveItem } from "./reorderSlots";
import { ReorderGrip, RowReorder } from "./RowReorder";

/** One arrangeable section: its key and the name shown. */
export interface SectionOption {
  key: string;
  label: string;
}

/**
 * @param sections Every section, which gives the label of each key.
 * @param order The order now (a permutation of the keys).
 * @param onChange Called with the new order after a move.
 * @param onReset Returns to the layer underneath; the button is omitted when this is not given.
 * @param resetLabel The reset button's text.
 * @param resetDisabled True while there is nothing to reset (the order is not customised).
 * @param ariaLabel Accessible name of the list.
 */
export function SectionOrderEditor({
  sections, order, onChange, onReset, resetLabel = "Reset", resetDisabled = false, ariaLabel = "Section order",
}: {
  sections: readonly SectionOption[];
  order: readonly string[];
  onChange: (next: string[]) => void;
  onReset?: () => void;
  resetLabel?: string;
  resetDisabled?: boolean;
  ariaLabel?: string;
}) {
  const label = (key: string) => sections.find((s) => s.key === key)?.label ?? key;
  return (
    <div className="stack">
      <RowReorder
        rows={flatRows(order)} nest={false} enabled noun="section" labelOf={label}
        onMove={(move) => onChange(moveItem(order, order.indexOf(move.id), move.position))}
      >
        <AlignedRows
          ordered ariaLabel={ariaLabel}
          rows={order.map((key, index) => ({
            id: key,
            lead: <span className="row-lead"><ReorderGrip id={key} /><span className="text-muted">{index + 1}</span></span>,
            main: label(key),
          }))}
        />
      </RowReorder>
      {onReset && (
        <div><button type="button" className="btn btn-sm" disabled={resetDisabled} onClick={onReset}>{resetLabel}</button></div>
      )}
    </div>
  );
}
