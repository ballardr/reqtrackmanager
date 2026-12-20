import type { Meta, StoryObj } from "@storybook/react-vite";
import { MemoryRouter } from "react-router-dom";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { LinkedRequirement, RequirementAction } from "../api/types";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { buildRequirementAction, withToast } from "../testing/storybook-helpers";
import { TextStress } from "../testing/TextStress";
import { ActionResultsCard } from "./ActionResultsCard";

const REQUIREMENTS: LinkedRequirement[] = [
  { id: "r1", unique_code: "REQ-001", name: "Boot within three seconds" },
  { id: "r2", unique_code: "REQ-002", name: "Show the status light" },
];

const RESULTS_ONE = [{ requirement_id: "r1", result: "passed" as const, note: "Measured on target", recorded_by: null, recorded_at: "2026-12-01T00:00:00Z" }];

const meta: Meta<typeof ActionResultsCard> = {
  title: "Components/ActionResultsCard",
  component: ActionResultsCard,
  decorators: [withToast(), (Story) => <MemoryRouter><div style={{ maxWidth: 760 }}><Story /></div></MemoryRouter>],
  args: {
    projectId: "project-1", onChanged: () => undefined,
    action: buildRequirementAction({ id: "a1", results: RESULTS_ONE, result_summary: { uses: 2, recorded: 1, passed: 1, failed: 0 } }),
  },
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue(REQUIREMENTS);
  },
};
export default meta;

type Story = StoryObj<typeof ActionResultsCard>;

/** One row for each requirement the action serves, with the result recorded for it and the rest not recorded. */
export const ResultPerRequirement: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByText(/Boot within three seconds/);
    await expect(canvas.getByLabelText(/Result for REQ-001/)).toHaveValue("passed");
    await expect(canvas.getByLabelText(/Result for REQ-002/)).toHaveValue("none");
    await expect(canvas.getByLabelText(/Result note for REQ-002/)).toBeDisabled();
  },
};

/** Choosing a result records it for that requirement only. */
export const RecordingAResult: Story = {
  play: async ({ canvasElement }) => {
    const updated: RequirementAction = buildRequirementAction({ id: "a1", results: RESULTS_ONE });
    const put = spyOn(api, "put").mockResolvedValue(updated);
    const canvas = within(canvasElement);
    await userEvent.selectOptions(await canvas.findByLabelText(/Result for REQ-002/), "failed");
    await waitFor(() => expect(put).toHaveBeenCalledWith(
      "/api/v1/projects/project-1/actions/a1/results", { requirement_id: "r2", result: "failed", note: null },
    ));
  },
};

/** Choosing Not recorded clears the result of that requirement. */
export const ClearingAResult: Story = {
  play: async ({ canvasElement }) => {
    const remove = spyOn(api, "delete").mockResolvedValue(buildRequirementAction({ id: "a1", results: [] }));
    const canvas = within(canvasElement);
    await userEvent.selectOptions(await canvas.findByLabelText(/Result for REQ-001/), "none");
    await waitFor(() => expect(remove).toHaveBeenCalledWith("/api/v1/projects/project-1/actions/a1/results?requirement_id=r1"));
  },
};

/** An archived action shows its results and offers no change. */
export const ReadOnly: Story = {
  args: { disabled: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByLabelText(/Result for REQ-001/)).toBeDisabled();
  },
};

/** An action that serves no requirement has one result of its own. */
export const ServesNoRequirement: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue([]);
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/serves no requirement/i)).toBeInTheDocument();
  },
};

/** Long requirement names and notes keep each row's select and note in their own columns. */
export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={760}
      render={(long) => (
        <ActionResultsCard
          {...args}
          action={buildRequirementAction({ id: "a1", results: RESULTS_ONE, result_summary: { uses: 2, recorded: 1, passed: 1, failed: 0 } })}
          key={String(long)}
        />
      )}
    />
  ),
  beforeEach: () => {
    spyOn(api, "get").mockImplementation(async () => [
      { id: "r1", unique_code: "REQ-001", name: stressText(true, "Boot within three seconds") },
      { id: "r2", unique_code: "REQ-002", name: stressText(true, "Show the status light", "word") },
    ] satisfies LinkedRequirement[]);
  },
  play: async ({ canvasElement }) => {
    await within(canvasElement).findAllByLabelText(/Result for REQ-001/);
    await expectStressStable(canvasElement);
  },
};
