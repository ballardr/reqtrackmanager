import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, userEvent, waitFor, within } from "storybook/test";

import { stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import {
  buildComponent, buildComponentPhases, buildComponentTrack, buildPhasePlan, buildStage, buildStageWorkflow, buildUser,
  withAuth, withRouter, withToast,
} from "../testing/storybook-helpers";
import { DeliveryCalendarView } from "./DeliveryCalendarView";

const TODAY = "2026-11-09";
const WORKFLOW = buildStageWorkflow();
const SCOPING = buildStage({ id: "s1", name: "Scoping", sort_order: 0, can_lock: true });
const IMPLEMENTATION = buildStage({ id: "s2", name: "Implementation", sort_order: 1, can_lock: true });
const REVIEW = buildStage({ id: "s3", name: "Review", sort_order: 2, can_lock: true });
const AIRFRAME = buildComponent({ id: "c1", name: "AirFrame" });
const AVIONICS = buildComponent({ id: "c2", name: "Avionics", sort_order: 1 });

/** AirFrame is planned in all three stages with a gap between the second and the third; Avionics has one overdue stage. */
const plans = [
  buildPhasePlan({ stage_id: "s1", component_id: "c1", phase_id: "phase-scoping", expected_from: "2026-11-02", expected_to: "2026-11-13" }),
  buildPhasePlan({ stage_id: "s2", component_id: "c1", phase_id: "phase-scoping", expected_from: "2026-11-23", expected_to: "2026-12-04" }),
  buildPhasePlan({ stage_id: "s3", component_id: "c1", phase_id: "phase-scoping", expected_from: "2026-12-07", expected_to: "2026-12-18" }),
  buildPhasePlan({ stage_id: "s1", component_id: "c2", phase_id: "phase-scoping", expected_from: "2026-11-02", expected_to: "2026-11-06" }),
  buildPhasePlan({ stage_id: "s1", component_id: null, phase_id: "phase-scoping", expected_from: "2026-11-02", expected_to: "2026-11-27" }),
];
const state = buildComponentPhases({
  tracks: [
    buildComponentTrack({ component_id: "c1", stage_id: "s1" }),
    buildComponentTrack({ component_id: "c1", stage_id: "s2" }),
    buildComponentTrack({ component_id: "c1", stage_id: "s3" }),
    buildComponentTrack({ component_id: "c2", stage_id: "s1" }),
  ],
});
let finishStoring = () => {};
const datesEditor = () => ({ open: fn(), apply: fn(async () => undefined), dialog: null });

/** Dates are drawn as bars over the days of a month: a component's whole range holds the bars of its stages. */
const meta: Meta<typeof DeliveryCalendarView> = {
  title: "Components/DeliveryCalendarView",
  component: DeliveryCalendarView,
  decorators: [withRouter("/projects/project-1/status"), withToast(), withAuth(buildUser())],
  args: {
    stages: [SCOPING, IMPLEMENTATION, REVIEW], state, components: [AIRFRAME, AVIONICS], workflows: [WORKFLOW], plans, canManage: true,
    datesEditor: datesEditor(), today: TODAY,
  },
};
export default meta;

type Story = StoryObj<typeof DeliveryCalendarView>;

/** Opens the gear's popover and returns a query over it (the popover is drawn outside the story's canvas). */
const openOptions = async (canvas: ReturnType<typeof within>) => {
  await userEvent.click(canvas.getByRole("button", { name: /^View options/ }));
  return within(await screen.findByRole("dialog", { name: "View options" }));
};

const bar = (canvasElement: HTMLElement, key: string) => canvasElement.querySelector<HTMLElement>(`[data-testid="calendar-bar-${key}"]`);
const bars = (canvasElement: HTMLElement, key: string) => [...canvasElement.querySelectorAll<HTMLElement>(`[data-testid="calendar-bar-${key}"]`)];

/** A stage's bar sits inside its component's whole range, over the days it covers, and today's cell says so in words. */
export const StagesSitInsideTheirComponent: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("heading", { name: /November 2026/ })).toBeInTheDocument();
    const outer = canvasElement.querySelector<HTMLElement>('[data-outer="c:c1"]')!;
    const inner = bar(canvasElement, "t:c1:s1")!.getBoundingClientRect();
    const whole = outer.getBoundingClientRect();
    await expect(inner.left).toBeGreaterThanOrEqual(whole.left - 1);
    await expect(inner.right).toBeLessThanOrEqual(whole.right + 1);
    await expect(inner.top).toBeGreaterThanOrEqual(whole.top - 1);
    await expect(inner.bottom).toBeLessThanOrEqual(whole.bottom + 1);
    const day = (d: string) => canvasElement.querySelector<HTMLElement>(`[data-day="${d}"]`)!.getBoundingClientRect();
    await expect(Math.round(inner.left)).toBe(Math.round(day("2026-11-02").left) + 2);
    await expect(Math.round(inner.right)).toBe(Math.round(day("2026-11-08").right) - 2);
    await expect(canvasElement.querySelector('[aria-current="date"]')).toHaveTextContent("9 Today");
  },
};

