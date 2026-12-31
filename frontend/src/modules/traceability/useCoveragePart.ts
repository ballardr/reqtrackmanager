/**
 * Module: modules/traceability/useCoveragePart
 *
 * One part of a project's coverage (`types` or `matrices`), read on its own for the tab that shows it.
 *
 * Design decisions: the server computes each part from every link of the project, which takes seconds on a large one, so a
 * tab reads only its own part and shows the rest of its content meanwhile. Only the answer to the latest read is kept.
 *
 * Dependencies: `matrixApi.coverage`.
 */
import { useCallback, useRef, useState } from "react";

import { toErrorMessage } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import type { Coverage } from "./ruleTypes";
import { matrixApi, type CoveragePart } from "./traceabilityApi";

/**
 * @param projectId The project.
 * @param part The part to read.
 * @param on Whether matrices are in effect; nothing is read while they are not.
 * @returns The answer (`null` while it is read or after a failure), why the read failed, and `reload`.
 */
export function useCoveragePart(projectId: string, part: CoveragePart, on = true) {
  const [answer, setAnswer] = useState<Coverage | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const latest = useRef(0);
  const load = useCallback(async () => {
    const read = ++latest.current;
    setAnswer(null);
    setFailure(null);
    if (!on) return;
    try {
      const found = await matrixApi.coverage(projectId, part);
      if (read === latest.current) setAnswer(found);
    } catch (err) {
      if (read === latest.current) setFailure(toErrorMessage(err, "Coverage could not be loaded."));
    }
  }, [projectId, part, on]);
  useLoadOnChange(load, [projectId, part, on]);
  return { answer, failure, reload: () => void load() };
}
