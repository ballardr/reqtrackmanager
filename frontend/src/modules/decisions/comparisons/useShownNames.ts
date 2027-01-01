/**
 * Module: modules/decisions/comparisons/useShownNames
 *
 * How the name of an option or a criterion is shown. A name taken from a record starts with the record's code, which is stored
 * without the code of its project, so the platform's record code rule (`useRecordCode`) decides whether that goes in front.
 *
 * Design decisions:
 * - Only a code the server lists as one of the project's own records is changed. A typed name may start with text of the same form
 *   ("ISO-9001 certified"), and the name of another project's record has its project code already.
 * - A name edited in a dialog is stored without the project code again, so it follows the rule for every reader.
 * - A page provides its comparison's or version's codes once (`RecordCodesContext`), for the tabs and dialogs beneath.
 *
 * External dependencies: `useRecordCode`.
 */
import { createContext, useContext, useMemo } from "react";

import { useRecordCode } from "../../../hooks/useRecordCode";

/** The codes before a record is read; one value, so that what is worked out from it is kept. */
export const NO_CODES: readonly string[] = [];

/** The codes of the project's own records that the names beneath may start with. */
export const RecordCodesContext = createContext<readonly string[]>(NO_CODES);

export interface ShownNames {
  /** A stored name as it is shown. */
  show: (name: string) => string;
  /** The same for the label of each item. */
  showAll: <T extends { label: string }>(items: readonly T[]) => T[];
  /** A name as it was typed over a shown one, as it is stored. */
  store: (name: string) => string;
}

/**
 * @param codes The codes the names may start with; the page's own when left out.
 * @param ownerProjectCode The code of the project that owns the comparison, where that is another project.
 */
export function useShownNames(codes?: readonly string[], ownerProjectCode?: string | null): ShownNames {
  const provided = useContext(RecordCodesContext);
  const { code } = useRecordCode();
  const used = codes ?? provided;
  return useMemo(() => shownNames(used, (bare) => code(bare, ownerProjectCode)), [used, code, ownerProjectCode]);
}

/**
 * The same without a hook, for rows that each have codes of their own.
 *
 * @param codes The codes the names may start with.
 * @param format Writes one of them as it is shown.
 */
export function shownNames(codes: readonly string[], format: (code: string) => string): ShownNames {
  const shown = new Map(codes.map((bare) => [bare, format(bare)]));
  const stored = new Map(codes.map((bare) => [format(bare), bare]));
  const replace = (name: string, by: Map<string, string>) => {
    const end = name.indexOf(" ");
    const first = end < 0 ? name : name.slice(0, end);
    const other = by.get(first);
    return other === undefined ? name : other + name.slice(first.length);
  };
  const show = (name: string) => replace(name, shown);
  return { show, showAll: (items) => items.map((item) => ({ ...item, label: show(item.label) })), store: (name) => replace(name, stored) };
}
