import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../../api/client";
import { withToast } from "../../../testing/storybook-helpers";
import { ConcludeComparisonDialog } from "./ConcludeComparisonDialog";
import { buildCheck, buildComparison, ENFORCED_GAPS, buildRanking, mockComparisonReads, PROJECT_ID } from "./fixtures";

const meta: Meta<typeof ConcludeComparisonDialog> = {
  title: "Modules/Decisions/Comparisons/ConcludeComparisonDialog",
  component: ConcludeComparisonDialog,
  args: { projectId: PROJECT_ID, comparison: buildComparison(), onConclude: fn(), onApplied: fn(), onCancel: fn() },
  decorators: [withToast()],
};
export default meta;

type Story = StoryObj<typeof ConcludeComparisonDialog>;

/** The highest ranked option needs no reason; a lower one does, and the reason is required. */
export const ALowerRankedOptionNeedsAReason: Story = {
  beforeEach: () => mockComparisonReads({ check: buildCheck({ warnings: [{ kind: "no_evidence", count: 2, text: "2 scores have no evidence." }] }) }),
  play: async ({ args }) => {
    const dialog = within(await screen.findByRole("dialog", { name: "Conclude CMP-001" }));
    await expect(await dialog.findByRole("status", { name: "Conclusion warnings" })).toHaveTextContent("2 scores have no evidence.");
    await userEvent.click(dialog.getByRole("button", { name: /^Recommended options/ }));
    await userEvent.click(await screen.findByRole("checkbox", { name: "Recommend Managed queue" }));
    await expect(dialog.queryByRole("textbox", { name: "Reason for the recommendation" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: "Recommend Managed queue" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Recommend Self-hosted broker" }));
    await userEvent.keyboard("{Escape}");
    await expect(dialog.getByRole("button", { name: "Conclude" })).toBeDisabled();
    await userEvent.type(dialog.getByRole("textbox", { name: "Reason for the recommendation" }), "Data stays on site.");
    await userEvent.click(dialog.getByRole("button", { name: "Conclude" }));
    await expect(args.onConclude).toHaveBeenCalledWith({
      recommended_option_ids: ["option-2"], recommendation_reason: "Data stays on site.", summary: null, recommendation: null,
    });
  },
};

export const SealedScoresCannotBeConcluded: Story = {
  beforeEach: () => mockComparisonReads({ check: buildCheck({ scores_withheld: true }), ranking: buildRanking({ scores_withheld: true, options: [] }) }),
  play: async () => {
    const dialog = within(await screen.findByRole("dialog"));
    await expect(await dialog.findByText(/A moderator opens them before/)).toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Conclude" })).toBeDisabled();
  },
};

export const RefusedByTheServer: Story = {
  args: { error: "The comparison was changed meanwhile." },
  beforeEach: () => mockComparisonReads(),
  play: async () => expect(await screen.findByText("The comparison was changed meanwhile.")).toBeInTheDocument(),
};

/** A failed read offers to try again and never an unusable form. */
export const LoadFailureIsRetried: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("The server is unavailable."));
  },
  play: async () => {
    const dialog = within(await screen.findByRole("dialog"));
    const retry = await dialog.findByRole("button", { name: "Retry" });
    mockComparisonReads();
    await userEvent.click(retry);
    await expect(await dialog.findByRole("button", { name: /^Recommended options/ })).toBeInTheDocument();
  },
};

/** The dialog names what the type enforces and applies it; only then is the comparison concluded. */
export const EnforcedCriteriaComeFirst: Story = {
  beforeEach: () => {
    mockComparisonReads({ check: buildCheck({ enforced_gaps: ENFORCED_GAPS }) });
    spyOn(api, "post").mockResolvedValue({ row_version: 4, notices: [], criteria_added: 2, criteria_changed: 0 });
  },
  play: async ({ args }) => {
    const dialog = within(await screen.findByRole("dialog"));
    await expect(await dialog.findByText(/"Data location" \(Pass or Fail, mandatory\) is missing/)).toBeInTheDocument();
    await expect(dialog.getByRole("button", { name: "Conclude" })).toBeDisabled();
    await userEvent.click(dialog.getByRole("button", { name: "Apply enforced criteria" }));
    await waitFor(() => expect(args.onApplied).toHaveBeenCalled());
  },
};
