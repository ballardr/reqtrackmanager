import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { DRAFT_ARTEFACT_ID } from "../api/artefactLinks";
import { takePendingReview } from "../hooks/pendingReviews";
import { buildReview, buildReviewApi, reviewDay, REVIEW_PROJECT_ID } from "../testing/reviewFixtures";
import { ReviewField } from "./ReviewField";

/**
 * The review date of a create form. It asks about a record that does not exist yet, holds the schedule for
 * `useCommitTags` to apply once the record is saved, and shows nothing when the type has no review date or the caller
 * may not set one.
 */
const meta: Meta<typeof ReviewField> = {
  title: "Components/ReviewField",
  component: ReviewField,
  args: { projectId: REVIEW_PROJECT_ID, artefactType: "decision" },
};
export default meta;

type Story = StoryObj<typeof ReviewField>;

export const ChoosingADateForANewRecord: Story = {
  args: { api: buildReviewApi(buildReview({ review_date: null })) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    const next = reviewDay(45);
    const date = (await canvas.findByLabelText("Review date")) as HTMLInputElement;
    await userEvent.type(date, next);
    await expect(args.api!.get).toHaveBeenCalledWith({ projectId: REVIEW_PROJECT_ID }, "decision", DRAFT_ARTEFACT_ID);
    await expect(takePendingReview(REVIEW_PROJECT_ID, "decision")).toEqual({ review_date: next, reviewer: null });
  },
};

export const HiddenWhenTheCallerCannotSetTheDate: Story = {
  args: { api: buildReviewApi(buildReview({ can_edit: false })) },
  play: async ({ canvasElement, args }) => {
    await waitFor(() => expect(args.api!.get).toHaveBeenCalled());
    await expect(within(canvasElement).queryByLabelText("Review date")).not.toBeInTheDocument();
  },
};

export const HiddenForATypeWithoutAReviewDate: Story = {
  args: { api: buildReviewApi(buildReview(), {}, ["strategy"]) },
  play: async ({ canvasElement, args }) => {
    await waitFor(() => expect(args.api!.types).toHaveBeenCalled());
    await expect(within(canvasElement).queryByLabelText("Review date")).not.toBeInTheDocument();
  },
};
