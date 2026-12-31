import type { Decorator, Meta, StoryObj } from "@storybook/react-vite";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { TextStress } from "../../testing/TextStress";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { buildUser, withStatefulAuth, withThemeProvider, withToast } from "../../testing/storybook-helpers";
import {
  buildDiagram, buildDiagramModel, buildDiagramView, buildElement, buildModelElement, buildStateMachine, buildStateMachineModel, buildViewNode,
  mockArchitectureReads, PROJECT_ID,
} from "./architectureFixtures";
import { DiagramEditorPage } from "./DiagramEditorPage";
import { PeekChoiceList } from "./DiagramPeekPanel";
import { PEEK_MIN_HEIGHT, PeekFrame } from "./DiagramPeekViews";
import { canGoBack, currentOf, drillInto, goBack, openPeek, peekChoicesOf, peekPath, type PeekTarget } from "./diagramPeek";
import type { DiagramModel, DiagramView } from "./types";

/**
 * The peek panel: a read-only preview of what is inside a block, opened from the badge on the box, the Selection card or the
 * Outline. Gateway has one inner diagram (whose Auth block has another, and whose second block cannot be read), Orders has two
 * (one of them unreadable), Firewall has a state machine diagram and Cache has nothing.
 */
const ELEMENTS = [
  buildElement(),
  buildElement({ id: "el-2", unique_code: "ELM-002", name: "Orders", ports: [] }),
  buildElement({ id: "el-3", unique_code: "ELM-003", name: "Firewall", ports: [] }),
  buildElement({ id: "el-4", unique_code: "ELM-004", name: "Cache", ports: [] }),
];
const GATEWAY_INSIDE = { id: "dgm-2", unique_code: "DGM-002", name: "Gateway internals" };
const MODEL = buildDiagramModel({
  elements: [
    buildModelElement({ inner_diagrams: [GATEWAY_INSIDE] }),
    buildModelElement({
      id: "el-2", unique_code: "ELM-002", name: "Orders",
      inner_diagrams: [{ id: "dgm-3", unique_code: "DGM-003", name: "Orders internals" }, { id: "dgm-4", unique_code: "DGM-004", name: "Orders deployment" }],
    }),
    buildModelElement({ id: "el-3", unique_code: "ELM-003", name: "Firewall", state_machines: [{ id: "smd-1", unique_code: "SMD-001", name: "Firewall modes" }] }),
    buildModelElement({ id: "el-4", unique_code: "ELM-004", name: "Cache" }),
  ],
});

/** A diagram of an element's inside with the given boxes, and the model that lists them. */
function inner(id: string, code: string, name: string, scope: string, boxes: { id: string; code: string; name: string; locked?: boolean; inside?: PeekTarget[] }[]): { view: DiagramView; model: DiagramModel } {
  return {
    view: buildDiagramView({
      diagram: buildDiagram({ id, unique_code: code, name, scope_element_id: scope }),
      toggles: [], edges: [],
      nodes: boxes.map((b, index) => buildViewNode({
        placement_id: `pl-${id}-${index}`, element_id: b.id, unique_code: b.code, name: b.locked ? "" : b.name, locked: b.locked ?? false, x: index * 220, y: 0,
      })),
    }),
    model: buildDiagramModel({
      elements: boxes.map((b) => buildModelElement({
        id: b.id, unique_code: b.code, name: b.locked ? "" : b.name, locked: b.locked ?? false,
        inner_diagrams: (b.inside ?? []).map((t) => ({ id: t.id, unique_code: t.code, name: t.name })),
      })),
      parents: Object.fromEntries(boxes.map((b) => [b.id, null])), connections: [], toggle_members: [],
    }),
  };
}

const AUTH_INSIDE: PeekTarget = { kind: "diagram", id: "dgm-5", code: "DGM-005", name: "Auth tokens" };
const GATEWAY = inner("dgm-2", "DGM-002", "Gateway internals", "el-1", [
  { id: "el-5", code: "ELM-005", name: "Auth", inside: [AUTH_INSIDE] },
  { id: "el-6", code: "ELM-006", name: "Secret", locked: true },
]);
const AUTH = inner("dgm-5", "DGM-005", "Auth tokens", "el-5", [{ id: "el-7", code: "ELM-007", name: "Token store" }]);
const ORDERS = inner("dgm-3", "DGM-003", "Orders internals", "el-2", [{ id: "el-8", code: "ELM-008", name: "Order API" }]);

