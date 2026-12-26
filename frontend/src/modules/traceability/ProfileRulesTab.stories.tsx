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
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withToast()],
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/rules/options") ? buildRuleOptions() : [buildRule()]));
    spyOn(api, "delete").mockResolvedValue(undefined as never);
  },
};
export default meta;

type Story = StoryObj<typeof ProfileRulesTab>;
const atList = withRouter("/");

/** A profile's rule is deleted after a confirmation. */
export const DeletesAProfileRule: Story = {
  decorators: [atList],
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
  decorators: [atList],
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

/** The Export row writes the profile's rules to the policy file through the profile's own export route. */
export const ExportsTheRules: Story = {
  decorators: [atList],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Profile rules" });
    const policyFile = { format: "reqtrack-governance-policies", version: 1, profiles: [] };
    const get = spyOn(api, "get").mockResolvedValue(policyFile);
    spyOn(URL, "createObjectURL").mockReturnValue("blob:story");
    spyOn(URL, "revokeObjectURL").mockReturnValue(undefined);
    await userEvent.click(canvas.getByRole("button", { name: "List actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "Export rules" }));
    await waitFor(() => expect(get).toHaveBeenCalledWith(
      "/api/v1/orgs/org-1/modules/traceability/policy-files/export?profile_id=profile-1&kind=traceability%3Atraceability_rules",
    ));
    await expect(await within(document.body).findByText("Exported the rules to a policy file.")).toBeInTheDocument();
  },
};

/** A shortcut that asks to add a rule opens the New rule dialog once the rules have loaded. */
export const OpensTheNewRuleDialogWhenAsked: Story = {
  decorators: [withRouter("/?add=rule")],
  play: async () => {
    await expect(await within(document.body).findByRole("dialog", { name: "New rule" })).toBeInTheDocument();
  },
};
