import { useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";

import { useBodyScrollLock } from "../hooks/useBodyScrollLock";
import { useDialogA11y } from "./dialogA11y";
import { DialogFrame } from "./DialogHeader";
import { SidePanelResizeHandle } from "./SidePanelResizeHandle";
import { useDialogGuard } from "./useDialogGuard";
import { usePanelWidth } from "./usePanelWidth";

/**
 * A right-anchored sliding-in panel for a multi-field create/edit flow: the "layer, not a page reflow" half of style
 * guide Principle 3 (`docs/ux-style-guide.md`, "Pattern: create panels, popovers, and one door for bulk"), for content
 * too field-heavy for `Popover`. It has the same dialog chrome as `Modal` (portalled to `document.body`; Escape and the
 * close button close it, asking first when a form in it has unsaved changes, and a backdrop click closes it only when it
 * holds no form, see `useDialogGuard.tsx`; focus is trapped and restored, see `dialogA11y.ts`) but is anchored to the
 * right edge at full height, so the page underneath stays visible and in place. `wide` suits read-only content that needs
 * room, such as a diagram preview. `resizable` adds a drag handle on the left edge (also operated with the arrow keys) and keeps
 * the chosen width for the session.
 */
export function SidePanel({
  title,
  onClose,
  children,
  dirty,
  dismissOnBackdrop,
  wide,
  resizable,
}: {
  title: string;
  /** Closes the panel (unmounts it); the guard calls it once nothing is unsaved or the discard is confirmed. */
  onClose: () => void;
  children: ReactNode;
  /** Whether the form has unsaved changes; omit it to have a panel that renders `FormActions` measured from its inputs. */
  dirty?: boolean;
  /** Overrides whether a backdrop click closes (default: only a panel with no form). */
  dismissOnBackdrop?: boolean;
  /** Widens the panel (up to 760 px) for content that needs room; the default is 420 px. */
  wide?: boolean;
  /**
   * Makes the panel's width adjustable between a minimum and the window's width. The value names the panel (for example
   * `"architecture-peek"`), so the width a person chose is kept for the session and used when the same panel opens again.
   */
  resizable?: string;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const guard = useDialogGuard(onClose, dirty, dismissOnBackdrop);
  useDialogA11y(dialogRef, guard.requestClose);
  useBodyScrollLock();
  const defaultWidth = wide ? 760 : 420;
  const panelWidth = usePanelWidth(resizable ?? "", defaultWidth);

  return createPortal(
    <>
      <div
        role="presentation"
        onClick={guard.backdropCloses ? guard.requestClose : undefined}
        style={{
          position: "fixed",
          inset: 0,
          background: "rgba(0, 0, 0, 0.5)",
          display: "flex",
          justifyContent: "flex-end",
          zIndex: 1100,
        }}
      >
        <div
          ref={dialogRef}
          className="card dialog-card"
          role="dialog"
          aria-modal="true"
          aria-label={title}
          tabIndex={-1}
          onClick={(e) => e.stopPropagation()}
          style={{
            position: "relative",
            width: resizable === undefined ? "100%" : panelWidth.width,
            maxWidth: resizable === undefined ? defaultWidth : "100vw",
            height: "100%",
            maxHeight: "100vh",
            borderRadius: 0,
            margin: 0,
          }}
        >
          <DialogFrame title={title} onClose={guard.requestClose} guard={guard.frame}>
            {children}
          </DialogFrame>
          {resizable !== undefined && <SidePanelResizeHandle panel={panelWidth} label="Resize panel" />}
        </div>
      </div>
      {guard.prompt}
    </>,
    document.body
  );
}