const EDITOR = `/projects/${PROJECT_ID}/modules/architecture/diagrams/dgm-1`;
const MACHINES = `/projects/${PROJECT_ID}/modules/architecture/state-machine-diagrams`;

/** Shows where the router went when a click leaves the editor. */
function Where() {
  const location = useLocation();
  return <p data-testid="where">{location.pathname}{location.search}</p>;
}

const editorAt: Decorator = (Story) => (
  <MemoryRouter initialEntries={[EDITOR]}>
    <Routes>
      <Route path="/projects/:projectId/modules/architecture/diagrams/:diagramId" element={<Story />} />
      <Route path="*" element={<Where />} />
    </Routes>
  </MemoryRouter>
);

const meta: Meta<typeof DiagramEditorPage> = {
  title: "Modules/Architecture/DiagramEditorPage/Peek panel",
  component: DiagramEditorPage,
  // Automatic saving waits far longer than a story, so an edit stays unsaved until a story saves it.
  args: { autoSaveDelayMs: 600_000 },
  decorators: [withStatefulAuth(buildUser({ id: "user-1", ui_preferences: {} })), editorAt, withToast(), withThemeProvider()],
  loaders: [async () => { await import("../../components/GraphCanvasView"); return {}; }],
  beforeEach: () => {
    mockArchitectureReads({
      elements: ELEMENTS, diagramModel: MODEL,
      diagramView: buildDiagramView({
        nodes: [
          buildViewNode(),
          buildViewNode({ placement_id: "pl-2", element_id: "el-2", unique_code: "ELM-002", name: "Orders", x: 300, y: 0 }),
          buildViewNode({ placement_id: "pl-3", element_id: "el-3", unique_code: "ELM-003", name: "Firewall", x: 150, y: 150 }),
          buildViewNode({ placement_id: "pl-4", element_id: "el-4", unique_code: "ELM-004", name: "Cache", x: 450, y: 150 }),
        ],
        toggles: [], edges: [],
      }),
      diagramViews: { "dgm-2": GATEWAY.view, "dgm-5": AUTH.view, "dgm-3": ORDERS.view },
      diagramModels: { "dgm-2": GATEWAY.model, "dgm-5": AUTH.model, "dgm-3": ORDERS.model },
      stateMachineModels: { "smd-1": buildStateMachineModel({ diagram: buildStateMachine({ id: "smd-1", unique_code: "SMD-001", name: "Firewall modes" }) }) },
      unreadableDiagrams: ["dgm-4"],
    });
  },
};
export default meta;

type Story = StoryObj<typeof DiagramEditorPage>;

/** The preview badge on the box named `name`. */
async function previewBadge(canvas: ReturnType<typeof within>, name: string, label: string | RegExp = /^Preview what is inside/) {
  const node = (await canvas.findByLabelText(`${name}, node`)).closest(".react-flow__node") as HTMLElement;
  return within(node).getByRole("button", { name: label });
}

/** Focuses a node and selects it with Enter. */
async function select(canvas: ReturnType<typeof within>, name: string) {
  const node = await canvas.findByLabelText(`${name}, node`);
  node.focus();
  await userEvent.keyboard("{Enter}");
}

const body = () => within(document.body);
const panel = (name: string | RegExp) => body().findByRole("dialog", { name });

export const OnlyABoxWithSomethingInsideHasAPreviewBadge: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByLabelText("Gateway, node");
    expect(await previewBadge(canvas, "Gateway")).toBeInTheDocument();
    expect(await previewBadge(canvas, "Orders", "Preview what is inside (2 available)")).toHaveTextContent("2");
    expect(await previewBadge(canvas, "Firewall")).toBeInTheDocument();
    const cache = (await canvas.findByLabelText("Cache, node")).closest(".react-flow__node") as HTMLElement;
    expect(within(cache).queryByRole("button", { name: /Preview what is inside/ })).toBeNull();
  },
};

