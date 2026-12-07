/**
 * Module: components/LabeledSelect
 *
 * The labelled `<select className="input">` block shared by forms: one `<select>` with a leading placeholder
 * option and an optional disabled state, plus `help`/`helpNotNeeded` for the `(?)` help, `ariaLabel` when the
 * accessible name differs from the label, `hint`, `inputProps` for a stray `select` attribute and `autoWidth` for
 * a few short options, and `fixedWidth` for a select repeated down rows. Purely presentational: callers own any
 * cascading reset.
 *
 * Design decision: a select repeated down a column takes its width from the column, never from its options
 * (`autoWidth` gives each row the width of its own longest option, so the widths differ down the column). With
 * `fixedWidth` a chosen text too long for it is cut off and a `Tooltip` shows it in full, only while it is cut off
 * (`useIsSelectClipped`); the open list always shows every option in full.
 */
import { useId } from "react";
import type { ReactNode, RefObject, SelectHTMLAttributes } from "react";

import { useIsSelectClipped } from "../hooks/useIsSelectClipped";
import { FieldShell } from "./FieldHelp";
import type { FieldHelpProps } from "./FieldHelp";
import { Tooltip } from "./Tooltip";

/**
 * Gives a select a set width and a tooltip with the chosen text, shown only while the select cuts it off.
 *
 * @param text The label of the chosen option.
 * @param width A CSS length for the select (`"100%"` fills a cell whose own width is fixed).
 * @param children Draws the select, given the ref the clipping measurement needs.
 */
function FixedWidthSelect({
  text, width, children,
}: { text: string; width: string; children: (ref: RefObject<HTMLSelectElement | null>) => ReactNode }) {
  const [ref, clipped] = useIsSelectClipped(text);
  return (
    <Tooltip label={text} wrap disabled={!clipped} style={{ display: "block", width, maxWidth: "100%", minWidth: 0 }}>
      {children(ref)}
    </Tooltip>
  );
}

/** The label of the chosen option, or of the placeholder entry when none is chosen. */
function chosenLabel(options: { value: string; label: string }[], value: string, placeholder: string | null): string {
  return options.find((o) => o.value === value)?.label ?? (value === "" && placeholder !== null ? placeholder : "");
}

