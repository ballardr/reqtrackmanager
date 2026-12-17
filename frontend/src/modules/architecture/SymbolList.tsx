/**
 * Module: modules/architecture/SymbolList
 *
 * The body of the symbol picker's List view: a "None" row first (the default the empty choice stands for) and one text row
 * per symbol name, the current choice marked, drawn with the shared `OptionListbox`.
 */
import { OptionListbox } from "../../components/OptionListbox";
import type { ArchitectureSymbol } from "./types";

/** The key of the None row, which no symbol id can equal. */
const NONE_KEY = "none";

/**
 * @param symbols The symbols shown (already narrowed by the picker's filter).
 * @param total How many symbols the library holds, to tell an empty library from a filter with no match.
 * @param value The chosen symbol's id, or `null` for none.
 * @param onChoose Called with the chosen id, or `null` for the None row.
 * @param emptyLabel The None row's text (what the default is).
 */
export function SymbolList({
  symbols, total, value, onChoose, emptyLabel,
}: {
  symbols: ArchitectureSymbol[];
  total: number;
  value: string | null;
  onChoose: (next: string | null) => void;
  emptyLabel: string;
}) {
  return (
    <div className="stack" style={{ gap: "var(--space-2)" }}>
      <OptionListbox
        ariaLabel="Symbols" maxHeight="min(20rem, 50vh)" value={value ?? NONE_KEY}
        groups={[{ options: [{ key: NONE_KEY, label: emptyLabel }, ...symbols.map((symbol) => ({ key: symbol.id, label: symbol.name }))] }]}
        onChoose={(key) => onChoose(key === NONE_KEY ? null : key)}
      />
      {total === 0 && <div className="text-muted">The symbol library is empty.</div>}
      {total > 0 && symbols.length === 0 && <div className="text-muted">No symbols match.</div>}
    </div>
  );
}
