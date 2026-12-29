import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, userEvent, waitFor, within } from "storybook/test";
import { page } from "vitest/browser";

import { formatDay } from "../utils/deliveryPlan";
import { columnTexts, expectHeaderSorts, expectHeaderOrdersText, headerLabels } from "../testing/sortHelpers";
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
  decorators: [withToast(), withAuth(buildUser({ ui_preferences: { column_choice_component_tracks: ["stage", "phase", "workflow", "owner", "state", "progress", "current", "expected"] } }))],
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
    // A track that does not apply says so in place of its status.
    await expect(canvas.getByText("Not applicable")).toHaveClass("delivery-status-text");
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
    const columnHeaders = headerLabels(table);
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
    const columnHeaders = headerLabels(canvas.getByRole("table"));
    await expect(columnHeaders).toEqual(["Component", "Stage", "Progress", "Current status", "Current status dates", "Owner", "Whole stage dates"]);
    await expect(canvas.getAllByText("Step 1 of 5").length).toBeGreaterThan(0);
    // Overdue is said once, beside the current status's dates.
    await expect(canvas.getByText("Overdue").closest(".delivery-current")).not.toBeNull();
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
  args: { state: buildComponentPhases({ tracks: [tracks[0], buildComponentTrack({ component_id: "c1", stage_id: "s2", customised: true }), tracks[2], tracks[3]] }) },
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table");
    await expectHeaderSorts(table, "Notes", ["Customised", "", "", ""]);
  },
};

/** The Workflow column is off by default; the column chooser adds it and the reset removes it. */
export const WorkflowColumnIsOptionalAndOffByDefault: Story = {
  decorators: [withStatefulAuth(buildUser({ id: "user-1" }))],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table");
    const heads = () => headerLabels(table);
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
    const wholeButtons = canvas.getAllByRole("button", { name: /^Set whole stage dates for/ });
    await expect(wholeButtons).toHaveLength(3);
    const lefts = [...buttons, ...wholeButtons].map((b) => Math.round(b.getBoundingClientRect().left));
    await expect(new Set(lefts).size).toBe(1);
    const pickers = canvas.getAllByRole("combobox", { name: /^Status of/ });
    await expect(pickers).toHaveLength(3);
    const widths = pickers.map((p) => Math.round(p.getBoundingClientRect().width));
    await expect(new Set(widths).size).toBe(1);
    await expect(canvas.getByText("Overdue")).toBeInTheDocument();
    await expect(canvas.getAllByText("No dates set").length).toBeGreaterThan(0);
    const table = canvas.getByRole("table");
    await expect(headerLabels(table))
      .toEqual(["Component", "Stage", "Progress", "Current status", "Current status dates", "Owner", "Whole stage dates"]);
  },
};

/**
 * In a narrow list column, whatever the window's width, the records stack as cards instead of scrolling sideways: the
 * headings give way to Sort by and Order, and the buttons and pickers still share one position and width.
 */
