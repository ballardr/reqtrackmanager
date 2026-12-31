import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildPart, buildParts } from "../testing/lifecyclePartsFixtures";
import { ApproveWithPartsDialog } from "./ApproveWithPartsDialog";

const meta: Meta<typeof ApproveWithPartsDialog> = {
  title: "Components/ApproveWithPartsDialog",
  component: ApproveWithPartsDialog,
  args: { recordLabel: "Diagram", parts: buildParts(), onApprove: fn(async () => null), onClose: fn() },
};
export default meta;

type Story = StoryObj<typeof ApproveWithPartsDialog>;

const dialogOf = async () => within(await within(document.body).findByRole("dialog", { name: "Approve this diagram" }));

/** One confirmation names every part and what each moves to, and says the action is all or nothing. */
export const ListsThePartsOnce: Story = {
  play: async () => {
    const dialog = await dialogOf();
    await expect(dialog.getByText(/is made of 3 parts that are not yet approved/)).toBeInTheDocument();
    await expect(dialog.getByText("ELM-002")).toBeInTheDocument();
    await expect(dialog.getByText("Also used by DGM-002")).toBeInTheDocument();
  },
};

/** Approve with parts sends the choice to approve everything and closes the dialog. */
export const ApprovesWithTheParts: Story = {
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.click(dialog.getByRole("button", { name: "Approve with 3 parts" }));
    await waitFor(() => expect(args.onApprove).toHaveBeenCalledWith(true));
    await waitFor(() => expect(args.onClose).toHaveBeenCalled());
  },
};

/** Approve the record only leaves the parts as they are. */
export const ApprovesTheRecordOnly: Story = {
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.click(dialog.getByRole("button", { name: "Approve diagram only" }));
    await waitFor(() => expect(args.onApprove).toHaveBeenCalledWith(false));
  },
};

/** A refusal names the part and keeps the dialog open for another choice. */
export const RefusalStaysInTheDialog: Story = {
  args: { onApprove: fn(async () => "ELM-001 Gateway cannot be approved with the record: The element is locked.") },
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await userEvent.click(dialog.getByRole("button", { name: "Approve with 3 parts" }));
    await expect(await dialog.findByText(/ELM-001 Gateway cannot be approved with the record/)).toBeInTheDocument();
    await expect(args.onClose).not.toHaveBeenCalled();
  },
};

/** A part the caller may not move makes approving with parts unavailable and shows why; the record alone can still be approved. */
export const BlockedPartDisablesTheCascade: Story = {
  args: { parts: [buildPart({ blocked: "Only an Architect (or admin/manager) may do this." })] },
  play: async ({ args }) => {
    const dialog = await dialogOf();
    await expect(dialog.getByRole("button", { name: "Approve with 1 part" })).toBeDisabled();
    await expect(dialog.getByRole("alert")).toHaveTextContent("Only an Architect");
    await userEvent.click(dialog.getByRole("button", { name: "Approve diagram only" }));
    await waitFor(() => expect(args.onApprove).toHaveBeenCalledWith(false));
  },
};
