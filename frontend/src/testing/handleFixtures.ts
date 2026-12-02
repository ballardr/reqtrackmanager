/**
 * Module: testing/handleFixtures
 *
 * Builders and a fake `HandlesApi` for the handle stories: settings with the default rule, a preview of the example
 * name and two members, and a regeneration plan with one generated and one manual handle.
 */
import { fn } from "storybook/test";

import type { HandlesApi } from "../api/handles";
import type { HandlePreviewRow, HandleSettings } from "../api/types";

export const HANDLE_ORG_ID = "org-1";

export function buildHandleSettings(overrides: Partial<HandleSettings> = {}): HandleSettings {
  return {
    enabled: true, self_service: true, rule: "{family}{given:1}",
    presets: ["{family}{given:1}", "{given}.{family}", "{given:1}{family}", "{email_name}"],
    reserved: ["admin", "root"], ...overrides,
  };
}

export function buildPreviewRow(overrides: Partial<HandlePreviewRow> = {}): HandlePreviewRow {
  return { user_id: null, display_name: "Jane van Berg", current: null, proposed: "vanbergj", manual: false, ...overrides };
}

/** A rule's preview as the server answers it: the example name, then members. */
export function buildRulePreview(): HandlePreviewRow[] {
  return [
    buildPreviewRow(),
    buildPreviewRow({ user_id: "u-1", display_name: "Ann Lee", current: "leea", proposed: "leea" }),
    buildPreviewRow({ user_id: "u-2", display_name: "Bob Ray", current: "bobby", proposed: "rayb" }),
  ];
}

/** A regeneration plan: one generated handle changes, one manual handle would change if chosen. */
export function buildRegenerationPlan(): HandlePreviewRow[] {
  return [
    buildPreviewRow({ user_id: "u-1", display_name: "Ann Lee", current: "leea", proposed: "ann.lee" }),
    buildPreviewRow({ user_id: "u-2", display_name: "Bob Ray", current: "bobby", proposed: "bob.ray", manual: true }),
  ];
}

/** A fake `HandlesApi` whose methods are spies. */
export function buildHandlesApi(overrides: Partial<HandlesApi> = {}): HandlesApi {
  return {
    settings: fn(async () => buildHandleSettings()),
    saveSettings: fn(async (_org: string, enabled: boolean, selfService: boolean, rule: string) => buildHandleSettings({ enabled, self_service: selfService, rule })),
    previewRule: fn(async () => buildRulePreview()),
    memberIds: fn(async () => ["u-1", "u-2"]),
    previewRegeneration: fn(async () => buildRegenerationPlan()),
    regenerate: fn(async (_org: string, userIds: string[] | null) => userIds?.length ?? 0),
    setHandle: fn(async (_org: string, _user: string, handle: string) => handle.replace(/^@/, "").toLowerCase()),
    duplicateGroupNames: fn(async () => []),
    ...overrides,
  };
}