export const ANarrowColumnStacksTheRecords: Story = {
  args: ControlsKeepTheirPlaceOnEveryRow.args,
  decorators: [(Story) => <div style={{ width: 560 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("columnheader")).not.toBeInTheDocument();
    await expect(canvas.getByRole("combobox", { name: "Sort by" })).toBeVisible();
    const buttons = canvas.getAllByRole("button", { name: /^Set expected dates for/ });
    await expect(new Set(buttons.map((b) => Math.round(b.getBoundingClientRect().left))).size).toBe(1);
    const pickers = canvas.getAllByRole("combobox", { name: /^Status of/ });
    await expect(new Set(pickers.map((p) => Math.round(p.getBoundingClientRect().width))).size).toBe(1);
    const table = canvas.getByRole("table");
    await expect(table.scrollWidth).toBeLessThanOrEqual(table.parentElement!.clientWidth + 1);
  },
};

/** Just above the width at which the records stack, the table fits without scrolling and short names keep their words whole. */
export const TheTightestTableFits: Story = {
  args: { plans: MIXED_PLANS, onSchedule: fn() },
  decorators: [(Story) => <div style={{ width: 800 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table");
    await expect(canvas.getByRole("columnheader", { name: "Component" })).toBeVisible();
    await expect(table.scrollWidth).toBeLessThanOrEqual(table.parentElement!.clientWidth + 1);
    for (const name of canvas.getAllByText("Release 1", { selector: "td .cell-text" })) {
      await expect(name.scrollWidth).toBeLessThanOrEqual(name.clientWidth + 1);
      await expect(name.getBoundingClientRect().height).toBeLessThan(2 * parseFloat(getComputedStyle(name).lineHeight));
    }
  },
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

/** The header cell of a column, by its text. */
const header = (table: HTMLElement, name: string) => within(table).getByRole("columnheader", { name });
/** Where a header cell's left and top edges are. */
const at = (element: HTMLElement) => {
  const box = element.getBoundingClientRect();
  return { left: Math.round(box.left), top: Math.round(box.top), height: Math.round(box.height) };
};

/**
 * With the schedule each track is two lines: Component and Stage beside both, Progress over Owner, Current status over
 * both, and the current status's dates over the whole stage's range, each with a dates button.
 */
export const EachTrackIsTwoLines: Story = {
  args: { plans, onSchedule: fn() },
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table");
    await expect(table.querySelectorAll("tbody")).toHaveLength(4);
    for (const [upper, lower] of [["Progress", "Owner"], ["Current status dates", "Whole stage dates"]]) {
      await expect(at(header(table, lower)).left).toBe(at(header(table, upper)).left);
      await expect(at(header(table, lower)).top).toBeGreaterThan(at(header(table, upper)).top);
    }
    await expect(at(header(table, "Current status")).height).toBeGreaterThan(at(header(table, "Progress")).height);
    const first = table.querySelector("tbody") as HTMLElement;
    const picker = within(first).getByRole("combobox", { name: "Status of Software in Release 1" });
    const button = within(first).getByRole("button", { name: "Set expected dates for Software in Release 1" });
    const middle = (el: Element) => (el.getBoundingClientRect().top + el.getBoundingClientRect().bottom) / 2;
    await expect(Math.abs(middle(button) - middle(picker))).toBeLessThan(3);
    const dates = button.closest(".delivery-current")!.querySelector(".delivery-current__range")!;
    await expect(button.getBoundingClientRect().left - dates.getBoundingClientRect().right).toBeLessThan(16);
    const whole = within(first).getByRole("button", { name: "Set whole stage dates for Software in Release 1" });
    await expect(whole.getBoundingClientRect().top).toBeGreaterThanOrEqual(button.getBoundingClientRect().bottom);
    await expect(Math.abs(whole.getBoundingClientRect().left - button.getBoundingClientRect().left)).toBeLessThan(1.5);
  },
};

/** The button beside the whole stage's dates opens the host's editor too; a row with no dates shows a dash. */
export const TheWholeStageDatesHaveAButton: Story = {
  args: { onSchedule: fn(), plans: [] },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Set whole stage dates for Software in Release 1" }));
    await expect(args.onSchedule).toHaveBeenCalledWith(expect.objectContaining({ component_id: "c1", stage_id: "s1" }));
    await expect(canvas.getAllByText("—")[0]).toBeVisible();
    await expect(canvas.getAllByText("No dates set")[0]).toHaveClass("sr-only");
  },
};

/** The current status's own dates and the range of the whole stage are both shown, and differ when other statuses have dates. */
export const BothDateRangesAreShown: Story = {
  args: {
    state: buildComponentPhases({ tracks: [tracks[0]] }),
    plans: [
      buildPhasePlan({ stage_id: "s1", component_id: "c1", phase_id: "phase-scoping", expected_from: "2099-01-01", expected_to: "2099-02-01" }),
      buildPhasePlan({ stage_id: "s1", component_id: "c1", phase_id: "phase-review", expected_from: "2099-03-01", expected_to: "2099-04-01" }),
    ],
  },
  play: async ({ canvasElement }) => {
    const table = within(canvasElement).getByRole("table");
    await expect(columnTexts(table, "Current status dates")).toEqual([`${formatDay("2099-01-01")} – ${formatDay("2099-02-01")}`]);
    await expect(columnTexts(table, "Whole stage dates")).toEqual([`${formatDay("2099-01-01")} – ${formatDay("2099-04-01")}`]);
  },
};

/** The dates button stays when the person sets dates: the column that carries it cannot be hidden. */
export const TheDatesColumnCannotBeHiddenByOneWhoSetsDates: Story = {
  args: { plans, onSchedule: fn() },
  decorators: [withStatefulAuth(buildUser({ id: "user-1" }))],
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await expect(within(dialog).getByRole("checkbox", { name: "Current status dates" })).toBeDisabled();
    await expect(within(dialog).getByRole("checkbox", { name: "Whole stage dates" })).toBeEnabled();
  },
};

/** Hiding a field moves its partner up to span both lines; hiding both removes their column. */
export const AHiddenFieldLeavesNoGap: Story = {
  args: { plans },
  decorators: [withStatefulAuth(buildUser({ id: "user-1" }))],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table");
    const heads = () => headerLabels(table);
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Progress" }));
    await expect(heads()).toEqual(["Component", "Stage", "Owner", "Current status", "Current status dates", "Whole stage dates"]);
    await expect(header(table, "Owner")).toHaveAttribute("rowspan", "2");
    await expect(at(header(table, "Owner")).top).toBe(at(header(table, "Current status")).top);
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Owner" }));
    await expect(heads()).toEqual(["Component", "Stage", "Current status", "Current status dates", "Whole stage dates"]);
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
    await expect(heads()).toContain("Progress");
  },
};

