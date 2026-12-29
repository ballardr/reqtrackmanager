import type { Meta, StoryObj } from "@storybook/react-vite";
import { useEffect, useState } from "react";
import { page } from "vitest/browser";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";

import { buildTraceApi, LINKS_PROJECT_ID, type TraceLink, type TraceRecord } from "../testing/artefactLinksFixtures";
import { buildSupersessionApi, buildUniverseApi, FOCUS_ID, SUPERSESSION_FOCUS_ID } from "../testing/linkTraceUniverse";
import { withRouter } from "../testing/storybook-helpers";
import { LinkTraceMap } from "./LinkTraceMap";
import { layoutLinkMap, wrapLabel, MAP_NODE_TEXT_W, MAP_NODE_W } from "./linkTrace";

/**
 * The trace map: a layered, read-only SVG (upstream left, downstream right, related below) that scrolls and grows
 * as records are opened.
 */
const meta: Meta<typeof LinkTraceMap> = {
  title: "Components/LinkTraceMap",
  component: LinkTraceMap,
  decorators: [withRouter("/")],
  // The trace views are part of the a11y acceptance: violations fail here, not just show in the UI.
  parameters: { a11y: { test: "error" } },
  args: { projectId: LINKS_PROJECT_ID, artefactType: "requirement", artefactId: FOCUS_ID },
};
export default meta;

type Story = StoryObj<typeof LinkTraceMap>;

const left = (el: HTMLElement) => el.getBoundingClientRect().left;
const top = (el: HTMLElement) => el.getBoundingClientRect().top;

export const DrawsLayersAroundTheRecord: Story = {
  args: { api: buildUniverseApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const region = await canvas.findByRole("region", { name: "Map of the records linked to REQ-002 Store reports" });
    const map = within(region);
    const upstream = await map.findByRole("link", { name: /REQ-001 Keep reports/ });
    const focus = map.getByRole("link", { name: /REQ-002 Store reports/ });
    const downstream = map.getByRole("link", { name: /TST-001 Restore from backup/ });
    const related = map.getByRole("link", { name: /REQ-003 Export reports/ });
    // Direction is position: upstream left of the record, downstream right of it, related below.
    await expect(left(upstream)).toBeLessThan(left(focus));
    await expect(left(focus)).toBeLessThan(left(downstream));
    await expect(top(related)).toBeGreaterThan(top(focus));
    // Two hops are drawn from the start, in the same direction as the first.
    await expect(left(map.getByRole("link", { name: /REQ-000 Platform baseline/ }))).toBeLessThan(left(upstream));
    await expect(left(map.getByRole("link", { name: /TST-002 Restore under load/ }))).toBeGreaterThan(left(downstream));
    // The key is behind a button (a popover), so it takes no room until asked for; the hint says records open on click.
    await expect(canvas.queryByRole("list", { name: "Key" })).not.toBeInTheDocument();
    await expect(canvas.getByText(/Hover over a record to highlight its links/)).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Key" }));
    const key = within(await within(document.body).findByRole("dialog", { name: "Key" }));
    await expect(key.getByText("Arrow points downstream")).toBeInTheDocument();
    await expect(key.queryByText(/Show more/)).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Key" }));
    await waitFor(() => expect(within(document.body).queryByRole("dialog", { name: "Key" })).not.toBeInTheDocument());
    for (const lane of ["upstream", "focus", "downstream", "related"]) await expect(canvasElement.querySelector(`.link-trace__lane--${lane}`)).not.toBeNull();
    // Upstream links point downstream (their arrowhead is at the focus end); related links have none.
    await expect(canvasElement.querySelectorAll("path[marker-start], path[marker-end]").length).toBeGreaterThan(0);
    // The diagram names its text alternative.
    await expect(canvasElement.querySelector("svg desc")?.textContent).toMatch(/Tree tab/);
    await expect(map.getByRole("link", { name: /REQ-001 Keep reports/ })).toHaveAttribute("href", `/projects/${LINKS_PROJECT_ID}/requirements/req-1`);
  },
};

