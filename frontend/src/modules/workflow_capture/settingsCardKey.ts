/**
 * Module: modules/workflow_capture/settingsCardKey
 *
 * The key a Workflow settings card's open state is remembered under, kept apart from the card component (Fast Refresh).
 */

/** Which Workflow settings page a card is on. */
export type SettingsScope = "project" | "organization";

/**
 * @param scope The page the card is on.
 * @param title The group's heading.
 * @returns The key the card's open state is remembered under.
 */
export const settingsCardKey = (scope: SettingsScope, title: string): string =>
  `workflow-settings:${scope}:${title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
