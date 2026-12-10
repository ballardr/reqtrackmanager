/**
 * Module: hooks/useBodyScrollLock
 *
 * Stops the page behind a modal dialog or side panel from scrolling while it is open.
 *
 * Responsibilities:
 * - Hide the viewport's scrolling (`overflow: hidden` on `<html>`) and pad `<body>` by the scrollbar's width so the
 *   page does not shift sideways.
 * - Hold the page at the offset it had when the first dialog opened: a script that scrolls an element into view while
 *   the page is locked (programmatic scrolling ignores `overflow: hidden`) is undone, so the application's header and
 *   the page's cards never end up scrolled out of view behind a dialog.
 * - Count open dialogs, so a dialog opened over another one keeps the lock until the last one closes.
 *
 * Design decisions: the modal chrome (`ModalBase`, `SidePanel`) applies the lock, never a caller; `Popover` does not
 * lock because it is a small anchored layer, not a blocking one. Only `<html>` is set to `overflow: hidden`: with both
 * `<html>` and `<body>` hidden, `<body>` stops being the viewport's scroller and becomes a scroll container of its own,
 * which a script can scroll and which detaches the sticky header from the viewport.
 */
import { useEffect } from "react";

let openDialogs = 0;
let saved: { htmlOverflow: string; bodyPaddingRight: string; x: number; y: number } | null = null;

/** Puts the viewport back at the offset held while the page is locked. */
function holdOffset(): void {
  if (saved && (window.scrollX !== saved.x || window.scrollY !== saved.y)) window.scrollTo(saved.x, saved.y);
}

/**
 * Locks page scrolling for as long as the calling component is mounted.
 *
 * Side effects: sets inline `overflow` on `document.documentElement` and `padding-right` on `document.body`, listens
 * for document scrolling to restore the held offset, and restores their previous values when the last dialog using the
 * lock unmounts.
 */
export function useBodyScrollLock(): void {
  useEffect(() => {
    if (openDialogs === 0) {
      const html = document.documentElement;
      const body = document.body;
      saved = { htmlOverflow: html.style.overflow, bodyPaddingRight: body.style.paddingRight, x: window.scrollX, y: window.scrollY };
      const scrollbar = window.innerWidth - html.clientWidth;
      if (scrollbar > 0) {
        body.style.paddingRight = `${(parseFloat(getComputedStyle(body).paddingRight) || 0) + scrollbar}px`;
      }
      html.style.overflow = "hidden";
      window.addEventListener("scroll", holdOffset);
    }
    openDialogs += 1;
    return () => {
      openDialogs -= 1;
      if (openDialogs === 0 && saved) {
        window.removeEventListener("scroll", holdOffset);
        document.documentElement.style.overflow = saved.htmlOverflow;
        document.body.style.paddingRight = saved.bodyPaddingRight;
        window.scrollTo(saved.x, saved.y);
        saved = null;
      }
    };
  }, []);
}