export const GrowsWhenARecordIsOpened: Story = {
  args: { api: buildUniverseApi() },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: /TST-002 Restore under load/ });
    await expect(args.api!.graph).toHaveBeenCalledWith(LINKS_PROJECT_ID, "requirement", FOCUS_ID, 2);
    // Past the two hops drawn at first: open the furthest records one at a time, without limit.
    await expect(canvas.queryByRole("link", { name: /TST-003/ })).not.toBeInTheDocument();
    // The control reads as a labelled pill, not a bare icon.
    const showMore = canvas.getByRole("button", { name: "Show more links of TST-002 Restore under load" });
    await expect(within(showMore).getByText("Show more")).toBeInTheDocument();
    await userEvent.click(showMore);
    await canvas.findByRole("link", { name: /TST-003 Restore across regions/ });
    await userEvent.click(await canvas.findByRole("button", { name: "Show more links of TST-003 Restore across regions" }));
    await canvas.findByRole("link", { name: /TST-004 Restore after failover/ });
    await expect(args.api!.graph).toHaveBeenLastCalledWith(LINKS_PROJECT_ID, "requirement", "test-3", 1);
    // An opened record has nothing left to open.
    await expect(canvas.queryByRole("button", { name: "Show more links of TST-002 Restore under load" })).not.toBeInTheDocument();
  },
};

export const SaysWhenAnOpenedRecordHasNothingFurther: Story = {
  args: { api: buildUniverseApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    // REQ-000 sits two hops upstream and has no links of its own; its control goes once it has been read.
    await userEvent.click(await canvas.findByRole("button", { name: "Show more links of REQ-000 Platform baseline" }));
    await waitFor(() => expect(canvas.getAllByText("Nothing further from REQ-000 Platform baseline in this direction.").length).toBeGreaterThan(0));
    await expect(canvas.queryByRole("button", { name: "Show more links of REQ-000 Platform baseline" })).not.toBeInTheDocument();
    // The record itself says so, not only a note off to the side.
    await expect(canvas.getByText("No more links")).toBeInTheDocument();
  },
};

/** An API whose records past the first reads wait until `release` is called. */
function slowUniverse() {
  const api = buildUniverseApi();
  let release: () => void = () => {};
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  const graph = api.graph;
  return {
    release: () => release(),
    api: { ...api, graph: fn(async (...args: Parameters<typeof graph>) => (args[3] === 1 ? gate.then(() => graph(...args)) : graph(...args))) },
  };
}

let releaseSlow: () => void = () => {};

/** Builds its own gated API per mount, so replaying the story starts from a pending read again. */
function SlowMap(props: React.ComponentProps<typeof LinkTraceMap>) {
  const [slow] = useState(slowUniverse);
  useEffect(() => {
    releaseSlow = slow.release;
  }, [slow]);
  return <LinkTraceMap {...props} api={slow.api} />;
}

export const ShowsAPendingStateWhileARecordIsRead: Story = {
  render: (args) => <SlowMap {...args} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const showMore = await canvas.findByRole("button", { name: "Show more links of TST-002 Restore under load" });
    await userEvent.click(showMore);
    await expect(showMore).toHaveAttribute("aria-disabled", "true");
    await expect(within(showMore).getByText("Loading…")).toBeInTheDocument();
    releaseSlow();
    await canvas.findByRole("link", { name: /TST-003 Restore across regions/ });
    await expect(canvas.queryByRole("button", { name: "Show more links of TST-002 Restore under load" })).not.toBeInTheDocument();
  },
};

export const HighlightsTheEdgesOfTheRecordUnderThePointer: Story = {
  args: { api: buildUniverseApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const link = await canvas.findByRole("link", { name: /REQ-001 Keep reports/ });
    await expect(canvasElement.querySelector(".link-trace__edge-group--active")).toBeNull();
    await userEvent.hover(link);
    // Keep reports has two edges: one to the focus record and one to REQ-000.
    await waitFor(() => expect(canvasElement.querySelectorAll(".link-trace__edge-group--active")).toHaveLength(2));
    await userEvent.unhover(link);
    await waitFor(() => expect(canvasElement.querySelector(".link-trace__edge-group--active")).toBeNull());
  },
};

export const ShowsALoadingState: Story = {
  args: { api: { ...buildUniverseApi(), graph: () => new Promise(() => {}) } },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("status")).toHaveTextContent("Loading…");
  },
};

export const KeepsADirectionAndSkipsLinksThatWouldDoubleBack: Story = {
  args: { api: buildUniverseApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    // The decision is downstream; the pain point it addresses is upstream of the decision, so it is not drawn.
    await canvas.findByRole("link", { name: /DEC-001 Use Postgres/ });
    await expect(canvas.queryByRole("link", { name: /Reports arrive late/ })).not.toBeInTheDocument();
  },
};

