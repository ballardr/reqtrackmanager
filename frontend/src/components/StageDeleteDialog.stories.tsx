import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { StagePreview } from "../api/types";
import { StageDeleteDialog } from "./StageDeleteDialog";

const PREVIEW: StagePreview = {
  stage_id: "stage-1", requirements: 12, change_request_proposals: 1, component_tracks: 3, status_schedule_rows: 1, baselines: 0,
  can_delete: true, delete_blocked_reason: null,
};

const meta: Meta<typeof StageDeleteDialog> = {
  title: "Components/StageDeleteDialog",
  component: StageDeleteDialog,
  args: {
    projectId: "project-1",
    stage: { id: "stage-1", name: "Design" },
    others: [{ id: "stage-2", name: "Build" }],
    onMove: fn(async () => {}),
    onClose: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof StageDeleteDialog>;

const body = () => within(document.body);

/** The counts of what moves and what is removed are read before a replacement is chosen. */
export const StatesWhatTheDeleteDoes: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(PREVIEW);
  },
  play: async ({ args }) => {
    const dialog = within(await body().findByRole("dialog", { name: "Delete “Design”?" }));
    await expect(await dialog.findByText("12 requirements move to the stage you choose.")).toBeInTheDocument();
    await expect(dialog.getByText("1 pending change request that proposes this stage moves to the stage you choose.")).toBeInTheDocument();
    await expect(dialog.getByText("3 component tracks are removed with it.")).toBeInTheDocument();
    await expect(dialog.getByText("1 status schedule row is removed with it.")).toBeInTheDocument();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Reassign existing items to" }), "stage-2");
    await userEvent.click(dialog.getByRole("button", { name: "Confirm delete" }));
    await waitFor(() => expect(args.onMove).toHaveBeenCalledWith("stage-2"));
    await expect(api.get).toHaveBeenCalledWith("/api/v1/projects/project-1/stages/stage-1/usage");
  },
};

/** A baseline refuses the delete: the reason is shown and the delete stays unavailable. */
export const ABaselineRefusesTheDelete: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ ...PREVIEW, baselines: 2, can_delete: false, delete_blocked_reason: "A stage with a baseline cannot be deleted." });
  },
  play: async () => {
    const dialog = within(await body().findByRole("dialog", { name: "Delete “Design”?" }));
    await expect(await dialog.findByText(/A stage with a baseline cannot be deleted\./)).toBeInTheDocument();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Reassign existing items to" }), "stage-2");
    await expect(dialog.getByRole("button", { name: "Confirm delete" })).toBeDisabled();
  },
};

/** A stage nothing targets says so. */
export const AnEmptyStageSaysNothingTargetsIt: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ ...PREVIEW, requirements: 0, change_request_proposals: 0, component_tracks: 0, status_schedule_rows: 0 });
  },
  play: async () => {
    const dialog = within(await body().findByRole("dialog", { name: "Delete “Design”?" }));
    await expect(await dialog.findByText("Nothing targets this stage.")).toBeInTheDocument();
  },
};

/** A preview that cannot be read still opens the dialog and says so; the server's own checks decide the delete. */
export const AFailedReadStillOpensTheDialog: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("offline"));
  },
  play: async () => {
    const dialog = within(await body().findByRole("dialog", { name: "Delete “Design”?" }));
    await expect(await dialog.findByText("offline")).toBeInTheDocument();
  },
};
