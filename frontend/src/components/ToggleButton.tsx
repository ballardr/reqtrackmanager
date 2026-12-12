/**
 * Module: components/ToggleButton
 *
 * A button that is pressed or not (`aria-pressed`), or a plain action button in the same toolbar look: the one button the
 * table editor's toolbar and a block form's on/off setting share.
 *
 * Design decisions: a pressed button carries the accent edge (`btn-marked`) and `aria-pressed`, never colour alone. An
 * `expanded` makes it a disclosure for a panel opened under a row (`aria-expanded` and the same accent edge, in place of `aria-pressed`). An icon-only button is named by `label` and shown with a tooltip; one with text (`iconOnly={false}`) is named by that
 * text. Omitting `pressed` makes it an action button. Help is the button's tooltip (`help`), never a `(?)` beside it
 * (docs/ux-style-guide.md, "Pattern: help on interactive elements"): an icon-only button's tooltip is its name, then the help.
 */
import { useId, type ReactNode } from "react";

import { Tooltip } from "./Tooltip";

/**
 * @param label The accessible name (and the tooltip of an icon-only button).
 * @param pressed Whether it is on; absent for an action button.
 * @param expanded Whether the panel it opens is open; for a disclosure, instead of `pressed`.
 * @param onClick Called on a press.
 * @param disabled Disables it.
 * @param help What the button does, one line per state for a toggle; shown as the button's tooltip and its description.
 * @param iconOnly Draws a square icon button with a tooltip (default); false draws `children` as the button's text.
 * @param children The icon, or the text.
 */
export function ToggleButton({
  label, pressed, expanded, onClick, disabled, help, iconOnly = true, children,
}: {
  label: string;
  pressed?: boolean;
  expanded?: boolean;
  onClick: () => void;
  disabled?: boolean;
  help?: string;
  iconOnly?: boolean;
  children: ReactNode;
}) {
  const bubbleId = useId();
  const button = (
    <button
      type="button" className={`btn btn-sm${iconOnly ? " btn-icon" : ""}${pressed || expanded ? " btn-marked" : ""}`} aria-label={label}
      aria-describedby={help ? bubbleId : undefined} aria-pressed={pressed} aria-expanded={expanded} disabled={disabled} onClick={onClick}
    >
      {children}
    </button>
  );
  if (help) {
    return <Tooltip label={iconOnly ? `${label}\n${help}` : help} wrap bubbleId={bubbleId}>{button}</Tooltip>;
  }
  return iconOnly ? <Tooltip label={label}>{button}</Tooltip> : button;
}
