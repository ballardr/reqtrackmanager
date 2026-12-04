import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import { expectHeaderSorts } from "../testing/sortHelpers";
import { buildPhasePlan, buildStage, buildStageWorkflow, buildUser, withAuth, withStatefulAuth, withToast } from "../testing/storybook-helpers";
import { StagePlanTable } from "./StagePlanTable";

const DESIGN = buildStage({ id: "s1", name: "Design", can_lock: true });
const BUILD = buildStage({ id: "s2", name: "Build", sort_order: 1, can_lock: true });

/** The stages with phase, progress and expected range; a manager moves one in place. */
const meta: Meta<typeof StagePlanTable> = {
  title: "Components/StagePlanTable",
  component: StagePlanTable,
  decorators: [withToast(), withAuth(buildUser())],
  args: {
    projectId: "project-1", stages: [DESIGN, BUILD], workflows: [buildStageWorkflow()], canManage: true, onChanged: fn(),
    plans: [buildPhasePlan({ stage_id: "s1", component_id: null, phase_id: "phase-scoping", expected_from: "2020-01-01", expected_to: "2020-02-01" })],
  },
};
export default meta;

type Story = StoryObj<typeof StagePlanTable>;

/** Progress, the expected range and an overdue badge (a past end) read in the table; a stage with no dates says so. */
export const ProgressDatesAndOverdue: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByText("Step 1 of 5")).toHaveLength(2);
    await expect(canvas.getByText("Overdue")).toBeInTheDocument();
    await expect(canvas.getByText("No dates set")).toBeInTheDocument();
  },
};

/** A manager moves a stage from the picker. */
export const AManagerMovesAStage: Story = {
  beforeEach: () => { spyOn(api, "post").mockResolvedValue({}); },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Status of Design" }), "Review");
    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      "/api/v1/projects/project-1/stages/s1/transition", { phase_id: "phase-review", cascade_to_requirements: false },
    ));
    await waitFor(() => expect(args.onChanged).toHaveBeenCalled());
  },
};

/** Entering a locked phase runs the baseline checks: the move says so and a second move waits for it. */
export const SaysWhenAMoveIsRunning: Story = {
  beforeEach: () => { spyOn(api, "post").mockReturnValue(new Promise(() => {})); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Status of Design" }), "Review");
    await expect(await canvas.findByText(/Moving the status/)).toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Status of Design" })).toBeDisabled();
    await expect(canvas.getByRole("combobox", { name: "Status of Build" })).toBeDisabled();
  },
};

/** Without the manager role the picker is unavailable and no schedule button is offered. */
export const ReadOnlyForAMember: Story = {
  args: { canManage: false, stages: [buildStage({ id: "s1", name: "Design", can_lock: false })] },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Status of Design" })).toBeDisabled();
    await expect(canvas.queryByRole("button", { name: /Set expected dates/ })).not.toBeInTheDocument();
  },
};

/**
 * Someone an approval policy admits to locking, but who does not manage the project, is offered only the moves into or out
 * of a locked phase.
 */
export const ALockOnlyApproverMovesOnlyIntoAndOutOfALockedPhase: Story = {
  args: { canManage: false, onSchedule: undefined, stages: [buildStage({ id: "s1", name: "Design", can_lock: true })] },
  play: async ({ canvasElement }) => {
    const picker = within(canvasElement).getByRole("combobox", { name: "Status of Design" });
    await expect(picker).toBeEnabled();
    await expect(within(picker).getByRole("option", { name: "Approved" })).toBeEnabled();
    await expect(within(picker).getByRole("option", { name: "Review (project management only)" })).toBeDisabled();
  },
};

/** The schedule button opens the host's editor for the stage. */
export const ScheduleButtonCallsTheHost: Story = {
  args: { onSchedule: fn() },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Set expected dates for Design" }));
    await expect(args.onSchedule).toHaveBeenCalledWith(expect.objectContaining({ id: "s1" }));
  },
};

/** The timeline view draws the same rows as bars. */
export const TimelineView: Story = {
  args: { view: "timeline" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByRole("listitem")).toHaveLength(2);
    await expect(canvas.getByText("Overdue")).toBeInTheDocument();
  },
};

/** The Stage header orders the stages by name, ascending then descending (the default is the project's stage order). */
export const StageHeaderSortsTheStages: Story = {
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table");
    await expectHeaderSorts(table, "Stage", ["Build", "Design"]);
  },
};
/** Every column after the stage is on by default; the column chooser hides one and the reset brings it back. */
export const OptionalColumnsCanBeHidden: Story = {
  decorators: [withStatefulAuth(buildUser({ id: "user-1" }))],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table");
    const heads = () => within(table).getAllByRole("columnheader").map((h) => h.textContent);
    await expect(heads()).toEqual(["Stage", "Current status", "Owner", "Progress", "Expected"]);
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Owner" }));
    await expect(heads()).toEqual(["Stage", "Current status", "Progress", "Expected"]);
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
    await expect(heads()).toContain("Owner");
  },
};

/** A phase the project's lifecycle turned off is shown unavailable with the reason in its label; the others stay choosable. */
export const ATurnedOffPhaseIsUnavailable: Story = {
  args: {
    stages: [buildStage({
      id: "s1", name: "Design", can_lock: true,
      unavailable_phases: [{ phase_id: "phase-review", reason: "Review statuses are turned off in this project.", turned_off: true }],
    })],
  },
  play: async ({ canvasElement }) => {
    const picker = within(canvasElement).getByRole("combobox", { name: "Status of Design" });
    const off = within(picker).getByRole("option", { name: "Review (turned off in this project)" });
    await expect(off).toBeDisabled();
    await expect(within(picker).getByRole("option", { name: "Approved" })).toBeEnabled();
  },
};
