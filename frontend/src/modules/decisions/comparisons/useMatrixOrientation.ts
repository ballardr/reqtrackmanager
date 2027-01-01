/**
 * Module: modules/decisions/comparisons/useMatrixOrientation
 *
 * Which way round the evaluation matrix is drawn, remembered for the person. Until they choose, a few options stand side by side as
 * columns and a longer list stands in rows.
 *
 * External dependencies: `useUiPreference`.
 */
import { useUiPreference } from "../../../hooks/useUiPreference";

/** More options than this stand in rows by default. */
const SIDE_BY_SIDE = 8;

/** @param optionCount The number of options. @returns Whether the options are the rows, and the setter of the choice. */
export function useMatrixOrientation(optionCount: number): [boolean, (turned: boolean) => void] {
  const [choice, setChoice] = useUiPreference<string>("comparison_matrix_options", "");
  return [choice === "" ? optionCount > SIDE_BY_SIDE : choice === "rows", (turned) => setChoice(turned ? "rows" : "columns")];
}
