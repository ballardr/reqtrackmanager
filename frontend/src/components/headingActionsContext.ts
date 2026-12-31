/**
 * Module: components/headingActionsContext
 *
 * The contexts through which a heading row offers places to what stands beneath it, kept apart from the components so
 * those files export only components (Fast Refresh): `HeadingActionsContext` for a list's Add control
 * (`headingActions.tsx`) and `SaveSlotContext` for a settings group's Save (`SettingsForm`).
 *
 * Design decisions: the two are separate because a list changes its own heading when a card offers it a place, while
 * every heading can offer a place for Save without affecting the lists inside it.
 */
import { createContext, useContext } from "react";

/** `null`: no heading offers a place. Otherwise the heading's element, `null` until it is mounted. */
export const HeadingActionsContext = createContext<{ target: HTMLElement | null } | null>(null);

/** @returns Whether the nearest card offers a place for actions in its heading row. */
export function useHasHeadingActions(): boolean {
  return useContext(HeadingActionsContext) !== null;
}

/** The heading's place for Save: `null` when no heading offers one; `target` is `null` until the element is mounted. */
export const SaveSlotContext = createContext<{ target: HTMLElement | null } | null>(null);
