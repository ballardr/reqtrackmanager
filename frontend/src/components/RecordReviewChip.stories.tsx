import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildReview, buildReviewApi, reviewDay, REVIEW_ORGANIZATION_ID, REVIEW_PROJECT_ID } from "../testing/reviewFixtures";
import { RecordReviewControl } from "./RecordReviewChip";

/**
 * A record's review date in its header row: the chip with the date, an Overdue badge once it has passed, buttons to
 * record a review and to change the schedule for someone who may, and an "Add review date" button for a record with none.
 * It draws nothing for a type without a review date and for a viewer who cannot add one.
 */
const meta: Meta<typeof RecordReviewControl> = {
  title: "Components/RecordReviewChip",
  component: RecordReviewControl,
  args: { scope: { projectId: REVIEW_PROJECT_ID }, artefactType: "decision", artefactId: "record-1" },
};
export default meta;

type Story = StoryObj<typeof RecordReviewControl>;

export const DueLater: Story = {
  args: { api: buildReviewApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/^Review due /)).toBeInTheDocument();
    await expect(canvas.queryByText("Overdue")).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Record review" })).toBeInTheDocument();
  },
};

export const Overdue: Story = {
  args: { api: buildReviewApi(buildReview({ review_date: reviewDay(-3), overdue: true })) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("Overdue")).toBeInTheDocument();
  },
};

export const ChangingTheDate: Story = {
  args: { api: buildReviewApi() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Change the review date" }));
    const dialog = within(await within(document.body).findByRole("dialog"));
    const next = reviewDay(60);
    const date = dialog.getByLabelText("Review date") as HTMLInputElement;
    await userEvent.clear(date);
    await userEvent.type(date, next);
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(args.api!.set).toHaveBeenCalledWith(
      { projectId: REVIEW_PROJECT_ID }, "decision", "record-1", expect.objectContaining({ review_date: next }),
    ));
  },
};

export const RecordingAReview: Story = {
  args: { api: buildReviewApi(), onChanged: fn() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Record review" }));
    const dialog = within(await within(document.body).findByRole("dialog"));
    await userEvent.type(dialog.getByLabelText("Review note"), "Still valid.");
    await userEvent.click(dialog.getByRole("button", { name: "Record review" }));
    await waitFor(() => expect(args.api!.record).toHaveBeenCalledWith(
      { projectId: REVIEW_PROJECT_ID }, "decision", "record-1", expect.objectContaining({ note: "Still valid." }),
    ));
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
  },
};

export const NoDateYet: Story = {
  args: { api: buildReviewApi(buildReview({ review_date: null })) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("button", { name: "Add review date" })).toBeInTheDocument();
  },
};

export const OrganisationRecord: Story = {
  args: { scope: { organizationId: REVIEW_ORGANIZATION_ID }, artefactType: "strategy", api: buildReviewApi() },
  play: async ({ canvasElement, args }) => {
    await expect(await within(canvasElement).findByText(/^Review due /)).toBeInTheDocument();
    await expect(args.api!.get).toHaveBeenCalledWith({ organizationId: REVIEW_ORGANIZATION_ID }, "strategy", "record-1");
  },
};

export const ReadOnlyWithADate: Story = {
  args: { api: buildReviewApi(buildReview({ can_edit: false, can_record: false })) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/^Review due /)).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Record review" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Change the review date" })).not.toBeInTheDocument();
  },
};

export const HiddenWithNoDateForAViewerWhoCannotAddOne: Story = {
  args: { api: buildReviewApi(buildReview({ review_date: null, can_edit: false, can_record: false })) },
  play: async ({ canvasElement, args }) => {
    await waitFor(() => expect(args.api!.get).toHaveBeenCalled());
    await expect(canvasElement.querySelector("button")).toBeNull();
  },
};

export const HiddenForATypeWithoutAReviewDate: Story = {
  args: { api: buildReviewApi(buildReview(), {}, ["strategy"]) },
  play: async ({ canvasElement, args }) => {
    await waitFor(() => expect(args.api!.types).toHaveBeenCalled());
    await expect(args.api!.get).not.toHaveBeenCalled();
    await expect(canvasElement.querySelector("button")).toBeNull();
  },
};
