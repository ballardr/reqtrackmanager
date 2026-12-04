/**
 * Module: modules/architecture/AutoArrangeMenu
 *
 * The "Auto arrange" menu button of a diagram editor, shared by the block diagram and the state machine diagram: one entry per
 * reading direction. When the drawing holds line routes or note leaders a person set (attach points, vertices), an arrangement
 * would return them to Automatic, so a confirmation names how many first; with none, the arrangement runs at once. The editor
 * applies the arrangement as one undo step and stores it only on Save.
 */
import { useState } from "react";

import { ConfirmDialog } from "../../components/ConfirmDialog";
import { MenuButton } from "../../components/MenuButton";
import type { ArrangeDirection } from "./diagramArrange";

const HELP = [
  "Places every box by the lines between them, so none overlap.",
  "Left to right: lines run from the left of the drawing to the right.",
  "Top to bottom: lines run from the top of the drawing to the bottom.",
].join("\n");

/**
 * @param disabled True when the diagram cannot be edited (read-only or saving).
 * @param routesSet How many line routes and note leaders have attach points or vertices a person chose.
 * @param onArrange Called with the chosen direction once any confirmation is given.
 */
export function AutoArrangeMenu({ disabled, routesSet, onArrange }: {
  disabled: boolean; routesSet: number; onArrange: (direction: ArrangeDirection) => void;
}) {
  const [pending, setPending] = useState<ArrangeDirection | null>(null);
  const choose = (direction: ArrangeDirection) => (routesSet > 0 ? setPending(direction) : onArrange(direction));
  return (
    <>
      <MenuButton
        label="Auto arrange" menuLabel="Auto arrange direction" size="sm" disabled={disabled} help={HELP}
        items={[
          { label: "Left to right", key: "LR", onSelect: () => choose("LR") },
          { label: "Top to bottom", key: "TB", onSelect: () => choose("TB") },
        ]}
      />
      {pending && (
        <ConfirmDialog
          title="Arrange automatically?"
          message={`${routesSet} ${routesSet === 1 ? "line has" : "lines have"} attach points or vertices you set. Arranging returns ${routesSet === 1 ? "it" : "them"} to Automatic. Undo restores ${routesSet === 1 ? "it" : "them"} until the diagram is saved.`}
          confirmLabel="Arrange" confirmTone="primary"
          onCancel={() => setPending(null)}
          onConfirm={() => { const direction = pending; setPending(null); onArrange(direction); }}
        />
      )}
    </>
  );
}
