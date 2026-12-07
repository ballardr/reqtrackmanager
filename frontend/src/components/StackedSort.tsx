/**
 * Module: components/StackedSort
 *
 * The **Sort by** and **Order** fields of a `DirectoryTable` whose list has none of its own, shown only while the rows are
 * stacked as cards: the header that sorts the table is hidden there (docs/ux-style-guide.md, "Pattern: two-line rows").
 *
 * Responsibilities: present the table's sort, which may be "the list's own order", through the shared `SortField`, and
 * the help of the columns that have it, which the hidden header would otherwise take with it; the visibility follows the
 * stylesheet's stacking breakpoint.
 *
 * Dependencies: `SortField`, `FieldCaption`, `strings.sort`.
 */
import type { ReactNode } from "react";

import { useStrings } from "../context/TerminologyContext";
import { FieldCaption } from "./FieldHelp";
import { SortField } from "./SortField";
import type { SortableColumn } from "./sortChoices";
import type { SortState } from "./sortState";

/** The value standing for the list's own order; no column may use it as its key. */
const OWN_ORDER = "default-order";

/**
 * @param columns The columns whose sortable ones are offered.
 * @param explained The columns on screen, whose help is repeated here.
 * @param sort The table's sort, `null` for the list's own order.
 * @param onChange Called with the chosen sort.
 * @param defaultLabel What the list's own order is called.
 * @param defaultHelp The help line describing it.
 */
export function StackedSort({
  columns, explained, sort, onChange, defaultLabel, defaultHelp,
}: {
  columns: readonly SortableColumn[];
  explained: readonly { key: string; label: ReactNode; help?: string }[];
  sort: SortState | null;
  onChange: (next: SortState | null) => void;
  defaultLabel: string;
  defaultHelp: string;
}) {
  const text = useStrings().sort;
  const choices: SortableColumn[] = [{ key: OWN_ORDER, label: defaultLabel, sortable: true }, ...columns];
  const apply = (next: SortState) => onChange(next.key === OWN_ORDER ? null : next);
  return (
    <div className="row directory-stacked-sort">
      <SortField
        list={{
          sort: sort ?? { key: OWN_ORDER, direction: "asc" },
          keys: choices.map((c) => c.key),
          set: apply,
          onHeaderSort: (key) => apply({ key, direction: "asc" }),
        }}
        columns={choices} fixedOrder={[OWN_ORDER]} describe={{ [OWN_ORDER]: defaultHelp }}
        intro={text.stackedIntro} timeChoices={false}
      />
      {explained.some((c) => c.help) && (
        <div className="row directory-stacked-help">
          {explained.map((c) => (c.help && typeof c.label === "string" ? <FieldCaption key={c.key} label={c.label} help={c.help} muted /> : null))}
        </div>
      )}
    </div>
  );
}
