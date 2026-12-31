import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { RequirementDueForReview } from "../api/types";
import { expectOneLine, expectTableOnPage } from "../testing/listTable";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { withRouter } from "../testing/storybook-helpers";
import { MyReviewsDuePage } from "./MyReviewsDuePage";

function reviewItem(overrides: Partial<RequirementDueForReview>): RequirementDueForReview {
  return {
    requirement_id: "req-1", project_id: "project-1", project_name: "Atlas Platform", unique_code: "AUTH-LOG-001",
    name: "Users can reset a forgotten password", review_date: "2026-03-01",
    reviewer: { type: "user", id: "user-1", label: "Alex Morgan", member_count: null, exists: true }, component_id: "component-1", component_name: "Authentication",
    ...overrides,
  };
}

const meta: Meta<typeof MyReviewsDuePage> = {
  title: "Pages/MyReviewsDuePage",
  component: MyReviewsDuePage,
  decorators: [withRouter("/my-reviews")],
};
export default meta;

type Story = StoryObj<typeof MyReviewsDuePage>;

export const DueReviews: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({
      items: [
        reviewItem({}),
        reviewItem({ requirement_id: "req-2", unique_code: "AUTH-LOG-002", name: "Session expiry", project_id: "project-2", project_name: "Beacon Mobile" }),
      ],
      total: 2,
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("AUTH-LOG-001")).toBeInTheDocument();
    await expect(canvas.getByText("Session expiry")).toBeInTheDocument();
    // Spans every project the reviewer has a role on, so each row shows
    // which one it belongs to — the project-scoped sibling page doesn't
    // need this column since it's already in that page's own URL.
    await expect(canvas.getByText("Atlas Platform")).toBeInTheDocument();
    await expect(canvas.getByText("Beacon Mobile")).toBeInTheDocument();
    await expectTableOnPage(canvasElement);
    for (const date of canvas.getAllByText("2026-03-01")) await expectOneLine(date);
  },
};

/** The list is paged, so a column heading asks the server for the order; a third click returns to the review date. */
export const AHeadingOrdersTheWholeList: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({ items: [reviewItem({})], total: 1 });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const heading = async () => canvas.findByRole("button", { name: "Name" });
    const read = "/api/v1/me/reviews/due?limit=30&offset=0";
    await heading();
    await expect(api.getPage).toHaveBeenLastCalledWith(read);
    await userEvent.click(await heading());
    await waitFor(() => expect(api.getPage).toHaveBeenLastCalledWith(`${read}&sort=name&order=asc`));
    await userEvent.click(await heading());
    await waitFor(() => expect(api.getPage).toHaveBeenLastCalledWith(`${read}&sort=name&order=desc`));
    await userEvent.click(await heading());
    await waitFor(() => expect(api.getPage).toHaveBeenLastCalledWith(read));
  },
};

/** A refused request shows what failed with Retry, not a spinner that never ends; Retry loads the first page again. */
export const FailedLoadOffersRetry: Story = {
  beforeEach: () => {
    let calls = 0;
    spyOn(api, "getPage").mockImplementation(async () => {
      calls += 1;
      if (calls === 1) throw new Error("The server is down.");
      return { items: [reviewItem({})], total: 1 };
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("alert")).toHaveTextContent("The reviews due could not be loaded.");
    await userEvent.click(canvas.getByRole("button", { name: "Retry" }));
    await expect(await canvas.findByText("AUTH-LOG-001")).toBeInTheDocument();
  },
};

export const LoadMoreAppendsTheNextPage: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({
      items: Array.from({ length: 30 }, (_, i) => reviewItem({ requirement_id: `req-${i}`, unique_code: `AUTH-LOG-${i}` })),
      total: 35,
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("button", { name: /30\/35/ })).toBeInTheDocument();
  },
};

export const NoDueReviews: Story = {
  beforeEach: () => {
    spyOn(api, "getPage").mockResolvedValue({ items: [], total: 0 });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Nothing due for review.")).toBeInTheDocument();
  },
};

export const LightTheme: Story = { ...DueReviews, globals: { theme: "light" } };
export const DarkTheme: Story = { ...DueReviews, globals: { theme: "dark" } };

/** Long names, components and reviewers leave the table's shape unchanged. */
export const LongText: Story = {
  beforeEach: () => {
    let reads = 0;
    spyOn(api, "getPage").mockImplementation(async () => {
      const long = reads++ > 0;
      const item = reviewItem({});
      return { items: [{ ...item, name: stressText(long, item.name), project_name: stressText(long, item.project_name ?? "") }], total: 1 };
    });
  },
  render: () => <TextStress width={1100} render={() => <MyReviewsDuePage />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table")).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
