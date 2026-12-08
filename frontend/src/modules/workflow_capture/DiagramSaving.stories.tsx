import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { clickThatCloses } from "../../testing/clickThatCloses";
import { DiagramSaveControls, DiagramSaveNotices } from "./DiagramSaving";
import type { DiagramSaving } from "./useDiagramSaving";

function saving(overrides: Partial<DiagramSaving> = {}): DiagramSaving {
  return {
    autosave: false, setAutosave: fn(), status: "Unsaved changes kept in this browser", problem: false, conflict: false,
    choosing: null, closeChoice: fn(), save: fn(async () => true), discard: fn(), reload: fn(), ...overrides,
  };
}

interface Args {
  saving: DiagramSaving;
  dirty: boolean;
}

/** The saving controls and notices both diagram editors share. */
const meta: Meta<Args> = {
  title: "Modules/WorkflowCapture/DiagramSaving",
  render: ({ saving: state, dirty }) => (
    <div className="stack">
      <DiagramSaveNotices saving={state} codeOf={(code) => `ACME-${code}`} />
      <DiagramSaveControls saving={state} dirty={dirty} busy={false} />
    </div>
  ),
  args: { dirty: true },
  parameters: { a11y: { test: "error" } },
};
export default meta;

type Story = StoryObj<Args>;

export const AutoSaveOff: Story = {
  args: { saving: saving() },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Save" }));
    await expect(args.saving.save).toHaveBeenCalled();
    await userEvent.click(canvas.getByRole("button", { name: "Discard changes" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Discard your changes?" }));
    clickThatCloses(dialog.getByRole("button", { name: "Discard changes" }));
    await expect(args.saving.discard).toHaveBeenCalled();
  },
};

export const AutoSaveOn: Story = {
  args: { saving: saving({ autosave: true, status: "Saving…" }) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("button", { name: "Discard changes" })).not.toBeInTheDocument();
  },
};

export const ChangedBySomeoneElse: Story = {
  args: { saving: saving({ conflict: true, problem: true, status: "Not saved: the diagram was changed by someone else" }) },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.click(canvas.getByRole("button", { name: "Reload diagram" }));
    await expect(args.saving.reload).toHaveBeenCalled();
  },
};

export const AsksAboutLinkedSteps: Story = {
  args: { saving: saving({ choosing: ["STP-002"] }) },
  play: async ({ args }) => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Steps with links or comments" }));
    await expect(dialog.getByText(/ACME-STP-002/)).toBeInTheDocument();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Those steps" }), "delete");
    clickThatCloses(dialog.getByRole("button", { name: "Save diagram" }));
    await expect(args.saving.save).toHaveBeenCalledWith("delete");
  },
};
