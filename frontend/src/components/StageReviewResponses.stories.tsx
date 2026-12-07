import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import { buildStage, buildUser, withAuth, withToast } from "../testing/storybook-helpers";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { StageReviewResponses } from "./StageReviewResponses";

const IN_REVIEW = buildStage({
  id: "s1", name: "Design", phase_id: "phase-review", phase_name: "Review", phase_kind: "review",
  review_deadline: "2030-01-15T09:00:00Z", can_respond_review: true,
});

/** The stage reviews a stakeholder may respond to, with the deadline and the two responses. */
const meta: Meta<typeof StageReviewResponses> = {
  title: "Components/StageReviewResponses",
  component: StageReviewResponses,
  decorators: [withToast(), withAuth(buildUser())],
  args: { projectId: "project-1", stages: [IN_REVIEW], onResponded: fn() },
};
export default meta;

type Story = StoryObj<typeof StageReviewResponses>;

/** Approving posts the response, confirms it and asks the page to reload. */
export const ApprovingRecordsTheResponse: Story = {
  beforeEach: () => { spyOn(api, "post").mockResolvedValue({}); },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/Respond by/)).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/v1/projects/project-1/stages/s1/review-response", { response: "approved" }));
    await waitFor(() => expect(args.onResponded).toHaveBeenCalled());
  },
};

/** Rejecting posts the other response. */
export const RejectingRecordsTheResponse: Story = {
  beforeEach: () => { spyOn(api, "post").mockResolvedValue({}); },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/api/v1/projects/project-1/stages/s1/review-response", { response: "rejected" }));
  },
};

/** A stage the caller may not respond to, or one with no deadline, is not listed; with none, nothing is drawn. */
export const NothingToRespondTo: Story = {
  args: {
    stages: [
      buildStage({ id: "s2", name: "Build", phase_kind: "review", review_deadline: "2030-01-15T09:00:00Z", can_respond_review: false }),
      buildStage({ id: "s3", name: "Test", phase_kind: "review", review_deadline: null, can_respond_review: true }),
    ],
  },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  },
};

/** Long stage names stay in their row and keep the buttons on it. */
export const LongText: Story = {
  render: (args) => (
    <TextStress render={(long) => (
      <StageReviewResponses
        {...args}
        stages={[1, 2, 3].map((n) => ({ ...IN_REVIEW, id: `s${n}`, name: stressText(long, `Stage ${n}`) }))}
      />
    )} />
  ),
  play: async ({ canvasElement }) => { await expectStressStable(canvasElement); },
};