const MANY: TraceRecord[] = [
  { id: FOCUS_ID, label: "REQ-002 Store reports" },
  ...Array.from({ length: 70 }, (_, i) => ({ id: `rel-${i}`, label: `REL-${String(i).padStart(3, "0")} Related record` })),
];
const MANY_LINKS: TraceLink[] = MANY.slice(1).map((r) => ({
  source: FOCUS_ID, target: r.id, forward: "Related to", reverse: "Related to", flow: "none" as const,
}));

export const CapsAVeryLargeGraph: Story = {
  args: { api: buildTraceApi(MANY, MANY_LINKS) },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText(/Showing 60 of 71 records/)).toBeInTheDocument();
    await expect(canvas.getAllByRole("link")).toHaveLength(60);
  },
};

export const ExplainsWhenMostLinksHaveNoDirection: Story = {
  args: { api: buildTraceApi(MANY.slice(0, 3), MANY_LINKS.slice(0, 2)) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText(/Most of these links have no direction/)).toBeInTheDocument();
  },
};

export const OnlyTheRecordItself: Story = {
  args: { api: buildTraceApi(MANY.slice(0, 1), []) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("link", { name: /REQ-002 Store reports/ })).toBeInTheDocument();
    await expect(within(canvasElement).getByText(/no links to draw yet/)).toBeInTheDocument();
  },
};

export const WrapsLongLabelsAndMarksArchivedAndOtherProjectRecords: Story = {
  args: {
    api: buildTraceApi(
      [
        { id: FOCUS_ID, label: "REQ-002 Store reports" },
        { id: "long", label: "REQ-010 A very long requirement name that cannot possibly fit on two short lines of a map node", isArchived: true },
        { id: "far", label: "REQ-011 In the parent", projectId: "project-parent", projectName: "Programme" },
      ],
      [
        { source: FOCUS_ID, target: "long", forward: "Depends on", reverse: "Is a dependency of", flow: "forward_is_upstream" },
        { source: FOCUS_ID, target: "far", forward: "Depends on", reverse: "Is a dependency of", flow: "forward_is_upstream" },
      ],
    ),
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    // The node's accessible name keeps the whole label even though the drawing cuts it.
    await expect(await canvas.findByRole("link", { name: /A very long requirement name that cannot possibly fit/ })).toBeInTheDocument();
    const ofTwenty = (line: string) => line.length <= 20;
    await expect(wrapLabel("REQ-010 A very long requirement name that cannot possibly fit", ofTwenty)).toEqual(["REQ-010 A very long", "requirement name…"]);
    await expect(wrapLabel("ABCDEFGHIJKLMNOPQRSTUVWXYZ end", ofTwenty)).toEqual(["ABCDEFGHIJKLMNOPQRST", "UVWXYZ end"]);
    await expect(canvas.getByRole("link", { name: /Programme/ })).toHaveAttribute("href", "/projects/project-parent/requirements/far");
    await expect(canvasElement.querySelector(".link-trace__node--archived")).not.toBeNull();
    await expect(canvasElement.querySelector(".link-trace__node--elsewhere")).not.toBeNull();
  },
};

export const ReportsAMapThatCannotBeRead: Story = {
  args: {
    api: {
      ...buildUniverseApi(),
      graph: async () => {
        throw new Error("boom");
      },
    },
  },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("Could not load links.")).toBeInTheDocument();
  },
};

export const HidingInactiveRecordsJoinsTheirLinksToTheRecordInFront: Story = {
  args: { api: buildSupersessionApi(), artefactId: SUPERSESSION_FOCUS_ID, artefactType: "decision", hideInactive: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: /AV-PERF-001 Acquire GPS lock/ });
    await expect(canvas.getByRole("link", { name: /Reports arrive late/ })).toBeInTheDocument();
    // DEC-001 sat between them and the record, and DEC-000 beyond it was read on the way: both are skipped, REQ-000 is reached.
    await waitFor(() => expect(canvas.getByRole("link", { name: /REQ-000 Platform baseline/ })).toBeInTheDocument());
    await expect(canvas.queryByRole("link", { name: /DEC-001/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: /DEC-000/ })).not.toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: /REQ-900/ })).not.toBeInTheDocument();
    // They join the record directly, in the same lane, with dashed edges.
    await expect(left(canvas.getByRole("link", { name: /AV-PERF-001/ }))).toBeLessThan(left(canvas.getByRole("link", { name: /DEC-002/ })));
    await expect(canvasElement.querySelectorAll(".link-trace__edge--joined").length).toBe(3);
  },
};