/** Each bar is read once, whatever number of weeks it crosses; the other segments are hidden from assistive technology. */
export const ABarThatCrossesWeeksIsReadOnce: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(bars(canvasElement, "t:c1:s2").length).toBeGreaterThan(1);
    await expect(canvas.getAllByRole("button", { name: /^AirFrame in Implementation: Scoping/ })).toHaveLength(1);
  },
};

/** Hovering a bar shows its component and stage, status, progress, dates and whether it is overdue. */
export const HoveringShowsStatusAndDates: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.hover(bar(canvasElement, "t:c2:s1")!);
    const text = (await screen.findByText(/Status: Scoping/)).textContent ?? "";
    await expect(text).toContain("Avionics · Scoping");
    await expect(text).toContain("Progress: Step 1 of 5");
    await expect(text).toContain("Expected: ");
    await expect(text).toContain("Overdue");
  },
};

/** Components only draws each whole range with no stages; Stages only draws stage and track bars with no outer range. */
export const ShowChoosesWhatIsDrawn: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const options = await openOptions(canvas);
    await userEvent.selectOptions(options.getByRole("combobox", { name: "Show" }), "Components only");
    await expect(bar(canvasElement, "c:c1")).toBeInTheDocument();
    await expect(bar(canvasElement, "t:c1:s1")).toBeNull();
    await expect(canvas.getByRole("button", { name: "View options: Month, Components only" })).toBeInTheDocument();
    await userEvent.selectOptions(options.getByRole("combobox", { name: "Show" }), "Stages only");
    await expect(bar(canvasElement, "c:c1")).toBeNull();
    await expect(canvasElement.querySelector(".dc-outer")).toBeNull();
    await expect(bar(canvasElement, "t:c1:s1")).toBeInTheDocument();
    await expect(bar(canvasElement, "t:c1:s1")).toHaveTextContent("AirFrame · Scoping");
    await expect(bar(canvasElement, "s:s1")).toBeInTheDocument();
  },
};

/** The span widens to a quarter and a year; the previous and next controls step by the span. */
export const SpanAndStepping: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const options = await openOptions(canvas);
    await userEvent.selectOptions(options.getByRole("combobox", { name: "Span" }), "Quarter");
    await expect(canvasElement.querySelectorAll(".dc-month")).toHaveLength(3);
    await expect(canvas.getByRole("region", { name: /October 2026/ })).toBeInTheDocument();
    await userEvent.selectOptions(options.getByRole("combobox", { name: "Span" }), "Year");
    await expect(canvasElement.querySelectorAll(".dc-month")).toHaveLength(12);
    await userEvent.selectOptions(options.getByRole("combobox", { name: "Span" }), "Month");
    await userEvent.keyboard("{Escape}");
    await userEvent.click(canvas.getByRole("button", { name: "Next month" }));
    await expect(canvas.getByRole("heading", { name: /December 2026/ })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Today" }));
    await expect(canvas.getByRole("heading", { name: /November 2026/ })).toBeInTheDocument();
  },
};

/** The toolbar's buttons are one height, the gear and the legend open from their own left edge, and the legend takes no room until it is opened; it then names each kind of bar and marker, and the drag edge only for a manager. */
export const LegendOpensOnRequest: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const heights = [...canvasElement.querySelectorAll<HTMLElement>('[role="group"][aria-label="Calendar controls"] .btn')].map((b) => Math.round(b.getBoundingClientRect().height));
    await expect(new Set(heights).size).toBe(1);
    await expect(heights.length).toBeGreaterThanOrEqual(6);
    await expect(screen.queryByRole("dialog", { name: "Calendar legend" })).not.toBeInTheDocument();
    const button = canvas.getByRole("button", { name: "Legend" });
    await userEvent.click(button);
    const dialog = await screen.findByRole("dialog", { name: "Calendar legend" });
    await waitFor(() => expect(Math.round(dialog.getBoundingClientRect().left)).toBe(Math.round(button.getBoundingClientRect().left)));
    const legend = within(dialog);
    await expect(legend.getByText(/Component, whole range/)).toBeInTheDocument();
    await expect(legend.getByText(/Overdue: the current status ended before today/)).toBeInTheDocument();
    await expect(legend.getByText("Today.")).toBeInTheDocument();
    await expect(legend.getByText(/Edge: with dragging on/)).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Calendar legend" })).not.toBeInTheDocument());
  },
};

