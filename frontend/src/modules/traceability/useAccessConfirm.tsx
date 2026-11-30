/**
 * Module: modules/traceability/useAccessConfirm
 *
 * Asks before a change that would alter project access: it reads the server's preview and, when any project is affected,
 * shows `AccessChangeDialog` and waits for the answer.
 *
 * Design decisions: `ask` resolves `true` at once when nothing is affected, so a change with no effect on access costs no
 * extra step. A preview that fails (an invalid change) rejects, and the caller reports it as it reports a failed save.
 *
 * Dependencies: `AccessChangeDialog`.
 */
import { useCallback, useState, type ReactNode } from "react";

import { AccessChangeDialog } from "./AccessChangeDialog";
import type { AccessPreview, ProjectAccessChange } from "./types";

interface Pending {
  changes: ProjectAccessChange[];
  answer: (proceed: boolean) => void;
}

/**
 * @returns `ask(preview)`, which resolves to whether to make the change, and `dialog`, to be drawn by the caller.
 */
export function useAccessConfirm(): { ask: (preview: () => Promise<AccessPreview>) => Promise<boolean>; dialog: ReactNode } {
  const [pending, setPending] = useState<Pending | null>(null);

  const ask = useCallback(async (preview: () => Promise<AccessPreview>) => {
    const { projects } = await preview();
    if (projects.length === 0) return true;
    return new Promise<boolean>((answer) => setPending({ changes: projects, answer }));
  }, []);

  function close(proceed: boolean) {
    pending?.answer(proceed);
    setPending(null);
  }

  const dialog = pending && <AccessChangeDialog changes={pending.changes} onConfirm={() => close(true)} onCancel={() => close(false)} />;
  return { ask, dialog };
}
