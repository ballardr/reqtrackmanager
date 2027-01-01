import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, waitFor, within } from "storybook/test";

import { api } from "../../../api/client";
import { withRouter, withToast } from "../../../testing/storybook-helpers";
import { expectStressStable, stressText } from "../../../testing/stressFixtures";
import { TextStress } from "../../../testing/TextStress";
import { DecisionComparisonsCard } from "./DecisionComparisonsCard";
import { buildSupporting, PROJECT_ID } from "./fixtures";

const meta: Meta<typeof DecisionComparisonsCard> = {
  title: "Modules/Decisions/Comparisons/DecisionComparisonsCard",
  component: DecisionComparisonsCard,
  args: { projectId: PROJECT_ID, decisionId: "decision-1" },
  decorators: [withRouter("/"), withToast()],
};
export default meta;

type Story = StoryObj<typeof DecisionComparisonsCard>;

export const WhatEachRecommends: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([buildSupporting(), buildSupporting({ id: "c-2", unique_code: "CMP-002", title: "Choose a host", status: "in_progress", recommendation: null, recommended_options: [] })]);
  },
  play: async ({ canvasElement }) => {
    const table = within(await within(canvasElement).findByRole("table", { name: "Options comparisons" }));
    await expect(table.getByRole("link", { name: "Choose a message broker" })).toHaveAttribute("href", "/projects/project-1/modules/decisions/comparisons/comparison-1");
    const rows = table.getAllByRole("row").slice(1);
    await expect(rows[0]).toHaveTextContent("ConcludedManaged queueUse the managed queue.");
    await expect(rows[1]).toHaveTextContent("In progressNone");
  },
};

export const NoneLinkedNoCard: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([]);
  },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    await expect(within(canvasElement).queryByRole("region")).not.toBeInTheDocument();
  },
};

export const LongText: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async (path: string) => {
      const long = path.includes("/long/");
      return [buildSupporting({
        title: stressText(long, "Choose a broker"), unique_code: stressText(long, "CMP-001", "code"), recommendation: stressText(long, "Use it."),
        recommended_options: [{ id: "option-1", label: stressText(long, "Managed queue", "word") }],
      }), buildSupporting({ id: "c-2", title: stressText(long, "Choose a host", "word") })];
    });
  },
  render: () => <TextStress render={(long) => <DecisionComparisonsCard projectId="project-1" decisionId={long ? "long" : "short"} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table")).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
