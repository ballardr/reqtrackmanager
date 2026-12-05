import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, userEvent, waitFor, within } from "storybook/test";

import { expectHeaderSorts, expectHeaderOrdersText } from "../testing/sortHelpers";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import {
  buildComponent, buildComponentPhases, buildComponentTrack, buildPhasePlan, buildStage, buildStageWorkflow, buildUser, withAuth,
  withStatefulAuth, withToast,
} from "../testing/storybook-helpers";
import { ComponentTracksList } from "./ComponentTracksList";

const SOFTWARE = buildComponent({ id: "c1", name: "Software" });
const HARDWARE = buildComponent({ id: "c2", name: "Hardware", sort_order: 1 });
const RELEASE_1 = buildStage({ id: "s1", name: "Release 1" });
const RELEASE_2 = buildStage({ id: "s2", name: "Release 2", sort_order: 1 });

const tracks = [
  buildComponentTrack({ component_id: "c1", stage_id: "s1", can_move: true }),
  buildComponentTrack({ component_id: "c1", stage_id: "s2", can_move: true }),
  buildComponentTrack({ component_id: "c2", stage_id: "s1", can_move: false }),
  buildComponentTrack({ component_id: "c2", stage_id: "s2", can_move: false, not_applicable: true }),
];

/** The tracks of every component through the stages, with a picker each; shared by project administration and the Project status page. */
const meta: Meta<typeof ComponentTracksList> = {
  title: "Components/ComponentTracksList",
  component: ComponentTracksList,
  decorators: [withToast(), withAuth(buildUser({ ui_preferences: { column_choice_component_tracks: ["stage", "phase", "workflow", "owner", "state", "progress", "expected"] } }))],
  args: {
    projectId: "project-1", state: buildComponentPhases({ tracks }), stages: [RELEASE_1, RELEASE_2],
    components: [SOFTWARE, HARDWARE], workflows: [buildStageWorkflow()], onChanged: fn(),
  },
};
export default meta;

type Story = StoryObj<typeof ComponentTracksList>;

/** A picker for every track the person may move; a track they may not move shows its status as text, with no picker. */
export const PickersFollowWhoMayMove: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Status of Software in Release 1" })).toBeEnabled();
    await expect(canvas.queryByRole("combobox", { name: "Status of Hardware in Release 1" })).not.toBeInTheDocument();
    await expect(canvas.getAllByText("Scoping").length).toBeGreaterThan(0);
    await expect(canvas.getByText("Not applicable")).toBeInTheDocument();
  },
};

/** Filtering to one stage keeps only its tracks. */
export const FilterByStage: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Stage" }), "Release 2");
    await expect(canvas.queryByRole("combobox", { name: "Status of Software in Release 1" })).not.toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Status of Software in Release 2" })).toBeInTheDocument();
  },
};

/** "Only tracks I can move" drops the rows the person may not move. */
export const OnlyTracksIMayMove: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("checkbox", { name: /Only tracks I can move/ }));
    await waitFor(() => expect(canvas.queryByText("Hardware")).not.toBeInTheDocument());
    await expect(canvas.getAllByText("Software")).toHaveLength(2);
  },
};

/** One flat row per component and stage, in component then stage order, with no disclosure. */
export const OneFlatRowPerComponentAndStage: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table");
    await expect(within(table).getAllByRole("row")).toHaveLength(5);
    await expect(canvas.queryByRole("button", { name: /Show or hide/ })).not.toBeInTheDocument();
    const columnHeaders = within(table).getAllByRole("columnheader").map((h) => h.textContent);
    await expect(columnHeaders).toEqual(["Component", "Stage", "Status", "Workflow", "Owner", "Notes"]);
  },
};

/** With every track filtered out the list says there is nothing to show. */
export const NoTracksMatchTheFilter: Story = {
  args: { state: buildComponentPhases({ tracks: [] }) },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText(/no components or stages yet/)).toBeInTheDocument();
  },
};

/** The edit column appears only where the host can edit a track. */
export const EditColumnNeedsOnEdit: Story = {
  args: { onEdit: fn() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Edit Software in Release 1" }));
    await expect(args.onEdit).toHaveBeenCalled();
  },
};

const plans = [
  buildPhasePlan({ stage_id: "s1", component_id: "c1", phase_id: "phase-scoping", expected_from: "2020-01-01", expected_to: "2020-02-01" }),
  buildPhasePlan({ stage_id: "s2", component_id: "c1", phase_id: "phase-scoping", expected_from: "2099-01-01", expected_to: "2099-02-01" }),
];

