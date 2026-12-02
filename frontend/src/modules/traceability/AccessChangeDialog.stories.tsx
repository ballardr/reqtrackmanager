import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { AccessChangeDialog } from "./AccessChangeDialog";
import type { ProjectAccessChange } from "./types";

const role = (group: string, label: string) => ({ group_name: group, role_label: label, source_name: "Regulated" });

const CHANGES: ProjectAccessChange[] = [
  {
    project_id: "proj-1", project_name: "HBR Harbour crossing", created_groups: ["Safety team"],
    added: [role("Safety team", "Stakeholder")], removed: [role("Assurance", "Member")], kept: [],
  },
  { project_id: "proj-2", project_name: "SIG Signalling upgrade", created_groups: [], added: [], removed: [], kept: [role("Leads", "Project Manager")] },
];

const meta: Meta<typeof AccessChangeDialog> = {
  title: "Modules/Governance/AccessChangeDialog",
  component: AccessChangeDialog,
  args: { changes: CHANGES, onConfirm: fn(), onCancel: fn() },
};
export default meta;

type Story = StoryObj<typeof AccessChangeDialog>;

/** Every affected project lists what each group gains, loses or keeps; the change is applied only on confirmation. */
export const ListsTheChanges: Story = {
  play: async ({ args }) => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Project access changes" }));
    await expect(dialog.getByText("This change alters who has access in 2 projects.")).toBeInTheDocument();
    await expect(dialog.getByText("New project group: Safety team")).toBeInTheDocument();
    await expect(dialog.getByText("Safety team gains Stakeholder")).toBeInTheDocument();
    await expect(dialog.getByText("Assurance loses Member")).toBeInTheDocument();
    await expect(dialog.getByText("Leads keeps Project Manager, so the project keeps a project manager")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Apply change" }));
    await expect(args.onConfirm).toHaveBeenCalled();
  },
};

/** Closing the dialog leaves everything as it is. */
export const ClosingDeclines: Story = {
  play: async ({ args }) => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Project access changes" }));
    await userEvent.click(dialog.getByRole("button", { name: "Close" }));
    await expect(args.onCancel).toHaveBeenCalled();
    await expect(args.onConfirm).not.toHaveBeenCalled();
  },
};

/** Long project and group names wrap inside the list. */
export const LongText: Story = {
  render: () => (
    <TextStress
      render={(long) => (
        <ul aria-label="Affected projects" style={{ margin: 0 }}>
          <li data-stress-row style={{ minWidth: 0, overflowWrap: "anywhere" }}>{stressText(long, "Harbour crossing")}</li>
        </ul>
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
