/**
 * Module: components/useConfirmedAction
 *
 * Pairs one object-action menu item with the confirmation dialog it opens, so a detail page lists its Delete
 * permanently action in `RecordHeader`'s menu without its own `useState` and `ConfirmDialog` per action (style guide
 * "Pattern: record header and object actions").
 *
 * - Tier 1 (plain Cancel/confirm) by default; `requireTypedText` makes it Tier 2 (type the exact name), as `ConfirmDialog` does.
 * - Ending a record is not one of these: Withdraw, Abandon, Reinstate and Restart come from `RecordHeader`'s `endState`.
 * - A hidden action (no permission) yields `item: null`; it is never rendered disabled.
 *
 * External dependencies: `ConfirmDialog`, `ActionMenu`'s item type.
 */
import { useState, type ReactNode } from "react";

import type { ActionMenuItem } from "./ActionMenu";
import { ConfirmDialog } from "./ConfirmDialog";

export interface ConfirmedActionConfig {
  /** Menu item label, also the default confirm button label. */
  label: string;
  icon?: ReactNode;
  /** Danger outline on the menu item (Archive, Delete permanently). */
  danger?: boolean;
  /** Omit the action entirely (the user may not perform it). */
  hidden?: boolean;
  /** Skip the dialog and run `onConfirm` straight away (a reversible action such as Restore). */
  immediate?: boolean;
  title: string;
  message: ReactNode;
  confirmLabel?: string;
  requireTypedText?: string;
  onConfirm: () => void | Promise<void>;
}

/**
 * @param config The action, or `null` when the page has none right now.
 * @returns `item` for `RecordHeader`'s `actions` (null when hidden) and `dialog`,
 *   which the page renders anywhere inside its tree.
 */
export function useConfirmedAction(config: ConfirmedActionConfig | null): {
  item: ActionMenuItem | null;
  dialog: ReactNode;
} {
  const [open, setOpen] = useState(false);
  if (!config || config.hidden) return { item: null, dialog: null };
  const { label, icon, danger, immediate, title, message, confirmLabel, requireTypedText, onConfirm } = config;
  return {
    item: {
      label,
      icon,
      danger,
      onSelect: () => (immediate ? void onConfirm() : setOpen(true)),
    },
    dialog: open ? (
      <ConfirmDialog
        title={title}
        message={message}
        confirmLabel={confirmLabel ?? label}
        requireTypedText={requireTypedText}
        onConfirm={async () => {
          setOpen(false);
          await onConfirm();
        }}
        onCancel={() => setOpen(false)}
      />
    ) : null,
  };
}
