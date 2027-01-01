/**
 * Module: modules/decisions/comparisons/TurnMatrixButton
 *
 * The button that turns the evaluation matrix; `useMatrixOrientation` holds the choice.
 *
 * External dependencies: `ToggleButton`.
 */
import { Rows3 } from "lucide-react";

import { ToggleButton } from "../../../components/ToggleButton";
import { COMPARISONS_HELP } from "./help";

/** @param turned Whether the options are the rows. @param onTurn Stores the person's choice. */
export function TurnMatrixButton({ turned, onTurn }: { turned: boolean; onTurn: (turned: boolean) => void }) {
  return <ToggleButton label="Options in rows" pressed={turned} help={COMPARISONS_HELP.turnMatrix} onClick={() => onTurn(!turned)}><Rows3 /></ToggleButton>;
}
