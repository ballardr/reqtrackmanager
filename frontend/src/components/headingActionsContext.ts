/**
 * Module: components/headingActionsContext
 *
 * The context behind `headingActions.tsx`, kept apart so that file exports only components (Fast Refresh).
 */
import { createContext, useContext } from "react";

/** `null`: no heading offers a place. Otherwise the heading's element, `null` until it is mounted. */
export const HeadingActionsContext = createContext<{ target: HTMLElement | null } | null>(null);

/** @returns Whether the nearest card offers a place for actions in its heading row. */
export function useHasHeadingActions(): boolean {
  return useContext(HeadingActionsContext) !== null;
}