export const LegendOmitsTheEdgeForAMember: Story = {
  args: { canManage: false },
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Legend" }));
    const legend = within(await screen.findByRole("dialog", { name: "Calendar legend" }));
    await expect(legend.getByText(/Component, whole range/)).toBeInTheDocument();
    await expect(legend.queryByText(/Edge: with dragging on/)).not.toBeInTheDocument();
  },
};

/** A click on a bar the person may edit opens the dates of every status, as the table's button does. */
export const ClickingABarOpensItsDates: Story = {
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: /^AirFrame in Scoping/ }));
    await expect(args.datesEditor.open).toHaveBeenCalledWith(expect.objectContaining({
      stageId: "s1", componentId: "c1", title: "Expected dates: AirFrame, Scoping",
    }));
  },
};

/** Without the manager role a bar is described but is not a control, and there is no switch for dragging. */
export const ReadOnlyForAMember: Story = {
  args: { canManage: false },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByRole("button", { name: /^AirFrame in Scoping/ })).not.toBeInTheDocument();
    await expect(canvas.getByRole("group", { name: /^AirFrame in Scoping/ })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Drag to change dates" })).not.toBeInTheDocument();
  },
};

/** Rows with no dates are counted rather than silently missing; with none drawn the calendar says so. */
export const RowsWithoutDatesAreCounted: Story = {
  args: { plans: plans.slice(0, 1) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText(/rows have no expected dates and are not drawn/)).toBeInTheDocument();
  },
};

export const NothingToDraw: Story = {
  args: { plans: [] },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText(/nothing to draw/)).toBeInTheDocument();
  },
};

const pointer = (type: string, x: number, y: number, target: EventTarget) =>
  target.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, pointerId: 1 }));
const centre = (element: Element) => {
  const r = element.getBoundingClientRect();
  return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
};

/** Dragging is off until it is switched on; then each edge is a few pixels inside its bar and dragging it saves new dates. */
export const DraggingAnEdgeChangesTheEnd: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await expect(canvasElement.querySelector(".dc-handle")).toBeNull();
    await userEvent.click(canvas.getByRole("button", { name: "Drag to change dates" }));
    const handle = bars(canvasElement, "t:c1:s1").slice(-1)[0].querySelector<HTMLElement>(".dc-handle--end")!;
    await expect(handle.getBoundingClientRect().width).toBeLessThanOrEqual(8);
    const from = centre(handle);
    pointer("pointerdown", from.x, from.y, handle);
    await waitFor(() => expect(canvasElement.querySelector('.dc-bar[data-dragging="end"]')).not.toBeNull());
    const to = centre(canvasElement.querySelector<HTMLElement>('[data-day="2026-11-19"]')!);
    pointer("pointermove", to.x, to.y, window);
    await waitFor(() => expect(canvasElement.querySelector('[data-day="2026-11-17"]')).toHaveAttribute("data-active"));
    await waitFor(() => expect(canvasElement.querySelector<HTMLElement>('.dc-bar[data-dragging="end"] .dc-handle--end')!.getBoundingClientRect().width).toBeGreaterThan(8));
    await expect(canvasElement.querySelector('[data-day="2026-11-17"]')).toHaveAttribute("data-active");
    pointer("pointerup", to.x, to.y, window);
    await waitFor(() => expect(args.datesEditor.apply).toHaveBeenCalledWith(
      { stageId: "s1", componentId: "c1" }, [{ phase_id: "phase-scoping", expected_from: "2026-11-02", expected_to: "2026-11-19" }],
    ));
    await expect(args.datesEditor.open).not.toHaveBeenCalled();
  },
};

/** The bar stays on the dates it was dragged to while they are stored, so nothing moves under the pointer until the calendar reloads. */
export const ADraggedBarStaysWhileItsDatesAreStored: Story = {
  args: { datesEditor: { ...datesEditor(), apply: fn(() => new Promise<void>((settle) => { finishStoring = settle; })) } },
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Drag to change dates" }));
    const end = () => bars(canvasElement, "t:c1:s1").slice(-1)[0].getBoundingClientRect().right;
    const before = end();
    const handle = bars(canvasElement, "t:c1:s1").slice(-1)[0].querySelector<HTMLElement>(".dc-handle--end")!;
    const from = centre(handle);
    pointer("pointerdown", from.x, from.y, handle);
    await waitFor(() => expect(canvasElement.querySelector('.dc-bar[data-dragging="end"]')).not.toBeNull());
    const to = centre(canvasElement.querySelector<HTMLElement>('[data-day="2026-11-19"]')!);
    pointer("pointermove", to.x, to.y, window);
    await waitFor(() => expect(bars(canvasElement, "t:c1:s1")).toHaveLength(3));
    const reached = end();
    pointer("pointerup", to.x, to.y, window);
    await waitFor(() => expect(args.datesEditor.apply).toHaveBeenCalled());
    await expect(canvasElement.querySelector(".dc-bar[data-dragging]")).toBeNull();
    await expect(end()).toBe(reached);
    // The story's plans do not change, so once storing settles the bar shows the stored dates again.
    finishStoring();
    await waitFor(() => expect(end()).toBe(before));
  },
};

