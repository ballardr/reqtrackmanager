/**
 * Module: components/headingActions
 *
 * Lets a list that sits inside a headed card draw its one Add control in the card's heading row (docs/ux-style-guide.md,
 * "Pattern: headed settings group"), without the card knowing what the list is.
 *
 * Responsibilities:
 * - `HeadingActionsProvider`: a card's heading row offers the element its actions are drawn into.
 * - `InHeading`: draws its children in that element, or where it stands when no heading offers one (nothing until the
 *   offered element is mounted, so the control is never drawn in place first and then moved).
 * - `SaveSlotProvider`: a heading row offers the element the Save of the group beneath it is drawn into (`SettingsForm`).
 * - `NoHeading`: a layer over the page (a popover, a dialog) offers no place, so a control of the layer is never drawn in
 *   the heading of the card behind it, where pressing it would close the layer.
 * - `useHasHeadingActions` (`headingActionsContext.ts`): whether a heading offers the element, for a list that draws its own
 *   heading otherwise.
 *
 * Design decisions: the element is held in state, set by the heading's callback ref, so the children appear in the heading
 * before the first paint. A portal keeps the children in the list's own
 * React tree, so its dialogs, state and tests are unchanged.
 */
import { useContext, useMemo, type ReactNode } from "react";
import { createPortal } from "react-dom";

import { HeadingActionsContext, SaveSlotContext } from "./headingActionsContext";

/**
 * @param target The element in the heading row the actions are drawn into, or `null` while it is not mounted.
 * @param children The content that may draw into it.
 */
export function HeadingActionsProvider({ target, children }: { target: HTMLElement | null; children: ReactNode }) {
  const value = useMemo(() => ({ target }), [target]);
  return <HeadingActionsContext.Provider value={value}>{children}</HeadingActionsContext.Provider>;
}

/**
 * @param target The element in the heading row, `null` while it is not mounted, or `undefined` when this heading has no
 *   place, so a form inside it draws its Save in place and never in the heading of an outer group.
 * @param children The group's content.
 */
export function SaveSlotProvider({ target, children }: { target: HTMLElement | null | undefined; children: ReactNode }) {
  const value = useMemo(() => (target === undefined ? null : { target }), [target]);
  return <SaveSlotContext.Provider value={value}>{children}</SaveSlotContext.Provider>;
}

/** @param children The content of a layer over the page. */
export function NoHeading({ children }: { children: ReactNode }) {
  return (
    <HeadingActionsContext.Provider value={null}>
      <SaveSlotContext.Provider value={null}>{children}</SaveSlotContext.Provider>
    </HeadingActionsContext.Provider>
  );
}

/**
 * @param children The group's actions: drawn in the heading row of the nearest card, else in place.
 */
export function InHeading({ children }: { children: ReactNode }) {
  const offered = useContext(HeadingActionsContext);
  if (!offered) return <>{children}</>;
  return offered.target ? createPortal(children, offered.target) : null;
}