export const ShowsInactiveRecordsByDefault: Story = {
  args: { api: buildSupersessionApi(), artefactId: SUPERSESSION_FOCUS_ID, artefactType: "decision" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("link", { name: /DEC-001/ })).toBeInTheDocument();
    await expect(canvas.getByRole("link", { name: /REQ-900/ })).toBeInTheDocument();
    await expect(canvasElement.querySelectorAll(".link-trace__edge--joined").length).toBe(0);
  },
};

export const RelatedRecordsOpenOneHopAtATime: Story = {
  args: { api: buildUniverseApi() },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    // Upstream and downstream start two hops deep; related records can be numerous, so they start one hop deep.
    await canvas.findByRole("link", { name: /TST-002 Restore under load/ });
    await expect(canvas.getByRole("link", { name: /REQ-003 Export reports/ })).toBeInTheDocument();
    await expect(canvas.queryByRole("link", { name: /REQ-004 Email reports/ })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Show more links of REQ-003 Export reports" }));
    await expect(await canvas.findByRole("link", { name: /REQ-004 Email reports/ })).toBeInTheDocument();
    // It had links to show, so it is not reported as exhausted.
    await expect(canvas.queryByText("No more links")).not.toBeInTheDocument();
  },
};

const upstreamOf = (source: string, target: string): TraceLink => ({
  source, target, forward: "Depends on", reverse: "Is a dependency of", flow: "forward_is_upstream",
});
const many = (prefix: string, count: number, isArchived = false): TraceRecord[] =>
  Array.from({ length: count }, (_, i) => ({ id: `${prefix}-${i}`, label: `${prefix.toUpperCase()}-${String(i).padStart(3, "0")} Record`, isArchived }));
/** Twelve records one hop upstream (every other one inactive), two more hops beyond the first of them, one record downstream. */
const NEAR = many("near", 12).map((record, i) => ({ ...record, isArchived: i % 2 === 1 }));
const FAR = many("far", 3);
const FURTHER = many("further", 16);
const TALL_AND_WIDE = [{ id: FOCUS_ID, label: "REQ-002 Store reports" }, ...NEAR, ...FAR, ...FURTHER, { id: "down", label: "TST-001 Restore" }];
const TALL_AND_WIDE_LINKS = [
  ...NEAR.map((record) => upstreamOf(FOCUS_ID, record.id)),
  ...FAR.map((record) => upstreamOf("near-0", record.id)),
  ...FURTHER.map((record) => upstreamOf("far-0", record.id)),
  upstreamOf("down", FOCUS_ID),
];

/** The drawn box of a record. */
const boxOf = (canvasElement: HTMLElement, name: RegExp) =>
  within(canvasElement).getByRole("link", { name }).querySelector(".link-trace__node-box")!.getBoundingClientRect();

/** Asserts that the traced record's box is inside the visible part of the map, and that nothing around the map was scrolled. */
async function expectFocusInView(canvasElement: HTMLElement) {
  await within(canvasElement).findByRole("link", { name: /REQ-002 Store reports/ });
  const area = canvasElement.querySelector<HTMLElement>(".link-trace__map")!;
  const visible = area.getBoundingClientRect();
  const box = boxOf(canvasElement, /REQ-002 Store reports/);
  await expect(box.left).toBeGreaterThanOrEqual(visible.left);
  await expect(box.right).toBeLessThanOrEqual(visible.right);
  await expect(box.top).toBeGreaterThanOrEqual(visible.top);
  await expect(box.bottom).toBeLessThanOrEqual(visible.bottom);
  await expect(area.scrollTop).toBeGreaterThan(0);
  await expect(document.scrollingElement!.scrollTop).toBe(0);
}

/** Asserts that a record is drawn where it was, within a pixel. */
async function expectSamePlace(before: DOMRect, after: DOMRect) {
  await expect(Math.abs(after.left - before.left)).toBeLessThanOrEqual(1);
  await expect(Math.abs(after.top - before.top)).toBeLessThanOrEqual(1);
}

