import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect } from "storybook/test";

import { buildComponentTrack, buildPhasePlan, buildStage, buildStageWorkflow } from "../testing/storybook-helpers";
import {
  buildGroups, layoutMonths, monthWeeks, previewRange, retimeStatuses, shiftAnchor, spanMonths, withPreview,
  type CalendarGroup,
} from "./deliveryCalendar";
import { stageRows, trackRows, type StatusDates } from "./deliveryPlan";

const WORKFLOW = buildStageWorkflow();
const TODAY = "2026-11-09";

/** Pure-function checks for the calendar's months, groups, layout and retiming, run as stories like the other helpers. */
const meta: Meta = { title: "Utils/DeliveryCalendar" };
export default meta;

type Story = StoryObj;

/** A month has Monday-first weeks with blank cells outside it; a quarter and a year are the calendar's own; stepping moves a whole span. */
export const MonthsAndStepping: Story = {
  render: () => <div>Months</div>,
  play: async () => {
    const november = monthWeeks(2026, 10);
    await expect(november).toHaveLength(6);
    await expect(november[0]).toEqual([null, null, null, null, null, null, "2026-11-01"]);
    await expect(november[4].slice(0, 3)).toEqual(["2026-11-23", "2026-11-24", "2026-11-25"]);
    await expect(november[4][6]).toBe("2026-11-29");
    await expect(monthWeeks(2028, 1).flat().filter(Boolean)).toHaveLength(29);
    await expect(spanMonths("2026-11-09", "month")).toEqual([{ year: 2026, month: 10 }]);
    await expect(spanMonths("2026-11-09", "quarter").map((m) => m.month)).toEqual([9, 10, 11]);
    await expect(spanMonths("2026-11-09", "year")).toHaveLength(12);
    await expect(shiftAnchor("2026-12-01", "month", 1)).toBe("2027-01-01");
    await expect(shiftAnchor("2026-01-01", "month", -1)).toBe("2025-12-01");
    await expect(shiftAnchor("2026-11-01", "quarter", 1)).toBe("2027-02-01");
    await expect(shiftAnchor("2026-11-01", "year", -1)).toBe("2025-11-01");
  },
};

const plans = [
  buildPhasePlan({ stage_id: "s1", component_id: "c1", phase_id: "phase-scoping", expected_from: "2026-11-02", expected_to: "2026-11-13" }),
  buildPhasePlan({ stage_id: "s2", component_id: "c1", phase_id: "phase-scoping", expected_from: "2026-11-23", expected_to: "2026-12-04" }),
  buildPhasePlan({ stage_id: "s1", component_id: "c2", phase_id: "phase-scoping", expected_from: "2026-11-04" }),
  buildPhasePlan({ stage_id: "s1", component_id: null, phase_id: "phase-scoping", expected_from: "2026-11-02", expected_to: "2026-11-27" }),
];
const tracks = trackRows([
  buildComponentTrack({ component_id: "c1", stage_id: "s1" }),
  buildComponentTrack({ component_id: "c1", stage_id: "s2" }),
  buildComponentTrack({ component_id: "c2", stage_id: "s1" }),
  buildComponentTrack({ component_id: "c2", stage_id: "s2" }),
  buildComponentTrack({ component_id: "c3", stage_id: "s1", not_applicable: true }),
], [WORKFLOW], plans, TODAY);
const [stageOne, stageTwo] = stageRows([buildStage({ id: "s1" }), buildStage({ id: "s2" })], [WORKFLOW], plans, true, TODAY);
const components = [{ id: "c1", name: "AirFrame" }, { id: "c2", name: "Avionics" }, { id: "c3", name: "Packaging" }];
const input = (show: "both" | "components" | "stages", canEdit = true) => buildGroups(
  show,
  [{ id: "s1", name: "Scoping", row: stageOne }, { id: "s2", name: "Build", row: stageTwo }],
  tracks.map((row) => ({
    componentId: row.componentId as string, componentName: components.find((c) => c.id === row.componentId)!.name, stageId: row.stageId,
    stageName: row.stageId === "s1" ? "Scoping" : "Build", row,
  })),
  components, canEdit,
);