export const TheBadgeOpensAReadOnlyPreviewAndLeavesThePageAsItWas: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Cache");
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
    await userEvent.click(await previewBadge(canvas, "Gateway"));
    const dialog = await panel("Preview of DGM-002 Gateway internals");
    expect(await within(dialog).findByLabelText("Auth, node")).toBeInTheDocument();
    // A block the person cannot read is drawn locked, with no preview control.
    const locked = await within(dialog).findByLabelText(/ELM-006/);
    expect(within(locked.closest(".react-flow__node") as HTMLElement).queryByRole("button")).toBeNull();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(body().queryByRole("dialog")).toBeNull());
    expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled();
    expect(canvas.queryByTestId("where")).toBeNull();
  },
};

export const ABadgeWithSeveralDiagramsOffersAListThenPreviewsTheOneChosen: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await previewBadge(canvas, "Orders", "Preview what is inside (2 available)"));
    const list = await body().findByRole("list", { name: "Preview what is inside (2 available)" });
    expect(within(list).getAllByRole("button").map((b) => b.textContent)).toEqual(["DGM-003 Orders internals", "DGM-004 Orders deployment"]);
    await userEvent.click(within(list).getByRole("button", { name: /Orders internals/ }));
    const dialog = await panel("Preview of DGM-003 Orders internals");
    expect(await within(dialog).findByLabelText("Order API, node")).toBeInTheDocument();
  },
};

export const TheSelectionCardOffersTheKeyboardRouteAndListsWhatIsInside: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Orders");
    const actions = await canvas.findByRole("group", { name: "Actions" });
    await userEvent.click(within(actions).getByRole("button", { name: "Preview inside" }));
    const dialog = await panel("Inside Orders");
    const list = within(dialog).getByRole("list", { name: "Inside Orders" });
    expect(within(list).getAllByRole("button").map((b) => b.textContent)).toEqual([
      "DGM-003 Orders internalsDiagram", "DGM-004 Orders deploymentDiagram",
    ]);
    await userEvent.click(within(list).getByRole("button", { name: /Orders internals/ }));
    expect(await within(await panel(/Preview of DGM-003/)).findByLabelText("Order API, node")).toBeInTheDocument();
    // Back from the first preview of a block with several choices returns to their list.
    await userEvent.click(within(document.body).getByRole("button", { name: "← Inside Orders" }));
    expect(await panel("Inside Orders")).toBeInTheDocument();
  },
};

export const AnElementWithNothingInsideOffersNoPreview: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Cache");
    const actions = await canvas.findByRole("group", { name: "Actions" });
    expect(within(actions).queryByRole("button", { name: "Preview inside" })).toBeNull();
  },
};

export const ABlockOfThePreviewDrillsDeeperAndBackReturns: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await previewBadge(canvas, "Gateway"));
    const first = await panel("Preview of DGM-002 Gateway internals");
    await userEvent.click(await within(first).findByRole("button", { name: "Preview what is inside" }));
    const second = await panel("Preview of DGM-005 Auth tokens");
    expect(await within(second).findByLabelText("Token store, node")).toBeInTheDocument();
    await userEvent.click(within(second).getByRole("button", { name: "← DGM-002 Gateway internals" }));
    expect(await within(await panel("Preview of DGM-002 Gateway internals")).findByLabelText("Auth, node")).toBeInTheDocument();
    // The first preview of a block with one diagram has nothing to go back to.
    expect(within(document.body).queryByRole("button", { name: /^← (DGM-002|Inside)/ })).toBeNull();
  },
};

export const AnInnerDiagramThePersonCannotReadShowsANotFoundMessage: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await previewBadge(canvas, "Orders", "Preview what is inside (2 available)"));
    await userEvent.click(within(await body().findByRole("list", { name: /Preview what is inside/ })).getByRole("button", { name: /Orders deployment/ }));
    const dialog = await panel("Preview of DGM-004 Orders deployment");
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/not found/i);
    expect(within(dialog).queryByRole("progressbar")).toBeNull();
  },
};

