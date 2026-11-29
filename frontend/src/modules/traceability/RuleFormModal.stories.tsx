import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { requiredCaptions } from "../../testing/requiredMarkers";
import { buildRule, buildRuleOptions } from "./ruleFixtures";
import { RuleFormModal } from "./RuleFormModal";

const meta: Meta<typeof RuleFormModal> = {
  title: "Modules/Traceability/RuleFormModal",
  component: RuleFormModal,
  args: {
    options: buildRuleOptions(), onClose: fn(), onSave: fn(async () => undefined),
    onPreset: fn(async () => ({ requires: buildRule().requires })),
  },
};
export default meta;

type Story = StoryObj<typeof RuleFormModal>;

/** A preset builds the requirement, which is then saved with the rule. */
export const BuildsFromAPreset: Story = {
  play: async ({ args }) => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(dialog.getByRole("button", { name: "Create" })).toBeDisabled();
    await expect(requiredCaptions(document.body)).toEqual(expect.arrayContaining(["Name", "Level", "Record type", "Requires"]));
    await userEvent.type(dialog.getByRole("textbox", { name: "Name" }), "Verified");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Record type" }), "requirement");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Start from" }), "type");
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Linked record type" }), "requirement_action|");
    // An action links to the record it verifies, so its preset reads links into the record.
    await expect(dialog.getByRole("combobox", { name: "Link direction" })).toHaveValue("incoming");
    await userEvent.click(dialog.getByRole("button", { name: "Use this preset" }));
    await waitFor(() => expect(dialog.getByRole("button", { name: "Create" })).toBeEnabled());
    await userEvent.click(dialog.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(expect.objectContaining({
      name: "Verified", applies_when: null, requires: { ...buildRule().requires, direction: "incoming" },
    })));
  },
};

/** Editing starts from the stored rule and offers no preset. */
export const EditsAStoredRule: Story = {
  args: { initial: buildRule() },
  play: async () => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(dialog.getByRole("textbox", { name: "Name" })).toHaveValue("Project requirements derive from stakeholders");
    await expect(dialog.queryByRole("combobox", { name: "Start from" })).not.toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Save" })).toBeEnabled();
  },
};

/** A refusal keeps the dialog open with the server's reason. */
export const ShowsWhyTheRuleIsRefused: Story = {
  args: { initial: buildRule(), onSave: fn(async () => { throw new Error("A rule with this name already exists."); }) },
  play: async () => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(await dialog.findByText("A rule with this name already exists.")).toBeInTheDocument();
  },
};
