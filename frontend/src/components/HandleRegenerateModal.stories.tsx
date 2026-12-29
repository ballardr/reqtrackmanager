import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { freshArgs } from "../testing/freshArgs";
import { buildHandlesApi, HANDLE_ORG_ID } from "../testing/handleFixtures";
import { expectSearchNarrows } from "../testing/listSearch";
import { HandleRegenerateModal } from "./HandleRegenerateModal";

const fakes = freshArgs({ api: () => buildHandlesApi() });

/** The before-and-after list for regenerating handles: manually set handles start unchecked and apply only when chosen. */
const meta: Meta<typeof HandleRegenerateModal> = {
  title: "Components/HandleRegenerateModal",
  component: HandleRegenerateModal,
  beforeEach: fakes.beforeEach,
  args: { organizationId: HANDLE_ORG_ID, onClose: fn(), onDone: fn(), ...fakes.args },
};
export default meta;

type Story = StoryObj<typeof HandleRegenerateModal>;

async function dialogOf() {
  return within(await within(document.body).findByRole("dialog"));
}

export const ManualHandlesStartUnchecked: Story = {
  play: async () => {
    const dialog = await dialogOf();
    await expect(await dialog.findByRole("checkbox", { name: "Regenerate the handle of Ann Lee" })).toBeChecked();
    await expect(dialog.getByRole("checkbox", { name: "Regenerate the handle of Bob Ray" })).not.toBeChecked();
    await expect(dialog.getByText("Manual")).toBeInTheDocument();
  },
};

export const ApplyingRegeneratesTheCheckedPeople: Story = {
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.click(await dialog.findByRole("button", { name: "Regenerate" }));
    await waitFor(() => expect(args.api!.regenerate).toHaveBeenCalledWith(HANDLE_ORG_ID, ["u-1"]));
    await waitFor(() => expect(args.onClose).toHaveBeenCalled());
    await expect(args.onDone).toHaveBeenCalled();
  },
};

export const ChoosingAManualHandleIncludesIt: Story = {
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.click(await dialog.findByRole("checkbox", { name: "Regenerate the handle of Bob Ray" }));
    await userEvent.click(dialog.getByRole("button", { name: "Regenerate" }));
    await waitFor(() => expect(args.api!.regenerate).toHaveBeenCalledWith(HANDLE_ORG_ID, expect.arrayContaining(["u-1", "u-2"])));
  },
};

export const NothingToChange: Story = {
  args: { api: buildHandlesApi({ previewRegeneration: async () => [] }) },
  play: async () => {
    const dialog = await dialogOf();
    await expect(await dialog.findByText("No handle would change.")).toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Regenerate" })).toBeDisabled();
  },
};

const MANY_PEOPLE = Array.from({ length: 14 }, (_, index) => ({
  user_id: `u-${index + 1}`, display_name: `Person ${index + 1}`, current: `person${index + 1}`, proposed: `p.${index + 1}`, manual: false,
}));

/** A search narrows what is shown and not who is chosen: a checked person outside the search is still regenerated. */
export const SearchKeepsTheChosenPeople: Story = {
  beforeEach: ({ args }) => {
    args.api = buildHandlesApi({ previewRegeneration: async () => MANY_PEOPLE });
  },
  play: async ({ args }) => {
    const dialog = await within(document.body).findByRole("dialog");
    await expectSearchNarrows(dialog, "Search by person or handle", /./, "person 14", ["Person 14"]);
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Regenerate the handle of Person 14" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Regenerate" }));
    const others = MANY_PEOPLE.slice(0, -1).map((person) => person.user_id);
    await waitFor(() => expect(args.api!.regenerate).toHaveBeenCalledWith(HANDLE_ORG_ID, others));
  },
};