/** With the phase schedule the table adds progress, the expected range and an overdue badge, and a track without dates says so. */
export const ProgressDatesAndOverdue: Story = {
  args: { plans },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const columnHeaders = within(canvas.getByRole("table")).getAllByRole("columnheader").map((h) => h.textContent);
    await expect(columnHeaders).toEqual(["Component", "Stage", "Current status", "Owner", "Progress", "Expected", "Notes"]);
    await expect(canvas.getAllByText("Step 1 of 5").length).toBeGreaterThan(0);
    await expect(canvas.getByText("Overdue")).toBeInTheDocument();
    await expect(canvas.getAllByText("No dates set").length).toBeGreaterThan(0);
  },
};

/** The schedule button opens the host's range editor for the track's current phase. */
export const ScheduleButtonCallsTheHost: Story = {
  args: { plans, onSchedule: fn() },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Set expected dates for Software in Release 1" }));
    await expect(args.onSchedule).toHaveBeenCalledWith(expect.objectContaining({ component_id: "c1", stage_id: "s1" }));
  },
};

/** The timeline view draws the same filtered rows as bars, one per track. */
export const TimelineView: Story = {
  args: { plans, view: "timeline" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getAllByRole("listitem")).toHaveLength(4);
    await userEvent.selectOptions(canvas.getByRole("combobox", { name: "Stage" }), "Release 2");
    await waitFor(() => expect(canvas.getAllByRole("listitem")).toHaveLength(2));
  },
};

/** The Component header orders the tracks by component name, ascending then descending (the default is the project's component order). */
export const ComponentHeaderSortsTheTracks: Story = {
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table");
    await expectHeaderOrdersText(table, "Component");
  },
};
/** The State header orders the tracks by their state badges (a track with none sorts last when ascending). */
export const StateHeaderSortsTheTracks: Story = {
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table");
    await expectHeaderSorts(table, "Notes", ["Not applicable", "", "", ""]);
  },
};

/** The Workflow column is off by default; the column chooser adds it and the reset removes it. */
export const WorkflowColumnIsOptionalAndOffByDefault: Story = {
  decorators: [withStatefulAuth(buildUser({ id: "user-1" }))],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table");
    const heads = () => within(table).getAllByRole("columnheader").map((h) => h.textContent);
    await expect(heads()).toEqual(["Component", "Stage", "Status", "Owner", "Notes"]);
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Workflow" }));
    await expect(heads()).toContain("Workflow");
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
    await expect(heads()).not.toContain("Workflow");
  },
};

/** A phase the project's lifecycle does not let the track move to is shown unavailable with the reason in its label. */
export const AnUnavailablePhaseIsNotChoosable: Story = {
  args: {
    state: buildComponentPhases({
      tracks: [buildComponentTrack({
        component_id: "c1", stage_id: "s1", can_move: true,
        unavailable_phases: [{ phase_id: "phase-review", reason: "Review statuses are turned off in this project.", turned_off: true }],
      })],
    }),
  },
  play: async ({ canvasElement }) => {
    const picker = within(canvasElement).getByRole("combobox", { name: "Status of Software in Release 1" });
    await expect(within(picker).getByRole("option", { name: "Review (turned off in this project)" })).toBeDisabled();
    await expect(within(picker).getByRole("option", { name: "Completed" })).toBeEnabled();
  },
};

/** A second workflow whose status names are short, so a row's picker would be narrower if its options set the width. */
const SHORT_WORKFLOW = buildStageWorkflow({
  id: "workflow-2", name: "Short",
  phases: [{ id: "short-a", name: "Go", kind: "open", sort_order: 0 }, { id: "short-b", name: "Done", kind: "closed", sort_order: 1 }],
});
/** A workflow with a very long status name. */
const LONG_WORKFLOW = buildStageWorkflow({
  id: "workflow-3", name: "Long",
  phases: [
    { id: "long-a", name: "Waiting for the external supplier to confirm the delivery schedule", kind: "open", sort_order: 0 },
    { id: "long-b", name: "Done", kind: "closed", sort_order: 1 },
  ],
});
const MIXED_TRACKS = [
  buildComponentTrack({ component_id: "c1", stage_id: "s1", can_move: true }),
  buildComponentTrack({ component_id: "c1", stage_id: "s2", can_move: true, workflow_id: "workflow-2", workflow_name: "Short", phase_id: "short-a", phase_name: "Go" }),
  buildComponentTrack({
    component_id: "c2", stage_id: "s1", can_move: true, workflow_id: "workflow-3", workflow_name: "Long", phase_id: "long-a",
    phase_name: "Waiting for the external supplier to confirm the delivery schedule",
  }),
  buildComponentTrack({ component_id: "c2", stage_id: "s2", can_move: true, not_applicable: true }),
];
/** One row with a range, one overdue, one with none, so the expected cells differ in length and badges. */
const MIXED_PLANS = [
  buildPhasePlan({ stage_id: "s1", component_id: "c1", phase_id: "phase-scoping", expected_from: "2099-01-01", expected_to: "2099-02-01" }),
  buildPhasePlan({ stage_id: "s2", component_id: "c1", phase_id: "short-a", expected_from: "2020-01-01", expected_to: "2020-02-01" }),
];

