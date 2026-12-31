import { useEffect, useRef, type RefObject } from "react";

export const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Shared focus-trap, focus-restoration and Escape-to-close behaviour for the floating dialog components (`Modal`,
 * `SidePanel`, `Popover`). Initial focus moves into the dialog only if nothing inside already has focus (so a child's own
 * `autoFocus`, e.g. `RichTextEditor`'s link-URL field, is kept), Tab and Shift+Tab cycle within the dialog while it is
 * open, and focus returns to whatever triggered it on close.
 *
 * Escape closes this dialog only if it currently contains focus. Every open `Modal`/`SidePanel`/`Popover` registers its
 * own `window` "keydown" listener and all fire for one Escape press, so without the guard a `Popover` opened inside a
 * `Modal` closed both. Each instance moves focus inside itself on open and all three are portalled to `document.body` as
 * independent subtrees, so only the innermost open one contains `document.activeElement` (the same containment check the
 * Tab trap relies on). When focus has fallen to the page itself (the focused control was disabled, or removed, by the
 * change the person just made) Escape closes the topmost open dialog, so the key keeps working for them.
 */

/** The open dialogs, the last opened last; only the last is "topmost". */
const openDialogs: RefObject<HTMLElement | null>[] = [];

/**
 * The Escape presses a dialog has already closed for. Closing re-renders between one dialog's listener and the next, so
 * a second dialog would otherwise find itself topmost and close for the same press.
 */
const closedFor = new WeakSet<KeyboardEvent>();

/** @param active The focused element. @returns True when nothing in the page holds the focus. */
function focusIsLost(active: Element | null): boolean {
  return active === null || active === document.body;
}

/**
 * Moves the focus to an element of the page in the next frame, once a closing dialog has returned it. A dialog opened before
 * that frame keeps the focus: taking it out of the dialog would leave the dialog deaf to Escape and Tab.
 *
 * @param find Looks the element up when the frame runs, since the close may draw it again.
 */
export function focusAfterDialogCloses(find: () => HTMLElement | null | undefined): void {
  requestAnimationFrame(() => {
    if (openDialogs.some((dialog) => dialog.current?.contains(document.activeElement))) return;
    find()?.focus({ preventScroll: true });
  });
}

export function useDialogA11y(dialogRef: RefObject<HTMLElement | null>, onClose: () => void): void {
  const previouslyFocused = useRef<HTMLElement | null>(null);

  useEffect(() => {
    previouslyFocused.current = document.activeElement as HTMLElement | null;
    openDialogs.push(dialogRef);
    const dialog = dialogRef.current;
    if (dialog && !dialog.contains(document.activeElement)) {
      // A control marked `data-skip-initial-focus` (a dialog's move handle, a field's help) is never where focus starts.
      const first = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).find((el) => !el.hasAttribute("data-skip-initial-focus"));
      (first ?? dialog).focus();
    }
    return () => {
      const at = openDialogs.indexOf(dialogRef);
      if (at !== -1) openDialogs.splice(at, 1);
      // No scroll: a press outside a popover closes it before the page receives the click, and scrolling to the trigger
      // would move the pressed control away from the pointer.
      previouslyFocused.current?.focus({ preventScroll: true });
    };
  }, [dialogRef]);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        const dialog = dialogRef.current;
        if (!dialog || closedFor.has(e)) return;
        const topmostWithLostFocus = focusIsLost(document.activeElement) && openDialogs[openDialogs.length - 1] === dialogRef;
        if (!dialog.contains(document.activeElement) && !topmostWithLostFocus) return;
        closedFor.add(e);
        onClose();
        return;
      }
      if (e.key !== "Tab") return;
      const dialog = dialogRef.current;
      if (!dialog) return;
      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [dialogRef, onClose]);
}