/** Dragging the body moves the whole range, and Escape abandons a drag without saving or opening the dates. */
export const DraggingTheBodyMovesAndEscapeCancels: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Drag to change dates" }));
    const target = bar(canvasElement, "t:c1:s1")!;
    const start = centre(canvasElement.querySelector<HTMLElement>('[data-day="2026-11-04"]')!);
    pointer("pointerdown", start.x, start.y, target);
    await waitFor(() => expect(canvasElement.querySelector('.dc-bar[data-dragging="move"]')).not.toBeNull());
    const over = centre(canvasElement.querySelector<HTMLElement>('[data-day="2026-11-05"]')!);
    pointer("pointermove", over.x, over.y, window);
    await waitFor(() => expect(canvasElement.querySelector('[data-day="2026-11-14"]')).toHaveAttribute("data-active"));
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await waitFor(() => expect(canvasElement.querySelector("[data-dragging]")).toBeNull());
    pointer("pointerup", over.x, over.y, window);
    target.click(); // the release that follows an abandoned drag is not a click on the bar
    await expect(args.datesEditor.apply).not.toHaveBeenCalled();
    await expect(args.datesEditor.open).not.toHaveBeenCalled();
    await expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  },
};

/** Escape pressed while a bar is held, before the pointer reaches another day, is not a click either. */
export const EscapeBeforeTheDayChangesDoesNotOpenTheDates: Story = {
  play: async ({ canvasElement, args }) => {
    await userEvent.click(within(canvasElement).getByRole("button", { name: "Drag to change dates" }));
    const target = bar(canvasElement, "t:c1:s1")!;
    const start = centre(canvasElement.querySelector<HTMLElement>('[data-day="2026-11-04"]')!);
    pointer("pointerdown", start.x, start.y, target);
    await waitFor(() => expect(canvasElement.querySelector('.dc-bar[data-dragging="move"]')).not.toBeNull());
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await waitFor(() => expect(canvasElement.querySelector("[data-dragging]")).toBeNull());
    pointer("pointerup", start.x, start.y, window);
    target.click(); // the click the browser raises for that release
    await expect(args.datesEditor.open).not.toHaveBeenCalled();
  },
};

const shapeOf = (box: Element) => {
  const rect = (selector: string) => {
    const r = box.querySelector(selector)!.getBoundingClientRect();
    const o = box.querySelector(".delivery-calendar")!.getBoundingClientRect();
    return [Math.round(r.left - o.left), Math.round(r.top - o.top), Math.round(r.width), Math.round(r.height)];
  };
  return {
    outer: rect('[data-outer="c:c1"]'), inner: rect('[data-testid="calendar-bar-t:c1:s1"]'), day: rect('[data-day="2026-11-10"]'),
    weeks: [...box.querySelectorAll(".dc-week")].map((w) => Math.round(w.getBoundingClientRect().height)),
    overflow: box.querySelector<HTMLElement>(".delivery-calendar")!.scrollWidth - box.querySelector<HTMLElement>(".delivery-calendar")!.clientWidth,
  };
};

/**
 * Long component and stage names do not change the shape of the grid. The shared grid check measures tables and column
 * grids; a calendar's bars sit on different lanes by design, so this compares the geometry of the same bar, day and
 * week heights in the short and the long render, and that nothing makes the calendar scroll sideways.
 */
export const LongText: Story = {
  render: (args) => (
    <TextStress
      width={1000}
      render={(long) => (
        <DeliveryCalendarView
          {...args}
          stages={[buildStage({ ...SCOPING, name: stressText(long, "Scoping", "word") }), IMPLEMENTATION, REVIEW]}
          components={[buildComponent({ ...AIRFRAME, name: stressText(long, "AirFrame") }), AVIONICS]}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    const short = shapeOf(canvasElement.querySelector('[data-stress="short"]')!);
    const long = shapeOf(canvasElement.querySelector('[data-stress="long"]')!);
    await expect(long).toEqual(short);
    await expect(long.overflow).toBeLessThanOrEqual(0);
  },
};
