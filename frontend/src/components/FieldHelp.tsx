/**
 * Module: components/FieldHelp
 *
 * The help affordance every non-obvious form field carries (docs/ux-style-guide.md, "Pattern: field help"): a
 * `(?)` button after the caption revealing one or two sentences as a tooltip. `FieldCaption` is the caption line
 * every shared field component renders.
 *
 * - The text is a pinnable `Tooltip` (hover or focus shows it, a click pins it, Escape or an outside press closes
 *   it), portalled to `document.body`, so opening it never moves the fields around the caption and works inside
 *   dialogs and popovers, where a popover from a popover is not allowed.
 * - The button is named "Help: {label}" by visually hidden text, not `aria-label`, so a label lookup for the field
 *   finds the field alone, and described by the tooltip text.
 * - A self-explanatory field passes `helpNotNeeded` instead (`scripts/check_field_help.py` fails on neither).
 * - A button inside a `<label>` becomes its control, so a field with help ties a sibling `<label htmlFor>` to the
 *   control (`FieldShell`), and keeps the wrapping `<label>` only for a field without help.
 */
import { CircleHelp } from "lucide-react";
import { useId } from "react";
import type { ReactNode } from "react";

import { useStrings } from "../context/TerminologyContext";
import { Tooltip } from "./Tooltip";

/** The props every shared field component takes for field help: give `help`, or `helpNotNeeded` when the field explains itself. */
export type FieldHelpProps = {
  /** One or two sentences (from `strings.help`) saying what the field is, what it affects and typical values. */
  help?: string;
  /** Opt-out for a self-explanatory field (a title, a name); never combine with `help`. */
  helpNotNeeded?: boolean;
  /**
   * Marks the field required: a `*` after the caption and `required` on the control. Mark exactly the fields the
   * form blocks on and the API rejects; an unmarked field is optional and its label never says so
   * (docs/ux-style-guide.md, "Pattern: required fields").
   */
  required?: boolean;
};

/**
 * The `*` after a required field's caption. The star is drawn by CSS (`.field-required::after`), so it is
 * not part of the caption's text (a label lookup by its text still finds the field) and assistive
 * technology never reads it: the control itself carries `required`.
 */
export function RequiredMark() {
  return <span className="field-required" aria-hidden="true" />;
}

/**
 * The `(?)` button and the text it reveals. A popover or dialog that opens starts at its first field, not at that field's help:
 * the focused button would show its tooltip, and the first Escape would close the tooltip instead of the popover.
 *
 * @param label The field's visible caption; names the button ("Help: {label}").
 * @param help The help text.
 */
export function FieldHelp({ label, help }: { label: string; help: string }) {
  const strings = useStrings();
  const textId = useId();

  return (
    <Tooltip label={help} pinnable wrap bubbleId={textId}>
      <button type="button" className="field-help__button" aria-describedby={textId} data-skip-initial-focus>
        <CircleHelp aria-hidden="true" />
        <span className="sr-only">{strings.common.fieldHelp(label)}</span>
      </button>
    </Tooltip>
  );
}

/**
 * A field's caption line: the label text, then the help button when the field has `help`, then an
 * optional control of the caller's (an `OverridePill`).
 *
 * @param label The visible caption.
 * @param help The help text, when the field has any.
 * @param extra A control beside the caption.
 * @param actions Controls at the far end of the caption line (the Markdown editor's view switch); they take no row of
 * their own, so a field that shows them only while in use never moves.
 * @param muted Renders the small bold style detail pages use for a field group's caption.
 * @param required Adds the `*` after the caption.
 */
export function FieldCaption({
  label, help, extra, actions, htmlFor, muted, required,
}: { label: string; help?: string; extra?: ReactNode; actions?: ReactNode; htmlFor?: string; muted?: boolean; required?: boolean }) {
  const mark = required ? <RequiredMark /> : null;
  const text = htmlFor ? <label htmlFor={htmlFor}>{label}{mark}</label> : <span>{label}{mark}</span>;
  const mutedText = <span className="text-muted" style={{ fontSize: "0.8rem", fontWeight: 600 }}>{label}{mark}</span>;
  if (!help && !extra && !actions) return muted ? mutedText : text;
  return (
    <span className="field-caption">
      {muted ? mutedText : text}
      {extra}
      {help && <FieldHelp label={label} help={help} />}
      {actions && <span className="field-caption__actions">{actions}</span>}
    </span>
  );
}

/**
 * The labelled block every single-control field is built on: the caption over the control, and an
 * optional hint under it.
 *
 * Without help or `extra` the whole block is one `<label>`, so clicking the caption focuses the control.
 * With either, the caption is a sibling `<label htmlFor>` (a button or pill inside the label would hijack it) and the
 * control carries `controlId`.
 *
 * @param label The visible caption.
 * @param controlId The control's `id`, always set on it so the caption can point at it.
 * @param help The help text, when the field has any.
 * @param extra A control beside the caption (an `OverridePill`).
 * @param hint Muted text under the control.
 * @param required Adds the `*` after the caption (the control carries `required` itself).
 * @param children The control.
 */
export function FieldShell({
  label, controlId, help, extra, hint, required, children,
}: {
  label: string; controlId: string; help?: string; extra?: ReactNode; hint?: ReactNode; required?: boolean;
  children: ReactNode;
}) {
  const hintNode = hint && <span className="text-muted" style={{ fontSize: "0.8rem" }}>{hint}</span>;
  if (!help && !extra) {
    return (
      <label className="stack" style={{ gap: "var(--space-1)" }}>
        <span>{label}{required && <RequiredMark />}</span>
        {children}
        {hintNode}
      </label>
    );
  }
  return (
    <div className="stack" style={{ gap: "var(--space-1)" }}>
      <FieldCaption htmlFor={controlId} label={label} extra={extra} help={help} required={required} />
      {children}
      {hintNode}
    </div>
  );
}