export const AStateMachineDiagramIsPreviewedToo: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await previewBadge(canvas, "Firewall"));
    const dialog = await panel("Preview of SMD-001 Firewall modes");
    expect(await within(dialog).findByLabelText("Idle, node")).toBeInTheDocument();
  },
};

export const OpenGoesToThePageAndAsksBeforeDiscardingChanges: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await select(canvas, "Cache");
    await userEvent.keyboard("{ArrowRight}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Save diagram" })).toBeEnabled());
    await userEvent.click(await previewBadge(canvas, "Gateway"));
    await userEvent.click(await within(await panel(/Preview of DGM-002/)).findByRole("button", { name: "Open diagram" }));
    const dialog = await body().findByRole("dialog");
    expect(within(dialog).getByText("Leave this diagram?")).toBeInTheDocument();
    expect(canvas.queryByTestId("where")).toBeNull();
    await userEvent.click(within(dialog).getByRole("button", { name: "Leave" }));
    // The address is the editor's own, so the page now draws the diagram that was previewed.
    expect(await canvas.findByLabelText("Auth, node")).toBeInTheDocument();
  },
};

export const OpeningAStateMachineDiagramNamesTheDiagramItCameFrom: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await previewBadge(canvas, "Firewall"));
    await userEvent.click(await within(await panel(/Preview of SMD-001/)).findByRole("button", { name: "Open state machine diagram" }));
    await waitFor(() => expect(canvas.getByTestId("where")).toHaveTextContent(`${MACHINES}/smd-1?from=dgm-1`));
  },
};

export const TheOutlineHasAPreviewButtonForEachElementWithSomethingInside: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("tab", { name: "Outline" }));
    await userEvent.click(await canvas.findByRole("button", { name: "List view" }));
    const table = await canvas.findByRole("table", { name: "Elements" });
    expect(within(table).getByRole("columnheader", { name: /^Inside/ })).toBeInTheDocument();
    expect(within(within(table).getByRole("row", { name: /Cache/ })).queryByRole("button", { name: /Preview/ })).toBeNull();
    await userEvent.click(within(within(table).getByRole("row", { name: /Gateway/ })).getByRole("button", { name: /Preview/ }));
    expect(await panel("Preview of DGM-002 Gateway internals")).toBeInTheDocument();
  },
};

/** The pure rules: what a block offers, the trail drilled through, and where Open goes. */
const FIRST: PeekTarget = { kind: "diagram", id: "dgm-2", code: "DGM-002", name: "Gateway internals" };
const SECOND: PeekTarget = { kind: "machine", id: "smd-1", code: "SMD-001", name: "Firewall modes" };

export const TheTrailRulesFollowWhatTheBlockOffers: Story = {
  render: () => <p>Trail rules</p>,
  play: async () => {
    // Diagrams of the inside come first, then state machine diagrams; a locked element offers nothing.
    const element = { locked: false, inner_diagrams: [{ id: "dgm-2", unique_code: "DGM-002", name: "Gateway internals" }], state_machines: [{ id: "smd-1", unique_code: "SMD-001", name: "Firewall modes" }] };
    expect(peekChoicesOf(element)).toEqual([FIRST, SECOND]);
    expect(peekChoicesOf({ ...element, locked: true })).toEqual([]);
    // One choice is shown at once; several are listed first.
    expect(currentOf(openPeek("Gateway", [FIRST]))).toEqual(FIRST);
    expect(currentOf(openPeek("Gateway", [FIRST, SECOND]))).toBeUndefined();
    expect(currentOf(openPeek("Gateway", [FIRST, SECOND], SECOND))).toEqual(SECOND);
    // Back exists after a first preview only when there was a list, and after any drill.
    expect(canGoBack(openPeek("Gateway", [FIRST]))).toBe(false);
    expect(canGoBack(openPeek("Gateway", [FIRST, SECOND], FIRST))).toBe(true);
    const deeper = drillInto(openPeek("Gateway", [FIRST]), SECOND);
    expect(canGoBack(deeper)).toBe(true);
    expect(currentOf(goBack(deeper))).toEqual(FIRST);
    expect(canGoBack(goBack(deeper))).toBe(false);
    expect(peekPath("p-1", FIRST)).toBe("/projects/p-1/modules/architecture/diagrams/dgm-2");
    expect(peekPath("p-1", SECOND, "dgm-1")).toBe("/projects/p-1/modules/architecture/state-machine-diagrams/smd-1?from=dgm-1");
  },
};

