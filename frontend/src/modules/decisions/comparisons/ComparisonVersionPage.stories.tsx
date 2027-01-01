import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, within } from "storybook/test";

import { api } from "../../../api/client";
import { buildUser, withAuth, withRouter, withToast } from "../../../testing/storybook-helpers";
import { ComparisonVersionPage } from "./ComparisonVersionPage";
import { buildVersion, mockComparisonReads, RETURNED } from "./fixtures";

const meta: Meta<typeof ComparisonVersionPage> = {
  title: "Modules/Decisions/Comparisons/ComparisonVersionPage",
  component: ComparisonVersionPage,
  decorators: [
    withAuth(buildUser({ id: "user-1" })),
    withRouter(
      "/projects/project-1/modules/decisions/comparisons/comparison-1/versions/1",
      "/projects/:projectId/modules/decisions/comparisons/:comparisonId/versions/:versionNumber",
    ),
    withToast(),
  ],
};
export default meta;

type Story = StoryObj<typeof ComparisonVersionPage>;

/** An earlier version says who ended it and why, and keeps its own result. */
export const AnEarlierVersion: Story = {
  beforeEach: () => mockComparisonReads({ version: buildVersion(RETURNED) }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("heading", { level: 1 })).toHaveTextContent("Choose a message broker");
    await expect(canvas.getByText("Version 1")).toBeInTheDocument();
    const notice = canvas.getByRole("note", { name: "Earlier version" });
    await expect(notice).toHaveTextContent("Returned to work on");
    await expect(notice).toHaveTextContent("by Sam Lee. The operation cost is out of date.");
    await expect(canvas.getByRole("table", { name: "Options by rank" })).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: "quote.pdf" })).toBeInTheDocument();
    await expect(canvas.getByText("draft.pdf (no longer attached)")).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /Comparison$/ })).toHaveAttribute("href", expect.stringMatching(/comparisons\/comparison-1$/));
  },
};

export const ThePresentVersion: Story = {
  beforeEach: () => mockComparisonReads({ version: buildVersion({ warnings: [{ kind: "no_evidence", count: 1, text: "1 score has no evidence." }] }) }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("1 score has no evidence.")).toBeInTheDocument();
    await expect(canvas.queryByRole("note", { name: "Earlier version" })).not.toBeInTheDocument();
  },
};

export const NotFound: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("Version not found."));
  },
  play: async ({ canvasElement }) => expect(await within(canvasElement).findByText("Version not found.")).toBeInTheDocument(),
};
