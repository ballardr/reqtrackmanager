/**
 * Module: components/DialogMoveHandle
 *
 * The button in a movable dialog's header that moves the dialog with the keyboard: the arrow keys (Shift for a larger
 * step) and Home to return it to the centre. A pointer drags the header itself (`useMovableDialog`), so the handle is the
 * keyboard and single-pointer route to the same movement and carries the instructions in its tooltip.
 *
 * Dependencies: lucide-react, `Tooltip`, `MovableDialog` from `useMovableDialog`.
 */
import { Move } from "lucide-react";

import { Tooltip } from "./Tooltip";
import type { MovableDialog } from "./useMovableDialog";

const LABEL = "Move dialog: drag the header, or press the arrow keys (Shift for larger steps, Home to centre)";

/**
 * @param move The dialog's movement handlers.
 */
export function DialogMoveHandle({ move }: { move: MovableDialog }) {
  return (
    <Tooltip label={LABEL} wrap>
      <button type="button" className="btn" aria-label={LABEL} data-skip-initial-focus onKeyDown={move.onHandleKeyDown}>
        <Move />
      </button>
    </Tooltip>
  );
}
