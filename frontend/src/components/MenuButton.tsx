/**
 * Module: components/MenuButton
 *
 * A labelled button with a chevron ("New ▾") that opens a short menu of choices: one primary action that comes in
 * several kinds, such as creating a Persona, Stakeholder or Need from one list. It is `ActionMenu`'s labelled
 * sibling (same `Popover`, same `role="menu"` list `ActionMenuList`) with a visible word instead of a kebab,
 * because the choice is the point of the button (docs/ux-style-guide.md, "Pattern: action menu"). Help for the
 * menu is a tooltip on the trigger (`help`), never a `(?)` beside it ("Pattern: help on interactive elements").
 */
import { ChevronDown } from "lucide-react";
import { useId, useRef, useState, type ReactNode } from "react";

import { ActionMenuList, type ActionMenuItem } from "./ActionMenu";
import { Popover } from "./Popover";
import { Tooltip } from "./Tooltip";

/**
 * @param label - The button's text and accessible name (e.g. "New").
 * @param items - The choices, in display order; choosing one closes the menu, then calls its `onSelect`.
 * @param primary - Gives the button the primary style (the page's main action).
 * @param disabled - Disables the button.
 * @param menuLabel - The menu's accessible name; defaults to `label`.
 * @param help - What the menu is for, one line per choice where they need explaining; the trigger's tooltip.
 * @param size - `md` (default) at page or panel level; `sm` inside a group of small buttons such as a diagram editor's
 *   toolbar, so the trigger matches its neighbours' height (docs/ux-style-guide.md, "Pattern: button sizes").
 * @param openGroupsOnHover - Opens a group the pointer rests on and keeps one branch open at a time (`ActionMenu`).
 */
export function MenuButton({
  label,
  items,
  primary,
  disabled,
  menuLabel,
  help,
  size = "md",
  openGroupsOnHover,
}: {
  label: ReactNode;
  items: ActionMenuItem[];
  primary?: boolean;
  disabled?: boolean;
  menuLabel?: string;
  help?: string;
  size?: "md" | "sm";
  openGroupsOnHover?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const name = menuLabel ?? (typeof label === "string" ? label : "Menu");
  const bubbleId = useId();

  const trigger = (
    <button
      ref={triggerRef}
      type="button"
      className={`btn${primary ? " btn-primary" : ""}${size === "sm" ? " btn-sm" : ""}`}
      aria-haspopup="menu"
      aria-expanded={open}
      aria-describedby={help ? bubbleId : undefined}
      disabled={disabled}
      onClick={() => setOpen((o) => !o)}
    >
      {label}
      <ChevronDown aria-hidden="true" />
    </button>
  );

  return (
    <>
      {help ? <Tooltip label={help} wrap bubbleId={bubbleId}>{trigger}</Tooltip> : trigger}
      {open && (
        <Popover anchorRef={triggerRef} fit menu steady={openGroupsOnHover} title={name} onClose={() => setOpen(false)}>
          <ActionMenuList label={name} items={items} openGroupsOnHover={openGroupsOnHover} onSelect={() => setOpen(false)} />
        </Popover>
      )}
    </>
  );
}
