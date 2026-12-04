import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, userEvent, waitFor, within } from "storybook/test";

import { expectHeaderSorts, expectHeaderOrdersText } from "../testing/sortHelpers";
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

/** A picker for every track, disabled where the person may not move it. */
export const PickersFollowWhoMayMove: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("combobox", { name: "Status of Software in Release 1" })).toBeEnabled();
    await expect(canvas.getByRole("combobox", { name: "Status of Hardware in Release 1" })).toBeDisabled();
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
    await expect(columnHeaders).toEqual(["Component", "Stage", "Current status", "Progress", "Expected", "Owner", "Notes"]);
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