/** Both nested: a component's whole range covers its dated tracks, a stage stands alone, and rows with no dates are counted but not drawn. */
export const GroupsNestTracksInTheirComponent: Story = {
  render: () => <div>Groups</div>,
  play: async () => {
    const { groups, undated } = input("both");
    await expect(groups.map((g) => g.key)).toEqual(["s:s1", "c:c1", "c:c2"]);
    const airframe = groups[1];
    await expect([airframe.outer?.from, airframe.outer?.to, airframe.outer?.members]).toEqual(["2026-11-02", "2026-12-04", 2]);
    await expect(airframe.inner.map((b) => b.key)).toEqual(["t:c1:s1", "t:c1:s2"]);
    await expect(airframe.inner.every((b) => b.editable)).toBe(true);
    await expect([groups[2].outer?.from, groups[2].outer?.to]).toEqual(["2026-11-04", "2026-11-04"]);
    await expect(undated).toBe(2);
    await expect(input("both").groups.every((g) => !g.outer?.overdue)).toBe(true);
    await expect(input("both", false).groups[1].inner[0].editable).toBe(false);
  },
};

/** Components only has no inner bars; Stages only has no outer bar and names the component in each track's bar. */
export const ShowChoosesTheLevels: Story = {
  render: () => <div>Show</div>,
  play: async () => {
    const components_only = input("components").groups;
    await expect(components_only.map((g) => [g.key, g.inner.length])).toEqual([["c:c1", 0], ["c:c2", 0]]);
    const stages_only = input("stages").groups;
    await expect(stages_only.every((g) => g.outer === null && g.inner.length === 1)).toBe(true);
    await expect(stages_only.map((g) => g.inner[0].title)).toEqual(["Scoping", "AirFrame · Scoping", "AirFrame · Build", "Avionics · Scoping"]);
  },
};

const count = (groups: CalendarGroup[], month: number, weekIndex: number) => layoutMonths([{ year: 2026, month }], groups)[0].weeks[weekIndex];

/** A bar is clipped to each week, knows which weeks hold its own ends, is read once, and overlapping groups take separate lanes. */
export const LayoutClipsBarsToWeeksAndPacksLanes: Story = {
  render: () => <div>Layout</div>,
  play: async () => {
    const { groups } = input("both");
    const first = count(groups, 10, 1);
    await expect(first.blocks.map((b) => [b.group.key, b.lane, b.start, b.end])).toEqual([["s:s1", 0, 1, 7], ["c:c1", 1, 1, 7], ["c:c2", 2, 3, 3]]);
    const airframe = first.blocks[1];
    await expect([airframe.outer?.startsHere, airframe.outer?.endsHere, airframe.outer?.primary]).toEqual([true, false, true]);
    await expect(airframe.subRows).toBe(1);
    const second = count(groups, 10, 2);
    const continued = second.blocks.find((b) => b.group.key === "c:c1")!;
    await expect([continued.outer?.startsHere, continued.outer?.primary, continued.inner[0].segment.endsHere]).toEqual([false, false, true]);
    await expect(second.blocks[0].group.key).toBe("s:s1");
    await expect(count(groups, 9, 0).blocks).toEqual([]);
  },
};

/** Two inner bars that overlap in time are placed in separate rows inside their component's block. */
export const OverlappingTracksTakeSeparateRows: Story = {
  render: () => <div>Rows</div>,
  play: async () => {
    const overlapping = trackRows([
      buildComponentTrack({ component_id: "c1", stage_id: "s1" }), buildComponentTrack({ component_id: "c1", stage_id: "s2" }),
    ], [WORKFLOW], [
      buildPhasePlan({ stage_id: "s1", component_id: "c1", phase_id: "phase-scoping", expected_from: "2026-11-02", expected_to: "2026-11-10" }),
      buildPhasePlan({ stage_id: "s2", component_id: "c1", phase_id: "phase-scoping", expected_from: "2026-11-05", expected_to: "2026-11-20" }),
    ], TODAY);
    const { groups } = buildGroups("both", [], overlapping.map((row) => ({
      componentId: "c1", componentName: "AirFrame", stageId: row.stageId, stageName: row.stageId, row,
    })), [{ id: "c1", name: "AirFrame" }], true);
    const block = count(groups, 10, 1).blocks[0];
    await expect([block.subRows, block.inner.map((i) => i.subRow)]).toEqual([2, [0, 1]]);
  },
};

