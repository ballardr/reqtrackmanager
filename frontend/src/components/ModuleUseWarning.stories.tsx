import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import type { ModuleUseLoss } from "../api/types";
import { withRouter } from "../testing/storybook-helpers";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { LOSSES_SHOWN, ModuleSwitchOffDialog, ModuleUseLosses } from "./ModuleUseWarning";

const USE = { project_count: 12, kept_on_by: ["Safety critical", "Regulated"], kept_on_label: "Enforced governance profile" };

function loss(index: number, count: number | null): ModuleUseLoss {
  return {
    organization_id: `org-${index}`, organization_name: `Organisation ${index}`, module_key: "traceability",
    module_name: "Traceability & Governance", project_count: count,
  };
}

const meta: Meta<typeof ModuleSwitchOffDialog> = {
  title: "Components/ModuleUseWarning",
  component: ModuleSwitchOffDialog,
  args: { what: "Traceability & Governance", organizationId: "org-1", filterValue: "traceability", use: USE, onConfirm: fn(), onCancel: fn() },
  decorators: [withRouter("/")],
};
export default meta;

type Story = StoryObj<typeof ModuleSwitchOffDialog>;

/** What keeps the module on, how many projects use it and a link to them; nothing is listed project by project. */
export const SwitchOff: Story = {
  play: async ({ args }) => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Switch off Traceability & Governance?" }));
    await expect(dialog.getByText(/Enforced governance profiles Safety critical, Regulated/)).toBeInTheDocument();
    await expect(dialog.getByText("12 projects use it.")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Switch off" }));
    await expect(args.onConfirm).toHaveBeenCalled();
  },
};

/** A module that is only asked for, not kept on, says what asks for it and that switching it off leaves it unmet. */
export const SwitchOffRequiredModule: Story = {
  args: { use: { project_count: 3, kept_on_by: [], kept_on_label: null, required_by: ["Assurance"], required_by_label: "governance policy" } },
  play: async ({ args }) => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Switch off Traceability & Governance?" }));
    await expect(dialog.getByText(/is required in .* by the governance policy Assurance/)).toBeInTheDocument();
    await expect(dialog.queryByText(/is kept on in/)).not.toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Switch off" }));
    await expect(args.onConfirm).toHaveBeenCalled();
  },
};

/** A long list of organisations shows the first few and counts the rest. */
export const ManyOrganisations: Story = {
  render: () => <ModuleUseLosses losses={Array.from({ length: LOSSES_SHOWN + 3 }, (_, i) => loss(i, i === 0 ? 1 : null))} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByRole("listitem")).toHaveLength(LOSSES_SHOWN);
    await expect(canvas.getByText("And 3 more.")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "Show 1 project of Organisation 0 (opens in a new tab)" })).toBeInTheDocument();
  },
};

/** Long organisation names wrap inside their rows without moving the links. */
export const LongText: Story = {
  render: () => (
    <TextStress render={(long) => (
      <ModuleUseLosses
        losses={[0, 1].map((i) => ({ ...loss(i, 4), organization_name: stressText(long, `Organisation ${i}`, i === 0 ? "word" : "name") }))}
      />
    )} />
  ),
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(canvasElement.querySelectorAll("li").length).toBe(4));
    await expectStressStable(canvasElement);
  },
};

export const DarkTheme: Story = { ...SwitchOff, globals: { theme: "dark" } };
