import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { requiredCaptions } from "../../testing/requiredMarkers";
import { MatrixFormModal } from "./MatrixFormModal";
import { buildMatrix, buildMatrixOptions } from "./ruleFixtures";

const meta: Meta<typeof MatrixFormModal> = {
  title: "Modules/Traceability/MatrixFormModal",
  component: MatrixFormModal,
  args: { options: buildMatrixOptions(), title: "New matrix", onClose: fn(), onSave: fn(async () => undefined) },
};
export default meta;

type Story = StoryObj<typeof MatrixFormModal>;

const dialog = () => within(document.body.querySelector<HTMLElement>("[role=dialog]")!);

/** A saved matrix needs a name, a first column and a record type in each further column. */
export const CreatesAMatrix: Story = {
  args: { initial: { definition: buildMatrix().definition } },
  play: async ({ args }) => {
    await expect(requiredCaptions(document.body)).toEqual(expect.arrayContaining(["Name", "First column", "Record types"]));
    await expect(dialog().getByRole("button", { name: "Create" })).toBeDisabled();
    await userEvent.type(dialog().getByRole("textbox", { name: "Name" }), "Verification");
    await userEvent.click(dialog().getByRole("button", { name: "Add column" }));
    await expect(dialog().getByRole("button", { name: "Remove Column 3" })).toBeInTheDocument();
    await userEvent.click(dialog().getByRole("button", { name: "Remove Column 3" }));
    await userEvent.click(dialog().getByRole("button", { name: "Create" }));
    await waitFor(() => expect(args.onSave).toHaveBeenCalledWith(expect.objectContaining({ name: "Verification" })));
  },
};

/** An unsaved matrix asks for no name. */
export const AdHoc: Story = {
  args: { adHoc: true, title: "Unsaved matrix", initial: { definition: buildMatrix().definition } },
  play: async () => {
    await expect(dialog().queryByRole("textbox", { name: "Name" })).not.toBeInTheDocument();
    await expect(dialog().getByRole("button", { name: "Generate" })).toBeEnabled();
  },
};
