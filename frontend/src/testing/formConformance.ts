/**
 * Module: testing/formConformance
 *
 * The runtime half of the forms conformance harness: reads every open dialog form in the document and returns the
 * style-guide rules a script reading source cannot see (docs/ux-style-guide.md, "Pattern: form header", "Pattern:
 * required fields", "Pattern: field width"). `.storybook/preview.tsx` runs it after every story, so each of the
 * stories that opens a `Modal` or `SidePanel` is a conformance test and a new form is covered by its own story.
 *
 * Rules (each violation names its rule in square brackets):
 * - `[header-actions]` a dialog whose body ends in a primary or destructive button has no actions in its header (`FormActions`);
 * - `[second-save]` the body holds no second primary button, no hand-written Cancel and no repeat of a header button;
 * - `[save-reachable]` the header is outside the scrolling body, the card fits the window and the header's buttons are
 *   inside it, so Save is reachable however long the form is;
 * - `[header-row]` no header button sticks out of the header;
 * - `[body-overflow]` the body never scrolls sideways, whatever the text in it;
 * - `[control-name]` every field has an accessible name;
 * - `[required-mark]` a field is marked required (`*`) exactly when its control is required, and no label says "(optional)".
 *
 * Design notes:
 * - Self-contained (no imports), so a Playwright spec can ship it with `page.evaluate`.
 * - A viewer or picker has fields and no primary button, so it is not asked for header actions. A confirmation dialog
 *   (`ConfirmDialog`, which the style guide keeps with a short footer of its own) marks its content
 *   `data-form-conformance-ok="<reason>"`, which exempts only the header-actions, second-Save and Cancel rules; its
 *   fields are still named. The title may wrap above the actions in a narrow dialog (`.dialog-header-row` wraps), so only a
 *   button cut off by the header is reported.
 * - Field width (`fieldWidths.ts`) is not run here: it is a settings-page pattern that long single-line fields in dialogs
 *   (titles, names) deliberately do not follow.
 */

/** The header buttons that leave a dialog by a name other than the close button (style guide: no Cancel in a dialog). */
const CANCEL_TEXT = /^\s*cancel\s*$/i;

/** One form dialog and what is wrong with it. */
export interface FormViolation {
  /** The dialog's accessible name. */
  dialog: string;
  /** The rule, in square brackets, then what is wrong. */
  message: string;
}

const isVisible = (el: Element): boolean => {
  const rect = el.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0 && getComputedStyle(el).visibility !== "hidden";
};

/** Whether `el` sits in a nested dialog, popover or menu inside `dialog`, which have their own rules. */
const inNestedLayer = (el: Element, dialog: Element): boolean => {
  const layer = el.closest('[role="dialog"], [role="menu"], [role="listbox"]');
  return layer !== null && layer !== dialog;
};

/** The editable single controls a person fills in (not a hidden input, a file chooser's input or a search box in a picker). */
const editableFields = (body: Element, dialog: Element): HTMLElement[] =>
  Array.from(body.querySelectorAll<HTMLElement>("input, textarea, select, [contenteditable='true']")).filter((el) => {
    if (inNestedLayer(el, dialog) || !isVisible(el)) return false;
    if (el instanceof HTMLInputElement && ["hidden", "button", "submit", "image"].includes(el.type)) return false;
    return true;
  });

/** The accessible name of a control, as far as a label, `aria-label` or `aria-labelledby` give one. */
const nameOf = (el: HTMLElement): string => {
  const aria = el.getAttribute("aria-label")?.trim();
  if (aria) return aria;
  const by = el.getAttribute("aria-labelledby");
  if (by) {
    const text = by.split(/\s+/).map((id) => document.getElementById(id)?.textContent ?? "").join(" ").trim();
    if (text) return text;
  }
  const labels = (el as HTMLInputElement).labels;
  if (labels && labels.length > 0) {
    const text = Array.from(labels).map((l) => l.textContent ?? "").join(" ").trim();
    if (text) return text;
  }
  if (el.isContentEditable) {
    const owner = el.closest("[aria-label]");
    return owner?.getAttribute("aria-label")?.trim() ?? "";
  }
  return el.getAttribute("title")?.trim() ?? "";
};

/**
 * Runs every runtime form rule against each open dialog form under `root`.
 *
 * @param root Element to search; defaults to the document body, where dialogs are portalled.
 * @returns One entry per broken rule per dialog; empty when every open form conforms or no form is open.
 */
