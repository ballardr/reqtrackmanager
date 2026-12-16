/**
 * Module: components/CreatableSelect
 *
 * A drop-down for a value taken from a list the owner of the form also keeps (a pool, a lane, an area, a stage): the
 * person chooses an existing entry or types a name that is not in the list, and the list gains it.
 *
 * Responsibilities:
 * - Show the chosen entry, filter the list as the person types and choose with a click or the keyboard
 *   (arrows, Enter, Escape).
 * - Offer "Create <typed text>" when the typed text matches no entry and the control may create; the caller makes the
 *   entry (`onCreate`) and chooses it.
 * - Offer one entry that clears the choice (`clearLabel`), for a value that is optional or inherited.
 * - Draw with no visible caption (`inline`) in a table cell whose column heading is the caption.
 *
 * Design decisions:
 * - The list is `position: fixed` and placed from the input's rectangle, so a dialog or panel that scrolls cannot clip it;
 *   it opens above the input when there is more room there. Focus stays in the input.
 * - The caller owns the list: this control never stores an entry, it reports a choice (`onChange`) or a new name
 *   (`onCreate`). A name that matches an entry ignoring case chooses that entry, so a typed name cannot duplicate one.
 *
 * External dependencies: `FieldShell` for the caption and help.
 */
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";

import { FieldShell } from "./FieldHelp";
import type { FieldHelpProps } from "./FieldHelp";

export interface CreatableOption {
  value: string;
  label: string;
}

const LIST_MAX_HEIGHT_PX = 240;
const LIST_GAP_PX = 4;
const LIST_MARGIN_PX = 8;

/** One entry of the open list: an existing option, the clearing entry or the creating entry. */
type Row = { kind: "option"; option: CreatableOption } | { kind: "clear" } | { kind: "create"; name: string };

/**
 * @param label The caption, also the input's accessible name.
 * @param value The chosen entry's value; `""` when none is chosen.
 * @param options The entries of the list.
 * @param onChange Called with the value of the entry the person chose, or `""` for the clearing entry.
 * @param onCreate Called with the typed name that matches no entry; omit where the viewer may not create entries.
 * @param clearLabel Text of the entry that clears the choice (also the placeholder); omit when a value is always needed.
 * @param createLabel Builds the text of the creating entry from the typed name.
 * @param disabled Whether the control is unavailable.
 * @param help Field help (see `FieldHelpProps`); give `help` or `helpNotNeeded`.
 * @param required Marks the field required.
 * @param hint Format text shown under the control.
 * @param inline Draws the control with no visible caption, for a cell of a table; `label` stays its accessible name.
 */
