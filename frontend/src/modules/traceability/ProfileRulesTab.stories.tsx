import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { ProfileRulesTab } from "./ProfileRulesTab";
import { buildRule, buildRuleOptions } from "./ruleFixtures";

const meta: Meta<typeof ProfileRulesTab> = {
  title: "Modules/Traceability/ProfileRulesTab",
  component: ProfileRulesTab,
  args: { orgId: "org-1", profileId: "profile-1" },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/"), withToast()],
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/rules/options") ? buildRuleOptions() : [buildRule()]));
    spyOn(api, "delete").mockResolvedValue(undefined as never);
  },
};
export default meta;

type Story = StoryObj<typeof ProfileRulesTab>;

/** A profile's rule is deleted after a confirmation. */
export const DeletesAProfileRule: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Profile rules" });
    await userEvent.click(canvas.getByRole("button", { name: "Actions for Project requirements derive from stakeholders" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Delete rule" }));
    await userEvent.click(await within(document.body).findByRole("button", { name: "Delete" }));
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith("/api/v1/orgs/org-1/modules/traceability/profiles/profile-1/rules/rule-1"));
    await expect(canvas.getByRole("button", { name: "New rule" })).toBeInTheDocument();
  },
};

/** A template opens in the full editor, and nothing is saved before the editor's own Create. */
export const StartsARuleFromATemplate: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const page = within(document.body);
    await userEvent.click(await canvas.findByRole("button", { name: "More ways to add a rule" }));
    await userEvent.click(await page.findByRole("menuitem", { name: "New rule from template" }));
    const chooser = within(await page.findByRole("dialog", { name: "New rule from template" }));
    await userEvent.selectOptions(chooser.getByRole("combobox", { name: "Template" }), "verifying_action");
    await userEvent.click(chooser.getByRole("button", { name: "Continue" }));
    const editor = within(await page.findByRole("dialog", { name: "New rule" }));
    await expect(editor.getByRole("textbox", { name: "Name" })).toHaveValue("Requirement has a verifying action");
  },
};