/** The expected-dates buttons share one position and the status pickers one width, whatever the dates and the status names say. */
export const ControlsKeepTheirPlaceOnEveryRow: Story = {
  args: {
    state: buildComponentPhases({ tracks: MIXED_TRACKS }), workflows: [buildStageWorkflow(), SHORT_WORKFLOW, LONG_WORKFLOW],
    plans: MIXED_PLANS, onSchedule: fn(),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const buttons = canvas.getAllByRole("button", { name: /^Set expected dates for/ });
    await expect(buttons).toHaveLength(3);
    const lefts = buttons.map((b) => Math.round(b.getBoundingClientRect().left));
    await expect(new Set(lefts).size).toBe(1);
    const pickers = canvas.getAllByRole("combobox", { name: /^Status of/ });
    await expect(pickers).toHaveLength(3);
    const widths = pickers.map((p) => Math.round(p.getBoundingClientRect().width));
    await expect(new Set(widths).size).toBe(1);
    await expect(canvas.getByText("Overdue")).toBeInTheDocument();
    await expect(canvas.getAllByText("No dates set").length).toBeGreaterThan(0);
    const table = canvas.getByRole("table");
    await expect(within(table).getAllByRole("columnheader").slice(-1)[0]).toHaveTextContent("Actions");
  },
};

/** The same holds in a narrow list column: the table scrolls sideways rather than moving a control or resizing a picker. */
export const ControlsKeepTheirPlaceWhenNarrow: Story = {
  ...ControlsKeepTheirPlaceOnEveryRow,
  decorators: [(Story) => <div style={{ width: 560 }}><Story /></div>],
};

/** The long status name is cut off in its picker, with the whole name in the tooltip while it is cut and in the open list. */
export const ALongStatusNameIsCutOffWithATooltip: Story = {
  args: { state: buildComponentPhases({ tracks: MIXED_TRACKS }), workflows: [buildStageWorkflow(), SHORT_WORKFLOW, LONG_WORKFLOW] },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const picker = canvas.getByRole("combobox", { name: "Status of Hardware in Release 1" });
    await userEvent.hover(picker);
    await expect(await screen.findByText("Waiting for the external supplier to confirm the delivery schedule", { selector: ".tooltip-bubble, .tooltip-bubble *" })).toBeInTheDocument();
    await expect(within(picker).getByRole("option", { name: "Waiting for the external supplier to confirm the delivery schedule" })).toBeInTheDocument();
    const short = canvas.getByRole("combobox", { name: "Status of Software in Release 2" });
    await userEvent.unhover(picker);
    await userEvent.hover(short);
    await expect(screen.queryByText("Go", { selector: ".tooltip-bubble, .tooltip-bubble *" })).not.toBeInTheDocument();
  },
};

/** A person who may not set dates sees no schedule button and no Actions column. */
export const NoActionsColumnWithoutAnActionToOffer: Story = {
  args: { plans: MIXED_PLANS },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("columnheader", { name: "Actions" })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /^Set expected dates for/ })).not.toBeInTheDocument();
  },
};

/** Long component, stage and status names and mixed dates in several rows do not change the shape of the table. */
export const LongText: Story = {
  args: { plans: MIXED_PLANS, onSchedule: fn(), onEdit: fn() },
  render: (args) => (
    <TextStress
      width={1100}
      render={(long) => {
        const status = stressText(long, "Scoping", "name");
        const workflow = buildStageWorkflow({
          phases: [{ id: "phase-scoping", name: status, kind: "open", sort_order: 0 }, { id: "phase-completed", name: "Completed", kind: "closed", sort_order: 1 }],
        });
        const track = (component: string, stage: string, overrides = {}) =>
          buildComponentTrack({ component_id: component, stage_id: stage, can_move: true, phase_name: status, ...overrides });
        return (
          <ComponentTracksList
            {...args}
            components={[buildComponent({ id: "c1", name: stressText(long, "Software") }), buildComponent({ id: "c2", name: stressText(long, "Hardware", "word"), sort_order: 1 })]}
            stages={[buildStage({ id: "s1", name: stressText(long, "Release 1") }), buildStage({ id: "s2", name: stressText(long, "Release 2", "word"), sort_order: 1 })]}
            state={buildComponentPhases({ tracks: [track("c1", "s1"), track("c1", "s2", { can_move: false }), track("c2", "s1"), track("c2", "s2", { not_applicable: true })] })}
            workflows={[workflow]}
          />
        );
      }}
    />
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
  },
};
