import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, within } from "storybook/test";

import { LinkReviewNote } from "./LinkReviewNote";

const meta: Meta<typeof LinkReviewNote> = {
  title: "Components/LinkReviewNote",
  component: LinkReviewNote,
  args: { count: 2, recordId: "record-1" },
};
export default meta;

type Story = StoryObj<typeof LinkReviewNote>;

export const SaysHowManyLinksNeedReview: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("2 links point to a record that is no longer in force.")).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Review links" })).toBeInTheDocument();
  },
};

export const OneLinkReadsInTheSingular: Story = {
  args: { count: 1 },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("1 link points to a record that is no longer in force.")).toBeInTheDocument();
  },
};

export const NothingToReviewDrawsNothing: Story = {
  args: { count: 0 },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByTestId("link-review-note")).not.toBeInTheDocument();
  },
};

export const ReviewLinksMovesToTheLinksPanel: Story = {
  render: (args) => (
    <div>
      <LinkReviewNote {...args} />
      <section id="record-links-record-1" tabIndex={-1} aria-label="Links">Links panel</section>
    </div>
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Review links" }));
    await expect(canvas.getByRole("region", { name: "Links" })).toHaveFocus();
  },
};
