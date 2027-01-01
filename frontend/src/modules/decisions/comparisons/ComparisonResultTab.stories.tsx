import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../../api/client";
import { withRouter, withToast } from "../../../testing/storybook-helpers";
import { ComparisonResultTab } from "./ComparisonResultTab";
import { buildComparison, buildCriteria, buildRanking, COMPARISON_ID, mockComparisonReads, PROJECT_ID } from "./fixtures";

const OWN = `/api/v1/projects/${PROJECT_ID}/modules/decisions/comparisons/${COMPARISON_ID}`;

const meta: Meta<typeof ComparisonResultTab> = {
  title: "Modules/Decisions/Comparisons/ComparisonResultTab",
  component: ComparisonResultTab,
  args: {
    projectId: PROJECT_ID, comparison: buildComparison(), criteria: buildCriteria(), editable: true, mayConfirm: true, onChanged: fn(),
    ranking: buildRanking({
      is_provisional: true, proposed_values: 2, needs_reassessment: 1, weights_changed_at: "2027-01-15T09:00:00Z", weights_changed_by_name: "Sam Lee",
    }),
  },
  decorators: [withRouter("/"), withToast()],
  beforeEach: () => {
    mockComparisonReads();
    spyOn(api, "put").mockResolvedValue({ row_version: 4, notices: [] });
    spyOn(api, "post").mockResolvedValue({ row_version: 4, notices: [], confirmed: 1, resolved: 2, remaining: 0 });
  },
};
export default meta;

type Story = StoryObj<typeof ComparisonResultTab>;

/** No option is recommended from a result that is being replaced. */
export const AResultBeingRead: Story = {
  args: { updating: true },
  play: async ({ canvasElement }) => expect(within(canvasElement).getByRole("button", { name: "Recommend options…" })).toBeDisabled(),
};

/** Each thing that weakens the result is named, with what can be done about it. */
export const WhatWeakensTheResult: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Weights changed after scoring started").closest("[role]")).toHaveTextContent("Sam Lee");
    await userEvent.click(canvas.getByRole("button", { name: "Confirm all" }));
    const question = within(await screen.findByRole("dialog", { name: "Confirm every marked value?" }));
    await userEvent.click(question.getByRole("button", { name: "Confirm all" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${OWN}/scores/confirm`, { cells: null }));
  },
};

/** Proposed values are confirmed or discarded one by one or together, as they were when the list was read. */
export const ReviewsProposedValues: Story = {
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Review" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Values proposed by AI" }));
    await userEvent.click(await dialog.findByRole("button", { name: "Confirm: Self-hosted broker under Fit with the need" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${OWN}/proposals/confirm`, { recorded_until: "2027-01-12T09:00:00Z", ids: ["proposal-1"] }));
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
    await waitFor(() => expect(dialog.getByRole("button", { name: "Discard all" })).toBeEnabled());
    await userEvent.click(dialog.getByRole("button", { name: "Discard all" }));
    await userEvent.click(within(await screen.findByRole("dialog", { name: "Discard every proposed value?" })).getByRole("button", { name: "Discard all" }));
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(`${OWN}/proposals/discard`, { recorded_until: "2027-01-12T09:00:00Z", ids: null }));
  },
};

/** An option that is not ranked first is recommended with a reason. */
export const RecommendsALowerRankedOption: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Recommend options…" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Recommend options" }));
    await userEvent.click(dialog.getByRole("button", { name: /^Recommended options/ }));
    await userEvent.click(await screen.findByRole("checkbox", { name: "Recommend Self-hosted broker" }));
    await userEvent.keyboard("{Escape}");
    await expect(dialog.getByRole("button", { name: "Save" })).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox", { name: "Reason for the recommendation" }), "Data stays on site.");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith(`${OWN}/recommended-options`, { row_version: 3, option_ids: ["option-2"], reason: "Data stays on site." }));
  },
};

/** A reader sees the same notices without the controls. */
export const ReadOnly: Story = {
  args: { editable: false, mayConfirm: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: "Recommend options…" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Confirm all" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Show" }));
    const dialog = within(await screen.findByRole("dialog"));
    await dialog.findByRole("table");
    await expect(dialog.queryByRole("button", { name: /^(Confirm|Discard)/ })).not.toBeInTheDocument();
  },
};
