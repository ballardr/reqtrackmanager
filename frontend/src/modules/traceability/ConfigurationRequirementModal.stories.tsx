import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { requiredCaptions } from "../../testing/requiredMarkers";
import { ConfigurationRequirementModal } from "./ConfigurationRequirementModal";
import { buildProfileConfiguration } from "./policyFixtures";

const data = buildProfileConfiguration([]);

const meta: Meta<typeof ConfigurationRequirementModal> = {
  title: "Modules/Governance/ConfigurationRequirementModal",
  component: ConfigurationRequirementModal,
  args: {
    kind: "module", initial: null, modules: data.modules, checks: data.checks, settings: data.settings, ownedByProfile: true,
    onSave: fn(), onClose: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof ConfigurationRequirementModal>;

/** A module requirement asks for the module, what happens without it and how serious that is. */
export const RequireAModule: Story = {
  play: async ({ args }) => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(requiredCaptions(document.body)).toEqual(["Module"]);
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: /Module/ }), "compliance");
    await userEvent.click(dialog.getByRole("radio", { name: "Turn on once" }));
    await userEvent.click(dialog.getByRole("button", { name: "Add" }));
    await expect(args.onSave).toHaveBeenCalledWith({ kind: "module", key: "compliance", sub_component: null, level: "required", enforcement: "apply" });
  },
};

/** A check is only reported, so it offers no choice of action. */
export const RequireACheck: Story = {
  args: { kind: "check" },
  play: async () => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(requiredCaptions(document.body)).toEqual(["Check"]);
    await expect(dialog.getAllByRole("radiogroup")).toHaveLength(1);
  },
};

/** A project's own rows offer no lock. */
export const AProjectOffersNoLock: Story = {
  args: { ownedByProfile: false },
  play: async () => {
    const dialog = within(document.body.querySelector<HTMLElement>("[role=dialog]")!);
    await expect(dialog.queryByRole("radio", { name: "Turn on and lock" })).not.toBeInTheDocument();
  },
};

/** A setting requirement asks for the setting and its value. */
export const RequireASettingValue: Story = {
  args: { kind: "setting" },
  play: async () => {
    await expect(requiredCaptions(document.body)).toEqual(["Setting"]);
  },
};

export const DarkTheme: Story = { ...RequireAModule, globals: { theme: "dark" } };