export const LongText: Story = {
  render: () => (
    <TextStress render={(long) => (
      <PeekChoiceList
        title="Orders"
        choices={[
          { kind: "diagram", id: "d-1", code: "DGM-001", name: stressText(long, "Orders internals") },
          { kind: "machine", id: "m-1", code: "SMD-001", name: stressText(long, "Order life") },
          { kind: "diagram", id: "d-2", code: "DGM-002", name: stressText(long, "Deployment", "word") },
        ]}
        label={(target) => `${target.code} ${target.name}`} onChoose={() => undefined}
      />
    )} width={420} />
  ),
  play: async ({ canvasElement }) => { await expectStressStable(canvasElement); },
};

/** The frame in a column of a given height, as the panel body gives it: a title row, then the frame. */
function FrameIn({ height }: { height: number }) {
  return (
    <div data-testid="column" style={{ height, overflowY: "auto", display: "flex", flexDirection: "column", width: 300 }}>
      <div className="stack" style={{ flex: "1 0 auto" }}>
        <p style={{ margin: 0, height: 40 }}>Title row</p>
        <PeekFrame><div data-testid="drawing" style={{ height: "100%" }} /></PeekFrame>
      </div>
    </div>
  );
}

export const TheDrawingTakesAllTheHeightUnderTheTitleRow: Story = {
  render: () => <FrameIn height={900} />,
  play: async ({ canvasElement }) => {
    const column = within(canvasElement).getByTestId("column");
    const frame = within(canvasElement).getByTestId("peek-frame");
    expect(Math.round(frame.getBoundingClientRect().bottom)).toBe(Math.round(column.getBoundingClientRect().bottom));
    expect(frame.getBoundingClientRect().height).toBeGreaterThan(PEEK_MIN_HEIGHT);
    expect(within(canvasElement).getByTestId("drawing").getBoundingClientRect().height).toBe(frame.getBoundingClientRect().height);
    expect(column.scrollHeight).toBe(column.clientHeight);
  },
};

export const AShortWindowKeepsTheMinimumHeightAndScrolls: Story = {
  render: () => <FrameIn height={240} />,
  play: async ({ canvasElement }) => {
    const column = within(canvasElement).getByTestId("column");
    const frame = within(canvasElement).getByTestId("peek-frame");
    expect(frame.getBoundingClientRect().height).toBe(PEEK_MIN_HEIGHT);
    expect(column.scrollHeight).toBeGreaterThan(column.clientHeight);
  },
};

export const ThePreviewPanelIsResizableAndItsDrawingMeetsTheBodysFoot: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await previewBadge(canvas, "Gateway"));
    const dialog = await panel("Preview of DGM-002 Gateway internals");
    expect(await within(dialog).findByLabelText("Auth, node")).toBeInTheDocument();
    expect(within(dialog).getByRole("separator", { name: "Resize panel" })).toBeInTheDocument();
    const frame = within(dialog).getByTestId("peek-frame").getBoundingClientRect();
    const drawing = dialog.querySelector(".react-flow") as HTMLElement;
    expect(Math.abs(drawing.getBoundingClientRect().height - frame.height)).toBeLessThanOrEqual(1);
    const bodyElement = dialog.querySelector(".dialog-body") as HTMLElement;
    const bottomPadding = parseFloat(getComputedStyle(bodyElement).paddingBottom);
    expect(Math.abs(bodyElement.getBoundingClientRect().bottom - bottomPadding - frame.bottom)).toBeLessThanOrEqual(1);
  },
};