const MARKED_TRACKS = [
  buildComponentTrack({ component_id: "c1", stage_id: "s1", can_move: true, customised: true, previous_closed: true }),
  buildComponentTrack({ component_id: "c2", stage_id: "s1", can_move: true, not_applicable: true, customised: true }),
];

/**
 * The notes are badges under the component's name, level with the lower line, with no heading of their own: each explains
 * itself in a tooltip. A track that does not apply says so in place of its status, not in a badge. Hiding Notes in the
 * column chooser removes the badges.
 */
export const NotesSitUnderTheComponent: Story = {
  args: { state: buildComponentPhases({ tracks: MARKED_TRACKS }), plans, onSchedule: fn() },
  decorators: [withStatefulAuth(buildUser({ id: "user-1" }))],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const table = canvas.getByRole("table");
    const [first, second] = Array.from(table.querySelectorAll("tbody")) as HTMLElement[];
    const cell = within(first).getByText("Software").closest("td")!;
    const badge = within(cell).getByText("Customised");
    await expect(within(cell).getByText(/^Previous stage closed$/i)).toBeInTheDocument();
    await expect(badge.getBoundingClientRect().top).toBeGreaterThan(within(first).getByText("Software").getBoundingClientRect().bottom);
    await expect(canvas.queryByRole("columnheader", { name: "Notes" })).not.toBeInTheDocument();
    await expect(header(table, "Component")).toHaveAttribute("rowspan", "2");
    await userEvent.hover(badge);
    await expect(await screen.findByText(/has its own saved settings/i, { selector: ".tooltip-bubble, .tooltip-bubble *" })).toBeInTheDocument();
    await userEvent.unhover(badge);
    await expect(within(second).getAllByText("Not applicable")).toHaveLength(1);
    await expect(within(second).getByText("Not applicable")).toHaveClass("delivery-status-text");
    await expect(within(within(second).getByText("Hardware").closest("td")!).getByText("Customised")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Choose columns" }));
    const dialog = await screen.findByRole("dialog", { name: "Columns" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "Notes" }));
    await expect(canvas.queryByText("Customised")).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Show the default columns" }));
  },
};

/** While the rows are stacked the header is gone, so Sort by and Order stand above the table; a wide table has neither. */
export const NarrowScreensSortWithFields: Story = {
  args: { plans },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    try {
      await page.viewport(1200, 800);
      await expect(canvas.queryByRole("combobox", { name: "Sort by" })).not.toBeInTheDocument();
      await page.viewport(500, 800);
      // The filters move into the toolbar, which draws the list again: the fields are read after that.
      await canvas.findByRole("button", { name: "Filters" });
      const sortBy = await canvas.findByRole("combobox", { name: "Sort by" });
      const order = canvas.getByRole("combobox", { name: "Order" });
      await expect(sortBy).toHaveDisplayValue("Project order");
      await expect(order).toBeDisabled();
      // The headings' help stays available above the cards.
      await expect(canvas.getByRole("button", { name: "Help: Whole stage dates" })).toBeVisible();
      const firstComponent = () => canvasElement.querySelector("tbody td")!.textContent;
      await expect(firstComponent()).toBe("Software");
      await userEvent.selectOptions(sortBy, "Component");
      await waitFor(() => expect(firstComponent()).toBe("Hardware"));
      await userEvent.selectOptions(order, "Descending");
      await waitFor(() => expect(firstComponent()).toBe("Software"));
      await userEvent.selectOptions(sortBy, "Project order");
      await expect(order).toBeDisabled();
    } finally {
      await page.viewport(1200, 800);
    }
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

/** The same long text at the tightest width the two-line table is drawn at. */
export const LongTextAtTheTightestWidth: Story = {
  args: { plans: MIXED_PLANS, onSchedule: fn(), onEdit: fn() },
  render: (args) => (
    <TextStress
      width={800}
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

/** The search looks in the component, stage, status and owner of a track. */
export const SearchNarrowsTheTracks: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const search = canvas.getByRole("textbox", { name: "Search by component, stage, status or owner" });
    await userEvent.type(search, "software release 2");
    await waitFor(() => expect(canvas.queryByText("Hardware")).not.toBeInTheDocument());
    await expect(canvas.getAllByText("Software")).toHaveLength(1);
    await userEvent.type(search, "x");
    await expect(await canvas.findByText("No tracks match the search and filters.")).toBeInTheDocument();
  },
};
