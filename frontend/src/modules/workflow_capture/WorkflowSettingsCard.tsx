/**
 * Module: modules/workflow_capture/WorkflowSettingsCard
 *
 * One group of the Workflow settings pages (Project Administration and Organisation Administration) drawn as a card whose
 * heading closes, the shape every other settings page uses (docs/ux-style-guide.md, "Pattern: settings hierarchy").
 *
 * Responsibilities: a `CollapsibleSection` whose open or closed state is remembered per person, separately for the
 * project and the organisation page, and that starts closed unless the group is the one in most frequent use.
 *
 * Design decisions: a closed card does not draw its body, so a group's settings are read from the server only when the
 * card is opened. The remembered key is built from the page's scope and the group's title, so two groups never share one.
 * The group that lists records (`headingActions`) offers its Add control in the heading row.
 *
 * External dependencies: `CollapsibleSection`.
 */
import type { ReactNode } from "react";

import { CollapsibleSection } from "../../components/CollapsibleSection";
import { settingsCardKey, type SettingsScope } from "./settingsCardKey";

/**
 * @param scope The page the card is on.
 * @param title The group's heading, also the card's accessible name.
 * @param help Text for a `(?)` beside the heading: what the group covers and what it affects.
 * @param defaultOpen Whether the card starts open until the person chooses.
 * @param headingActions Whether the group's Add control is drawn in the heading row (`InHeading`).
 * @param children The group's controls.
 */
export function WorkflowSettingsCard({
  scope, title, help, defaultOpen = false, headingActions = false, children,
}: {
  scope: SettingsScope;
  title: string;
  help?: string;
  defaultOpen?: boolean;
  headingActions?: boolean;
  children: ReactNode;
}) {
  return (
    <CollapsibleSection
      sectionKey={settingsCardKey(scope, title)} title={title} help={help} defaultCollapsed={!defaultOpen}
      headingActions={headingActions}
    >
      {children}
    </CollapsibleSection>
  );
}
