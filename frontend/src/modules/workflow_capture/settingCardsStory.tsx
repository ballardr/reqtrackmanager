/**
 * Module: modules/workflow_capture/settingCardsStory
 *
 * Story support for the Workflow Settings cards, which start closed and remember their state in the person's
 * preferences: a decorator that supplies a person who has opened every card on both pages.
 */
import { withStatefulAuth, buildUser } from "../../testing/storybook-helpers";
import { settingsCardKey, type SettingsScope } from "./settingsCardKey";

const SCOPES: SettingsScope[] = ["project", "organization"];
const TITLES = ["Review", "Approval", "Workflow type", "Common step types", "Workflow types"];

/** The preferences of a person who has every Workflow Settings card open, except the `closed` titles. */
export const openCardPreferences = (closed: string[] = []) =>
  Object.fromEntries(SCOPES.flatMap((scope) => TITLES.map((title) => [`section_collapsed:${settingsCardKey(scope, title)}`, closed.includes(title)])));

/** A decorator for a story of the settings groups, with every card open. */
export const withOpenSettingCards = withStatefulAuth(buildUser({ ui_preferences: openCardPreferences() }));