export function CreatableSelect({
  label, value, options, onChange, onCreate, clearLabel, createLabel = (name) => `Create "${name}"`, disabled, help,
  required, hint, inline,
}: FieldHelpProps & {
  label: string;
  value: string;
  options: readonly CreatableOption[];
  onChange: (value: string) => void;
  onCreate?: (name: string) => void;
  clearLabel?: string;
  createLabel?: (name: string) => string;
  disabled?: boolean;
  hint?: string;
  inline?: boolean;
}) {
  const id = useId();
  const listboxId = `${id}-list`;
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const [highlighted, setHighlighted] = useState(0);
  const chosen = options.find((o) => o.value === value);
  const shownText = text ?? chosen?.label ?? "";
  const typed = (text ?? "").trim();

  const rows = useMemo<Row[]>(() => {
    const needle = typed.toLowerCase();
    const found = options.filter((o) => needle === "" || o.label.toLowerCase().includes(needle));
    const exact = options.some((o) => o.label.toLowerCase() === needle);
    return [
      ...(clearLabel && needle === "" ? [{ kind: "clear" } as Row] : []),
      ...found.map((option): Row => ({ kind: "option", option })),
      ...(onCreate && typed !== "" && !exact ? [{ kind: "create", name: typed } as Row] : []),
    ];
  }, [options, typed, clearLabel, onCreate]);

  const showList = open && !disabled && rows.length > 0;

  useLayoutEffect(() => {
    if (!showList) return;
    function place() {
      const input = inputRef.current;
      const list = listRef.current;
      if (!input || !list) return;
      list.style.maxHeight = "";
      const anchor = input.getBoundingClientRect();
      const natural = Math.min(list.scrollHeight, LIST_MAX_HEIGHT_PX);
      const below = window.innerHeight - anchor.bottom - LIST_GAP_PX - LIST_MARGIN_PX;
      const above = anchor.top - LIST_GAP_PX - LIST_MARGIN_PX;
      const openBelow = below >= natural || below >= above;
      const height = Math.min(natural, Math.max(0, openBelow ? below : above));
      list.style.maxHeight = `${height}px`;
      list.style.left = `${anchor.left}px`;
      list.style.width = `${anchor.width}px`;
      list.style.top = `${openBelow ? anchor.bottom + LIST_GAP_PX : anchor.top - LIST_GAP_PX - height}px`;
      list.style.visibility = "visible";
    }
    place();
    const onScroll = (e: Event) => {
      if (e.target instanceof Node && listRef.current?.contains(e.target)) return;
      place();
    };
    window.addEventListener("resize", place);
    window.addEventListener("scroll", onScroll, true);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", onScroll, true);
    };
  }, [showList, rows.length]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (e.target instanceof Node && (inputRef.current?.contains(e.target) || listRef.current?.contains(e.target))) return;
      setOpen(false);
      setText(null);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  function choose(row: Row) {
    if (row.kind === "option") onChange(row.option.value);
    else if (row.kind === "clear") onChange("");
    else onCreate?.(row.name);
    setOpen(false);
    setText(null);
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setOpen(true);
      setHighlighted((i) => Math.min(i + 1, rows.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setHighlighted((i) => Math.max(i - 1, 0));
    } else if (event.key === "Enter" && open) {
      const exact = typed === "" ? undefined : rows.find((r) => r.kind === "option" && r.option.label.toLowerCase() === typed.toLowerCase());
      const row = exact ?? rows[highlighted] ?? rows[0];
      if (row) {
        event.preventDefault();
        choose(row);
      }
    } else if (event.key === "Escape" && open) {
      event.stopPropagation();
      setOpen(false);
      setText(null);
    }
  }

  const optionId = (index: number) => `${id}-option-${index}`;
  const control = (
    <>
      <input
        ref={inputRef}
        id={id}
        type="text"
        className="input"
        role="combobox"
        autoComplete="off"
        aria-autocomplete="list"
        aria-expanded={showList}
        aria-controls={showList ? listboxId : undefined}
        aria-activedescendant={showList ? optionId(highlighted) : undefined}
        aria-label={label}
        required={required}
        aria-required={required || undefined}
        disabled={disabled}
        placeholder={clearLabel}
        value={shownText}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setText(e.target.value);
          setHighlighted(0);
          setOpen(true);
        }}
        onKeyDown={onKeyDown}
      />
      {showList && (
        <div
          ref={listRef}
          id={listboxId}
          role="listbox"
          aria-label={label}
          className="card stack scroll-region"
          onMouseDown={(e) => e.preventDefault()}
          style={{ position: "fixed", zIndex: 1100, visibility: "hidden", padding: "var(--space-1)", gap: "0.15rem" }}
        >
          {rows.map((row, index) => (
            <button
              key={row.kind === "option" ? row.option.value : row.kind === "create" ? `create:${row.name}` : "clear"}
              id={optionId(index)}
              role="option"
              type="button"
              aria-selected={highlighted === index}
              className="menu-item"
              onMouseEnter={() => setHighlighted(index)}
              onClick={() => choose(row)}
            >
              {row.kind === "option" ? row.option.label : row.kind === "clear" ? clearLabel : createLabel(row.name)}
            </button>
          ))}
        </div>
      )}
    </>
  );
  return inline ? control : <FieldShell label={label} controlId={id} help={help} hint={hint} required={required}>{control}</FieldShell>;
}
