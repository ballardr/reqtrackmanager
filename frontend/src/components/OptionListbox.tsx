/**
 * Module: components/OptionListbox
 *
 * The one list of choices a picker opens: a listbox of text rows (`menu-item`), each with an optional picture and an optional
 * second line saying what the choice means, in labelled groups, with an optional "more" level below that expands in place.
 *
 * Responsibilities:
 * - Draw the rows, mark the chosen one, and report the one chosen.
 * - Keyboard: Up, Down, Home and End move between the visible rows (the "more" row included), Enter or Space chooses, and one
 *   row stays in the Tab order (the chosen one, else the first).
 * - The "more" row is a disclosure button: it shows or hides the rows of the next level and never chooses.
 *
 * Design decisions:
 * - Rows are found in document order when the keys move, so the groups and the second level need no index bookkeeping.
 * - The component holds no open state of its own for the second level: the caller says whether it is shown, so a picker can
 *   start it open when the current choice is in it.
 * - A row's meaning is part of its accessible name, so a person on a screen reader hears what each choice means.
 *
 * Dependencies: none beyond the shared `menu-item` rows in the stylesheet.
 */
import { ChevronRight } from "lucide-react";
import { useRef, useState, type KeyboardEvent, type ReactNode } from "react";

/** One choice. */
export interface ListOption {
  /** What the choice reports; unique in the list. */
  key: string;
  /** The choice's name. */
  label: string;
  /** What it means, on a second line. */
  description?: string;
  /** A picture before the name. */
  icon?: ReactNode;
}

/** Choices that sit together under a heading (none for the first, unlabelled run). */
export interface OptionGroup {
  heading?: string;
  options: ListOption[];
}

/** The level below the first: shown when `expanded`, toggled by its row. */
export interface MoreOptions {
  /** The row's words (`More types`). */
  label: string;
  expanded: boolean;
  onToggle: () => void;
  groups: OptionGroup[];
}

/**
 * @param ariaLabel The listbox's accessible name.
 * @param groups The first level.
 * @param value The chosen option's key, or `null` for none.
 * @param onChoose Called with the chosen key.
 * @param more The second level, or omitted for a single level.
 * @param maxHeight The list's tallest height before it scrolls.
 */
export function OptionListbox({
  ariaLabel, groups, value, onChoose, more, maxHeight = "min(22rem, 55vh)",
}: {
  ariaLabel: string;
  groups: OptionGroup[];
  value: string | null;
  onChoose: (key: string) => void;
  more?: MoreOptions;
  maxHeight?: string;
}) {
  const root = useRef<HTMLDivElement>(null);
  const shown = [...groups, ...(more?.expanded ? more.groups : [])].flatMap((g) => g.options);
  const [active, setActive] = useState<string | null>(null);
  const tabbable = active !== null && shown.some((o) => o.key === active) ? active
    : shown.some((o) => o.key === value) ? value : shown[0]?.key ?? null;

  function move(event: KeyboardEvent<HTMLElement>) {
    const rows = Array.from(root.current?.querySelectorAll<HTMLElement>("[data-option-row]") ?? []);
    const from = rows.indexOf(event.currentTarget);
    const target = event.key === "Home" ? 0
      : event.key === "End" ? rows.length - 1
        : event.key === "ArrowDown" ? (from + 1) % rows.length
          : event.key === "ArrowUp" ? (from - 1 + rows.length) % rows.length : null;
    if (target === null || rows.length === 0) return;
    event.preventDefault();
    rows[target]?.focus();
  }

  const row = (option: ListOption) => (
    <button
      key={option.key} type="button" role="option" aria-selected={option.key === value} className="menu-item" data-option-row
      tabIndex={tabbable === option.key ? 0 : -1} onFocus={() => setActive(option.key)} onKeyDown={move}
      onClick={() => onChoose(option.key)}
    >
      {option.icon && <span className="menu-option-icon" aria-hidden="true">{option.icon}</span>}
      <span className="menu-option-text">
        <span>{option.label}</span>
        {option.description && <span className="menu-item-hint text-muted">{option.description}</span>}
      </span>
    </button>
  );

  const block = (group: OptionGroup, index: number) => (
    <div key={group.heading ?? `group-${index}`} role="group" aria-label={group.heading}>
      {group.heading && <div className="menu-group-label" aria-hidden="true">{group.heading}</div>}
      {group.options.map(row)}
    </div>
  );

  return (
    <div ref={root} className="menu-list scroll-region" style={{ maxHeight }}>
      <div role="listbox" aria-label={ariaLabel} className="menu-option-list">{groups.map(block)}</div>
      {more && (
        <button
          type="button" className="menu-item menu-parent" data-option-row aria-expanded={more.expanded}
          tabIndex={-1} onKeyDown={move} onClick={more.onToggle}
        >
          <span>{more.label}</span>
          <ChevronRight className="menu-parent-chevron" size={14} aria-hidden="true" />
        </button>
      )}
      {more?.expanded && (
        <div role="listbox" aria-label={`${ariaLabel}: ${more.label}`} className="menu-option-list">
          {more.groups.map((group, index) => block(group, groups.length + index))}
        </div>
      )}
    </div>
  );
}
