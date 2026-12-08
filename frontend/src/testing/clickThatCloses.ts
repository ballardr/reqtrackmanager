/**
 * Module: testing/clickThatCloses
 *
 * The click or key press, in a story, whose handler closes a dialog or popover.
 *
 * Design decisions:
 * - A DOM event, not `userEvent`: Storybook runs each `userEvent` event in a synchronous React `act` scope, and the focus
 *   returned to the opening control while that scope unwinds is reported as an update outside it. A DOM event runs outside
 *   `act`, as a person's does. The result is therefore awaited (`findBy...`, `waitFor`), never read at once.
 */
/** Clicks `element`, a control whose handler closes a dialog or popover. */
export function clickThatCloses(element: HTMLElement): void {
  element.click();
}

/** Presses a key whose handler closes a dialog or popover, on `element` or on what has the focus. */
export function pressThatCloses(key: "Enter" | "Escape", element: Element | null = document.activeElement): void {
  (element ?? document.body).dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
}