export function LabeledSelect({
  label,
  value,
  onChange,
  options,
  disabled,
  placeholder = "Select…",
  ariaLabel,
  hint,
  inputProps,
  help,
  required,
  autoWidth,
  fixedWidth,
}: FieldHelpProps & {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: { value: string; label: string }[];
  disabled?: boolean;
  /** Leading empty option's text; `null` omits it, for a select that
   * always has a value (e.g. a scoring-model switcher). */
  placeholder?: string | null;
  /** Overrides the label as the select's accessible name when they differ. */
  ariaLabel?: string;
  hint?: ReactNode;
  /** Sizes the select to its longest option instead of filling the row: for a select that appears once. */
  autoWidth?: boolean;
  /** A CSS length for a select repeated down rows, so each has one width whatever its options say; a chosen text
   * that does not fit is cut off with the full text in a tooltip. Takes the place of `autoWidth`. */
  fixedWidth?: string;
  inputProps?: Omit<SelectHTMLAttributes<HTMLSelectElement>, "value" | "onChange" | "className" | "aria-label" | "disabled">;
}) {
  const id = useId();
  const controlId = inputProps?.id ?? id;
  const draw = (ref?: RefObject<HTMLSelectElement | null>) => (
    <select
      {...inputProps}
      ref={ref}
      required={required}
      aria-required={required || undefined}
      id={controlId}
      className="input"
      style={autoWidth ? { width: "auto", alignSelf: "flex-start" } : undefined}
      aria-label={ariaLabel ?? label}
      disabled={disabled}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      {placeholder !== null && <option value="">{placeholder}</option>}
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
  return (
    <FieldShell label={label} controlId={controlId} help={help} hint={hint} required={required}>
      {fixedWidth ? (
        <FixedWidthSelect text={chosenLabel(options, value, placeholder)} width={fixedWidth}>{(ref) => draw(ref)}</FixedWidthSelect>
      ) : draw()}
    </FieldShell>
  );
}

export interface InlineSelectOption<V extends string = string> {
  value: V;
  label: string;
  /** Shown but not choosable (a candidate that is unavailable, with the reason in its label). */
  disabled?: boolean;
  /** Options with the same consecutive `group` render under one `<optgroup>` of that name. */
  group?: string;
}

/**
 * A select with no visible caption, for a control that sits in a row of other controls (an "add to this
 * group" picker beside its button, a column mapping inside a table cell) where the row or the cell heading
 * is the caption. The accessible name is required, so it cannot be left unnamed. A field in a form is a
 * `LabeledSelect`; a narrowing filter is a `FilterSelect`.
 *
 * @param ariaLabel The select's accessible name.
 * @param value The chosen value; `""` shows the placeholder entry.
 * @param onChange Called with the chosen value.
 * @param options The choices; typed to the enum when the options are.
 * @param disabled Whether the select is unavailable.
 * @param placeholder Leading empty option's text; `null` omits it.
 * @param maxWidth Optional width cap in pixels.
 * @param autoWidth Sizes the select to its content instead of filling the row: for a select that appears once.
 * @param fixedWidth A CSS length for a select repeated down rows (`"100%"` fills a cell of a fixed-width table
 *   column): every row has the same width whatever its options say, and a chosen text that does not fit is cut off
 *   with the full text in a tooltip. Takes the place of `autoWidth`.
 * @param className Extra classes after `input`, for a select a stylesheet positions (a grid cell, a toolbar).
 * @param inputProps Rare extra `select` attributes (`id`, `aria-describedby`, `data-*`).
 */
export function InlineSelect<V extends string = string>({
  ariaLabel,
  value,
  onChange,
  options,
  disabled,
  placeholder = "Select…",
  maxWidth,
  autoWidth,
  fixedWidth,
  className,
  inputProps,
}: {
  ariaLabel: string;
  value: V | "";
  onChange: (value: V) => void;
  options: InlineSelectOption<V>[];
  disabled?: boolean;
  placeholder?: string | null;
  maxWidth?: number;
  autoWidth?: boolean;
  fixedWidth?: string;
  className?: string;
  inputProps?: Omit<SelectHTMLAttributes<HTMLSelectElement>, "value" | "onChange" | "className" | "aria-label" | "disabled">;
}) {
  const rendered: ReactNode[] = [];
  let groupOptions: ReactNode[] = [];
  let currentGroup: string | undefined;
  const flush = () => {
    if (currentGroup !== undefined) {
      rendered.push(
        <optgroup key={`group:${currentGroup}`} label={currentGroup}>
          {groupOptions}
        </optgroup>,
      );
    }
    groupOptions = [];
  };
  for (const o of options) {
    if (o.group !== currentGroup) {
      flush();
      currentGroup = o.group;
    }
    const node = (
      <option key={o.value} value={o.value} disabled={o.disabled}>
        {o.label}
      </option>
    );
    if (currentGroup === undefined) rendered.push(node);
    else groupOptions.push(node);
  }
  flush();
  const draw = (ref?: RefObject<HTMLSelectElement | null>) => (
    <select
      {...inputProps}
      ref={ref}
      className={className ? `input ${className}` : "input"}
      style={maxWidth || autoWidth ? { maxWidth, width: autoWidth ? "auto" : undefined } : undefined}
      aria-label={ariaLabel}
      disabled={disabled}
      value={value}
      onChange={(e) => onChange(e.target.value as V)}
    >
      {placeholder !== null && <option value="">{placeholder}</option>}
      {rendered}
    </select>
  );
  if (!fixedWidth) return draw();
  return <FixedWidthSelect text={chosenLabel(options, value, placeholder)} width={fixedWidth}>{(ref) => draw(ref)}</FixedWidthSelect>;
}
