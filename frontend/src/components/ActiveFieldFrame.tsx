/**
 * Module: components/ActiveFieldFrame
 *
 * The frame of a rich text field (Markdown editor views, policy editor) that shows the field's controls (toolbar,
 * view switch) only while the person is working in it. It tracks whether focus is anywhere inside the field
 * (editor, toolbar, link entry, view switch, a toolbar panel), tells `ActiveFieldToolbar` through context, and
 * keeps focus in the editor when a toolbar button is pressed so the selection survives.
 *
 * A control slot is absent while unused, or hidden but keeping its place (`reserveSpace`); hidden controls are out
 * of the tab order. Focus decides, not the pointer (touch has no hover); focus moving between controls or into a
 * panel drawn outside the frame's element is not leaving (a blur settles after the next focus). The toolbar row
 * is never drawn or removed while the pointer is pressed, anywhere on the page: removing it moves what is below the
 * field, and a Save pressed there would move from under the pointer before the click completed. It is drawn on
 * release, and removed once the click has been delivered. A nested frame tracks nothing.
 */
import { createContext, useCallback, useContext, useEffect, useRef, useState, type CSSProperties, type MouseEvent, type ReactNode } from "react";

/** Whether focus is inside the nearest frame; null outside any frame. */
const ActiveFieldContext = createContext<boolean | null>(null);

/**
 * @param children The field: its editor, its view switch and its `ActiveFieldToolbar` slots.
 * @param className The frame's class (the field's own layout).
 * @param style The frame's inline style.
 * @returns The field wrapped so that focus inside it is tracked.
 */
export function ActiveFieldFrame({ children, className, style }: { children: ReactNode; className?: string; style?: CSSProperties }) {
  const outer = useContext(ActiveFieldContext);
  const [active, setActive] = useState(false);
  const focusInside = useRef(false);
  const pointerDown = useRef(false);
  const settle = useRef<ReturnType<typeof setTimeout> | null>(null);
  const release = useRef<(() => void) | null>(null);
  const frame = useRef<HTMLDivElement>(null);

  const enter = useCallback(() => {
    focusInside.current = true;
    if (settle.current) clearTimeout(settle.current);
    settle.current = null;
    if (!pointerDown.current) setActive(true);
  }, []);

  /** Ends the field's use after the current event, unless focus has come back or the pointer is still pressed. */
  const settleLater = useCallback(() => {
    if (settle.current) clearTimeout(settle.current);
    settle.current = setTimeout(() => {
      settle.current = null;
      if (!focusInside.current && !pointerDown.current) setActive(false);
    }, 0);
  }, []);

  const leave = useCallback(() => {
    focusInside.current = false;
    // Focus that moves to another control of the field raises its focus event right after this blur, so the field is
    // left only if none followed.
    settleLater();
  }, [settleLater]);

  /** Notes a pressed pointer until it is released; the field is then drawn active, or left once the click is delivered. */
  const trackPointer = useCallback(() => {
    if (pointerDown.current) return;
    pointerDown.current = true;
    const types = ["pointerup", "pointercancel", "mouseup", "dragend"];
    const done = () => {
      pointerDown.current = false;
      release.current = null;
      for (const type of types) document.removeEventListener(type, done, true);
      if (focusInside.current) setActive(true);
      // A click is delivered in the same task as the release, so the toolbar is removed only after it.
      else settleLater();
    };
    release.current = done;
    for (const type of types) document.addEventListener(type, done, true);
  }, [settleLater]);

  // While the field is in use a press anywhere is tracked, including one outside it that takes the focus away.
  useEffect(() => {
    if (!active) return undefined;
    document.addEventListener("pointerdown", trackPointer, true);
    return () => document.removeEventListener("pointerdown", trackPointer, true);
  }, [active, trackPointer]);

  useEffect(() => {
    // The focused control can be removed without a blur (a view that replaces the editor), which would leave the field
    // in use; the next focus that lands outside the frame ends it. A control drawn outside the frame's element for the
    // frame (a panel) raises its own focus event in the component tree right after, which cancels this.
    const onFocusElsewhere = (event: FocusEvent) => {
      if (focusInside.current && frame.current && event.target instanceof Node && !frame.current.contains(event.target)) leave();
    };
    document.addEventListener("focusin", onFocusElsewhere, true);
    return () => {
      document.removeEventListener("focusin", onFocusElsewhere, true);
      if (settle.current) clearTimeout(settle.current);
      release.current?.();
    };
  }, [leave]);

  // Nested in a field's frame: that frame decides, so this one only supplies the layout.
  if (outer !== null) return <div className={className} style={style}>{children}</div>;

  return (
    <ActiveFieldContext.Provider value={active}>
      <div ref={frame} className={className} style={style} onPointerDownCapture={trackPointer} onFocus={enter} onBlur={leave}>
        {children}
      </div>
    </ActiveFieldContext.Provider>
  );
}

/**
 * The slot a toolbar or other field control is drawn in: shown while the field is in use; otherwise absent, or
 * with `reserveSpace` hidden but keeping its place. Outside any frame the content is always shown.
 *
 * @param children The control.
 * @param reserveSpace Keep the slot's place while hidden (a control in a line that exists anyway, such as a caption).
 */
export function ActiveFieldToolbar({ children, reserveSpace }: { children: ReactNode; reserveSpace?: boolean }) {
  const active = useContext(ActiveFieldContext);
  const shown = active !== false;
  if (!shown && !reserveSpace) return null;

  // Pressing a toolbar button must not take focus from the editor: the field would stop being in use, and the selection would be lost.
  function keepEditorFocus(event: MouseEvent<HTMLDivElement>) {
    if (event.target instanceof Element && event.target.closest("button")) event.preventDefault();
  }

  return (
    <div onMouseDown={keepEditorFocus} style={shown ? undefined : { visibility: "hidden" }} data-active-field-toolbar={shown ? "shown" : "hidden"}>
      {children}
    </div>
  );
}