export function formViolations(root: ParentNode = document.body): FormViolation[] {
  const found: FormViolation[] = [];
  root.querySelectorAll<HTMLElement>('.dialog-card[role="dialog"]').forEach((dialog) => {
    const name = dialog.getAttribute("aria-label") ?? "dialog";
    const header = dialog.querySelector<HTMLElement>(".dialog-header");
    const body = dialog.querySelector<HTMLElement>(".dialog-body");
    if (!header || !body) return;
    const add = (message: string) => found.push({ dialog: name, message });

    const headerButtons = Array.from(header.querySelectorAll<HTMLElement>(".dialog-header-actions button, .dialog-header-actions [role='button']")).filter(isVisible);
    const fields = editableFields(body, dialog);
    if (fields.length === 0 && headerButtons.length === 0) return;

    // A dialog whose own buttons are at the foot, with nothing in the header, is the foot row the style guide replaced.
    // A viewer or picker has fields and no primary button; a confirmation dialog states its short footer.
    const exempt = (el: Element) => el.closest("[data-form-conformance-ok]") !== null;
    const bodyButtons = Array.from(body.querySelectorAll<HTMLElement>("button")).filter(
      (button) => !inNestedLayer(button, dialog) && isVisible(button) && !exempt(button),
    );
    const footPrimary = bodyButtons.filter(
      (b) => (b.classList.contains("btn-primary") || b.classList.contains("btn-danger")) && (b.textContent ?? "").trim() !== "",
    );
    if (headerButtons.length === 0 && footPrimary.length > 0) {
      add(`[header-actions] the dialog's actions (${footPrimary.map((b) => `"${(b.textContent ?? "").trim()}"`).join(", ")}) are in its body, not its header (render FormActions, never a foot row)`);
    }

    // A form's save sits in the header; a second one in the body, or a Cancel, is a second way out.
    const primaryHeaderText = headerButtons.filter((b) => b.classList.contains("btn-primary")).map((b) => (b.textContent ?? "").trim());
    if (headerButtons.length > 0) {
      bodyButtons.forEach((button) => {
        const text = (button.textContent ?? "").trim();
        if (button.classList.contains("btn-primary") && primaryHeaderText.includes(text)) {
          add(`[second-save] "${text}" is drawn in the header and again in the body`);
        }
        if (CANCEL_TEXT.test(text)) add("[second-save] a Cancel button is drawn in a dialog that has the close button");
      });
    }

    // Save stays reachable: the header is not part of the scrolling body and the whole dialog is inside the window.
    if (header.contains(body) || body.contains(header)) {
      add("[save-reachable] the header and the scrolling body are nested, so the header scrolls away");
    }
    const bodyOverflow = getComputedStyle(body).overflowY;
    if (bodyOverflow !== "auto" && bodyOverflow !== "scroll") {
      add(`[save-reachable] the body's overflow is "${bodyOverflow}", so a long form is clipped or grows past the window`);
    }
    const card = dialog.getBoundingClientRect();
    if (card.height > window.innerHeight + 1) {
      add(`[save-reachable] the dialog is ${Math.round(card.height)}px tall in a ${window.innerHeight}px window`);
    }
    headerButtons.forEach((button) => {
      const rect = button.getBoundingClientRect();
      if (rect.top < -1 || rect.bottom > window.innerHeight + 1 || rect.left < -1 || rect.right > window.innerWidth + 1) {
        add(`[save-reachable] the header button "${(button.textContent ?? "").trim()}" is outside the window`);
      }
    });

    // The header does not clip its buttons.
    const row = header.querySelector<HTMLElement>(".dialog-header-row");
    if (row) {
      const rowBox = row.getBoundingClientRect();
      headerButtons.forEach((button) => {
        const rect = button.getBoundingClientRect();
        if (rect.right > rowBox.right + 1) add(`[header-row] the header button "${(button.textContent ?? "").trim()}" sticks out of the header`);
      });
    }

    // Long text never makes the body scroll sideways.
    if (body.scrollWidth > body.clientWidth + 1) {
      add(`[body-overflow] the body is ${body.scrollWidth}px wide in a ${body.clientWidth}px dialog`);
    }

    // Every field is named.
    fields.forEach((field) => {
      if (field instanceof HTMLInputElement && field.type === "file") return;
      if (!nameOf(field)) add(`[control-name] a ${field.tagName.toLowerCase()} has no accessible name`);
    });

    // A star and the control's required state say the same thing.
    const marked = new Set<Element>();
    body.querySelectorAll<HTMLElement>(".field-required").forEach((mark) => {
      const label = mark.closest("label");
      const control = label ? ((label as HTMLLabelElement).control ?? label.querySelector("input, textarea, select")) : null;
      if (control && /^(INPUT|SELECT|TEXTAREA)$/.test(control.tagName)) {
        marked.add(control);
        const isRequired = (control as HTMLInputElement).required || control.getAttribute("aria-required") === "true";
        if (!isRequired) add(`[required-mark] "${(label?.textContent ?? "").trim()}" shows a * but its control is not required`);
      }
    });
    fields.forEach((field) => {
      const isRequired = (field as HTMLInputElement).required || field.getAttribute("aria-required") === "true";
      if (!isRequired || marked.has(field)) return;
      const labels = (field as HTMLInputElement).labels;
      const hasMark = labels ? Array.from(labels).some((l) => l.querySelector(".field-required")) : false;
      if (!hasMark) add(`[required-mark] the required field "${nameOf(field)}" has no * after its caption`);
    });
    if (/\(\s*optional\s*\)/i.test(body.textContent ?? "")) {
      add('[required-mark] a caption says "(optional)"; an unmarked field is optional');
    }

  });
  return found;
}

/**
 * The violations as one readable message, or `""` when there are none.
 *
 * @param violations The result of `formViolations`.
 * @returns A multi-line message for a thrown error.
 */
export function formatFormViolations(violations: FormViolation[]): string {
  return violations.map((v) => `"${v.dialog}": ${v.message}`).join("\n");
}
