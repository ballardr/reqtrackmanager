/**
 * Module: modules/decisions/comparisons/useMatrixContent
 *
 * What the evaluation matrix reads: every score in one compact answer, and the texts of the options in view.
 *
 * Responsibilities: read the scores when the comparison changes; read the options (rationale, evidence, marks) page by page as
 * they come into view, and those in view again when the comparison changes.
 *
 * Design decisions: a comparison can hold a thousand options and a hundred criteria, whose texts are many megabytes, so the texts
 * follow the view while the values, which the result is calculated from, are read whole.
 *
 * External dependencies: `partsApi`.
 */
import { useCallback, useMemo, useRef, useState } from "react";

import { toErrorMessage, useToast } from "../../../context/ToastContext";
import { useLatest } from "../../../hooks/useLatest";
import { useLoadOnChange } from "../../../hooks/useLoadOnChange";
import type { ComparisonOption, ScoreGrid } from "./partTypes";
import { getScores, listOptions } from "./partsApi";
import type { ShownNames } from "./useShownNames";

/** Options read at once. */
const PAGE = 50;

export interface MatrixContent {
  /** Every score; null until it is read. */
  grid: ScoreGrid | null;
  /** The options read so far, by id. */
  options: Map<string, ComparisonOption>;
  /** Told by the matrix which options are in view. */
  onVisibleOptions: (first: number, last: number) => void;
}

/**
 * @param projectId The comparison's project.
 * @param comparisonId The comparison.
 * @param version A value that changes with the comparison's content.
 * @param names How the names of the options are shown.
 */
export function useMatrixContent(projectId: string, comparisonId: string, version: number, names: ShownNames): MatrixContent {
  const { showToast } = useToast();
  const [grid, setGrid] = useState<ScoreGrid | null>(null);
  const [options, setOptions] = useState<Map<string, ComparisonOption>>(new Map());
  const asked = useRef(new Set<number>());
  const visible = useRef<[number, number] | null>(null);
  const live = useLatest({ showToast, projectId, comparisonId });

  const readVisible = useCallback(() => {
    if (!visible.current) return;
    const [first, last] = visible.current;
    for (let page = Math.floor(first / PAGE); page <= Math.floor(last / PAGE); page += 1) {
      if (asked.current.has(page)) continue;
      asked.current.add(page);
      listOptions(live.current.projectId, live.current.comparisonId, page * PAGE, PAGE)
        .then(({ items }) => setOptions((now) => new Map([...now, ...items.map((option) => [option.id, option] as const)])))
        .catch((err) => {
          asked.current.delete(page);
          live.current.showToast(toErrorMessage(err, "Could not load the details of the options."), "error");
        });
    }
  }, [live]);

  useLoadOnChange(async () => {
    try {
      const read = await getScores(projectId, comparisonId);
      asked.current.clear();
      setGrid(read);
      readVisible();
    } catch (err) {
      showToast(toErrorMessage(err, "Could not load the scores of this comparison."), "error");
    }
  }, [projectId, comparisonId, version]);

  const onVisibleOptions = useCallback((first: number, last: number) => {
    visible.current = [first, last];
    readVisible();
  }, [readVisible]);

  const shownGrid = useMemo(() => grid && { ...grid, option_labels: grid.option_labels.map(names.show) }, [grid, names]);
  const shownOptions = useMemo(
    () => new Map([...options].map(([id, option]) => [id, { ...option, label: names.show(option.label) }] as const)), [options, names],
  );
  return { grid: shownGrid, options: shownOptions, onVisibleOptions };
}
