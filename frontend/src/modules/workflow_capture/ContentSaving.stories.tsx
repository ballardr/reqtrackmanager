import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";

import { clickThatCloses } from "../../testing/clickThatCloses";
import { isApplePlatform } from "../../utils/platform";
import { ContentSaveControls, ContentSaveNotices } from "./ContentSaving";
import type { ContentSaving } from "./useContentSaving";

function saving(overrides: Partial<ContentSaving> = {}): ContentSaving {
  return {
    autosave: false, setAutosave: fn(), status: "Unsaved changes kept in this browser", problem: false, conflict: false,
    choosing: null, closeChoice: fn(), save: fn(async () => true), discard: fn(), reload: fn(), ...overrides,
  };
}

interface Args {
  saving: ContentSaving;
  dirty: boolean;
}

/** The saving controls and notices the BPMN and Blueprint views share. */
const meta: Meta<Args> = {
  title: "Modules/WorkflowCapture/ContentSaving",
  render: ({ saving: state, dirty }) => (
    <div className="stack">
      <ContentSaveNotices saving={state} codeOf={(code) => `ACME-${code}`} />
      <ContentSaveControls saving={state} dirty={dirty} busy={false} />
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

/** The platform's Save key stores the content while there are changes, and only then. */
export const TheSaveKeyStoresTheContent: Story = {
  args: { saving: saving() },
  play: async ({ args }) => {
    await userEvent.keyboard(isApplePlatform() ? "{Meta>}s{/Meta}" : "{Control>}s{/Control}");
    await expect(args.saving.save).toHaveBeenCalledTimes(1);
  },
};

export const AutoSaveOn: Story = {
  args: { saving: saving({ autosave: true, status: "Saving…" }) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("button", { name: "Discard changes" })).not.toBeInTheDocument();
  },
};

export const ChangedBySomeoneElse: Story = {
  args: { saving: saving({ conflict: true, problem: true, status: "Not saved: the workflow was changed by someone else" }) },
  play: async ({ args, canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.click(canvas.getByRole("button", { name: "Reload workflow" }));
    await expect(args.saving.reload).toHaveBeenCalled();
  },
};

export const AsksAboutLinkedSteps: Story = {
  args: { saving: saving({ choosing: ["STP-002"] }) },
  play: async ({ args }) => {
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Steps with links or comments" }));
    await expect(dialog.getByText(/ACME-STP-002/)).toBeInTheDocument();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Those steps" }), "delete");
    clickThatCloses(dialog.getByRole("button", { name: "Save changes" }));
    await expect(args.saving.save).toHaveBeenCalledWith("delete");
  },
};