/** With records on several levels and a tall lane, the map opens on the record it is about. */
export const OpensWithTheTracedRecordInView: Story = {
  args: { api: buildTraceApi(TALL_AND_WIDE, TALL_AND_WIDE_LINKS) },
  decorators: [(Story) => <div style={{ width: 640 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    await expectFocusInView(canvasElement);
    await expect(canvasElement.querySelector(".link-trace__map")!.scrollLeft).toBeGreaterThan(0);
  },
};

/** The same on a phone. */
export const OpensOnTheTracedRecordOnAPhone: Story = {
  args: { api: buildTraceApi(TALL_AND_WIDE, TALL_AND_WIDE_LINKS) },
  beforeEach: async () => {
    await page.viewport(390, 844);
    return () => page.viewport(1280, 720);
  },
  play: async ({ canvasElement }) => {
    await expectFocusInView(canvasElement);
  },
};

/** An area narrower than the record shows the record's left edge, where its type and name start. */
export const ANarrowAreaShowsTheRecordsLeftEdge: Story = {
  args: { api: buildTraceApi(TALL_AND_WIDE, TALL_AND_WIDE_LINKS) },
  decorators: [(Story) => <div style={{ width: 140 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("link", { name: /REQ-002 Store reports/ });
    const edge = boxOf(canvasElement, /REQ-002 Store reports/).left - canvasElement.querySelector(".link-trace__map")!.getBoundingClientRect().left;
    await expect(edge).toBeGreaterThanOrEqual(0);
    await expect(edge).toBeLessThan(20);
  },
};

/** Opening a record adds a column to its left and makes the drawing taller, and the record stays where it was on screen. */
export const ShowMoreLeavesTheOpenedRecordInPlace: Story = {
  args: { api: buildTraceApi(TALL_AND_WIDE, TALL_AND_WIDE_LINKS) },
  decorators: [(Story) => <div style={{ width: 640 }}><Story /></div>],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const showMore = await canvas.findByRole("button", { name: "Show more links of FAR-000 Record" });
    const area = canvasElement.querySelector<HTMLElement>(".link-trace__map")!;
    area.scrollLeft = 0;
    const height = area.scrollHeight;
    const before = boxOf(canvasElement, /FAR-000 Record/);
    await userEvent.click(showMore);
    await canvas.findByRole("link", { name: /FURTHER-000 Record/ });
    await expect(area.scrollHeight).toBeGreaterThan(height);
    await expectSamePlace(before, boxOf(canvasElement, /FAR-000 Record/));
  },
};

/** The map beside the switch that hides inactive records, as the trace dialog has it. */
function MapWithSwitch(props: React.ComponentProps<typeof LinkTraceMap>) {
  const [hideInactive, setHideInactive] = useState(false);
  return (
    <div style={{ width: 640 }}>
      <label><input type="checkbox" checked={hideInactive} onChange={(e) => setHideInactive(e.target.checked)} /> Hide inactive records</label>
      <LinkTraceMap {...props} hideInactive={hideInactive} />
    </div>
  );
}

/** Hiding the inactive records makes the drawing shorter, and the traced record stays where it was on screen, both ways. */
export const HidingInactiveRecordsLeavesTheTracedRecordInPlace: Story = {
  args: { api: buildTraceApi(TALL_AND_WIDE, TALL_AND_WIDE_LINKS) },
  render: (args) => <MapWithSwitch {...args} />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expectFocusInView(canvasElement);
    const before = boxOf(canvasElement, /REQ-002 Store reports/);
    for (const shown of [false, true]) {
      await userEvent.click(canvas.getByRole("checkbox", { name: "Hide inactive records" }));
      await waitFor(() => expect(canvas.queryAllByRole("link", { name: /NEAR-001 Record/ })).toHaveLength(shown ? 1 : 0));
      await expectSamePlace(before, boxOf(canvasElement, /REQ-002 Store reports/));
    }
  },
};

/** Related records stand under the traced record, and a row moves sideways only as far as the edge of the drawing makes it. */
export const RelatedRecordsStandUnderTheTracedRecord: Story = {
  args: { api: buildUniverseApi() },
  play: async ({ canvasElement }) => {
    const chain = (prefix: string, count: number, link: (source: string, target: string) => TraceLink) => {
      const records = many(prefix, count);
      return { records, links: records.map((record, i) => link(i === 0 ? FOCUS_ID : records[i - 1].id, record.id)) };
    };
    /** The layout with `up` and `down` columns beside the traced record and `related` records under it. */
    const drawn = async (up: number, down: number, related: number) => {
      const upstream = chain("up", up, upstreamOf);
      const downstream = chain("down", down, (source, target) => upstreamOf(target, source));
      const side = many("rel", related);
      const links = [...upstream.links, ...downstream.links, ...side.map((r) => ({ ...upstreamOf(FOCUS_ID, r.id), flow: "none" as const }))];
      const graph = await buildTraceApi([MANY[0], ...upstream.records, ...downstream.records, ...side], links).graph(LINKS_PROJECT_ID, "requirement", FOCUS_ID, 6);
      const layout = layoutLinkMap(graph);
      const focus = layout.nodes.find((n) => n.branch === "focus")!;
      const xs = layout.nodes.filter((n) => n.branch === "related").map((n) => n.x).sort((a, b) => a - b);
      const lane = layout.lanes.find((l) => l.flow === "related")!;
      await expect(xs[0]).toBeGreaterThanOrEqual(lane.x);
      await expect(xs[xs.length - 1] + MAP_NODE_W).toBeLessThanOrEqual(lane.x + lane.width);
      return { focus: focus.x, xs, middle: (xs[0] + xs[xs.length - 1]) / 2, width: layout.width };
    };
    // One related record is directly under the traced one in the first, a middle and the last column.
    for (const [up, down] of [[0, 3], [2, 1], [3, 0]]) {
      const one = await drawn(up, down, 1);
      await expect(one.xs).toEqual([one.focus]);
      // A full row takes the whole width, which is that of the columns above it.
      const full = await drawn(up, down, 4);
      await expect(full.xs).toHaveLength(4);
      await expect(full.width).toBe(one.width);
    }
    // Three records are centred where there is room on both sides, and moved to the edge where there is not.
    const middle = await drawn(2, 2, 3);
    await expect(middle.middle).toBe(middle.focus);
    const first = await drawn(0, 4, 3);
    await expect(first.xs[0]).toBe(first.focus);
    const last = await drawn(4, 0, 3);
    await expect(last.xs[2]).toBe(last.focus);
    // The same in the drawing itself.
    const canvas = within(canvasElement);
    await canvas.findByRole("link", { name: /REQ-003 Export reports/ });
    await expect(boxOf(canvasElement, /REQ-003 Export reports/).left).toBeCloseTo(boxOf(canvasElement, /REQ-002 Store reports/).left, 0);
  },
};

/** Asserts that every drawn line of text is inside the padding of its record. */
async function expectTextInsidePadding(canvasElement: HTMLElement) {
  const lines = [...canvasElement.querySelectorAll<SVGTextElement>(".link-trace__node-label, .link-trace__node-kind")];
  await expect(lines.length).toBeGreaterThan(3);
  for (const line of lines) {
    const words = line.textContent!.trimEnd();
    await expect(line.getSubStringLength(0, words.length), words).toBeLessThanOrEqual(MAP_NODE_TEXT_W + 0.5);
  }
}

/** A name in wide letters keeps the padding at the right of its box. */
export const WideLettersKeepThePadding: Story = {
  args: {
    api: buildTraceApi(
      [
        { id: FOCUS_ID, label: "FW-SAF-002 Autonomously MAWMAWMAW WWWWWWWWWW MMMMMMMMMM" },
        { id: "narrow", label: "Illicit filling till fill still fits" },
      ],
      [upstreamOf(FOCUS_ID, "narrow")],
    ),
  },
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("link", { name: /FW-SAF-002/ });
    await expectTextInsidePadding(canvasElement);
  },
};

/** A single word wider than the box is broken, and a type and status that do not fit are cut; both keep the padding. */
export const AVeryLongWordKeepsThePadding: Story = {
  // A word cut to its box is not a whole word of the accessible name, which holds the full text.
  parameters: { a11y: { test: "error", config: { rules: [{ id: "label-content-name-mismatch", enabled: false }] } } },
  args: {
    api: buildTraceApi(
      [
        { id: FOCUS_ID, label: "REQ-002 Store reports" },
        { id: "word", label: "W".repeat(48), typeLabel: "WWWWWWWWWW MMMMMMMMMM", status: "approved" },
      ],
      [upstreamOf(FOCUS_ID, "word")],
    ),
  },
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("link", { name: /REQ-002/ });
    await expectTextInsidePadding(canvasElement);
  },
};