/** A drag's range: an edge never passes the other one, and a move keeps the length. */
export const PreviewKeepsTheRangeValid: Story = {
  render: () => <div>Preview</div>,
  play: async () => {
    const original = { from: "2026-11-10", to: "2026-11-20" };
    await expect(previewRange(original, "end", "2026-11-20", "2026-11-25")).toEqual({ from: "2026-11-10", to: "2026-11-25" });
    await expect(previewRange(original, "end", "2026-11-20", "2026-11-01")).toEqual({ from: "2026-11-10", to: "2026-11-10" });
    await expect(previewRange(original, "start", "2026-11-10", "2026-11-30")).toEqual({ from: "2026-11-20", to: "2026-11-20" });
    await expect(previewRange(original, "move", "2026-11-12", "2026-11-14")).toEqual({ from: "2026-11-12", to: "2026-11-22" });
    await expect(previewRange(original, "move", "2026-11-12", "2026-12-01")).toEqual({ from: "2026-11-29", to: "2026-12-09" });
    const { groups } = input("both");
    const moved = withPreview(groups, "t:c1:s2", { from: "2026-12-10", to: "2026-12-20" });
    await expect([moved[1].outer?.from, moved[1].outer?.to]).toEqual(["2026-11-02", "2026-12-20"]);
  },
};

const status = (phaseId: string, from: string | null, to: string | null): StatusDates => ({ phaseId, name: phaseId, current: false, closed: false, from, to });
const dates = (list: StatusDates[]) => list.map((s) => [s.from, s.to]);

/** A move shifts every date; an end edge pulls later dates in or extends the last status; a start edge does the same at the front. */
export const RetimingEditsTheStatusesThatDefineTheRange: Story = {
  render: () => <div>Retime</div>,
  play: async () => {
    const statuses = [status("a", "2026-11-02", "2026-11-06"), status("b", "2026-11-09", "2026-11-13"), status("c", null, null)];
    await expect(dates(retimeStatuses(statuses, "move", { from: "2026-11-04", to: "2026-11-15" })))
      .toEqual([["2026-11-04", "2026-11-08"], ["2026-11-11", "2026-11-15"], [null, null]]);
    await expect(dates(retimeStatuses(statuses, "end", { from: "2026-11-02", to: "2026-11-20" })))
      .toEqual([["2026-11-02", "2026-11-06"], ["2026-11-09", "2026-11-20"], [null, null]]);
    await expect(dates(retimeStatuses(statuses, "end", { from: "2026-11-02", to: "2026-11-05" })))
      .toEqual([["2026-11-02", "2026-11-05"], ["2026-11-05", "2026-11-05"], [null, null]]);
    await expect(dates(retimeStatuses(statuses, "start", { from: "2026-10-28", to: "2026-11-13" })))
      .toEqual([["2026-10-28", "2026-11-06"], ["2026-11-09", "2026-11-13"], [null, null]]);
    await expect(dates(retimeStatuses(statuses, "start", { from: "2026-11-10", to: "2026-11-13" })))
      .toEqual([["2026-11-10", "2026-11-10"], ["2026-11-10", "2026-11-13"], [null, null]]);
    await expect(retimeStatuses(statuses, "end", { from: "2026-11-02", to: "2026-11-13" })).toEqual(statuses);
    await expect(retimeStatuses([status("a", null, null)], "move", { from: "2026-11-02", to: "2026-11-03" })).toEqual([status("a", null, null)]);
  },
};

/** A status with a single date stands for both ends, so moving the range's end past it keeps that date as both. */
export const ASingleDateKeepsBothEnds: Story = {
  render: () => <div>Single</div>,
  play: async () => {
    const statuses = [status("a", "2026-11-10", null)];
    await expect(dates(retimeStatuses(statuses, "end", { from: "2026-11-10", to: "2026-11-15" }))).toEqual([["2026-11-10", "2026-11-15"]]);
    await expect(dates(retimeStatuses(statuses, "start", { from: "2026-11-05", to: "2026-11-10" }))).toEqual([["2026-11-05", "2026-11-10"]]);
    await expect(dates(retimeStatuses(statuses, "start", { from: "2026-11-10", to: "2026-11-10" }))).toEqual([["2026-11-10", null]]);
  },
};
