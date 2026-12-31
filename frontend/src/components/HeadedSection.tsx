/**
 * Module: components/HeadedSection
 *
 * One headed group of related settings or content inside a card, a tab or a dialog (docs/ux-style-guide.md,
 * "Pattern: headed settings group"): a title row, then the group's body. Consecutive groups are separated by a
 * rule, so a reader sees which fields belong together and what one Save covers.
 *
 * Responsibilities: draw the heading (an `h3`, one step below the page's card title; `h4` when nested), the optional `(?)` help
 * beside it, the optional badge or pill that says where the group's value comes from, the group's actions on the
 * right of the heading row and the body beneath. The region is named by its heading.
 *
 * Design decisions: arrangement only. It holds no state and does not know what a group saves; a group with a Save
 * puts its `SettingsForm` in the body, which draws its Save at the end of the heading row (`SaveSlotProvider`), and the
 * one primary action of a group that adds records is passed as `actions`, or drawn in the heading row by the table that owns
 * it (`HeadingToolbar`, `HeadingActionsProvider`). The heading wraps its actions below it on a narrow screen, so nothing is cut off on a phone.
 */
import { useId, useState, type ReactNode } from "react";

import { FieldHelp, RequiredMark } from "./FieldHelp";
import { HeadingActionsProvider, SaveSlotProvider } from "./headingActions";

/**
 * @param title The group's name; also the accessible name of the region.
 * @param context Words after the title that only a screen reader hears, telling apart groups a page repeats ("of Outline").
 * @param help Text for a `(?)` beside the title (what the group covers and what it affects).
 * @param titleExtra A badge or override pill drawn beside the title (where the group's value comes from).
 * @param actions Controls on the right of the heading row: the group's Add button or its actions menu.
 * @param required Marks the group with the `*` of a required field (a group the form blocks on until it has content).
 * @param level The heading level: 3 for a group of a card or tab, 4 for a group inside another group.
 * @param children The group's fields, table or text.
 */
export function HeadedSection({
  title, context, help, titleExtra, actions, required = false, level = 3, children,
}: {
  title: string;
  context?: string;
  help?: string;
  titleExtra?: ReactNode;
  actions?: ReactNode;
  required?: boolean;
  level?: 3 | 4;
  children: ReactNode;
}) {
  const headingId = useId();
  const [saveSlot, setSaveSlot] = useState<HTMLElement | null>(null);
  const [toolbar, setToolbar] = useState<HTMLElement | null>(null);
  const Heading = level === 3 ? "h3" : "h4";
  return (
    <section className="headed-section" aria-labelledby={headingId}>
      <div className="headed-section__head">
        <div className="headed-section__title">
          <Heading id={headingId}>{title}{context && <span className="sr-only"> {context}</span>}{required && <RequiredMark />}</Heading>
          {help && <FieldHelp label={title} help={help} />}
          {titleExtra}
        </div>
        <div className="headed-section__actions">
          {actions}
          <span ref={setToolbar} className="row save-slot" />
          <span ref={setSaveSlot} className="save-slot" />
        </div>
      </div>
      <div className="stack headed-section__body">
        <SaveSlotProvider target={saveSlot}>
          <HeadingActionsProvider target={toolbar}>{children}</HeadingActionsProvider>
        </SaveSlotProvider>
      </div>
    </section>
  );
}
