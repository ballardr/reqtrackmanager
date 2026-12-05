import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, spyOn, userEvent, waitFor, within } from "storybook/test";
import { page } from "vitest/browser";

import { api } from "../api/client";
import { expectHeaderSorts, headerLabels } from "../testing/sortHelpers";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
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
    await expect(canvas.getAllByText("No dates set")).toHaveLength(2);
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

/** Without the manager role the status is text, not a picker, and no schedule button or Actions column is offered. */
export const ReadOnlyForAMember: Story = {
  args: { canManage: false, stages: [buildStage({ id: "s1", name: "Design", can_lock: false })] },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("combobox", { name: "Status of Design" })).not.toBeInTheDocument();
    await expect(canvas.getByText("Scoping")).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /Set expected dates/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("columnheader", { name: "Actions" })).not.toBeInTheDocument();
  },
};

/** A stage's status as text lines up with the pickers of the stages above and below it, at the same height. */
export const TextStatusLinesUpWithThePickers: Story = {
  args: { stages: [buildStage({ id: "s1", name: "Design", can_lock: true }), buildStage({ id: "s2", name: "Build", sort_order: 1, can_lock: false })], canManage: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const picker = canvas.getByRole("combobox", { name: "Status of Design" });
    const text = canvasElement.querySelector<HTMLElement>(".delivery-status-text .cell-text")!;
    const field = picker.getBoundingClientRect();
    const words = text.getBoundingClientRect();
    await expect(Math.round(words.left)).toBe(Math.round(field.left + 1 + 0.6 * 16));
    await expect(Math.round(picker.getBoundingClientRect().height)).toBe(Math.round(text.closest<HTMLElement>(".delivery-status-text")!.getBoundingClientRect().height));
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

/** Each row has a dates button beside the whole stage's range as well as beside the current status's dates. */
export const TheWholeStageDatesHaveAButton: Story = {
  args: { onSchedule: fn() },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Set whole stage dates for Design" }));
    await expect(args.onSchedule).toHaveBeenCalledWith(expect.objectContaining({ id: "s1" }));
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
    const heads = () => headerLabels(table);
    await expect(heads()).toEqual(["Stage", "Progress", "Current status", "Current status dates", "Owner", "Whole stage dates"]);
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Owner" }));
    await expect(heads()).toEqual(["Stage", "Progress", "Current status", "Current status dates", "Whole stage dates"]);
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

const SHORT_WORKFLOW = buildStageWorkflow({
  id: "workflow-2", name: "Short",
  phases: [{ id: "short-a", name: "Go", kind: "open", sort_order: 0 }, { id: "short-b", name: "Done", kind: "closed", sort_order: 1 }],
});

/** The schedule buttons share one position and the status pickers one width, whatever the dates and the workflow's status names say. */
export const ControlsKeepTheirPlaceOnEveryRow: Story = {
  args: {
    stages: [DESIGN, BUILD, buildStage({ id: "s3", name: "Test", sort_order: 2, can_lock: true, workflow_id: "workflow-2", phase_id: "short-a", phase_name: "Go" })],
    workflows: [buildStageWorkflow(), SHORT_WORKFLOW],
    plans: [
      buildPhasePlan({ stage_id: "s1", component_id: null, phase_id: "phase-scoping", expected_from: "2020-01-01", expected_to: "2020-02-01" }),
      buildPhasePlan({ stage_id: "s3", component_id: null, phase_id: "short-a", expected_from: "2099-01-01", expected_to: "2099-02-01" }),
    ],
    onSchedule: fn(),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const buttons = canvas.getAllByRole("button", { name: /^Set expected dates for/ });
    await expect(buttons).toHaveLength(3);
    await expect(new Set(buttons.map((b) => Math.round(b.getBoundingClientRect().left))).size).toBe(1);
    const pickers = canvas.getAllByRole("combobox", { name: /^Status of/ });
    await expect(new Set(pickers.map((p) => Math.round(p.getBoundingClientRect().width))).size).toBe(1);
    await expect(headerLabels(canvas.getByRole("table")))
      .toEqual(["Stage", "Progress", "Current status", "Current status dates", "Owner", "Whole stage dates"]);
  },
};

/** A stage is two lines: Progress over Owner, and the current status's dates, with their button, over the whole range. */
export const EachStageIsTwoLines: Story = {
  args: { onSchedule: fn() },
  decorators: [withStatefulAuth(buildUser({ id: "user-1" }))],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table");
    await expect(table.querySelectorAll("tbody")).toHaveLength(2);
    const header = (name: string) => within(table).getByRole("columnheader", { name }).getBoundingClientRect();
    for (const [upper, lower] of [["Progress", "Owner"], ["Current status dates", "Whole stage dates"]]) {
      await expect(Math.round(header(lower).left)).toBe(Math.round(header(upper).left));
      await expect(header(lower).top).toBeGreaterThan(header(upper).top);
    }
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Progress" }));
    await expect(Math.round(header("Owner").top)).toBe(Math.round(header("Current status").top));
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
  },
};

/** While the rows are stacked, Sort by and Order above the table order the stages; Project order is the default. */
export const NarrowScreensSortWithFields: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    try {
      await page.viewport(500, 800);
      const sortBy = await canvas.findByRole("combobox", { name: "Sort by" });
      await expect(sortBy).toHaveDisplayValue("Project order");
      const firstStage = () => canvasElement.querySelector("tbody td")!.textContent;
      await expect(firstStage()).toBe("Design");
      await userEvent.selectOptions(sortBy, "Stage");
      await waitFor(() => expect(firstStage()).toBe("Build"));
      await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Order" }), "Descending");
      await waitFor(() => expect(firstStage()).toBe("Design"));
    } finally {
      await page.viewport(1200, 800);
    }
  },
};

/** The timeline view's buttons share one position too, whatever badges the label holds. */
export const TimelineButtonsKeepTheirPlace: Story = {
  args: { ...ControlsKeepTheirPlaceOnEveryRow.args, view: "timeline" },
  play: async ({ canvasElement }) => {
    const buttons = within(canvasElement).getAllByRole("button", { name: /^Set expected dates for/ });
    await expect(buttons).toHaveLength(3);
    await expect(new Set(buttons.map((b) => Math.round(b.getBoundingClientRect().left))).size).toBe(1);
  },
};

/** Long stage and status names and mixed dates in several rows do not change the shape of the table. */
export const LongText: Story = {
  args: { onSchedule: fn() },
  render: (args) => (
    <TextStress
      width={1000}
      render={(long) => {
        const status = stressText(long, "Scoping");
        return (
          <StagePlanTable
            {...args}
            stages={[
              buildStage({ id: "s1", name: stressText(long, "Design"), can_lock: true, phase_name: status }),
              buildStage({ id: "s2", name: stressText(long, "Build", "word"), sort_order: 1, can_lock: true, phase_name: status }),
            ]}
            workflows={[buildStageWorkflow({ phases: [{ id: "phase-scoping", name: status, kind: "open", sort_order: 0 }, { id: "phase-completed", name: "Completed", kind: "closed", sort_order: 1 }] })]}
          />
        );
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
