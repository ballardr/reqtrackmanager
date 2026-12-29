/**
 * Module: components/Notice
 *
 * The one shape of a standing notice: something a person should know about what is on the page, that stays while it is true
 * (docs/ux-style-guide.md, "Pattern: standing notice"). An icon and a left edge in the tone's colour, an optional heading
 * line, the text in the ordinary text colour and an optional action.
 *
 * Responsibilities: draw the notice and announce it by its tone. Nothing is drawn for an empty message with no heading.
 *
 * Design decisions:
 * - The result of an action beside its control is an `InlineMessage`, an explanation is `help`, and a governance refusal is a
 *   `RefusalNotice`; this is for a condition of the page itself.
 * - The tone is also words: the icon of a warning or an error has a name, so the meaning never rests on colour.
 *
 * Dependencies: lucide icons.
 */
import { CircleAlert, Info, TriangleAlert, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { useStrings } from "../context/TerminologyContext";

export type NoticeTone = "info" | "warning" | "error";

const ICON: Record<NoticeTone, LucideIcon> = { info: Info, warning: TriangleAlert, error: CircleAlert };
const ROLE: Record<NoticeTone, "note" | "status" | "alert"> = { info: "note", warning: "status", error: "alert" };

/**
 * @param tone `info` (the default: a state to know of), `warning` (something is missing, limited or about to be lost) or
 *   `error` (something is wrong until it is corrected).
 * @param title A heading line above the text.
 * @param label The notice's accessible name, where a page holds several or a reader needs to find it.
 * @param action The one or two buttons that act on the notice, at its right (below the text where there is no room).
 * @param children The text.
 */
export function Notice({ tone = "info", title, label, action, children }: {
  tone?: NoticeTone;
  title?: string;
  label?: string;
  action?: ReactNode;
  children?: ReactNode;
}) {
  const strings = useStrings();
  const empty = children === null || children === undefined || children === false || children === "";
  if (empty && !title) return null;
  const Icon = ICON[tone];
  const named = tone === "info" ? { "aria-hidden": true } as const : { role: "img", "aria-label": strings.notice[tone] };
  return (
    <div className={`notice notice--${tone}`} role={ROLE[tone]} aria-label={label}>
      <Icon className="notice__icon" size={18} {...named} />
      <div className="notice__body">
        {title && <strong>{title}</strong>}
        {!empty && <div>{children}</div>}
      </div>
      {action && <div className="notice__action">{action}</div>}
    </div>
  );
}
