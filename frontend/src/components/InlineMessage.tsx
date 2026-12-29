/**
 * Module: components/InlineMessage
 *
 * A one-line outcome message drawn where an action happened (an error under a failed save, a success note under an
 * upload), so every such line takes its colour from the theme's tokens and is announced to assistive technology.
 * Nothing is drawn for an empty message; errors are `role="alert"`, successes `role="status"`. A failure also shown
 * as a toast keeps only the toast; this is for a result that belongs beside its control. A condition of the page that stays
 * while it is true is a `Notice`, so there is no warning tone here.
 */
import type { ReactNode } from "react";

const TONE_COLOUR = { error: "var(--color-danger)", success: "var(--color-accent)" } as const;

/**
 * @param tone `error` (the default) or `success`.
 * @param children The message; nothing is drawn when it is empty, null or false.
 */
export function InlineMessage({ tone = "error", children }: { tone?: "error" | "success"; children?: ReactNode }) {
  if (children === null || children === undefined || children === false || children === "") return null;
  return (
    <div role={tone === "error" ? "alert" : "status"} style={{ color: TONE_COLOUR[tone] }}>
      {children}
    </div>
  );
}
